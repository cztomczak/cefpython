# Copyright (c) 2026 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

include "../cefpython.pyx"
include "../browser.pyx"

# enum cef_media_access_permission_types_t
cimport cef_types
CEF_MEDIA_PERMISSION_NONE = cef_types.CEF_MEDIA_PERMISSION_NONE
CEF_MEDIA_PERMISSION_DEVICE_AUDIO_CAPTURE = \
        cef_types.CEF_MEDIA_PERMISSION_DEVICE_AUDIO_CAPTURE
CEF_MEDIA_PERMISSION_DEVICE_VIDEO_CAPTURE = \
        cef_types.CEF_MEDIA_PERMISSION_DEVICE_VIDEO_CAPTURE
CEF_MEDIA_PERMISSION_DESKTOP_AUDIO_CAPTURE = \
        cef_types.CEF_MEDIA_PERMISSION_DESKTOP_AUDIO_CAPTURE
CEF_MEDIA_PERMISSION_DESKTOP_VIDEO_CAPTURE = \
        cef_types.CEF_MEDIA_PERMISSION_DESKTOP_VIDEO_CAPTURE

# enum cef_permission_request_types_t
CEF_PERMISSION_TYPE_NONE = cef_types.CEF_PERMISSION_TYPE_NONE
CEF_PERMISSION_TYPE_AR_SESSION = cef_types.CEF_PERMISSION_TYPE_AR_SESSION
CEF_PERMISSION_TYPE_CAMERA_PAN_TILT_ZOOM = \
        cef_types.CEF_PERMISSION_TYPE_CAMERA_PAN_TILT_ZOOM
CEF_PERMISSION_TYPE_CAMERA_STREAM = \
        cef_types.CEF_PERMISSION_TYPE_CAMERA_STREAM
CEF_PERMISSION_TYPE_CAPTURED_SURFACE_CONTROL = \
        cef_types.CEF_PERMISSION_TYPE_CAPTURED_SURFACE_CONTROL
CEF_PERMISSION_TYPE_CLIPBOARD = cef_types.CEF_PERMISSION_TYPE_CLIPBOARD
CEF_PERMISSION_TYPE_TOP_LEVEL_STORAGE_ACCESS = \
        cef_types.CEF_PERMISSION_TYPE_TOP_LEVEL_STORAGE_ACCESS
CEF_PERMISSION_TYPE_DISK_QUOTA = cef_types.CEF_PERMISSION_TYPE_DISK_QUOTA
CEF_PERMISSION_TYPE_LOCAL_FONTS = cef_types.CEF_PERMISSION_TYPE_LOCAL_FONTS
CEF_PERMISSION_TYPE_GEOLOCATION = cef_types.CEF_PERMISSION_TYPE_GEOLOCATION
CEF_PERMISSION_TYPE_HAND_TRACKING = \
        cef_types.CEF_PERMISSION_TYPE_HAND_TRACKING
CEF_PERMISSION_TYPE_IDENTITY_PROVIDER = \
        cef_types.CEF_PERMISSION_TYPE_IDENTITY_PROVIDER
CEF_PERMISSION_TYPE_IDLE_DETECTION = \
        cef_types.CEF_PERMISSION_TYPE_IDLE_DETECTION
CEF_PERMISSION_TYPE_MIC_STREAM = cef_types.CEF_PERMISSION_TYPE_MIC_STREAM
CEF_PERMISSION_TYPE_MIDI_SYSEX = cef_types.CEF_PERMISSION_TYPE_MIDI_SYSEX
CEF_PERMISSION_TYPE_MULTIPLE_DOWNLOADS = \
        cef_types.CEF_PERMISSION_TYPE_MULTIPLE_DOWNLOADS
CEF_PERMISSION_TYPE_NOTIFICATIONS = \
        cef_types.CEF_PERMISSION_TYPE_NOTIFICATIONS
CEF_PERMISSION_TYPE_KEYBOARD_LOCK = \
        cef_types.CEF_PERMISSION_TYPE_KEYBOARD_LOCK
