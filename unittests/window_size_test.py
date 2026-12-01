# Copyright (c) 2026 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

"""Test the window size set by WindowInfo.SetAsChild(0, windowRect) (Issue #712).

The content size of every window is read back from the page itself
(window.innerWidth/innerHeight and window.devicePixelRatio, reported through
the document title), so the test needs no native calls and gives the same
result at any desktop scaling (100%, 125%, 150%...).

Checked:
 1. SetAsChild(0, rect) sets the content size of the top-level window.
 2. SetAsChild(0) without a rect, and a rect without a positive size, give
    the same size as CreateBrowserSync() without window_info.
 3. In OnBeforePopup, SetAsChild(0) and SetAsPopup(0) keep the size that
    window.open() asked for, and SetAsChild(0, rect) overrides it.
"""

import unittest
# noinspection PyUnresolvedReferences
import _test_runner
from _common import *

from cefpython3 import cefpython as cef

import json
import os
import sys

# Size of the rect that is passed to SetAsChild(). It is divisible by the
# common scale factors, so that the size in CSS pixels is a whole number.
WIDTH, HEIGHT = 600, 450
POPUP_WIDTH, POPUP_HEIGHT = 400, 300
# Position of the window of the "rect" case. It is only set, not checked:
# window.screenX/screenY can report the origin of the content instead of the
# origin of the window, depending on the platform, the window decorations and
# whether the window was initialized yet (https://crbug.com/40815883). They
# are reported and printed for the log, but not asserted.
X, Y = 60, 40

# The page reports every 50 ms with a tick counter. The size of a window is
# final when this many reports in a row had the same values. The time that
# passes without a report does not count, so a stalled or throttled page is
# not taken for a stable one: it just needs more time, up to TIMEOUT.
STABLE_TICKS = 12
TIMEOUT = 40

# The values of a report that must stay the same for a window to be settled.
SIZE_KEYS = ("w", "h", "scale", "pw", "ph")

# window.open() is called from a page that is not loaded from a URL, so
# the popup is created with the default window info of CEF unless
# OnBeforePopup() sets one.
PAGE = """
<!DOCTYPE html>
<html><head><title>start</title></head><body>
<script>
var popup = %s ? window.open("about:blank", "p",
        "left=200,top=150,width=500,height=400") : null;
var tick = 0;
function report() {
    var values = {t: ++tick, w: window.innerWidth, h: window.innerHeight,
                  scale: window.devicePixelRatio,
                  x: window.screenX, y: window.screenY};
    if (popup) {
        values.pw = popup.innerWidth;
        values.ph = popup.innerHeight;
        values.px = popup.screenX;
        values.py = popup.screenY;
    }
    document.title = JSON.stringify(values);
}
setInterval(report, 50);
</script>
</body></html>
"""


def rect_at(width, height, x=50, y=50):
    return [x, y, x + width, y + height]


def window_info(parent_function, *args):
    info = cef.WindowInfo()
    getattr(info, parent_function)(0, *args)
    return info


# name -> (WindowInfo of the main window or None, open a popup,
#          WindowInfo that OnBeforePopup() returns or None)
CASES = [
    ("default", None, False, None),
    ("rect", lambda: window_info("SetAsChild",
                                 rect_at(WIDTH, HEIGHT, X, Y)), False, None),
    ("no_rect", lambda: window_info("SetAsChild"), False, None),
    ("empty_rect",
     lambda: window_info("SetAsChild", rect_at(0, 0)), False, None),
    ("negative_rect",
     lambda: window_info("SetAsChild", rect_at(-100, HEIGHT)), False, None),
    ("popup_default",
     lambda: window_info("SetAsChild", rect_at(WIDTH, HEIGHT)), True, None),
    ("popup_child_no_rect",
     lambda: window_info("SetAsChild", rect_at(WIDTH, HEIGHT)), True,
     lambda: window_info("SetAsChild")),
    ("popup_as_popup",
     lambda: window_info("SetAsChild", rect_at(WIDTH, HEIGHT)), True,
     lambda: window_info("SetAsPopup", "title")),
    ("popup_child_rect",
     lambda: window_info("SetAsChild", rect_at(WIDTH, HEIGHT)), True,
     lambda: window_info("SetAsChild",
                         rect_at(POPUP_WIDTH, POPUP_HEIGHT, 300, 300))),
]


