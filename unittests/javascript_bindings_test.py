# Copyright (c) 2026 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

"""Javascript bindings and callbacks in a cross-site iframe, in each
renderer process model (Issue #468).

The page is served from 127.0.0.1 and its iframe from localhost, which are
different sites. The same checks run in three test processes:
 - the default: site isolation, the iframe runs in its own renderer process,
 - the site-per-process switch: the same, set explicitly,
 - the disable-site-isolation-trials switch: the iframe shares the main
   frame's renderer process.
The first two run without Chromium's spare renderer process, see
NO_SPARE_RENDERER.

Checked:
 1. With bindToFrames=True the cross-site iframe gets the bindings, and runs
    in the expected process. Callback ids are counted per renderer process,
    so the first callbacks of the main frame and the iframe have the same id
    in two processes and different ids in one.
 2. JavascriptCallback.Call() runs the callback in the frame that passed
    it. In two processes the callback ids are the same, so a call sent to
    the wrong process would run the wrong callback.
 3. Rebind() updates the bindings in the iframe.
 4. After SetJavascriptBindings() with bindToFrames=False, the main frame
    gets the new bindings and a new document in the iframe gets none.
 5. SetJavascriptBindings() with bindToFrames=True sets the bindings in the
    iframe that is already loaded.
"""

import unittest
# noinspection PyUnresolvedReferences
import _test_runner
from _common import *

from cefpython3 import cefpython as cef

import http.server
import os
import socketserver
import sys
import threading

TIMEOUT = 20

