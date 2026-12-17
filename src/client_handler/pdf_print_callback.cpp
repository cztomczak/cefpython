// Copyright (c) 2026 CEF Python, see the Authors file.
// All rights reserved. Licensed under BSD 3-clause license.
// Project website: https://github.com/cztomczak/cefpython

#include "pdf_print_callback.h"

void PdfPrintCallback::OnPdfPrintFinished(
        const CefString& path,
        bool ok
        ) {
    PdfPrintCallback_OnPdfPrintFinished(pdfPrintCallbackId_, path, ok);
}
