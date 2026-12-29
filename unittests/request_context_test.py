# Copyright (c) 2026 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

"""RequestContext and incognito mode binding tests (Issue #244).

Checked:
 1. Pre-Initialize() errors for GetGlobalContext() and CreateContext().
 2. Global vs. in-memory context wiring on CreateBrowserSync(),
    Browser.GetRequestContext(), GetCookieManager(), and WebRequest.Create().
 3. RequestContextSettings marshaling (accept_language_list,
    cookieable_schemes_*, cache_path with relative path, nonexistent child
    directory, and pathlib.Path; persist_session_cookies is accepted, its
    effect is not verified here).
 4. Invalid argument errors.
 5. Post-shutdown read-only SQLite check that Default contains global_cookie
    and none of the checked in-memory cookie names appear in discovered
    Cookies DBs under root_cache_path.
 6. unique_request_context_per_browser=True smoke test: default browsers get
    non-global contexts sharing storage, while an explicit in-memory context
    stays isolated. The Python binding does not expose handler identity, so
    uniqueness itself is not asserted here.
"""

import unittest
# noinspection PyUnresolvedReferences
import _test_runner
from _common import *

from cefpython3 import cefpython as cef

import http.server
import json
import os
import pathlib
import shutil
import socketserver
import sqlite3
import sys
import tempfile
import threading
import urllib.parse

PAGE = """
<!DOCTYPE html>
<html>
<head><title>page</title></head>
<body>
<script>
var query = new URLSearchParams(location.search);
var report = {
    id: query.get("id"),
    cookies_before: document.cookie,
    language: navigator.language
};
var cookie = query.get("cookie");
if (cookie) {
    document.cookie = cookie + "=1; max-age=86400; path=/";
}
report.cookies_after = document.cookie;
fetch("/report?data=" + encodeURIComponent(JSON.stringify(report)));
</script>
</body>
</html>
"""


