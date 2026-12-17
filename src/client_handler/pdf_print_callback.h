// Copyright (c) 2026 CEF Python, see the Authors file.
// All rights reserved. Licensed under BSD 3-clause license.
// Project website: https://github.com/cztomczak/cefpython

#pragma once

#include "common/cefpython_public_api.h"

class PdfPrintCallback : public CefPdfPrintCallback
{
public:
    int64_t pdfPrintCallbackId_;
public:
    PdfPrintCallback(int64_t pdfPrintCallbackId)
        : pdfPrintCallbackId_(pdfPrintCallbackId) {
    }

    virtual void OnPdfPrintFinished(
            const CefString& path,
            bool ok
            ) override;

protected:
  IMPLEMENT_REFCOUNTING(PdfPrintCallback);
};
