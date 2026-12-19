# Copyright (c) 2026 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

"""PermissionHandler: OnRequestMediaAccessPermission, OnShowPermissionPrompt
and OnDismissPermissionPrompt (Issue #779).

A page asks for getUserMedia() audio, which goes through
OnRequestMediaAccessPermission, and for the notification permission, which
goes through OnShowPermissionPrompt. What the page observes (the promise
result) is checked, not only what the handler receives.

Chromium remembers an accepted or denied permission for an origin, so each
case loads the page from a new origin, c<N>.localhost."""

import unittest
# noinspection PyUnresolvedReferences
import _test_runner
from _common import *

from cefpython3 import cefpython as cef

import collections
import contextlib
import http.server
import os
import socketserver
import sys
import threading
import traceback

# The title is "ready" when the page has loaded, and "result:<outcome>" when
# the request that runProbe() started has settled.
PAGE = """<!DOCTYPE html>
<html>
<body>
<script>
var probe = new URLSearchParams(location.search).get("probe");
var probes = {
    media: function() {
        return navigator.mediaDevices.getUserMedia({audio: true})
            .then(function(stream) {
                stream.getTracks().forEach(function(t) { t.stop(); });
                return "stream";
            });
    },
    notification: function() {
        return Notification.requestPermission();
    }
};
var settled = false;
function runProbe() {
    function settle(outcome) {
        settled = true;
        document.title = "result:" + outcome;
    }
    probes[probe]().then(settle, function(error) {
        settle("error " + error.name);
    });
}
function checkpoint() {
    if (!settled) {
        document.title = "open";
    }
}
document.title = window.isSecureContext ? "ready" : "insecure";
</script>
</body>
</html>
"""

RAISED_MESSAGE = "PermissionHandler test exception"

DENIED = "error NotAllowedError"
ACCEPT = cef.CEF_PERMISSION_RESULT_ACCEPT
DENY = cef.CEF_PERMISSION_RESULT_DENY
DISMISS = cef.CEF_PERMISSION_RESULT_DISMISS
IGNORE = cef.CEF_PERMISSION_RESULT_IGNORE

# probe:     what the page requests
# mode:      what the handler does
# outcome:   what the page sees, None if the request is not settled
# dismissal: the result that OnDismissPermissionPrompt reports. Right after the
#            answer, or when "finish" ends a prompt that was left open: a
#            navigation ("navigate") or closing the browser ("close"). None for
#            a request that CEF does not report a dismissal for.
Case = collections.namedtuple(
    "Case", "name probe mode outcome dismissal finish",
    defaults=(None, None, None))

MEDIA_CASES = [
    Case("OnRequestMediaAccessPermission: return False: CEF's default"
         " handling denies", "media", "default", DENIED),
    Case("OnRequestMediaAccessPermission: MediaAccessCallback.Continue()",
         "media", "accept", "stream"),
    Case("OnRequestMediaAccessPermission: MediaAccessCallback.Cancel()",
         "media", "cancel", DENIED),
    Case("OnRequestMediaAccessPermission: Continue() after the handler"
         " returned", "media", "later", "stream"),
    Case("OnRequestMediaAccessPermission: Continue() on a non-UI thread",
         "media", "thread", "stream"),
    Case("OnRequestMediaAccessPermission: released callback denies",
         "media", "drop", DENIED),
]