# Each document logs the bindings that its first script sees, and again a
# bit later, with a random id of the document. It waits for the bindings,
# which may reach its renderer process after its page started, and passes
# a callback to Python.
PAGE = """
<!DOCTYPE html>
<html><head><title>{name}</title></head><body>
<h1>{name}</h1>
{iframe}
<script>
var NAME = "{name}";
var DOCUMENT = Math.random().toString(36).slice(2);
function describe() {{
    return typeof bound_value === "undefined" ? "no bindings"
           : "bound_value=" + bound_value;
}}
function log(when) {{
    console.log(NAME + " " + DOCUMENT + " " + when + ": " + describe());
}}
log("first script");
setTimeout(function() {{ log("later"); }}, 500);
function handle(command, report) {{
    if (command === "reload") {{
        location.reload();
        return;
    }}
    if (command === "document") {{
        report(NAME, DOCUMENT);
    }} else {{
        report(NAME, command === "value" ? describe() : command);
    }}
}}
function start() {{
    if (typeof register !== "function") {{
        setTimeout(start, 10);
        return;
    }}
    register(NAME, handle);
}}
start();
</script>
</body></html>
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
        port = self.server_port
        self.main_url = "http://127.0.0.1:{port}/main".format(port=port)
        self.frame_url = "http://localhost:{port}/frame".format(port=port)
        iframe = '<iframe src="{url}"></iframe>'.format(url=self.frame_url)
        self.pages = {
            "/main": PAGE.format(name="main", iframe=iframe),
            "/frame": PAGE.format(name="frame", iframe=""),
        }


class PageHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        page = self.server.pages.get(self.path)
        if page is None:
            self.send_error(404)
            return
        body = page.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def create_bindings(external, bind_to_frames, value):
    bindings = cef.JavascriptBindings(bindToFrames=bind_to_frames,
                                      bindToPopups=False)
    bindings.SetFunction("register", external.register)
    bindings.SetProperty("bound_value", value)
    return bindings


class JavascriptBindingsChecks(object):
    # Set by the test cases below.
    SWITCHES = None  # switches for cef.Initialize()
    SEPARATE_PROCESS = None  # whether the iframe runs in its own process

    def test_cross_site_iframe(self):
        print("")
        print("CEF Python {ver}".format(ver=cef.__version__))
        print("Python {ver}".format(ver=sys.version[:6]))
        print("Switches: {switches}".format(switches=self.SWITCHES))

        server = PageServer()
        thread = threading.Thread(target=server.serve_forever)
        thread.daemon = True
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        settings = {
            "log_severity": cef.LOGSEVERITY_ERROR,
            "log_file": "",
            "root_cache_path": ROOT_CACHE_PATH,
            # cefpython picks a random remote debugging port from the range
            # the OS also uses for the server's port. If they match, DevTools
            # listens on [::1] and gets the iframe's request for localhost.
            "remote_debugging_port": -1,
        }
        cef.Initialize(settings, switches=self.SWITCHES)

        cef_active = True

        def shutdown_cef():
            nonlocal cef_active
            if cef_active:
                cef_active = False
                cef.Shutdown()

        self.addCleanup(shutdown_cef)
        subtest_message("cef.Initialize() ok")

        external = External(self)
        handler = Handler()
        browser = cef.CreateBrowserSync(url=server.main_url,
                                        window_title="Javascript bindings")
        browser.SetClientHandler(handler)
        bindings = create_bindings(external, True, 1)
        browser.SetJavascriptBindings(bindings)
        subtest_message("cef.CreateBrowserSync() ok")

        # 1. Both frames call the "register" binding.
        self.assertTrue(
            run_message_loop_until(
                lambda: external.registered("main", "frame"), TIMEOUT),
            "Timed out waiting for both frames to call register(),"
            " registered: {registered}, load errors: {errors}".format(
                registered=external.registrations,
                errors=handler.load_errors))
        main_callback = external.callbacks["main"]
        frame_callback = external.callbacks["frame"]
        self.assertTrue(main_callback.GetFrame().IsMain())
        self.assertFalse(frame_callback.GetFrame().IsMain())
        self.assertEqual(frame_callback.GetFrame().GetUrl(),
                         server.frame_url)
        # Callback ids are counted per renderer process. In one process the
        # second callback gets the next id.
        if self.SEPARATE_PROCESS:
            self.assertEqual(
                main_callback.GetId(), frame_callback.GetId(),
                "The iframe does not run in its own renderer process")
        else:
            self.assertNotEqual(
                main_callback.GetId(), frame_callback.GetId(),
                "The iframe does not share the main frame's renderer process")
        self.assertEqual(external.call(["main", "frame"], "value"),
                         [("frame", "bound_value=1"),
                          ("main", "bound_value=1")])
        subtest_message("bindings in the cross-site iframe ok")

        # 2. Each callback runs in its own frame: a call to one frame's
        # callback is answered by that frame.
        for name in ("main", "frame"):
            token = name + " token"
            self.assertEqual(external.call([name], token), [(name, token)])
        subtest_message("JavascriptCallback.Call() in the cross-site"
                        " iframe ok")

        # 3. Rebind() updates both frames. Each call is sent after the
        # bindings, through the same frame.
        bindings.SetProperty("bound_value", 2)
        bindings.Rebind()
        self.assertEqual(external.call(["main", "frame"], "value"),
                         [("frame", "bound_value=2"),
                          ("main", "bound_value=2")])
        subtest_message("Rebind() in the cross-site iframe ok")

        # 4. Bindings only for the main frame. Then a new document in the
        # iframe, which gets no bindings.
        browser.SetJavascriptBindings(create_bindings(external, False, 3))
        self.assertEqual(external.call(["main"], "value"),
                         [("main", "bound_value=3")])
        old_document = external.call(["frame"], "document")[0][1]
        external.callbacks["frame"].Call("reload", external.report)
        del frame_callback
        self.assertTrue(
            run_message_loop_until(
                lambda: handler._new_document("frame", old_document),
                TIMEOUT),
            "Timed out waiting for the reloaded iframe, console: "
            + str(handler.console_messages))
        new_document = handler._new_document("frame", old_document)
        for when in ("first script", "later"):
            self.assertEqual(
                handler._description("frame", new_document, when),
                "no bindings", when)
        subtest_message("bindToFrames=False in the cross-site iframe ok")

        # 5. Bindings for all frames again. The iframe that is loaded now
        # gets them without a new document.
        external.registrations = []
        browser.SetJavascriptBindings(create_bindings(external, True, 4))
        self.assertTrue(
            run_message_loop_until(lambda: external.registered("frame"),
                                   TIMEOUT),
            "Timed out waiting for the loaded iframe to get the bindings")
        self.assertEqual(external.call(["main", "frame"], "value"),
                         [("frame", "bound_value=4"),
                          ("main", "bound_value=4")])
        self.assertEqual(external.call(["frame"], "document"),
                         [("frame", new_document)])
        subtest_message("SetJavascriptBindings() in a loaded cross-site"
                        " iframe ok")

        del main_callback
        external.callbacks.clear()
        browser.CloseBrowser(True)
        del browser
        do_message_loop_work(25)
        shutdown_cef()
        subtest_message("cef.Shutdown() ok")
        show_test_summary(__file__)


# Chromium starts a spare renderer process ahead of time and gives it to the
# next site that needs a new process, here the cross-site iframe. In CEF 147
# a new frame in a renderer process that already runs may ask the browser
# process for its browser before the frame is registered there. The request
# then times out ("Timeout of new browser info response" in the log) and the
# iframe gets no browser, so no bindings and no V8 context callbacks. See
# https://github.com/chromiumembedded/cef/issues/4348, fixed in CEF 156.
# Without the spare process the iframe's renderer process starts after the
# browser process created the frame. Remove this after updating to CEF 156
# or newer.
NO_SPARE_RENDERER = {"disable-features": "SpareRendererForSitePerProcess"}


class JavascriptBindingsDefaultTest_IsolatedTest(JavascriptBindingsChecks,
                                                 unittest.TestCase):
    # Site isolation is the default on desktop platforms.
    SWITCHES = dict(NO_SPARE_RENDERER)
    SEPARATE_PROCESS = True


class JavascriptBindingsSitePerProcessTest_IsolatedTest(
        JavascriptBindingsChecks, unittest.TestCase):
    SWITCHES = dict(NO_SPARE_RENDERER)
    SWITCHES["site-per-process"] = ""
    SEPARATE_PROCESS = True


class JavascriptBindingsSharedProcessTest_IsolatedTest(
        JavascriptBindingsChecks, unittest.TestCase):
    SWITCHES = {"disable-site-isolation-trials": ""}
    SEPARATE_PROCESS = False


class External(object):
    def __init__(self, test_case):
        self.test_case = test_case
        self.callbacks = {}  # frame name -> JavascriptCallback
        self.registrations = []  # frame names, in the order of the calls
        self.reports = []

    def register(self, name, js_callback):
        self.callbacks[name] = js_callback
        self.registrations.append(name)

    def registered(self, *names):
        return all(name in self.registrations for name in names)

    def call(self, names, command):
        """Call the callbacks of the frames and return the sorted
        reports."""
        self.reports = []
        for name in names:
            self.callbacks[name].Call(command, self.report)
        self.test_case.assertTrue(
            run_message_loop_until(lambda: len(self.reports) >= len(names),
                                   TIMEOUT),
            "Timed out waiting for the reports of {names} to {command},"
            " reports: {reports}".format(names=names, command=command,
                                         reports=self.reports))
        # A callback called in the wrong process would report a second time
        # after the first reports.
        do_message_loop_work(25)
        return sorted(self.reports)

    def report(self, name, result):
        self.reports.append((name, result))


class Handler(object):
    def __init__(self):
        self.load_errors = []
        self.console_messages = []

    def OnLoadError(self, frame, error_code, failed_url, **_):
        self.load_errors.append((failed_url, error_code))

    def OnConsoleMessage(self, message, **_):
        print("[console] " + message)
        self.console_messages.append(message)

    def _messages(self):
        """(frame name, document id, when, description) of each message
        logged by PAGE."""
        for message in self.console_messages:
            words = message.split(" ", 2)
            if len(words) == 3 and ": " in words[2]:
                when, description = words[2].split(": ", 1)
                yield words[0], words[1], when, description

    def _new_document(self, name, old_document):
        """The id of a document of the frame other than |old_document|
        that logged its "later" message."""
        for frame, document, when, _ in self._messages():
            if (frame == name and document != old_document
                    and when == "later"):
                return document
        return None

    def _description(self, name, document, when):
        for message in self._messages():
            if message[:3] == (name, document, when):
                return message[3]
        return None


if __name__ == "__main__":
    _test_runner.main(os.path.basename(__file__))
