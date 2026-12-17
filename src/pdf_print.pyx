# Copyright (c) 2026 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

include "cefpython.pyx"

cimport cef_types
from libc.stdint cimport int64_t

# enum cef_pdf_print_margin_type_t
PDF_PRINT_MARGIN_DEFAULT = cef_types.PDF_PRINT_MARGIN_DEFAULT
PDF_PRINT_MARGIN_NONE = cef_types.PDF_PRINT_MARGIN_NONE
PDF_PRINT_MARGIN_CUSTOM = cef_types.PDF_PRINT_MARGIN_CUSTOM

# -----------------------------------------------------------------------------
# PDF print settings
# -----------------------------------------------------------------------------

cdef void SetPdfPrintString(
        object key,
        object value,
        cef_string_t* cefField
        ) except *:
    cdef CefString cefString
    if not isinstance(value, str):
        raise TypeError("Browser.PrintToPDF() failed: settings[%r] must be"
                        " str" % key)
    cefString.Attach(cefField, False)
    PyToCefString(value, cefString)

cdef void SetPdfPrintSettings(
        dict pdfSettings,
        CefPdfPrintSettings* cefPdfSettings
        ) except *:
    cdef int marginType
    for key in pdfSettings:
        if key == "landscape":
            cefPdfSettings.landscape = bool(pdfSettings[key])
        elif key == "print_background":
            cefPdfSettings.print_background = bool(pdfSettings[key])
        elif key == "scale":
            cefPdfSettings.scale = float(pdfSettings[key])
        elif key == "paper_width":
            cefPdfSettings.paper_width = float(pdfSettings[key])
        elif key == "paper_height":
            cefPdfSettings.paper_height = float(pdfSettings[key])
        elif key == "prefer_css_page_size":
            cefPdfSettings.prefer_css_page_size = bool(pdfSettings[key])
        elif key == "margin_type":
            if type(pdfSettings[key]) is not int \
                    or pdfSettings[key] not in (PDF_PRINT_MARGIN_DEFAULT,
                                                PDF_PRINT_MARGIN_NONE,
                                                PDF_PRINT_MARGIN_CUSTOM):
                raise ValueError("Browser.PrintToPDF() failed: invalid"
                                 " margin_type: %r" % pdfSettings[key])
            marginType = pdfSettings[key]
            cefPdfSettings.margin_type = (
                    <cef_types.cef_pdf_print_margin_type_t>marginType)
        elif key == "margin_top":
            cefPdfSettings.margin_top = float(pdfSettings[key])
        elif key == "margin_right":
            cefPdfSettings.margin_right = float(pdfSettings[key])
        elif key == "margin_bottom":
            cefPdfSettings.margin_bottom = float(pdfSettings[key])
        elif key == "margin_left":
            cefPdfSettings.margin_left = float(pdfSettings[key])
        elif key == "page_ranges":
            SetPdfPrintString(key, pdfSettings[key],
                              &cefPdfSettings.page_ranges)
        elif key == "display_header_footer":
            cefPdfSettings.display_header_footer = bool(pdfSettings[key])
        elif key == "header_template":
            SetPdfPrintString(key, pdfSettings[key],
                              &cefPdfSettings.header_template)
        elif key == "footer_template":
            SetPdfPrintString(key, pdfSettings[key],
                              &cefPdfSettings.footer_template)
        elif key == "generate_tagged_pdf":
            cefPdfSettings.generate_tagged_pdf = bool(pdfSettings[key])
        elif key == "generate_document_outline":
            cefPdfSettings.generate_document_outline = (
                    bool(pdfSettings[key]))
        else:
            raise ValueError("Browser.PrintToPDF() failed: invalid settings"
                             " key: %s" % key)

# -----------------------------------------------------------------------------
# PdfPrintCallback
# -----------------------------------------------------------------------------

cdef dict g_pdfPrintCallbacks = {}
cdef int64_t g_pdfPrintCallbackMaxId = 0

cdef CefRefPtr[CefPdfPrintCallback] CreatePdfPrintCallback(
        object callback) except *:
    global g_pdfPrintCallbackMaxId
    cdef int64_t pdfPrintCallbackId = 0
    if callback is not None:
        g_pdfPrintCallbackMaxId += 1
        pdfPrintCallbackId = g_pdfPrintCallbackMaxId
        g_pdfPrintCallbacks[pdfPrintCallbackId] = callback
    return <CefRefPtr[CefPdfPrintCallback]?>new PdfPrintCallback(
            pdfPrintCallbackId)

cdef public void PdfPrintCallback_OnPdfPrintFinished(
        int64_t pdfPrintCallbackId,
        const CefString& path,
        cpp_bool ok
        ) noexcept with gil:
    cdef object callback
    try:
        callback = g_pdfPrintCallbacks.pop(pdfPrintCallbackId, None)
        if callback is not None:
            callback(path=CefToPyString(path), ok=bool(ok))
    except:
        (exc_type, exc_value, exc_trace) = sys.exc_info()
        sys.excepthook(exc_type, exc_value, exc_trace)
