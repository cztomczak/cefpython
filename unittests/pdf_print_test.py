# Copyright (c) 2026 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

"""Browser.PrintToPDF (Issue #362)."""

import unittest
# noinspection PyUnresolvedReferences
import _test_runner
from _common import *

from cefpython3 import cefpython as cef

import os
import pathlib
import re
import shutil
import sys
import tempfile
import threading
import weakref

# Three pages. The background, the heading and the paragraph that wraps give
# the settings something to change.
PARAGRAPH = "The quick brown fox jumps over the lazy dog. " * 12
g_datauri = cef.GetDataUrl("""
<!DOCTYPE html>
<html>
<head>
    <style type="text/css">
    .page {
        break-after: page;
        height: 300px;
    }
    .background {
        background: #ccc;
    }
    </style>
</head>
<body>
    <div class="page background">
        <h1>Page one</h1>
        <p>%s</p>
    </div>
    <div class="page">Page two</div>
    <div>Page three</div>
</body>
</html>
""" % PARAGRAPH)

# prefer_css_page_size needs a page size in CSS
g_css_datauri = cef.GetDataUrl("""
<!DOCTYPE html>
<html>
<head>
    <style type="text/css">
    @page {
        size: 200px 400px;
    }
    </style>
</head>
<body>Page size from CSS</body>
</html>
""")


