# Copyright (c) 2026 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

"""Callbacks are released when they are no longer used (Issue #390).

A javascript function passed to Python is kept by the renderer process and a
python function passed to javascript by the browser process. Each is dropped
when the other side frees its wrapper, not only when the frame goes away.
Python functions are tracked with weakref.ref and javascript functions with
WeakRef, collected with gc.collect() and the javascript gc() function that
the "--expose-gc" setting adds. Checked:
 1. Callbacks that are passed back and forth are collected.
 2. A function name that the page chooses cannot break or forge the
    JavascriptCallback that Python gets.
 3. A callback that is still referenced stays callable and is collected
    after its last reference is dropped.
 4. The python callbacks of a message that failed to convert are dropped.
 5. The javascript callbacks of a call that was rejected, because its binding
    was replaced, are dropped. The new binding is called exactly once.
 6. Callbacks that worker threads call and drop are collected.
 7. The python callbacks of a cross-site iframe that is removed are dropped.
 8. The same for a same-site iframe, also when OnContextReleased raises.
 9. A restored page can still invoke its Python callbacks. A JavaScript
    callback that Python dropped while the page was in the back/forward
    cache is collected after the page is restored, also one of a same-site
    iframe.
10. All are gone when the browser is closed, also when OnBeforeClose raises.
A second test process runs without the back/forward cache and checks that the
python callbacks of a page are dropped after another page replaces it, without
a further navigation.
"""

import unittest
# noinspection PyUnresolvedReferences
import _test_runner
from _common import *
from javascript_bindings_test import PageServer, NO_SPARE_RENDERER

from cefpython3 import cefpython as cef

import collections
import gc
import json
import os
import queue
import sys
import threading
import time
import weakref

TIMEOUT = 20
COUNT = 50  # callbacks passed in a round trip
CHILDREN = 3  # iframes added and removed
WORKERS = 4  # threads that call and drop callbacks
# The first name looks like the rest of the JSON that describes a callback.
FUNCTION_NAMES = ['x","callbackId":1,"z":"', 'a\\"b\né']

# A script runs when the bindings are there. refs holds WeakRef objects of
# the javascript functions that a step passed to Python.
PAGE = """
<!DOCTYPE html>
<html><head><title>{name}</title></head><body>
{frame}
<script>
var refs = [];
function reportLive() {{
    record("live", refs.filter(function(ref) {{
        return ref.deref() !== undefined;
    }}).length);
}}
function onShow(event) {{
    if (typeof record !== "function") {{
        setTimeout(function() {{ onShow(event); }}, 10);
        return;
    }}
    record("pageshow", ["{name}", event.persisted]);
}}
addEventListener("pageshow", onShow);
function ready() {{
    if (typeof receive !== "function") {{
        setTimeout(ready, 10);
        return;
    }}
    {script}
}}
ready();
</script>
</body></html>
"""

MAIN_SCRIPT = 'record("ready", typeof gc);'
CHILD_SCRIPT = ('receive("child", {index}, function(cb) {{'
                ' window.kept = cb; cb({index}); }});')
PAGE_SCRIPT = ('const f = function(cb) { window.kept = cb; cb(0); };'
               ' refs.push(new WeakRef(f)); receive("page", 0, f);')
# An iframe of the same site: its javascript callbacks are called through
# the main frame. Its function is tracked by the page that contains it.
PAGE_FRAME_SCRIPT = (
    'const f = function(cb) { window.kept = cb; cb(0); };'
    ' parent.refs.push(new WeakRef(f)); receive("pageframe", 0, f);')


class CallbackReleaseTestBase(object):
    def start_server(self, pages):
        server = PageServer()
        server.pages = pages
        thread = threading.Thread(target=server.serve_forever)
        thread.daemon = True
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def initialize_cef(self, switches):
        """Returns a function that calls cef.Shutdown() once."""
        print("")
        print("CEF Python {ver}".format(ver=cef.__version__))
        print("Python {ver}".format(ver=sys.version[:6]))
        settings = {
            "root_cache_path": ROOT_CACHE_PATH,
            "remote_debugging_port": -1,
            "javascript_flags": "--expose-gc",
        }
        cef.Initialize(settings, switches=switches)
        cef_active = True

        def shutdown_cef():
            nonlocal cef_active
            if cef_active:
                cef_active = False
                cef.Shutdown()

        self.addCleanup(shutdown_cef)
        subtest_message("cef.Initialize() ok")
        return shutdown_cef

    def create_browser(self, url, external, handler):
        browser = cef.CreateBrowserSync(url=url,
                                        window_title="Callback release")
        browser.SetClientHandler(handler)
        external.browser = browser
        browser.SetJavascriptBindings(external.create_bindings(True))
        return browser


