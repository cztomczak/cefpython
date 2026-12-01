# Copyright (c) 2013 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

include "cefpython.pyx"
include "browser.pyx"

cdef JavascriptCallback CreateJavascriptCallback(int callbackId,
        CefRefPtr[CefBrowser] cefBrowser, py_string frameId,
        py_string mainFrameId, py_string functionName):
    Debug("Created javascript callback, callbackId=%s, functionName=%s" % \
            (callbackId, functionName))
    cdef JavascriptCallback jsCallback = JavascriptCallback()
    jsCallback.callbackId = callbackId
    cdef PyBrowser browser = GetPyBrowser(cefBrowser)
    jsCallback.frame = browser.GetFrameByIdentifier(frameId)
    jsCallback.mainFrameId = mainFrameId
    jsCallback.functionName = functionName

    return jsCallback

cdef class JavascriptCallback:
    """A javascript callback object may still live while browser/frame
    are destroyed. Always check frame/browser for None value."""
    cdef int callbackId
    cdef PyFrame frame
    # The identifier of the main frame when the callback was created, if
    # the main frame ran in the callback frame's renderer process, else
    # empty.
    cdef py_string mainFrameId
    cdef py_string functionName

    def Call(self, *args):
        # Send process message "ExecuteJavascriptCallback".
        cdef CefRefPtr[CefBrowser] cefBrowser
        cdef CefRefPtr[CefFrame] cefMainFrame
        cdef PyFrame route
        cdef cpp_vector[CefString] frameIds
        cdef cpp_vector[CefString].iterator iterator
        cdef py_bool current = False
        if self.frame:
            if self.frame.cefFrame.get():
                cefBrowser = self.frame.cefFrame.get().GetBrowser()
            if not cefBrowser.get():
                # The frame reference was released or has no browser anymore.
                # Sending the callback id to another renderer could run an
                # unrelated callback.
                Debug("JavascriptCallback.Call(): frame is no longer valid,"
                      " callbackId = %s" % self.callbackId)
                return
            # The frames of a page in the back/forward cache are not listed.
            # Javascript run in such a frame would evict the page.
            cefBrowser.get().GetFrameIdentifiers(frameIds)
            iterator = frameIds.begin()
            while iterator != frameIds.end():
                if CefToPyString(deref(iterator)) == self.frame.GetIdentifier():
                    current = True
                    break
                preinc(iterator)
            if not current:
                Debug("JavascriptCallback.Call(): the frame's page is not"
                      " the current page, callbackId = %s" % self.callbackId)
                return
            # Callback ids are unique only within a renderer process. A frame
            # in the main frame's process is called through the main frame,
            # like the bindings for that process are sent, so that a call
            # after Rebind() sees them. Under site isolation a frame in
            # another process is called through its own frame (Issue #468).
            route = self.frame
            if self.mainFrameId:
                cefMainFrame = cefBrowser.get().GetMainFrame()
                if cefMainFrame.get() != NULL:
                    if CefToPyString(cefMainFrame.get().GetIdentifier()) \
                            == self.mainFrameId:
                        route = GetPyFrame(cefBrowser, cefMainFrame)
            route.SendProcessMessage(
                    cef_types.PID_RENDERER,
                    self.frame.GetIdentifier(),
                    "ExecuteJavascriptCallback",
                    [self.callbackId] + list(args))
        else:
            # This code probably ain't needed
            raise Exception("JavascriptCallback.Call() FAILED: frame not found"
                            ", callbackId = %s" % self.callbackId)

    def GetFunctionName(self):
        return self.functionName

    def GetName(self):
        """@deprecated."""
        return self.GetFunctionName()

    def GetId(self):
        return self.callbackId

    def GetFrame(self):
        return self.frame
