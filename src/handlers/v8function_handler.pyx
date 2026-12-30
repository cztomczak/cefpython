# Copyright (c) 2012 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

include "../cefpython.pyx"
include "../browser.pyx"
include "../frame.pyx"

cdef public void V8FunctionHandler_Execute(
        CefRefPtr[CefBrowser] cefBrowser,
        CefString& frameId,
        CefString& cefFuncName,
        CefRefPtr[CefListValue] cefFuncArgs
        ) noexcept with gil:
    cdef PyBrowser pyBrowser
    cdef CefRefPtr[CefFrame] cefFrame
    cdef PyFrame pyFrame  # may be None
    cdef py_string funcName
    cdef object func
    cdef list funcArgs
    cdef py_string errorMessage
    try:
        # Before the lookup: when the call is rejected the arguments are
        # dropped, which releases their javascript callbacks.
        funcArgs = CefListValueToPyList(cefBrowser, cefFuncArgs)
        pyBrowser = GetPyBrowser(cefBrowser, "V8FunctionHandler_Execute")
        cefFrame = cefBrowser.get().GetFrameByName(frameId)
        if cefFrame.get():
            pyFrame = GetPyFrame(cefBrowser, cefFrame)
        else:
            pyFrame = None
        funcName = CefToPyString(cefFuncName)
        Debug("V8FunctionHandler_Execute(): funcName=%s" % funcName)
        jsBindings = pyBrowser.GetJavascriptBindings()
        func = jsBindings.GetFunctionOrMethod(funcName)
        if not func:
            # The Renderer process already checks whether function
            # name is valid before calling V8FunctionHandler_Execute(),
            # but it is possible for the javascript bindings to change
            # during execution, so it's possible for the Browser/Renderer
            # bindings to be out of sync due to delay in process messaging.
            errorMessage = "V8FunctionHandler_Execute() FAILED: " \
                           "python function not found: %s" % funcName
            Error(errorMessage)
            # Raise a javascript exception in that frame if it still exists
            if pyFrame:
                pyFrame.ExecuteJavascript("throw '%s';" % errorMessage)
            return
        func(*funcArgs)
    except:
        (exc_type, exc_value, exc_trace) = sys.exc_info()
        sys.excepthook(exc_type, exc_value, exc_trace)