class CallbackReleaseTest_IsolatedTest(CallbackReleaseTestBase,
                                       unittest.TestCase):

    def test_callbacks_are_released(self):
        pages = {
            "/main": PAGE.format(name="main", frame="", script=MAIN_SCRIPT),
            "/page": PAGE.format(name="page", script=PAGE_SCRIPT,
                                 frame='<iframe src="/pageframe"></iframe>'),
            "/pageframe": PAGE.format(name="pageframe", frame="",
                                      script=PAGE_FRAME_SCRIPT),
            # The page that follows the page that holds a callback.
            "/other": "<!DOCTYPE html><title>other</title>",
        }
        for index in range(CHILDREN):
            script = CHILD_SCRIPT.format(index=index)
            pages["/frame%d" % index] = PAGE.format(
                name="child", frame="", script=script)
        server = self.start_server(pages)
        other_site = server.frame_url.rsplit("/", 1)[0]

        shutdown_cef = self.initialize_cef(dict(NO_SPARE_RENDERER))
        external = External(self)
        handler = Handler()
        browser = self.create_browser(server.main_url, external, handler)
        self.assertTrue(
            run_message_loop_until(lambda: "ready" in external.reports,
                                   TIMEOUT),
            "Timed out waiting for the page, load errors: "
            + str(handler.load_errors))
        self.assertEqual(external.reports["ready"], "function",
                         "gc() is not exposed to javascript")
        subtest_message("cef.CreateBrowserSync() ok")

        # 1. Round trips: javascript passes a function, Python calls it with
        # a python function, which javascript calls and drops.
        external.start_step()
        browser.ExecuteJavascript(
            "for (let i = 0; i < %d; i++) {"
            " const f = function(cb) { cb(i); };"
            " refs.push(new WeakRef(f)); receive('ordinary', i, f); }"
            % COUNT)
        # The call of each callback is answered with its own index.
        self.assertTrue(
            run_message_loop_until(
                lambda: external.answered("ordinary", COUNT), TIMEOUT),
            "Timed out waiting for the callbacks, answered: "
            + str(external.calls))
        self.assertEqual(external.mismatches, [])
        external.wait_until_collected("ordinary")
        subtest_message("round trips of %d callbacks ok" % COUNT)

        # 2. The page picks the names of its functions. A quote, a backslash
        # or a newline in a name must not break the data that describes the
        # callback, and a name that looks like JSON must not change its id.
        external.start_step()
        for index, name in enumerate(FUNCTION_NAMES):
            literal = json.dumps(name)
            browser.ExecuteJavascript(
                "receive('named', %d, ({%s: function() {}})[%s]);"
                % (index, literal, literal))
        self.assertTrue(
            run_message_loop_until(
                lambda: len(external.names) == len(FUNCTION_NAMES), TIMEOUT),
            "Timed out waiting for the callbacks: " + str(external.names))
        for index, name in enumerate(FUNCTION_NAMES):
            function_name, callback_id = external.names[index]
            self.assertEqual(function_name, name)
            self.assertGreater(callback_id, 1)
        subtest_message("function names chosen by the page ok")

        # 3. A callback that javascript keeps and calls twice, with
        # references to the python callback nested in the arguments.
        external.start_step()
        browser.ExecuteJavascript(
            "{ const f = function(x) { if (x) { window.keep = x[0].cb; }"
            " window.keep(1); };"
            " refs.push(new WeakRef(f)); receive('hold', 0, f); }")
        self.assertTrue(
            run_message_loop_until(
                lambda: external.calls[("hold", 1)] == 1, TIMEOUT),
            "Timed out waiting for the first call: " + str(external.calls))
        external.collect_once()
        self.assertEqual(external.live_python("hold"), 1)
        self.assertEqual(external.live_javascript(), 1)
        external.held[0].Call()
        self.assertTrue(
            run_message_loop_until(
                lambda: external.calls[("hold", 1)] == 2, TIMEOUT),
            "Timed out waiting for the second call: " + str(external.calls))
        external.collect_once()
        self.assertEqual(external.live_python("hold"), 1)
        self.assertEqual(external.live_javascript(), 1)
        external.held.clear()
        browser.ExecuteJavascript("window.keep = null;")
        external.wait_until_collected("hold")
        subtest_message("a callback that is called twice and then dropped"
                        " ok")

        # 4. Failed conversion: an argument is nested too deeply, so the
        # message with the python callback in front of it is not sent.
        external.start_step()
        browser.ExecuteJavascript(
            "for (let i = 0; i < 10; i++) {"
            " const f = function() {};"
            " refs.push(new WeakRef(f)); receive('failed', i, f); }")
        self.assertTrue(
            run_message_loop_until(lambda: len(external.errors) == 10,
                                   TIMEOUT),
            "Timed out waiting for the conversion errors")
        self.assertIn("max nesting level", external.errors[0])
        external.errors.clear()
        self.assertEqual(external.live_python("failed"), 0)
        external.wait_until_collected("failed")
        subtest_message("python callbacks of failed conversions ok")

        # 5. A binding replaced during a burst of calls. The page sends all
        # the calls before the first one is handled. Nine are rejected.
        external.start_step()
        browser.ExecuteJavascript(
            "for (let i = 0; i < 10; i++) {"
            " const f = function() {};"
            " refs.push(new WeakRef(f)); receive('swap', i, f); }"
            " record('sent', 10);")
        self.assertTrue(
            run_message_loop_until(lambda: "sent" in external.reports,
                                   TIMEOUT), "Timed out waiting for the page")
        external.wait_until_collected("swap")
        do_message_loop_work(25)
        self.assertEqual(external.received["swap"], 1)
        browser.SetJavascriptBindings(external.create_bindings(True))
        subtest_message("javascript callbacks of rejected calls ok")

        # 6. Worker threads call the callbacks with a python function and drop
        # the last reference, while the UI thread runs the message loop.
        external.start_step()
        threads = [threading.Thread(target=external.work, daemon=True)
                   for _ in range(WORKERS)]
        for thread in threads:
            thread.start()
        browser.ExecuteJavascript(
            "for (let i = 0; i < %d; i++) {"
            " const f = function(cb) { cb(i); };"
            " refs.push(new WeakRef(f)); receive('worker', i, f); }"
            % COUNT)
        self.assertTrue(
            run_message_loop_until(
                lambda: external.answered("worker", COUNT), TIMEOUT),
            "Timed out waiting for the worker threads, answered: "
            + str(external.calls))
        for _ in threads:
            external.jobs.put(None)
        for thread in threads:
            thread.join(TIMEOUT)
            self.assertFalse(thread.is_alive())
        self.assertEqual(external.errors, [])
        self.assertEqual(external.mismatches, [])
        external.wait_until_collected("worker")
        subtest_message("callbacks used by worker threads ok")

        # 7. Cross-site iframes, each holds a python callback until removed.
        for index in range(CHILDREN):
            external.start_step()
            browser.ExecuteJavascript(
                "{ const frame = document.createElement('iframe');"
                " frame.src = '%s/frame%d'; document.body.append(frame); }"
                % (other_site, index))
            self.assertTrue(
                run_message_loop_until(
                    lambda: external.calls[("child", index)] == 1, TIMEOUT),
                "Timed out waiting for the iframe: " + str(external.calls))
            external.collect_once()
            self.assertEqual(external.live_python("child"), 1)
            browser.ExecuteJavascript(
                "document.querySelector('iframe').remove();")
            self.assertTrue(
                run_message_loop_until(
                    lambda: external.live_python("child") == 0, TIMEOUT),
                "The python callback of a removed iframe is alive")
        self.assertEqual(external.mismatches, [])
        subtest_message("python callbacks of removed iframes ok")

        # 8. A same-site iframe, and OnContextReleased of the handler raises.
        external.start_step()
        child_calls_before = external.calls[("child", 0)]
        browser.ExecuteJavascript(
            "{ const frame = document.createElement('iframe');"
            " frame.src = '/frame0'; document.body.append(frame); }")
        self.assertTrue(
            run_message_loop_until(
                lambda: (external.calls[("child", 0)]
                         == child_calls_before + 1), TIMEOUT),
            "Timed out waiting for the iframe: " + str(external.calls))
        self.assertEqual(external.mismatches, [])
        self.assertEqual(external.live_python("child"), 1)
        handler.raise_in_context_released = True
        with HookedExceptions() as hooked:
            browser.ExecuteJavascript(
                "document.querySelector('iframe').remove();")
            self.assertTrue(
                run_message_loop_until(
                    lambda: (hooked.types
                             and external.live_python("child") == 0),
                    TIMEOUT),
                "The python callback of a removed iframe is alive, raised: "
                + str(hooked.types))
        handler.raise_in_context_released = False
        self.assertEqual(hooked.types, [RuntimeError])
        subtest_message("OnContextReleased that raises ok")

        # 9. Another site and back. The page and its same-site iframe each
        # pass a javascript function and hold a python callback. Chromium
        # keeps the page in the back/forward cache, so going back shows the
        # same document.
        browser.GetMainFrame().LoadUrl(
            server.main_url.replace("/main", "/page"))
        self.assertTrue(
            run_message_loop_until(
                lambda: (external.calls[("page", 0)] == 1
                         and external.calls[("pageframe", 0)] == 1
                         and len(external.pageshows("page")) == 1), TIMEOUT),
            "Timed out waiting for the page: " + str(external.calls))
        browser.GetMainFrame().LoadUrl(other_site + "/other")
        self.assertTrue(
            run_message_loop_until(
                lambda: handler._loaded(other_site + "/other"), TIMEOUT),
            "Timed out waiting for the other site")
        # Drop the python objects of the javascript functions while the
        # page is away.
        self.assertEqual(len(external.held), 2)
        external.held.clear()
        do_message_loop_work(25)
        browser.GoBack()
        self.assertTrue(
            run_message_loop_until(
                lambda: len(external.pageshows("page")) == 2, TIMEOUT),
            "Timed out waiting for the first page: " + str(external.shows))
        self.assertTrue(external.pageshows("page")[-1],
                        "The page was not restored from the back/forward"
                        " cache")
        external.wait_until_collected("page", expected_python=1)
        self.assertEqual(external.live_python("pageframe"), 1)
        browser.ExecuteJavascript("window.kept(1); frames[0].kept(1);")
        self.assertTrue(
            run_message_loop_until(
                lambda: (external.calls[("page", 1)] == 1
                         and external.calls[("pageframe", 1)] == 1),
                TIMEOUT),
            "A python callback of a restored page was dropped: "
            + str(external.calls))
        subtest_message("callbacks of a restored page ok")

        # 10. Browser close. OnBeforeClose of the handler raises, which must
        # not stop the cleanup.
        external.held.clear()
        handler.raise_in_before_close = True
        with HookedExceptions() as hooked:
            browser.CloseBrowser(True)
            del browser
            external.browser = None

            def all_released():
                gc.collect()
                return not any(external.live_python(kind)
                               for kind in external.refs)

            self.assertTrue(run_message_loop_until(all_released, TIMEOUT),
                            "Python callbacks are alive after the browser"
                            " was closed")
        self.assertEqual(hooked.types, [RuntimeError])
        shutdown_cef()
        subtest_message("python callbacks released at browser close ok")
        show_test_summary(__file__)