class PageServer(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        # Avoid slow socket.getfqdn() reverse lookup on macOS CI runners.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def __init__(self):
        super(PageServer, self).__init__(("127.0.0.1", 0), PageHandler)
        self.base_url = "http://127.0.0.1:{port}".format(port=self.server_port)
        self.reports = {}
        self.requests = []  # (path, Cookie header, Accept-Language header)


class PageHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        self.server.requests.append((self.path,
                                     self.headers.get("Cookie"),
                                     self.headers.get("Accept-Language")))
        headers = {}
        if url.path == "/page":
            body = PAGE.encode("utf-8")
            content_type = "text/html; charset=utf-8"
        elif url.path == "/report":
            report = json.loads(urllib.parse.parse_qs(url.query)["data"][0])
            self.server.reports[report["id"]] = report
            body = b"ok"
            content_type = "text/plain"
        elif url.path == "/set-cookie":
            headers["Set-Cookie"] = "web_request_cookie=1; Max-Age=86400; Path=/"
            body = b"ok"
            content_type = "text/plain"
        elif url.path == "/echo":
            body = b"ok"
            content_type = "text/plain"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class RequestContextTest_IsolatedTest(unittest.TestCase):
    def test_request_context(self):
        """One CEF Initialize/Shutdown lifecycle per process; _test_runner.py
        isolates each test class."""

        print("")
        print("CEF Python {ver}".format(ver=cef.__version__))
        print("Python {ver}".format(ver=sys.version[:6]))

        with self.assertRaisesRegex(Exception, "Initialize"):
            cef.RequestContext.GetGlobalContext()
        with self.assertRaisesRegex(Exception, "Initialize"):
            cef.RequestContext.CreateContext()
        subtest_message("pre-Initialize() errors ok")

        server = PageServer()
        thread = threading.Thread(target=server.serve_forever)
        thread.daemon = True
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        # Fallback when CEFPYTHON_TEST_ROOT_CACHE_PATH is unset.
        root_cache_path = ROOT_CACHE_PATH
        if not root_cache_path:
            root_cache_path = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, root_cache_path, ignore_errors=True)

        settings = {
            "windowless_rendering_enabled": True,
            "root_cache_path": root_cache_path,
            "remote_debugging_port": -1,
        }
        switches = {
            "disable-gpu": "",
            "disable-gpu-compositing": "",
        }
        self.assertTrue(cef.Initialize(settings=settings, switches=switches))
        cef_active = True

        def shutdown_cef():
            nonlocal cef_active
            if cef_active:
                cef_active = False
                cef.Shutdown()
        self.addCleanup(shutdown_cef)
        subtest_message("cef.Initialize() ok")

        browsers = []

        def open_page(name, context=None, cookie=None):
            window_info = cef.WindowInfo()
            window_info.SetAsOffscreen(0)
            url = "{base}/page?id={name}".format(base=server.base_url,
                                                 name=name)
            if cookie:
                url += "&cookie=" + cookie
            browser = cef.CreateBrowserSync(window_info=window_info, url=url,
                                            request_context=context)
            self.assertIsNotNone(browser, "Failed to create browser " + name)
            browser.SetClientHandler(RenderHandler())
            browsers.append(browser)
            completed = run_message_loop_until(
                    lambda: name in server.reports)
            self.assertTrue(completed, "Timed out waiting for page " + name)
            return browser, server.reports[name]

        def visit_cookie_names(cookie_manager):
            """Names of all the cookies; there must be at least one."""
            visitor = CookieVisitor()
            self.assertTrue(cookie_manager.VisitAllCookies(visitor))
            completed = run_message_loop_until(lambda: visitor.done)
            self.assertTrue(completed, "Timed out visiting the cookies")
            return visitor.names

        def web_request(path, context=None):
            """Returns the names of the cookies that the server got."""
            request = cef.Request.CreateRequest()
            request.SetUrl(server.base_url + path)
            request.SetMethod("GET")
            request.SetFlags(cef.Request.Flags["AllowStoredCredentials"])
            client = WebRequestClient()
            count = len(server.requests)
            created = cef.WebRequest.Create(request, client,
                                            request_context=context)
            completed = run_message_loop_until(lambda: client.completed)
            self.assertTrue(completed, "Timed out waiting for " + path)
            self.assertEqual(created.GetRequestStatus(),
                             cef.WebRequest.Status["Success"])
            made = [r for r in server.requests[count:] if r[0] == path]
            self.assertEqual(len(made), 1)
            return cookie_names(made[0][1] or "")

        def run_checks():
            default_dir = os.path.join(root_cache_path, "Default")

            # Global context vs. in-memory context
            global_ctx = cef.RequestContext.GetGlobalContext()
            self.assertTrue(global_ctx.IsGlobal())
            self.assertTrue(same_path(global_ctx.GetCachePath(), default_dir))
            g1, report = open_page("g1", cookie="global_cookie")
            self.assertEqual(cookie_names(report["cookies_before"]), set())

            incognito = cef.RequestContext.CreateContext()
            self.assertEqual(incognito.GetCachePath(), "")
            self.assertFalse(incognito.IsGlobal())
            i1, report = open_page("i1", incognito, cookie="incognito_cookie")
            self.assertEqual(cookie_names(report["cookies_before"]), set())

            # Later default browser still shares storage with global context
            g2, report = open_page("g2")
            self.assertEqual(cookie_names(report["cookies_before"]),
                             {"global_cookie"})

            # Browser.GetRequestContext()
            i1_ctx = i1.GetRequestContext()
            self.assertTrue(i1_ctx.IsSame(incognito))
            self.assertTrue(i1_ctx.IsSharingWith(incognito))
            self.assertFalse(i1_ctx.IsSharingWith(global_ctx))
            g1_ctx = g1.GetRequestContext()
            self.assertTrue(g1_ctx.IsSharingWith(global_ctx))
            self.assertFalse(g1_ctx.IsSharingWith(incognito))
            self.assertTrue(g2.GetRequestContext().IsSharingWith(global_ctx))
            subtest_message("global, in-memory and Browser.GetRequestContext ok")

            # GetCookieManager() and WebRequest.Create(request_context=...)
            self.assertEqual(visit_cookie_names(incognito.GetCookieManager()),
                             {"incognito_cookie"})
            self.assertEqual(
                    visit_cookie_names(cef.CookieManager.GetGlobalManager()),
                    {"global_cookie"})
            self.assertEqual(web_request("/echo", incognito),
                             {"incognito_cookie"})
            self.assertEqual(web_request("/echo"), {"global_cookie"})
            self.assertEqual(web_request("/set-cookie", incognito),
                             {"incognito_cookie"})
            self.assertEqual(visit_cookie_names(incognito.GetCookieManager()),
                             {"incognito_cookie", "web_request_cookie"})
            self.assertEqual(
                    visit_cookie_names(global_ctx.GetCookieManager()),
                    {"global_cookie"})
            subtest_message("GetCookieManager() and WebRequest.Create() ok")

            # RequestContextSettings marshaling
            french = cef.RequestContext.CreateContext(
                    {"accept_language_list": "fr-FR,fr"})
            _, report = open_page("french", french)
            self.assertEqual(report["language"], "fr-FR")
            header = [r[2] for r in server.requests
                      if r[0].startswith("/page?id=french")]
            self.assertEqual(len(header), 1)
            self.assertTrue(header[0].startswith("fr-FR,fr"), header[0])

            no_cookies = cef.RequestContext.CreateContext(
                    {"cookieable_schemes_exclude_defaults": True})
            _, report = open_page("no_cookies", no_cookies,
                                  cookie="blocked_cookie")
            self.assertEqual(report["cookies_after"], "")

            only_http = cef.RequestContext.CreateContext(
                    {"cookieable_schemes_exclude_defaults": True,
                     "cookieable_schemes_list": "http",
                     "persist_session_cookies": True})
            _, report = open_page("only_http", only_http,
                                  cookie="http_only_cookie")
            self.assertEqual(report["cookies_after"], "http_only_cookie=1")

            # cache_path: relative path, nonexistent child, and pathlib.Path
            old_cwd = os.getcwd()
            try:
                os.chdir(root_cache_path)
                rel_ctx = cef.RequestContext.CreateContext(
                        {"cache_path": "Default"})
            finally:
                os.chdir(old_cwd)
            self.assertTrue(same_path(rel_ctx.GetCachePath(), default_dir))
            self.assertTrue(rel_ctx.IsSharingWith(global_ctx))

            new_dir = os.path.join(root_cache_path, "NonexistentProfile")
            new_ctx = cef.RequestContext.CreateContext({"cache_path": new_dir})
            self.assertTrue(same_path(new_ctx.GetCachePath(), new_dir))

            path_ctx = cef.RequestContext.CreateContext(
                    {"cache_path": pathlib.Path(root_cache_path) / "Default"})
            self.assertTrue(same_path(path_ctx.GetCachePath(), default_dir))
            self.assertTrue(path_ctx.IsSharingWith(global_ctx))
            subtest_message("RequestContextSettings ok")

            # Invalid arguments
            for args, exception in [
                    ((1,), TypeError),
                    (([("cache_path", "")],), TypeError),
                    (({"unknown": 1},), ValueError),
                    (({"cache_path": 1},), TypeError),
                    (({"cache_path": b""},), TypeError),
                    (({"accept_language_list": None},), TypeError),
                    (({"cookieable_schemes_list": 1},), TypeError)]:
                with self.assertRaises(exception, msg=repr(args)):
                    cef.RequestContext.CreateContext(*args)
            with self.assertRaisesRegex(Exception, "cannot instantiate"):
                cef.RequestContext()
            for method in [incognito.IsSame, incognito.IsSharingWith]:
                with self.assertRaises(TypeError):
                    method(None)
                with self.assertRaises(TypeError):
                    method(1)
            with self.assertRaises(TypeError):
                cef.CreateBrowserSync(url=server.base_url, request_context=1)
            with self.assertRaises(TypeError):
                cef.WebRequest.Create(cef.Request.CreateRequest(),
                                      WebRequestClient(), request_context=1)
            subtest_message("invalid arguments ok")

        run_checks()

        # Python RequestContext locals dropped when run_checks() returned.
        while browsers:
            browsers.pop().CloseBrowser(True)
        do_message_loop_work(25)
        shutdown_cef()
        subtest_message("cef.Shutdown() ok")

        # Confirm global_cookie is in Default and none of the checked
        # in-memory cookie names appear in discovered Cookies DBs under
        # root_cache_path.
        disk_cookies = read_profile_cookies(root_cache_path)
        self.assertEqual(disk_cookies.get("Default"), {"global_cookie"})
        in_memory = {"incognito_cookie", "web_request_cookie",
                     "blocked_cookie", "http_only_cookie"}
        for profile, names in disk_cookies.items():
            self.assertEqual(names & in_memory, set(),
                             "In-memory cookies found in " + profile)
        subtest_message("disk storage smoke check ok")

        show_test_summary(__file__)
        sys.stdout.flush()


