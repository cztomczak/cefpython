# Copyright (c) 2026 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

from libc.stdint cimport uint32_t
cimport cef_types

cdef extern from "include/cef_permission_handler.h":
    cdef cppclass CefMediaAccessCallback:
        void Continue(uint32_t allowed_permissions)
        void Cancel()

    cdef cppclass CefPermissionPromptCallback:
        void Continue(cef_types.cef_permission_request_result_t result)
