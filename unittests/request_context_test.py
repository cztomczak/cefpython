# Copyright (c) 2026 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

"""RequestContext and the incognito mode (Issue #244).

Cookies and localStorage need a real origin, so the pages are served from a
local HTTP server. Each page reports the cookies and the localStorage keys that
it found when it loaded, and then sets its own, named after the tag in its URL.

Checked:
 1. GetGlobalContext() and CreateContext() raise before cef.Initialize().
 2. The global context is stored on disk, in the "Default" directory of
    root_cache_path.
 3. A browser in an in-memory context (an empty cache_path) sees none of the
    data of the global context or of another in-memory context, and neither
    sees its data. Browsers in the same context share their data.
 4. Browser.GetRequestContext(), RequestContext.IsSame(), IsSharingWith(),
    IsGlobal() and GetCachePath().
 5. RequestContext.GetCookieManager() is the cookie manager of the context.
 6. WebRequest.Create() sends and saves the cookies of the context that it is
    given, and of the global context without one.
 7. Releasing a context mid-run after a browser and a WebRequest used it.
 8. RequestContextSettings reach CEF (persist_session_cookies is accepted; its
    startup effect is not verified on CEF 147 until GetPreference is exposed).
 9. RequestContextSettings.cache_path: a child directory profile on disk,
    relative path resolution, the "Default" directory sharing with the global
    context, and fallback to in-memory storage for an invalid path.
10. Invalid arguments raise the expected exceptions.
11. After cef.Shutdown(), the SQLite Cookies databases confirm disk persistence
    for "Default" and "Profile 1" and no in-memory cookie in any Cookies DB.
12. unique_request_context_per_browser gives default browsers non-global
    contexts that share storage, while an explicit context stays isolated.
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

# Reports the cookies and the localStorage keys that the page found, then sets
# a cookie and a localStorage key named after the tag, if there is one.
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
    storage_before: [],
    language: navigator.language
};
try {
    report.storage_before = Object.keys(localStorage);
} catch (e) {
    report.storage_error = String(e);
}
var tag = query.get("tag");
if (tag) {
    document.cookie = "c_" + tag + "=1; max-age=86400; path=/";
    try {
        localStorage.setItem("k_" + tag, "1");
    } catch (e) {
        report.storage_error = String(e);
    }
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
        # HTTPServer.server_bind() sets server_name with socket.getfqdn(), a
        # reverse lookup of the address. On the GitHub Actions macOS runners
        # that lookup takes about 35 seconds, see
        # https://github.com/actions/runner-images/issues/14409. Only CGI
        # uses server_name, so bind without the lookup.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def __init__(self):
        super(PageServer, self).__init__(("127.0.0.1", 0), PageHandler)
        self.base_url = "http://127.0.0.1:{port}".format(port=self.server_port)
        self.reports = {}  # page id -> report of the page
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
            headers["Set-Cookie"] = "wr=1; Max-Age=86400; Path=/"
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
        """All the code must run inside one single test, otherwise
        strange things happen."""

        print("")
        print("CEF Python {ver}".format(ver=cef.__version__))
        print("Python {ver}".format(ver=sys.version[:6]))

        # Before cef.Initialize()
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

        # Allow running this test file directly without _test_runner.py
        # setting CEFPYTHON_TEST_ROOT_CACHE_PATH.
        root_cache_path = ROOT_CACHE_PATH
        if not root_cache_path:
            root_cache_path = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, root_cache_path, ignore_errors=True)

        settings = {
            "windowless_rendering_enabled": True,
            "root_cache_path": root_cache_path,
            # A random remote debugging port may be the port of the server.
            "remote_debugging_port": -1,
        }
        switches = {
            "disable-gpu": "",
            "disable-gpu-compositing": "",
        }
        cef.Initialize(settings=settings, switches=switches)
        cef_active = True

        def shutdown_cef():
            nonlocal cef_active
            if cef_active:
                cef_active = False
                cef.Shutdown()
        self.addCleanup(shutdown_cef)
        subtest_message("cef.Initialize() ok")

        browsers = []

        def start_page(name, context=None, tag=None):
            window_info = cef.WindowInfo()
            window_info.SetAsOffscreen(0)
            url = "{base}/page?id={name}".format(base=server.base_url,
                                                 name=name)
            if tag:
                url += "&tag=" + tag
            browser = cef.CreateBrowserSync(window_info=window_info, url=url,
                                            request_context=context)
            if browser is not None:
                browser.SetClientHandler(RenderHandler())
                browsers.append(browser)
            return browser

        def wait_page(name):
            completed = run_message_loop_until(
                    lambda: name in server.reports)
            self.assertTrue(completed, "Timed out waiting for page " + name)
            report = server.reports[name]
            self.assertNotIn("storage_error", report)
            return report

        def open_page(name, context=None, tag=None):
            browser = start_page(name, context, tag)
            self.assertIsNotNone(browser, "Failed to create browser " + name)
            return browser, wait_page(name)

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
            # Without it no cookie is sent or saved.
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
            # Global context is stored in root_cache_path/Default
            global_context = cef.RequestContext.GetGlobalContext()
            self.assertTrue(global_context.IsGlobal())
            self.assertTrue(same_path(
                    global_context.GetCachePath(),
                    os.path.join(root_cache_path, "Default")))
            g1, report = open_page("g1", tag="G")
            self.assertEqual(cookie_names(report["cookies_before"]), set())
            self.assertEqual(report["storage_before"], [])
            subtest_message("RequestContext.GetGlobalContext() ok")

            # In-memory contexts
            context_a = cef.RequestContext.CreateContext()
            self.assertEqual(context_a.GetCachePath(), "")
            self.assertFalse(context_a.IsGlobal())
            a1, report = open_page("a1", context_a, tag="A")
            self.assertEqual(cookie_names(report["cookies_before"]), set())
            self.assertEqual(report["storage_before"], [])
            # Browsers in the same context share their data
            a2, report = open_page("a2", context_a, tag="A2")
            self.assertEqual(cookie_names(report["cookies_before"]), {"c_A"})
            self.assertEqual(report["storage_before"], ["k_A"])
            # Empty dict is the same as no settings
            context_b = cef.RequestContext.CreateContext({})
            b1, report = open_page("b1", context_b, tag="B")
            self.assertEqual(cookie_names(report["cookies_before"]), set())
            self.assertEqual(report["storage_before"], [])
            # Global context stays isolated from in-memory contexts
            _, report = open_page("g2")
            self.assertEqual(cookie_names(report["cookies_before"]), {"c_G"})
            self.assertEqual(report["storage_before"], ["k_G"])
            subtest_message("RequestContext.CreateContext() in-memory ok")

            # Browser.GetRequestContext()
            a1_context = a1.GetRequestContext()
            self.assertTrue(a1_context.IsSame(context_a))
            self.assertTrue(a1_context.IsSharingWith(context_a))
            self.assertTrue(a1_context.IsSharingWith(a2.GetRequestContext()))
            self.assertFalse(a1_context.IsSame(context_b))
            self.assertFalse(a1_context.IsSharingWith(context_b))
            self.assertFalse(a1_context.IsSharingWith(global_context))
            g1_context = g1.GetRequestContext()
            self.assertTrue(g1_context.IsSharingWith(global_context))
            self.assertFalse(g1_context.IsSharingWith(context_a))
            self.assertTrue(same_path(
                    g1_context.GetCachePath(),
                    os.path.join(root_cache_path, "Default")))
            subtest_message("Browser.GetRequestContext() ok")

            # Cookie managers
            self.assertEqual(visit_cookie_names(context_a.GetCookieManager()),
                             {"c_A", "c_A2"})
            self.assertEqual(visit_cookie_names(context_b.GetCookieManager()),
                             {"c_B"})
            self.assertEqual(visit_cookie_names(g1_context.GetCookieManager()),
                             {"c_G"})
            self.assertEqual(
                    visit_cookie_names(cef.CookieManager.GetGlobalManager()),
                    {"c_G"})
            subtest_message("RequestContext.GetCookieManager() ok")

            # WebRequest sends and saves cookies in the given context
            self.assertEqual(web_request("/set-cookie", context_b), {"c_B"})
            self.assertEqual(visit_cookie_names(context_b.GetCookieManager()),
                             {"c_B", "wr"})
            self.assertEqual(
                    visit_cookie_names(global_context.GetCookieManager()),
                    {"c_G"})
            self.assertEqual(web_request("/echo", context_b), {"c_B", "wr"})
            self.assertEqual(web_request("/echo"), {"c_G"})
            self.assertEqual(web_request("/set-cookie", global_context),
                             {"c_G"})
            self.assertEqual(
                    visit_cookie_names(global_context.GetCookieManager()),
                    {"c_G", "wr"})
            self.assertEqual(web_request("/echo", context_a), {"c_A", "c_A2"})
            subtest_message("WebRequest.Create() with a request context ok")

            # Release a context mid-run after browser and WebRequest use
            b1.CloseBrowser(True)
            browsers.remove(b1)
            del b1
            do_message_loop_work(25)
            del context_b
            context_c = cef.RequestContext.CreateContext()
            _, report = open_page("c1", context_c, tag="C")
            self.assertEqual(cookie_names(report["cookies_before"]), set())
            self.assertEqual(report["storage_before"], [])
            subtest_message("context release mid-run ok")

            # RequestContextSettings
            french = cef.RequestContext.CreateContext(
                    {"accept_language_list": "fr-FR,fr"})
            _, report = open_page("french", french)
            self.assertEqual(report["language"], "fr-FR")
            header = [r[2] for r in server.requests
                      if r[0].startswith("/page?id=french")]
            self.assertEqual(header, ["fr-FR,fr;q=0.9"])
            no_cookies = cef.RequestContext.CreateContext(
                    {"cookieable_schemes_exclude_defaults": True})
            _, report = open_page("no_cookies", no_cookies, tag="N")
            self.assertEqual(report["cookies_after"], "")
            only_http = cef.RequestContext.CreateContext(
                    {"cookieable_schemes_exclude_defaults": True,
                     "cookieable_schemes_list": "http"})
            _, report = open_page("only_http", only_http, tag="H")
            self.assertEqual(report["cookies_after"], "c_H=1")
            subtest_message("RequestContextSettings ok")

            # cache_path in root_cache_path
            profile_path = os.path.join(root_cache_path, "Profile 1")
            profile_context = cef.RequestContext.CreateContext(
                    {"cache_path": profile_path,
                     "persist_session_cookies": True})
            self.assertTrue(same_path(profile_context.GetCachePath(),
                                      profile_path))
            self.assertFalse(profile_context.IsSharingWith(global_context))
            # A new disk-backed context may not be ready right away, so retry
            # browser creation while pumping the message loop.
            created = run_message_loop_until(
                    lambda: start_page("profile", profile_context,
                                       tag="P") is not None)
            self.assertTrue(created, "Failed to create browser profile")
            report = wait_page("profile")
            self.assertEqual(cookie_names(report["cookies_before"]), set())
            self.assertEqual(report["storage_before"], [])
            # Profile shares data with itself and stays isolated from global
            _, report = open_page("profile2", profile_context)
            self.assertEqual(cookie_names(report["cookies_before"]), {"c_P"})
            self.assertEqual(report["storage_before"], ["k_P"])
            self.assertEqual(
                    visit_cookie_names(profile_context.GetCookieManager()),
                    {"c_P"})
            self.assertNotIn(
                    "c_P",
                    visit_cookie_names(global_context.GetCookieManager()))
            # Relative path is resolved against cwd; reuse "Default" to avoid
            # starting up an extra disk profile.
            old_cwd = os.getcwd()
            try:
                os.chdir(root_cache_path)
                rel_context = cef.RequestContext.CreateContext(
                        {"cache_path": "Default"})
            finally:
                os.chdir(old_cwd)
            self.assertTrue(same_path(
                    rel_context.GetCachePath(),
                    os.path.join(root_cache_path, "Default")))
            self.assertTrue(rel_context.IsSharingWith(global_context))
            # Default directory shares with global context (c_G from the global
            # page, wr from the WebRequest check). Also checks pathlib.Path.
            default_context = cef.RequestContext.CreateContext(
                    {"cache_path": pathlib.Path(root_cache_path) / "Default"})
            self.assertTrue(default_context.IsSharingWith(global_context))
            _, report = open_page("default", default_context)
            self.assertEqual(cookie_names(report["cookies_before"]),
                             {"c_G", "wr"})
            # Invalid cache_path outside root_cache_path falls back to memory
            outside_path = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, outside_path, ignore_errors=True)
            print("NOTE: the following invalid cache_path ERRORs are expected",
                  flush=True)
            bad_context = cef.RequestContext.CreateContext(
                    {"cache_path": outside_path})
            self.assertEqual(bad_context.GetCachePath(), "")
            subtest_message("RequestContextSettings.cache_path ok")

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
            for method in [context_a.IsSame, context_a.IsSharingWith]:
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

        # All RequestContext locals dropped when run_checks() returned; now
        # close browsers and shut down CEF.
        while browsers:
            browsers.pop().CloseBrowser(True)
        do_message_loop_work(25)
        shutdown_cef()
        subtest_message("cef.Shutdown() ok")

        # Verify SQLite Cookies databases on disk after shutdown
        disk_cookies = read_profile_cookies(root_cache_path)
        self.assertEqual(disk_cookies.get("Default"), {"c_G", "wr"})
        self.assertEqual(disk_cookies.get("Profile 1"), {"c_P"})
        in_memory = {"c_A", "c_A2", "c_B", "c_C", "c_H", "c_N"}
        for profile, names in disk_cookies.items():
            self.assertEqual(names & in_memory, set(),
                             "In-memory cookies found in " + profile)
        subtest_message("disk storage verified ok")

        show_test_summary(__file__)
        sys.stdout.flush()


class UniqueRequestContextTest_IsolatedTest(unittest.TestCase):
    def test_unique_request_context_per_browser(self):
        """All the code must run inside one single test, otherwise
        strange things happen."""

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
        cef.Initialize(settings=settings, switches=switches)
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
            # Each default browser wraps the global context with its own
            # handler: IsGlobal() is False, while CEF reports the same
            # underlying browser context as sharing storage (and IsSame True).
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