class UniqueRequestContextTest_IsolatedTest(unittest.TestCase):
    def test_unique_request_context_per_browser(self):
        """One CEF Initialize/Shutdown lifecycle per process; _test_runner.py
        isolates each test class."""

        print("")
        print("unique_request_context_per_browser test")

        root_cache_path = ROOT_CACHE_PATH
        if not root_cache_path:
            root_cache_path = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, root_cache_path, ignore_errors=True)

        settings = {
            "windowless_rendering_enabled": True,
            "root_cache_path": root_cache_path,
            "unique_request_context_per_browser": True,
        }
        switches = {
            "disable-gpu": "",
            "disable-gpu-compositing": "",
        }
        self.assertTrue(cef.Initialize(settings=settings, switches=switches))
        cef_active = True

        def shutdown_cef():
            nonlocal cef_active
            if cef_active:
                cef_active = False
                cef.Shutdown()
        self.addCleanup(shutdown_cef)

        def create_browser(context=None):
            window_info = cef.WindowInfo()
            window_info.SetAsOffscreen(0)
            browser = cef.CreateBrowserSync(window_info=window_info,
                                            url="about:blank",
                                            request_context=context)
            self.assertIsNotNone(browser)
            browser.SetClientHandler(RenderHandler())
            return browser

        def run_checks():
            b1 = create_browser()
            b2 = create_browser()
            b1_ctx = b1.GetRequestContext()
            b2_ctx = b2.GetRequestContext()
            self.assertFalse(b1_ctx.IsGlobal())
            self.assertFalse(b2_ctx.IsGlobal())
            self.assertTrue(b1_ctx.IsSharingWith(b2_ctx))

            explicit = cef.RequestContext.CreateContext()
            b3 = create_browser(explicit)
            b3_ctx = b3.GetRequestContext()
            self.assertTrue(b3_ctx.IsSame(explicit))
            self.assertFalse(b3_ctx.IsSame(b1_ctx))
            self.assertFalse(b3_ctx.IsSharingWith(b1_ctx))

            for browser in (b1, b2, b3):
                browser.CloseBrowser(True)

        run_checks()
        do_message_loop_work(25)
        shutdown_cef()
        subtest_message("unique_request_context_per_browser ok")

        show_test_summary(__file__)
        sys.stdout.flush()