class PdfPrintTest_IsolatedTest(unittest.TestCase):
    def test_pdf_print(self):
        """All the code must run inside one single test, otherwise
        strange things happen."""

        print("")
        print("CEF Python {ver}".format(ver=cef.__version__))
        print("Python {ver}".format(ver=sys.version[:6]))

        tmp_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp_dir, ignore_errors=True)

        settings = {
            "debug": False,
            "log_severity": cef.LOGSEVERITY_ERROR,
            "log_file": "",
            "windowless_rendering_enabled": True,
            "root_cache_path": ROOT_CACHE_PATH,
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

        window_info = cef.WindowInfo()
        window_info.SetAsOffscreen(0)
        browser = cef.CreateBrowserSync(window_info=window_info,
                                        url=g_datauri)
        load_handler = LoadHandler()
        for handler in [load_handler, RenderHandler()]:
            browser.SetClientHandler(handler)
        completed = run_message_loop_until(lambda: load_handler.loads)
        self.assertTrue(completed, "Timed out waiting for the page to load")

        callback_threads = []

        def print_to_pdf(name, pdf_settings=None, path=None):
            """Returns (path passed to the callback, ok, PDF bytes)."""
            path = path or os.path.join(tmp_dir, name + ".pdf")
            results = []

            def callback(path, ok):
                callback_threads.append(
                        threading.current_thread() is threading.main_thread())
                results.append((path, ok))
            browser.PrintToPDF(path, pdf_settings, callback)
            completed = run_message_loop_until(lambda: results)
            self.assertTrue(completed, "Timed out printing " + name)
            self.assertEqual(len(results), 1)
            data = None
            if results[0][1]:
                with open(path, "rb") as fp:
                    data = fp.read()
            return results[0] + (data,)

        # Default settings
        path, ok, data = print_to_pdf("default")
        self.assertTrue(ok)
        self.assertEqual(path, os.path.join(tmp_dir, "default.pdf"))
        self.assertTrue(data.startswith(b"%PDF-"))
        subtest_message("Browser.PrintToPDF() ok")

        # Each setting must reach CEF, so it changes the PDF. Settings of the
        # same kind get the same value, to tell the fields apart. The paper
        # size counts only with both a width and a height.
        margins = {"margin_type": cef.PDF_PRINT_MARGIN_CUSTOM}
        header_footer = {"display_header_footer": True}
        template = "<span class=title></span>"
        pdfs = {"default": pdf_content(data)}
        for name, pdf_settings in [
                ("landscape", {"landscape": True}),
                ("print_background", {"print_background": True}),
                ("scale", {"scale": 0.5}),
                ("paper_5x7", {"paper_width": 5, "paper_height": 7}),
                ("paper_7x5", {"paper_width": 7, "paper_height": 5}),
                ("page_ranges", {"page_ranges": "2-3"}),
                ("margin_none", {"margin_type": cef.PDF_PRINT_MARGIN_NONE}),
                ("margin_top", dict(margins, margin_top=1)),
                ("margin_right", dict(margins, margin_right=1)),
                ("margin_bottom", dict(margins, margin_bottom=1)),
                ("margin_left", dict(margins, margin_left=1)),
                ("display_header_footer", header_footer),
                ("header_template",
                 dict(header_footer, header_template=template)),
                ("footer_template",
                 dict(header_footer, footer_template=template)),
                ("generate_tagged_pdf", {"generate_tagged_pdf": True}),
                ("generate_document_outline",
                 {"generate_tagged_pdf": True,
                  "generate_document_outline": True})]:
            _, ok, data = print_to_pdf(name, pdf_settings)
            self.assertTrue(ok, name)
            pdfs[name] = pdf_content(data)
        names = {}
        for name, pdf in pdfs.items():
            if pdf in names:
                self.fail("{0} and {1} print the same PDF".format(
                        name, names[pdf]))
            names[pdf] = name
        self.assertNotIn(b"/StructTreeRoot", pdfs["default"])
        self.assertIn(b"/StructTreeRoot", pdfs["generate_tagged_pdf"])
        self.assertIn(b"/Outlines", pdfs["generate_document_outline"])
        _, ok, data = print_to_pdf("margin_default", {
                "margin_type": cef.PDF_PRINT_MARGIN_DEFAULT})
        self.assertTrue(ok)
        self.assertEqual(pdf_content(data), pdfs["default"])
        subtest_message("settings ok")

        loads = load_handler.loads
        browser.LoadUrl(g_css_datauri)
        completed = run_message_loop_until(
                lambda: load_handler.loads > loads)
        self.assertTrue(completed, "Timed out waiting for the second page")
        _, ok, data = print_to_pdf("css_default")
        self.assertTrue(ok)
        css_default = pdf_content(data)
        _, ok, data = print_to_pdf("css", {"prefer_css_page_size": True})
        self.assertTrue(ok)
        self.assertNotEqual(pdf_content(data), css_default)
        subtest_message("settings prefer_css_page_size ok")

        # CEF reports a failure to the callback
        for name, pdf_settings, path in [
                ("scale", {"scale": 5}, None),
                ("path", None, os.path.join(tmp_dir, "missing", "a.pdf"))]:
            result_path, ok, _ = print_to_pdf(name, pdf_settings, path)
            self.assertFalse(ok, name)
            self.assertEqual(result_path, path or "", name)
        subtest_message("callback ok=False ok")

        # Path as os.PathLike
        pathlib_path = pathlib.Path(tmp_dir) / "pathlib.pdf"
        path, ok, data = print_to_pdf("pathlib", path=pathlib_path)
        self.assertTrue(ok)
        self.assertEqual(path, str(pathlib_path))
        subtest_message("path as pathlib.Path ok")

        no_callback = os.path.join(tmp_dir, "no_callback.pdf")
        browser.PrintToPDF(no_callback)
        completed = run_message_loop_until(
                lambda: is_complete_pdf(no_callback))
        self.assertTrue(completed, "Timed out printing without callback")
        # CEF reports a failure to its callback, which cefpython creates
        # also when there is no Python callback.
        invalid = os.path.join(tmp_dir, "invalid_no_callback.pdf")
        browser.PrintToPDF(invalid, {"scale": 5})
        do_message_loop_work(25)
        self.assertFalse(os.path.exists(invalid))
        _, ok, _ = print_to_pdf("after_no_callback")
        self.assertTrue(ok)
        subtest_message("no callback ok")

        thread_results = []
        thread = threading.Thread(
                target=browser.PrintToPDF,
                args=(os.path.join(tmp_dir, "thread.pdf"), None,
                      lambda path, ok: thread_results.append(ok)),
                daemon=True)
        thread.start()
        thread.join(MESSAGE_LOOP_TIMEOUT)
        self.assertFalse(thread.is_alive())
        completed = run_message_loop_until(lambda: thread_results)
        self.assertTrue(completed, "Timed out printing in a thread")
        self.assertEqual(thread_results, [True])
        subtest_message("called from a non-UI thread ok")

        # The callback is released after it is called
        released = []

        def callback(path, ok):
            released.append(ok)
        callback_ref = weakref.ref(callback)
        browser.PrintToPDF(os.path.join(tmp_dir, "ref.pdf"), None, callback)
        del callback
        completed = run_message_loop_until(lambda: released)
        self.assertTrue(completed, "Timed out waiting for the callback")
        self.assertIsNone(callback_ref())
        subtest_message("callback released ok")

        # An exception in the callback goes to sys.excepthook
        errors = []

        def failing_callback(path, ok):
            raise RuntimeError("PrintToPDF test error")

        excepthook = sys.excepthook
        sys.excepthook = lambda *args: errors.append(args[1])
        try:
            browser.PrintToPDF(os.path.join(tmp_dir, "error.pdf"), None,
                               failing_callback)
            completed = run_message_loop_until(lambda: errors)
        finally:
            sys.excepthook = excepthook
        self.assertTrue(completed, "Timed out waiting for the exception")
        self.assertIsInstance(errors[0], RuntimeError)
        _, ok, _ = print_to_pdf("after_error")
        self.assertTrue(ok)
        subtest_message("exception in callback ok")

        # Invalid arguments raise before anything is printed
        pdf = os.path.join(tmp_dir, "invalid.pdf")
        for args, exception in [
                ((1,), TypeError),
                ((b"invalid.pdf",), TypeError),
                (("",), ValueError),
                ((pdf, {"scale": "a"}), ValueError),
                ((pdf, {"landscape": True, "unknown": 1}), ValueError),
                ((pdf, {"margin_type": 3}), ValueError),
                ((pdf, {"margin_type": 1.0}), ValueError),
                ((pdf, {"margin_type": True}), ValueError),
                ((pdf, {"page_ranges": 1}), TypeError),
                ((pdf, {"header_template": None}), TypeError),
                ((pdf, [("landscape", True)]), TypeError),
                ((pdf, None, "callback"), TypeError)]:
            with self.assertRaises(exception, msg=repr(args)):
                browser.PrintToPDF(*args)
        do_message_loop_work(25)
        self.assertFalse(os.path.exists(pdf))
        subtest_message("invalid arguments ok")

        # The callback runs on the UI thread, which is the main thread here
        self.assertEqual(set(callback_threads), {True})

        # Close browser and clean reference
        browser.CloseBrowser(True)
        del browser
        do_message_loop_work(25)
        shutdown_cef()
        subtest_message("cef.Shutdown() ok")

        show_test_summary(__file__)
        sys.stdout.flush()


def pdf_content(data):
    """The PDF without its dates, which differ for every print."""
    return re.sub(rb"/(CreationDate|ModDate)\s*\([^)]*\)", b"", data)


def is_complete_pdf(path):
    try:
        with open(path, "rb") as fp:
            return fp.read().rstrip().endswith(b"%%EOF")
    except OSError:
        return False


class LoadHandler(object):
    def __init__(self):
        self.loads = 0

    def OnLoadEnd(self, frame, **_):
        if frame.IsMain():
            self.loads += 1


class RenderHandler(object):
    def GetViewRect(self, rect_out, **_):
        rect_out.extend([0, 0, 800, 600])
        return True

    def OnPaint(self, **_):
        pass


if __name__ == "__main__":
    _test_runner.main(os.path.basename(__file__))
