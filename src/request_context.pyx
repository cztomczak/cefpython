# Copyright (c) 2026 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

include "cefpython.pyx"

cimport cef_types

# -----------------------------------------------------------------------------
# Request context settings
# -----------------------------------------------------------------------------

cdef void SetRequestContextString(
        object key,
        object value,
        cef_string_t* cefField
        ) except *:
    cdef CefString cefString
    if not isinstance(value, str):
        raise TypeError("RequestContext.CreateContext() failed:"
                        " settings[%r] must be str" % key)
    cefString.Attach(cefField, False)
    PyToCefString(value, cefString)

cdef str NormalizeRequestContextCachePath(str path):
    # CEF requires an absolute path, and would otherwise log an error and
    # fall back to in-memory storage. On POSIX CEF also resolves the symlinks
    # in root_cache_path, but not in a cache_path that does not exist yet, so
    # a new directory in root_cache_path would look like it is not in it when
    # the path has a symlink, like the temp directory on macOS (/var is
    # /private/var). Resolve the symlinks in the part that exists here.
    # CEF does not resolve them on Windows.
    if sys.platform == "win32":
        return os.path.abspath(path)
    return os.path.realpath(path)

cdef void SetRequestContextSettings(
        dict settings,
        CefRequestContextSettings* cefSettings
        ) except *:
    cdef object cachePath
    for key in settings:
        if key == "cache_path":
            cachePath = settings[key]
            if isinstance(cachePath, os.PathLike):
                cachePath = os.fspath(cachePath)
            if not isinstance(cachePath, str):
                raise TypeError("RequestContext.CreateContext() failed:"
                                " settings['cache_path'] must be str")
            if cachePath:
                cachePath = NormalizeRequestContextCachePath(cachePath)
            SetRequestContextString(key, cachePath, &cefSettings.cache_path)
        elif key == "persist_session_cookies":
            cefSettings.persist_session_cookies = bool(settings[key])
        elif key == "accept_language_list":
            SetRequestContextString(key, settings[key],
                                    &cefSettings.accept_language_list)
        elif key == "cookieable_schemes_list":
            SetRequestContextString(key, settings[key],
                                    &cefSettings.cookieable_schemes_list)
        elif key == "cookieable_schemes_exclude_defaults":
            cefSettings.cookieable_schemes_exclude_defaults = (
                    bool(settings[key]))
        else:
            raise ValueError("RequestContext.CreateContext() failed: invalid"
                             " settings key: %s" % key)

# -----------------------------------------------------------------------------
# RequestContext
# -----------------------------------------------------------------------------

# Static methods are not allowed in cdef classes, that's why we need
# a wrapper for PyRequestContext, see also CookieManager.

class RequestContext(object):
    """Class used to group browsers and URL requests that share storage
    (cookies, cache, localStorage etc.). To get an instance call
    GetGlobalContext() or CreateContext() static method."""

    def __init__(self):
        raise Exception("You cannot instantiate RequestContext directly, use"
                        " RequestContext.CreateContext() or"
                        " RequestContext.GetGlobalContext() static method")

    @staticmethod
    def GetGlobalContext():
        if not g_cef_initialized_successfully:
            raise Exception("RequestContext.GetGlobalContext() failed:"
                            " cef.Initialize() was not called or failed")
        cdef CefRefPtr[CefRequestContext] cefRequestContext = (
                CefRequestContext.GetGlobalContext())
        return CreatePyRequestContext(cefRequestContext)

    @staticmethod
    def CreateContext(settings=None):
        if settings is None:
            settings = {}
        elif not isinstance(settings, dict):
            raise TypeError("RequestContext.CreateContext() failed: settings"
                            " must be a dict")
        if not g_cef_initialized_successfully:
            raise Exception("RequestContext.CreateContext() failed:"
                            " cef.Initialize() was not called or failed")
        cdef CefRequestContextSettings cefSettings
        SetRequestContextSettings(settings, &cefSettings)
        cdef CefRefPtr[CefRequestContext] cefRequestContext = (
                CefRequestContext.CreateContext(
                        cefSettings,
                        <CefRefPtr[CefRequestContextHandler]?>nullptr))
        return CreatePyRequestContext(cefRequestContext)

# -----------------------------------------------------------------------------
# PyRequestContext
# -----------------------------------------------------------------------------

cdef PyRequestContext CreatePyRequestContext(
        CefRefPtr[CefRequestContext] cefRequestContext):
    if not cefRequestContext.get():
        raise Exception("RequestContext: CEF failed to return a request"
                        " context")
    cdef PyRequestContext pyRequestContext = PyRequestContext()
    pyRequestContext.cefRequestContext = cefRequestContext
    return pyRequestContext

cdef class PyRequestContext:
    cdef CefRefPtr[CefRequestContext] cefRequestContext

    cdef CefRefPtr[CefRequestContext] GetCefRequestContext(self) except *:
        if self.cefRequestContext.get():
            return self.cefRequestContext
        raise Exception("PyRequestContext.GetCefRequestContext() failed:"
                        " CefRequestContext was not created")

    cpdef py_bool IsSame(self, PyRequestContext other):
        if other is None:
            raise TypeError("RequestContext.IsSame() failed: other must be"
                            " a RequestContext object")
        return self.GetCefRequestContext().get().IsSame(
                other.GetCefRequestContext())

    cpdef py_bool IsSharingWith(self, PyRequestContext other):
        if other is None:
            raise TypeError("RequestContext.IsSharingWith() failed: other"
                            " must be a RequestContext object")
        return self.GetCefRequestContext().get().IsSharingWith(
                other.GetCefRequestContext())

    cpdef py_bool IsGlobal(self):
        return self.GetCefRequestContext().get().IsGlobal()

    cpdef py_string GetCachePath(self):
        cdef CefString cachePath = (
                self.GetCefRequestContext().get().GetCachePath())
        return CefToPyString(cachePath)

    cpdef PyCookieManager GetCookieManager(self):
        cdef CefRefPtr[CefCookieManager] cefCookieManager = (
                self.GetCefRequestContext().get().GetCookieManager(
                        <CefRefPtr[CefCompletionCallback]?>nullptr))
        if not cefCookieManager.get():
            raise Exception("RequestContext.GetCookieManager() failed:"
                            " CEF failed to return a cookie manager")
        return CreatePyCookieManager(cefCookieManager)