PROMPT_CASES = [
    # A prompt that is not handled is ignored with Alloy style
    Case("OnShowPermissionPrompt: return False: CEF's default handling"
         " ignores", "notification", "default"),
    Case("OnShowPermissionPrompt: CEF_PERMISSION_RESULT_ACCEPT",
         "notification", "accept", "granted", ACCEPT),
    Case("OnShowPermissionPrompt: CEF_PERMISSION_RESULT_DENY",
         "notification", "deny", "denied", DENY),
    Case("OnShowPermissionPrompt: CEF_PERMISSION_RESULT_DISMISS",
         "notification", "dismiss", "default", DISMISS),
    Case("OnShowPermissionPrompt: CEF_PERMISSION_RESULT_IGNORE",
         "notification", "ignore", "default", IGNORE),
    Case("OnShowPermissionPrompt: Continue() after the handler returned",
         "notification", "later", "granted", ACCEPT),
    Case("OnShowPermissionPrompt: Continue() on a non-UI thread",
         "notification", "thread", "granted", ACCEPT),
    Case("OnShowPermissionPrompt: a result that is not a"
         " CEF_PERMISSION_RESULT_* constant raises ValueError",
         "notification", "invalid", "default", IGNORE),
    # A handled prompt that stays open is dismissed by a navigation, and CEF
    # reports IGNORE. A Continue() after that is silently dropped.
    Case("OnDismissPermissionPrompt on navigation, late Continue()",
         "notification", "hold", None, IGNORE, "navigate"),
    Case("OnShowPermissionPrompt: released callback leaves the prompt open",
         "notification", "drop", None, IGNORE, "navigate"),
]

# An exception counts as returning False and goes to sys.excepthook
RAISE_CASES = [
    Case("OnRequestMediaAccessPermission: exception counts as False",
         "media", "raise", DENIED),
    Case("OnShowPermissionPrompt: exception counts as False",
         "notification", "raise"),
]

# Closing the browser dismisses a prompt that is still open. CEF reports it
# before OnBeforeClose, while the callbacks of the browser still exist.
CLOSE_CASE = Case("OnDismissPermissionPrompt on browser close, late"
                  " Continue()", "notification", "hold", None, IGNORE,
                  "close")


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

    def origin(self, number):
        # Any c<N>.localhost name resolves to the loopback address
        return "http://c{n}.localhost:{port}".format(n=number,
                                                     port=self.server_port)


class PageHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class PermissionHandlerTest_IsolatedTest(unittest.TestCase):
    def test_permission_handler(self):
        """All the code must run inside one single test, otherwise
        strange things happen."""

        print("")
        print("CEF Python {ver}".format(ver=cef.__version__))
        print("Python {ver}".format(ver=sys.version[:6]))

        self.check_constants()
        subtest_message("permission constants ok")

        server = PageServer()
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def stop_server():
            server.shutdown()
            server.server_close()

        self.addCleanup(stop_server)

        settings = {
            "windowless_rendering_enabled": True,
            "root_cache_path": ROOT_CACHE_PATH,
            # cefpython picks a random remote debugging port from the range
            # the OS also uses for the server's port. If they match, DevTools
            # listens on [::1] and gets the requests for c<N>.localhost.
            "remote_debugging_port": -1,
        }
        switches = {
            "disable-gpu": "",
            "disable-gpu-compositing": "",
            # A fake microphone, so that a granted getUserMedia() does not
            # need audio hardware or the operating system's permission.
            "use-fake-device-for-media-stream": "",
            # Resolve c<N>.localhost directly to the IPv4 loopback address
            # the server binds to, without trying [::1] first.
            "host-resolver-rules": "MAP *.localhost 127.0.0.1",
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

        window_info = cef.WindowInfo()
        window_info.SetAsOffscreen(0)
        self.browser = cef.CreateBrowserSync(window_info=window_info,
                                             url="about:blank")
        # The dismissals and OnBeforeClose, in the order they came
        self.history = []
        self.handler = PermissionHandler(self.history)
        self.display_handler = DisplayHandler()
        self.lifespan_handler = LifespanHandler(self.history)
        for client_handler in [RenderHandler(), self.display_handler,
                               self.handler, self.lifespan_handler]:
            self.browser.SetClientHandler(client_handler)
        self.browser.SetFocus(True)
        self.browser.WasResized()
        self.server = server
        self.number = 0
        # (prompt_id, result) of every dismissal that the cases expect
        self.expected_dismissals = []
        # Runs before shutdown_cef(), also when a case fails: threads and
        # callbacks must be gone and the browser closed before CEF shuts down.
        self.addCleanup(self.cleanup)

        for case in MEDIA_CASES + PROMPT_CASES:
            self.run_case(case)
        for case in RAISE_CASES:
            with capture_exceptions() as raised:
                self.run_case(case)
            self.assertEqual(raised, [("RuntimeError", RAISED_MESSAGE)],
                             case.name)
        # The last case, it closes the browser
        self.run_case(CLOSE_CASE)
        # Every dismissal was expected, none came twice, none was missing
        dismissals = [event for event in self.history
                      if event[0] == "dismiss"]
        self.assertEqual([(event[1], event[2]) for event in dismissals],
                         self.expected_dismissals)
        subtest_message("every OnDismissPermissionPrompt was expected ok")

        self.browser = None
        shutdown_cef()
        subtest_message("cef.Shutdown() ok")

        show_test_summary(__file__)
        sys.stdout.flush()

    def check_constants(self):
        types = [getattr(cef, name) for name in dir(cef)
                 if name.startswith("CEF_PERMISSION_TYPE_")
                 and name != "CEF_PERMISSION_TYPE_NONE"]
        # Each permission type is a flag of its own
        self.assertGreaterEqual(len(types), 29)
        self.assertEqual(len(set(types)), len(types))
        for value in types:
            self.assertEqual(bin(value).count("1"), 1)
        self.assertEqual(cef.CEF_PERMISSION_TYPE_NONE, 0)
        self.assertEqual(cef.CEF_PERMISSION_TYPE_DISK_QUOTA, 1 << 6)
        self.assertEqual(cef.CEF_PERMISSION_TYPE_NOTIFICATIONS, 1 << 15)
        self.assertEqual(cef.CEF_PERMISSION_TYPE_SENSORS, 1 << 28)
        self.assertEqual(
            [cef.CEF_MEDIA_PERMISSION_NONE,
             cef.CEF_MEDIA_PERMISSION_DEVICE_AUDIO_CAPTURE,
             cef.CEF_MEDIA_PERMISSION_DEVICE_VIDEO_CAPTURE,
             cef.CEF_MEDIA_PERMISSION_DESKTOP_AUDIO_CAPTURE,
             cef.CEF_MEDIA_PERMISSION_DESKTOP_VIDEO_CAPTURE], [0, 1, 2, 4, 8])
        self.assertEqual([ACCEPT, DENY, DISMISS, IGNORE], [0, 1, 2, 3])
        self.assertFalse(hasattr(cef, "CEF_PERMISSION_RESULT_NUM_VALUES"))

    def run_case(self, case):
        handler = self.handler
        self.number += 1
        origin = self.server.origin(self.number)
        self.display_handler.title = ""
        self.browser.LoadUrl("{0}/?probe={1}".format(origin, case.probe))
        self.wait(case, "the page", lambda: self.display_handler.title
                  in ("ready", "insecure"))
        self.assertEqual(self.display_handler.title, "ready",
                         "Not a secure context: " + origin)
        begin_case(handler, case.mode)
        mark = len(self.history)
        self.browser.ExecuteJavascript("runProbe()")

        self.wait(case, "the handler", lambda: handler.calls)
        self.check_call(case, origin)
        # The answers that are given after the handler has returned
        if case.mode in ("later", "thread"):
            if case.probe == "media":
                answer = handler.calls[0]["requested_permissions"]
            else:
                answer = ACCEPT
            if case.mode == "later":
                handler.callbacks[0].Continue(answer)
            else:
                start_thread(handler, handler.callbacks[0].Continue, answer)

        if case.outcome is not None:
            self.wait(case, "the result", lambda:
                      self.display_handler.title.startswith("result:"))
            self.assertEqual(self.display_handler.title,
                             "result:" + case.outcome, case.name)
        else:
            self.browser.ExecuteJavascript("checkpoint()")
            self.wait(case, "the prompt to stay open", lambda:
                      self.display_handler.title == "open"
                      or self.display_handler.title.startswith("result:"))
            self.assertEqual(self.display_handler.title, "open", case.name)
        prompt_id = handler.calls[0].get("prompt_id")
        if case.finish is None:
            if case.dismissal is not None:
                # OnDismissPermissionPrompt follows each answered prompt
                self.check_dismissal(case, mark, prompt_id)
        else:
            self.finish(case, mark, prompt_id)

        for thread in handler.threads:
            thread.join(10)
            self.assertFalse(thread.is_alive(), "A worker thread is stuck")
        self.assertEqual(handler.errors, [])
        self.assertEqual(len(handler.calls), 1, "Called more than once")
        # Not earlier: CEF answers a media request that is released without
        # an answer, which would hide a broken Cancel() or Continue().
        handler.callbacks.clear()
        subtest_message(case.name + " ok")

    def check_call(self, case, origin):
        self.assertEqual(len(self.handler.calls), 1, case.name)
        call = dict(self.handler.calls[0])
        if case.probe == "media":
            expected = {"requested_permissions":
                        cef.CEF_MEDIA_PERMISSION_DEVICE_AUDIO_CAPTURE,
                        "frame_is_main": True}
        else:
            self.assertIsInstance(call.pop("prompt_id"), int, case.name)
            expected = {"requested_permissions":
                        cef.CEF_PERMISSION_TYPE_NOTIFICATIONS}
        expected.update({"browser_id": self.browser.GetIdentifier(),
                         "requesting_origin": origin + "/",
                         "ui_thread": True})
        self.assertEqual(call, expected, case.name)

    def check_dismissal(self, case, mark, prompt_id):
        self.wait(case, "OnDismissPermissionPrompt",
                  lambda: self.dismissals(mark))
        self.assertEqual(self.dismissals(mark),
                         [("dismiss", prompt_id, case.dismissal, True)],
                         case.name)
        self.expected_dismissals.append((prompt_id, case.dismissal))

    def dismissals(self, mark):
        return [event for event in self.history[mark:]
                if event[0] == "dismiss"]

    def finish(self, case, mark, prompt_id):
        """Ends a prompt that was left open: CEF reports IGNORE, before the
        callbacks of a closing browser are gone."""
        if case.finish == "close":
            self.browser.CloseBrowser(True)
            self.wait(case, "OnBeforeClose",
                      lambda: self.lifespan_handler.closed)
            self.assertEqual(self.history[mark:],
                             [("dismiss", prompt_id, IGNORE, True),
                              ("before_close",)], case.name)
            self.expected_dismissals.append((prompt_id, case.dismissal))
        else:
            self.browser.LoadUrl("about:blank")
            self.check_dismissal(case, mark, prompt_id)
        # The prompt is gone, so a late Continue() has no effect
        if self.handler.callbacks:
            for callback in self.handler.callbacks:
                callback.Continue(ACCEPT)
            do_message_loop_work(5)

    def cleanup(self):
        for thread in self.handler.threads:
            thread.join(10)
        self.handler.callbacks.clear()
        if self.browser is not None and not self.lifespan_handler.closed:
            self.browser.CloseBrowser(True)
            run_message_loop_until(lambda: self.lifespan_handler.closed, 5)
        self.browser = None

    def wait(self, case, what, condition):
        completed = run_message_loop_until(
            lambda: condition() or self.handler.errors)
        self.assertEqual(self.handler.errors, [])
        self.assertTrue(completed, "Case '{0}': timed out waiting for {1},"
                                   " title {2!r}".format(
                                       case.name, what,
                                       self.display_handler.title))


class RenderHandler(object):
    def GetViewRect(self, rect_out, **_):
        rect_out.extend([0, 0, 800, 600])
        return True

    def OnPaint(self, **_):
        pass


class DisplayHandler(object):
    def __init__(self):
        self.title = ""

    def OnTitleChange(self, title, **_):
        self.title = title


class LifespanHandler(object):
    def __init__(self, history):
        self.history = history
        self.closed = False

    def OnBeforeClose(self, **_):
        self.closed = True
        self.history.append(("before_close",))


def begin_case(handler, mode):
    handler.mode = mode
    handler.calls = []
    # Callbacks that are kept alive until the case has been checked
    handler.callbacks = []
    # Threads that call a callback in the "thread" mode
    handler.threads = []


def start_thread(handler, target, *args):
    """Calls target on a non-UI thread. A failure is kept, otherwise it would
    only be printed and show up as a timeout."""
    def run():
        try:
            target(*args)
        except Exception:
            handler.errors.append(traceback.format_exc())

    thread = threading.Thread(target=run)
    handler.threads.append(thread)
    thread.start()


@contextlib.contextmanager
def capture_exceptions():
    """Collects the exceptions that cefpython passes to sys.excepthook, as
    (type name, message). The test runner would count a printed traceback as
    a failure."""
    raised = []
    original_excepthook = sys.excepthook
    sys.excepthook = lambda exc_type, exc_value, exc_trace: raised.append(
        (exc_type.__name__, str(exc_value)))
    try:
        yield raised
    finally:
        sys.excepthook = original_excepthook


class PermissionHandler(object):
    """Does what the mode of the case says."""

    # Browser.SetClientHandler() treats every public method as a callback, so
    # the helpers are module functions: begin_case() and start_thread().

    def __init__(self, history):
        self.history = history
        self.errors = []
        begin_case(self, "default")

    def OnRequestMediaAccessPermission(self, browser, frame,
                                       requesting_origin,
                                       requested_permissions, callback, **_):
        # "drop" releases the callback unanswered, the other modes keep it
        if self.mode != "drop":
            self.callbacks.append(callback)
        self.calls.append({
            "browser_id": browser.GetIdentifier(),
            "frame_is_main": frame.IsMain(),
            "requesting_origin": requesting_origin,
            "requested_permissions": requested_permissions,
            "ui_thread": on_ui_thread(),
        })
        mode = self.mode
        if mode == "raise":
            raise RuntimeError(RAISED_MESSAGE)
        if mode == "default":
            return False
        if mode == "accept":
            callback.Continue(requested_permissions)
        elif mode == "cancel":
            callback.Cancel()
        # "later" and "thread": answered by the test, after this method has
        # returned. "drop": nobody answers.
        return True

    def OnShowPermissionPrompt(self, browser, prompt_id, requesting_origin,
                               requested_permissions, callback, **_):
        if self.mode != "drop":
            self.callbacks.append(callback)
        self.calls.append({
            "browser_id": browser.GetIdentifier(),
            "prompt_id": prompt_id,
            "requesting_origin": requesting_origin,
            "requested_permissions": requested_permissions,
            "ui_thread": on_ui_thread(),
        })
        mode = self.mode
        results = {"accept": ACCEPT, "deny": DENY, "dismiss": DISMISS,
                   "ignore": IGNORE}
        if mode == "raise":
            raise RuntimeError(RAISED_MESSAGE)
        if mode == "default":
            return False
        if mode in results:
            callback.Continue(results[mode])
        elif mode == "invalid":
            # CEF_PERMISSION_RESULT_NUM_VALUES is 4, which CEF does not
            # accept. It would leave the prompt unresolved.
            for value in [-1, 4, 1 << 32, "0", None]:
                try:
                    callback.Continue(value)
                except ValueError:
                    continue
                self.errors.append("Continue({0!r}) did not raise"
                                   " ValueError".format(value))
            callback.Continue(IGNORE)
        # "later" and "thread": answered by the test, after this method has
        # returned. "hold": nobody answers. "drop": nobody answers either,
        # and the callback is released.
        return True

    def OnDismissPermissionPrompt(self, prompt_id, result, **_):
        self.history.append(("dismiss", prompt_id, result, on_ui_thread()))


def on_ui_thread():
    # MessageLoopWork() runs the browser process UI thread on the thread that
    # calls it, here the main thread.
    return threading.current_thread() is threading.main_thread()


if __name__ == "__main__":
    _test_runner.main(os.path.basename(__file__))