CEF_PERMISSION_TYPE_POINTER_LOCK = cef_types.CEF_PERMISSION_TYPE_POINTER_LOCK
CEF_PERMISSION_TYPE_PROTECTED_MEDIA_IDENTIFIER = \
        cef_types.CEF_PERMISSION_TYPE_PROTECTED_MEDIA_IDENTIFIER
CEF_PERMISSION_TYPE_REGISTER_PROTOCOL_HANDLER = \
        cef_types.CEF_PERMISSION_TYPE_REGISTER_PROTOCOL_HANDLER
CEF_PERMISSION_TYPE_STORAGE_ACCESS = \
        cef_types.CEF_PERMISSION_TYPE_STORAGE_ACCESS
CEF_PERMISSION_TYPE_VR_SESSION = cef_types.CEF_PERMISSION_TYPE_VR_SESSION
CEF_PERMISSION_TYPE_WEB_APP_INSTALLATION = \
        cef_types.CEF_PERMISSION_TYPE_WEB_APP_INSTALLATION
CEF_PERMISSION_TYPE_WINDOW_MANAGEMENT = \
        cef_types.CEF_PERMISSION_TYPE_WINDOW_MANAGEMENT
CEF_PERMISSION_TYPE_FILE_SYSTEM_ACCESS = \
        cef_types.CEF_PERMISSION_TYPE_FILE_SYSTEM_ACCESS
CEF_PERMISSION_TYPE_LOCAL_NETWORK_ACCESS = \
        cef_types.CEF_PERMISSION_TYPE_LOCAL_NETWORK_ACCESS
CEF_PERMISSION_TYPE_LOCAL_NETWORK = \
        cef_types.CEF_PERMISSION_TYPE_LOCAL_NETWORK
CEF_PERMISSION_TYPE_LOOPBACK_NETWORK = \
        cef_types.CEF_PERMISSION_TYPE_LOOPBACK_NETWORK
CEF_PERMISSION_TYPE_SENSORS = cef_types.CEF_PERMISSION_TYPE_SENSORS

# enum cef_permission_request_result_t. CEF_PERMISSION_RESULT_NUM_VALUES
# is a count and not a result, so it is not exposed.
CEF_PERMISSION_RESULT_ACCEPT = cef_types.CEF_PERMISSION_RESULT_ACCEPT
CEF_PERMISSION_RESULT_DENY = cef_types.CEF_PERMISSION_RESULT_DENY
CEF_PERMISSION_RESULT_DISMISS = cef_types.CEF_PERMISSION_RESULT_DISMISS
CEF_PERMISSION_RESULT_IGNORE = cef_types.CEF_PERMISSION_RESULT_IGNORE

# The values PermissionPromptCallback.Continue() accepts.
cdef tuple g_permissionResults = (CEF_PERMISSION_RESULT_ACCEPT,
                                  CEF_PERMISSION_RESULT_DENY,
                                  CEF_PERMISSION_RESULT_DISMISS,
                                  CEF_PERMISSION_RESULT_IGNORE)

# -----------------------------------------------------------------------------
# PyMediaAccessCallback
# -----------------------------------------------------------------------------
cdef PyMediaAccessCallback CreatePyMediaAccessCallback(
        CefRefPtr[CefMediaAccessCallback] cefCallback):
    cdef PyMediaAccessCallback pyCallback = PyMediaAccessCallback()
    pyCallback.cefCallback = cefCallback
    return pyCallback

cdef class PyMediaAccessCallback:
    cdef CefRefPtr[CefMediaAccessCallback] cefCallback

    cpdef py_void Continue(self, uint32_t allowed_permissions):
        self.cefCallback.get().Continue(allowed_permissions)

    cpdef py_void Cancel(self):
        self.cefCallback.get().Cancel()

# -----------------------------------------------------------------------------
# PyPermissionPromptCallback
# -----------------------------------------------------------------------------
cdef PyPermissionPromptCallback CreatePyPermissionPromptCallback(
        CefRefPtr[CefPermissionPromptCallback] cefCallback):
    cdef PyPermissionPromptCallback pyCallback = PyPermissionPromptCallback()
    pyCallback.cefCallback = cefCallback
    return pyCallback