class CallbackReleaseNoPageCacheTest_IsolatedTest(CallbackReleaseTestBase,
                                                  unittest.TestCase):

    def test_callbacks_of_replaced_page(self):
        server = self.start_server({
            "/main": PAGE.format(name="main", frame="", script=PAGE_SCRIPT),
            "/other": "<!DOCTYPE html><title>other</title>",
        })
        other_url = server.frame_url.rsplit("/", 1)[0] + "/other"
        switches = dict(NO_SPARE_RENDERER)
        switches["disable-features"] += ",BackForwardCache"
        shutdown_cef = self.initialize_cef(switches)
        external = External(self)
        handler = Handler()
        browser = self.create_browser(server.main_url, external, handler)
        self.assertTrue(
            run_message_loop_until(
                lambda: external.calls[("page", 0)] == 1, TIMEOUT),
            "Timed out waiting for the page, load errors: "
            + str(handler.load_errors))
        external.held.clear()
        self.assertEqual(external.live_python("page"), 1)

        # The browser process still knows the old main frame when the new
        # page has finished loading. The callback must not have to wait for
        # another navigation.
        browser.GetMainFrame().LoadUrl(other_url)
        self.assertTrue(
            run_message_loop_until(
                lambda: handler._loaded(other_url), TIMEOUT),
            "Timed out waiting for the other site")
        self.assertTrue(
            run_message_loop_until(
                lambda: external.live_python("page") == 0, TIMEOUT),
            "The python callback of a replaced page is alive")
        subtest_message("python callbacks of a replaced page ok")

        browser.CloseBrowser(True)
        del browser
        external.browser = None
        shutdown_cef()
        show_test_summary(__file__)