def cookie_names(cookies):
    return {c.split("=")[0] for c in cookies.split("; ") if c}


def same_path(path1, path2):
    return (os.path.normcase(os.path.realpath(path1))
            == os.path.normcase(os.path.realpath(path2)))


def read_profile_cookies(root_cache_path):
    """Returns {profile_dir_name: set_of_cookie_names} from SQLite DBs."""
    result = {}
    for dirpath, _, filenames in os.walk(root_cache_path):
        if "Cookies" not in filenames:
            continue
        db_path = os.path.join(dirpath, "Cookies")
        rel = os.path.relpath(dirpath, root_cache_path)
        profile = rel.split(os.sep)[0]
        db_uri = pathlib.Path(db_path).as_uri() + "?mode=ro"
        conn = sqlite3.connect(db_uri, uri=True)
        try:
            rows = conn.execute("SELECT name FROM cookies").fetchall()
        finally:
            conn.close()
        result.setdefault(profile, set()).update(row[0] for row in rows)
    return result


class CookieVisitor(object):
    def __init__(self):
        self.names = set()
        self.done = False

    def Visit(self, cookie, count, total, delete_cookie_out):
        self.names.add(cookie.GetName())
        self.done = count + 1 >= total
        return True


class WebRequestClient(object):
    def __init__(self):
        self.completed = False

    def OnRequestComplete(self, **_):
        self.completed = True

    def OnUploadProgress(self, **_):
        pass

    def OnDownloadProgress(self, **_):
        pass

    def OnDownloadData(self, **_):
        pass


class RenderHandler(object):
    def GetViewRect(self, rect_out, **_):
        rect_out.extend([0, 0, 800, 600])
        return True

    def OnPaint(self, **_):
        pass


if __name__ == "__main__":
    _test_runner.main(os.path.basename(__file__))