class WindowSizeTest_IsolatedTest(unittest.TestCase):
    def test_window_size(self):
        print("")
        print("CEF Python {ver}".format(ver=cef.__version__))
        print("Python {ver}".format(ver=sys.version[:6]))

        settings = {
            "log_severity": cef.LOGSEVERITY_ERROR,
            "log_file": "",
            "root_cache_path": ROOT_CACHE_PATH,
        }
        # window.open() without a user gesture is blocked by default.
        # The windows of this test overlap, and Chromium slows down the
        # timers of the page and stops updating window.screenX/screenY of a
        # window that is covered by other windows or in the background, so
        # this is turned off.
        switches = {
            "disable-popup-blocking": "",
            "disable-backgrounding-occluded-windows": "",
            "disable-renderer-backgrounding": "",
            "disable-background-timer-throttling": "",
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

        all_browsers = []
        cef.SetGlobalClientCallback(
            "OnAfterCreated", lambda browser, **_: all_browsers.append(browser))

        handlers = {}
        for name, main_info, open_popup, popup_info in CASES:
            handler = Handler(popup_info() if popup_info else None)
            handlers[name] = handler
            kwargs = {}
            if main_info:
                kwargs["window_info"] = main_info()
            browser = cef.CreateBrowserSync(
                url=cef.GetDataUrl(PAGE % ("true" if open_popup else "false")),
                window_title=name, **kwargs)
            browser.SetClientHandler(handler)
            handler.expects_popup = open_popup
        subtest_message("cef.CreateBrowserSync() ok")

        self.assertTrue(
            run_message_loop_until(
                lambda: all(h._settled() for h in handlers.values()),
                TIMEOUT),
            "Timed out waiting for the window sizes: " + str(
                {n: (h.title, h.stable_ticks) for n, h in handlers.items()}))
        subtest_message("window sizes reported ok")

        data = {name: h.values for name, h in handlers.items()}
        print("Reported values in CSS pixels: " + str(data))

        def size(name):
            return data[name]["w"], data[name]["h"], data[name]["scale"]

        def popup_size(name):
            return data[name]["pw"], data[name]["ph"], data[name]["scale"]

        default_size = size("default")[:2]

        # 1. SetAsChild(0, rect) sets the content size.
        self.assert_size(size("rect"), (WIDTH, HEIGHT), "rect")
        self.assertNotEqual(default_size, size("rect")[:2],
                            "The default size must differ from the rect")
        subtest_message("SetAsChild(0, rect) ok")

        # 2. No rect or a rect without a positive size: the default size.
        if LINUX:
            # Independent of the comparisons below, which would also pass
            # if every window without a rect got the same wrong size. CEF
            # uses 800x600 when the bounds have no size
            # (CefBrowserPlatformDelegateNativeLinux::CreateHostWindow()).
            self.assert_size(size("default"), (800, 600), "default size")
        for name in ("no_rect", "empty_rect", "negative_rect"):
            self.assertEqual(default_size, size(name)[:2], name)
        subtest_message("SetAsChild(0) without a size ok")

        # 3. Popups. The window.open() size is what CEF gives a popup when
        # OnBeforePopup() does not set a window info.
        baseline = popup_size("popup_default")[:2]
        self.assertGreater(baseline[0], 0)
        self.assertGreater(baseline[1], 0)
        self.assertNotEqual(baseline, default_size)
        for name in ("popup_child_no_rect", "popup_as_popup"):
            self.assertEqual(baseline, popup_size(name)[:2], name)
        subtest_message("OnBeforePopup() without a rect keeps the "
                        "window.open() size ok")
        self.assert_size(popup_size("popup_child_rect"),
                         (POPUP_WIDTH, POPUP_HEIGHT), "popup_child_rect")
        self.assertNotEqual(baseline, popup_size("popup_child_rect")[:2])
        subtest_message("OnBeforePopup() with a rect overrides the "
                        "window.open() size ok")

        for browser in all_browsers:
            browser.CloseBrowser(True)
        del browser
        all_browsers.clear()
        do_message_loop_work(25)
        shutdown_cef()
        subtest_message("cef.Shutdown() ok")
        show_test_summary(__file__)

    def assert_size(self, size, expected, name):
        """Compare a size in CSS pixels with the rect.
        The rect is in pixels on Windows and Linux and in points on Mac
        (see WindowInfo.SetAsChild()). The size in CSS pixels is a whole
        number and CEF converts the rect to DIPs and back, so at a
        fractional scale factor it can differ from the rect by a pixel or
        two (of CSS pixels). It is exact at 100%."""
        width, height, scale = size[0], size[1], size[2]
        if MAC:
            scale = 1.0
        tolerance = 0 if scale == 1.0 else 2 * scale
        for value, expected_value in zip((width, height), expected):
            self.assertLessEqual(
                abs(value * scale - expected_value), tolerance,
                "{name}: size {size} at scale {scale}, expected {expected}"
                .format(name=name, size=(width, height), scale=scale,
                        expected=expected))


class Handler(object):
    def __init__(self, popup_window_info):
        self.popup_window_info = popup_window_info
        self.expects_popup = False
        self.title = ""
        self.values = {}
        self.stable_ticks = 0

    def OnBeforePopup(self, window_info_out, **_):
        if self.popup_window_info:
            window_info_out.append(self.popup_window_info)
        return False

    def OnTitleChange(self, browser, title, **_):
        if browser.IsPopup():
            return
        self.title = title
        try:
            values = json.loads(title)
        except ValueError:
            return  # The title of the page before the first report.
        # Settled when the sizes stay the same. The positions are not
        # compared: they can flip between two values (see X, Y above).
        if all(values.get(k) == self.values.get(k) for k in SIZE_KEYS):
            self.stable_ticks += 1
        else:
            self.stable_ticks = 0
        self.values = values

    def _settled(self):
        values = self.values
        if not values or values["w"] <= 0 or values["h"] <= 0:
            return False
        if self.expects_popup and not values.get("pw", 0) > 0:
            return False
        return self.stable_ticks >= STABLE_TICKS


if __name__ == "__main__":
    _test_runner.main(os.path.basename(__file__))
