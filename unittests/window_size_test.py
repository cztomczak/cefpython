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

import os
import sys
import time

# Size of the rect that is passed to SetAsChild(). It is divisible by the
# common scale factors, so that the size in CSS pixels is a whole number.
WIDTH, HEIGHT = 600, 450
POPUP_WIDTH, POPUP_HEIGHT = 400, 300

# A window title that did not change for this long is the final one.
SETTLE_TIME = 0.7
TIMEOUT = 40

# window.open() is called from a page that is not loaded from a URL, so
# the popup is created with the default window info of CEF unless
# OnBeforePopup() sets one.
PAGE = """
<!DOCTYPE html>
<html><head><title>start</title></head><body>
<script>
var popup = %s ? window.open("about:blank", "p",
        "left=200,top=150,width=500,height=400") : null;
function report() {
    var values = [window.innerWidth, window.innerHeight,
                  window.devicePixelRatio];
    if (popup) {
        values.push(popup.innerWidth, popup.innerHeight);
    }
    document.title = values.join(",");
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
    ("rect", lambda: window_info("SetAsChild", rect_at(WIDTH, HEIGHT)),
     False, None),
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
        cef.Initialize(settings, switches={"disable-popup-blocking": ""})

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
                {n: (h.title, h._settled()) for n, h in handlers.items()}))
        subtest_message("window sizes reported ok")

        sizes = {name: h._sizes() for name, h in handlers.items()}
        print("Sizes in CSS pixels (width, height, scale, popup width, "
              "popup height): " + str(sizes))

        default = sizes["default"]
        default_size = default[:2]

        # 1. SetAsChild(0, rect) sets the content size.
        self.assert_size(sizes["rect"], (WIDTH, HEIGHT), "rect")
        self.assertNotEqual(default_size, sizes["rect"][:2],
                            "The default size must differ from the rect")
        subtest_message("SetAsChild(0, rect) ok")

        # 2. No rect or a rect without a positive size: the default size.
        for name in ("no_rect", "empty_rect", "negative_rect"):
            self.assertEqual(default_size, sizes[name][:2], name)
        subtest_message("SetAsChild(0) without a size ok")

        # 3. Popups. The window.open() size is what CEF gives a popup when
        # OnBeforePopup() does not set a window info.
        baseline = sizes["popup_default"][3:]
        self.assertGreater(baseline[0], 0)
        self.assertGreater(baseline[1], 0)
        self.assertNotEqual(baseline, default_size)
        for name in ("popup_child_no_rect", "popup_as_popup"):
            self.assertEqual(baseline, sizes[name][3:], name)
        subtest_message("OnBeforePopup() without a rect keeps the "
                        "window.open() size ok")
        self.assert_size(
            sizes["popup_child_rect"][3:] + (sizes["popup_child_rect"][2],),
            (POPUP_WIDTH, POPUP_HEIGHT), "popup_child_rect")
        self.assertNotEqual(baseline, sizes["popup_child_rect"][3:])
        subtest_message("OnBeforePopup() with a rect overrides the "
                        "window.open() size ok")

        for browser in all_browsers:
            browser.CloseBrowser(True)
        del browser
        do_message_loop_work(25)
        shutdown_cef()
        subtest_message("cef.Shutdown() ok")
        show_test_summary(__file__)

    def assert_size(self, size, expected, name):
        """The rect is in pixels on Windows and Linux and in points on Mac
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
        self.changed = 0

    def OnBeforePopup(self, window_info_out, **_):
        if self.popup_window_info:
            window_info_out.append(self.popup_window_info)
        return False

    def OnTitleChange(self, browser, title, **_):
        if browser.IsPopup():
            return
        self.title = title
        self.changed = time.monotonic()

    def _sizes(self):
        """(width, height, scale[, popup width, popup height])"""
        values = [float(v) for v in self.title.split(",")]
        return tuple(int(v) if i != 2 else v for i, v in enumerate(values))

    def _settled(self):
        try:
            values = self._sizes()
        except ValueError:
            return False
        if values[0] <= 0 or values[1] <= 0:
            return False
        if self.expects_popup and (len(values) < 5 or values[3] <= 0):
            return False
        return time.monotonic() - self.changed >= SETTLE_TIME


if __name__ == "__main__":
    _test_runner.main(os.path.basename(__file__))