class HookedExceptions(object):
    """Collects the types of the exceptions that sys.excepthook gets."""

    def __enter__(self):
        self.types = []
        self.original = sys.excepthook
        sys.excepthook = lambda exc_type, *_: self.types.append(exc_type)
        return self

    def __exit__(self, *_):
        sys.excepthook = self.original


class External(object):
    def __init__(self, test_case):
        self.test_case = test_case
        self.browser = None
        self.refs = collections.defaultdict(list)  # kind -> weakref.ref
        self.calls = collections.Counter()  # (kind, value) -> python calls
        self.received = collections.Counter()  # kind -> receive() calls
        self.reports = {}
        self.shows = []  # (page name, persisted) of each pageshow event
        self.held = []  # JavascriptCallback objects, kept on purpose
        self.errors = []
        self.jobs = queue.Queue()  # (index, JavascriptCallback) for work()
        self.names = {}  # index -> (function name, callback id)
        self.mismatches = []
        self.live = None

    def create_bindings(self, with_receive):
        bindings = cef.JavascriptBindings(bindToFrames=True,
                                          bindToPopups=False)
        bindings.SetFunction("record", self.record)
        if with_receive:
            bindings.SetFunction("receive", self.receive)
        return bindings

    def record(self, key, value):
        if key == "live":
            self.live = value
        elif key == "pageshow":
            self.shows.append(tuple(value))
        else:
            self.reports[key] = value

    def pageshows(self, name):
        """Whether the pageshow events of a page were persisted."""
        return [persisted for page, persisted in self.shows if page == name]

    def make_callback(self, kind, index=None):
        def reply(value):
            # Each callback is first called with its own index.
            if kind in ("ordinary", "child", "worker") and value != index:
                self.mismatches.append((kind, index, value))
            self.calls[(kind, value)] += 1
        self.refs[kind].append(weakref.ref(reply))
        return reply

    def receive(self, kind, index, js_callback):
        self.received[kind] += 1
        if kind == "failed":
            deep = 1
            for _ in range(10):
                deep = [deep]
            try:
                js_callback.Call(self.make_callback(kind), deep)
            except Exception as exc:
                self.errors.append(str(exc))
        elif kind == "hold":
            self.held.append(js_callback)
            js_callback.Call([{"cb": self.make_callback(kind)}])
        elif kind == "named":
            self.names[index] = (js_callback.GetFunctionName(),
                                 js_callback.GetId())
        elif kind == "worker":
            self.jobs.put((index, js_callback))
        elif kind == "swap":
            self.browser.SetJavascriptBindings(self.create_bindings(False))
        else:
            if kind in ("page", "pageframe"):
                self.held.append(js_callback)
            js_callback.Call(self.make_callback(kind, index))

    def work(self):
        """Runs in the worker threads, None ends it."""
        for index, js_callback in iter(self.jobs.get, None):
            try:
                js_callback.Call(self.make_callback("worker", index))
            except Exception as exc:
                self.errors.append(str(exc))
            del js_callback

    def answered(self, kind, count):
        return all(self.calls[(kind, index)] == 1 for index in range(count))

    def start_step(self):
        self.browser.ExecuteJavascript("refs = [];")

    def live_python(self, kind):
        return sum(ref() is not None for ref in self.refs[kind])

    def live_javascript(self):
        """The number of live javascript functions, as the page sees it."""
        self.live = None
        self.browser.ExecuteJavascript("reportLive();")
        self.test_case.assertTrue(
            run_message_loop_until(lambda: self.live is not None, TIMEOUT),
            "Timed out waiting for the page to count its functions")
        return self.live

    def collect_once(self):
        """Run both garbage collectors and let the release messages and the
        javascript finalizers, which run after the collection, go through."""
        gc.collect()
        self.browser.ExecuteJavascript("gc();")
        run_message_loop_until(lambda: False, 0.2)

    def wait_until_collected(self, kind, expected_python=0):
        """Wait for the expected Python count and no live JS functions."""
        deadline = time.monotonic() + TIMEOUT
        while True:
            self.collect_once()
            python = self.live_python(kind)
            javascript = self.live_javascript()
            if python == expected_python and not javascript:
                return
            if time.monotonic() > deadline:
                self.test_case.fail(
                    "After collecting {kind}, expected {expected} Python and"
                    " 0 JS callbacks, got {python} Python and {javascript} JS"
                    .format(kind=kind, expected=expected_python,
                            python=python, javascript=javascript))


class Handler(object):
    def __init__(self):
        self.load_errors = []
        self.loaded_urls = []
        self.raise_in_context_released = False
        self.raise_in_before_close = False

    def OnContextReleased(self, browser, frame, **_):
        if self.raise_in_context_released:
            raise RuntimeError("expected error from OnContextReleased")

    def OnBeforeClose(self, browser, **_):
        if self.raise_in_before_close:
            raise RuntimeError("expected error from OnBeforeClose")

    def OnLoadError(self, frame, error_code, failed_url, **_):
        self.load_errors.append((failed_url, error_code))

    def OnLoadEnd(self, frame, **_):
        if frame.IsMain():
            self.loaded_urls.append(frame.GetUrl())

    def _loaded(self, url):
        return url in self.loaded_urls


if __name__ == "__main__":
    _test_runner.main(os.path.basename(__file__))