cdef class PyPermissionPromptCallback:
    cdef CefRefPtr[CefPermissionPromptCallback] cefCallback

    cpdef py_void Continue(self, object result):
        # CEF_PERMISSION_RESULT_NUM_VALUES and anything above would hit
        # a DCHECK in CEF and leave the prompt unresolved in a release build.
        # A bool or a float compares equal to a result, so check the type too:
        # ACCEPT is 0, Continue(False) would grant the permission.
        if (not isinstance(result, int) or isinstance(result, bool)
                or result not in g_permissionResults):
            raise ValueError("PermissionPromptCallback.Continue() failed:"
                             " result is not one of the"
                             " CEF_PERMISSION_RESULT_* constants: "
                             + str(result))
        self.cefCallback.get().Continue(result)

# -----------------------------------------------------------------------------
# PermissionHandler
# -----------------------------------------------------------------------------

cdef public cpp_bool PermissionHandler_OnRequestMediaAccessPermission(
        CefRefPtr[CefBrowser] cefBrowser,
        CefRefPtr[CefFrame] cefFrame,
        const CefString& requesting_origin,
        uint32_t requested_permissions,
        CefRefPtr[CefMediaAccessCallback] cefCallback
        ) noexcept with gil:
    cdef PyBrowser pyBrowser
    cdef PyFrame pyFrame
    cdef PyMediaAccessCallback pyCallback
    cdef object clientCallback
    cdef py_bool returnValue
    try:
        pyBrowser = GetPyBrowser(cefBrowser,
                                 "OnRequestMediaAccessPermission")
        clientCallback = pyBrowser.GetClientCallback(
                "OnRequestMediaAccessPermission")
        if not clientCallback:
            return False
        pyFrame = GetPyFrame(cefBrowser, cefFrame)
        pyCallback = CreatePyMediaAccessCallback(cefCallback)
        returnValue = clientCallback(
                browser=pyBrowser,
                frame=pyFrame,
                requesting_origin=CefToPyString(requesting_origin),
                requested_permissions=requested_permissions,
                callback=pyCallback)
        return bool(returnValue)
    except:
        (exc_type, exc_value, exc_trace) = sys.exc_info()
        sys.excepthook(exc_type, exc_value, exc_trace)
    return False

cdef public cpp_bool PermissionHandler_OnShowPermissionPrompt(
        CefRefPtr[CefBrowser] cefBrowser,
        uint64_t prompt_id,
        const CefString& requesting_origin,
        uint32_t requested_permissions,
        CefRefPtr[CefPermissionPromptCallback] cefCallback
        ) noexcept with gil:
    cdef PyBrowser pyBrowser
    cdef PyPermissionPromptCallback pyCallback
    cdef object clientCallback
    cdef py_bool returnValue
    try:
        pyBrowser = GetPyBrowser(cefBrowser, "OnShowPermissionPrompt")
        clientCallback = pyBrowser.GetClientCallback("OnShowPermissionPrompt")
        if not clientCallback:
            return False
        pyCallback = CreatePyPermissionPromptCallback(cefCallback)
        returnValue = clientCallback(
                browser=pyBrowser,
                prompt_id=prompt_id,
                requesting_origin=CefToPyString(requesting_origin),
                requested_permissions=requested_permissions,
                callback=pyCallback)
        return bool(returnValue)
    except:
        (exc_type, exc_value, exc_trace) = sys.exc_info()
        sys.excepthook(exc_type, exc_value, exc_trace)
    return False

cdef public void PermissionHandler_OnDismissPermissionPrompt(
        CefRefPtr[CefBrowser] cefBrowser,
        uint64_t prompt_id,
        cef_types.cef_permission_request_result_t result
        ) noexcept with gil:
    cdef PyBrowser pyBrowser
    cdef object clientCallback
    try:
        pyBrowser = GetPyBrowser(cefBrowser, "OnDismissPermissionPrompt")
        clientCallback = pyBrowser.GetClientCallback(
                "OnDismissPermissionPrompt")
        if clientCallback:
            clientCallback(
                    browser=pyBrowser,
                    prompt_id=prompt_id,
                    result=result)
    except:
        (exc_type, exc_value, exc_trace) = sys.exc_info()
        sys.excepthook(exc_type, exc_value, exc_trace)
