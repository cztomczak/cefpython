# Copyright (c) 2013 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

from libcpp cimport bool as cpp_bool
from cef_ptr cimport CefRefPtr
from cef_string cimport CefString
from cef_types cimport CefRequestContextSettings
# noinspection PyUnresolvedReferences
from cef_request_context_handler cimport CefRequestContextHandler
from cef_callback cimport CefCompletionCallback
from cef_cookie cimport CefCookieManager

cdef extern from "include/cef_request_context.h":
    cdef cppclass CefRequestContext:
        @staticmethod
        CefRefPtr[CefRequestContext] GetGlobalContext()
        # Creates a context with its own storage. An empty
        # CefRequestContextSettings.cache_path makes it an in-memory
        # ("incognito") context.
        @staticmethod
        CefRefPtr[CefRequestContext] CreateContext(
                const CefRequestContextSettings& settings,
                CefRefPtr[CefRequestContextHandler] handler)
        # Creates a context that shares storage with |other|.
        @staticmethod
        CefRefPtr[CefRequestContext] CreateContext(
                CefRefPtr[CefRequestContext] other,
                CefRefPtr[CefRequestContextHandler] handler)
        cpp_bool IsSame(CefRefPtr[CefRequestContext] other)
        cpp_bool IsSharingWith(CefRefPtr[CefRequestContext] other)
        cpp_bool IsGlobal()
        CefString GetCachePath()
        CefRefPtr[CefCookieManager] GetCookieManager(
                CefRefPtr[CefCompletionCallback] callback)
