# Copyright (c) 2013 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

include "cefpython.pyx"

cdef int g_pythonCallbackMaxId = 0
# [callbackId] = (browserId, frameId, func)
cdef dict g_pythonCallbacks = {}

# TODO: send callbackId using CefBinaryNamedValue, see:
#       http://www.magpcss.org/ceforum/viewtopic.php?f=6&t=10881

cdef struct PythonCallback:
    int callbackId
    char uniqueCefBinaryValueSize[16]

cdef CefRefPtr[CefBinaryValue] PutPythonCallback(
        object browserId,
        object frameId,
        object func,
        list callbackIds
        ) except *:
    # |callbackIds| collects the new id, see DiscardPythonCallbacks().
    global g_pythonCallbacks
    global g_pythonCallbackMaxId
    if not browserId:
        raise Exception("PutPythonCallback() FAILED: browserId is empty")
    if not frameId:
        raise Exception("PutPythonCallback() FAILED: frameId is empty")
    cdef PythonCallback pyCallback
    g_pythonCallbackMaxId += 1
    pyCallback.callbackId = g_pythonCallbackMaxId
    cdef CefRefPtr[CefBinaryValue] binaryValue = CefBinaryValue_Create(
            &pyCallback, sizeof(pyCallback))
    g_pythonCallbacks[g_pythonCallbackMaxId] = (browserId, frameId, func)
    callbackIds.append(g_pythonCallbackMaxId)
    return binaryValue

cdef void DiscardPythonCallbacks(list callbackIds, str source="") except *:
    # Roll back a failed conversion or drop the callbacks of a closed
    # browser or frame. Pop one id at a time: freeing a callback can run
    # code that changes g_pythonCallbacks.
    global g_pythonCallbacks
    for callbackId in callbackIds:
        if g_pythonCallbacks.pop(callbackId, None) is not None and source:
            Debug("%s(): removed python callback, callbackId = %s"
                  % (source, callbackId))

cdef list GetPythonCallbackIds(object frameId):
    cdef list callbackIds = []
    for callbackId, value in g_pythonCallbacks.items():
        if value[1] == frameId:
            callbackIds.append(callbackId)
    return callbackIds

cdef public void RemovePythonCallbacksForFrame(
        object frameId
        ) noexcept with gil:
    try:
        DiscardPythonCallbacks(GetPythonCallbackIds(frameId),
                               "RemovePythonCallbacksForFrame")
    except:
        (exc_type, exc_value, exc_trace) = sys.exc_info()
        sys.excepthook(exc_type, exc_value, exc_trace)

cdef public void RemovePythonCallback(
        int browserId,
        CefString frameId,
        int callbackId
        ) noexcept with gil:
    # Called when the renderer freed the javascript function. Only the
    # frame the callback was sent to may release it: the ids are global in
    # the browser process, but a renderer must not name an id of another.
    cdef tuple value
    try:
        global g_pythonCallbacks
        value = g_pythonCallbacks.get(callbackId)
        if value and value[0] == browserId \
                and value[1] == CefToPyString(frameId):
            del g_pythonCallbacks[callbackId]
    except:
        (exc_type, exc_value, exc_trace) = sys.exc_info()
        sys.excepthook(exc_type, exc_value, exc_trace)

cdef public cpp_bool RemoveDestroyedFrameCallbacks(
        int browserId,
        CefString cefFrameId
        ) noexcept with gil:
    # Called from ClientHandler::OnFrameDestroyed(): a destroyed frame may
    # send no OnContextReleased. Returns True when it must be called again
    # later: CefBrowser still finds the frame, so its page is being unloaded
    # or is in the back/forward cache and can be restored.
    cdef PyBrowser pyBrowser
    cdef CefRefPtr[CefFrame] cefFrame
    cdef list callbackIds
    try:
        pyBrowser = GetPyBrowserById(browserId)
        if pyBrowser is None or not pyBrowser.cefBrowser.get():
            return False
        callbackIds = GetPythonCallbackIds(CefToPyString(cefFrameId))
        if not callbackIds:
            return False
        cefFrame = pyBrowser.cefBrowser.get().GetFrameByIdentifier(cefFrameId)
        if cefFrame.get():
            # A valid frame was restored. OnFrameDestroyed() is called again
            # when it is replaced again.
            return not cefFrame.get().IsValid()
        DiscardPythonCallbacks(callbackIds, "RemoveDestroyedFrameCallbacks")
    except:
        (exc_type, exc_value, exc_trace) = sys.exc_info()
        sys.excepthook(exc_type, exc_value, exc_trace)
    return False

cdef void RemovePythonCallbacksForBrowser(
        int browserId) except *:
    cdef list toRemove = []
    global g_pythonCallbacks
    for callbackId, value in g_pythonCallbacks.items():
        if value[0] == browserId:
            toRemove.append(callbackId)
    DiscardPythonCallbacks(toRemove, "RemovePythonCallbacksForBrowser")

cdef public cpp_bool ExecutePythonCallback(
        CefRefPtr[CefBrowser] cefBrowser,
        int callbackId, 
        CefRefPtr[CefListValue] cefFuncArgs,
        ) noexcept with gil:
    cdef object func
    cdef list funcArgs
    try:
        global g_pythonCallbacks
        # Before the lookup: when the callback is gone the arguments are
        # dropped, which releases their javascript callbacks.
        funcArgs = CefListValueToPyList(cefBrowser, cefFuncArgs)
        if callbackId in g_pythonCallbacks:
            func = g_pythonCallbacks[callbackId][2]
            func(*funcArgs)
            return True
        else:
            Debug("ExecutePythonCallback() FAILED: callback not found, " \
                  "callbackId = %s" % callbackId)
            return False
    except:
        (exc_type, exc_value, exc_trace) = sys.exc_info()
        sys.excepthook(exc_type, exc_value, exc_trace)
