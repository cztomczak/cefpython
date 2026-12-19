# Copyright (c) 2026 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

from libc.stdint cimport int64_t

cdef extern from "client_handler/pdf_print_callback.h":

    cdef cppclass PdfPrintCallback:
        PdfPrintCallback(int64_t pdfPrintCallbackId)
