# Copyright (c) 2013 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

include "cefpython.pyx"
include "browser.pyx"

cdef JavascriptCallback CreateJavascriptCallback(int callbackId,
        CefRefPtr[CefBrowser] cefBrowser, py_string frameId,
        py_bool inMainFrameProcess, py_string functionName):
    Debug("Created javascript callback, callbackId=%s, functionName=%s" % \
            (callbackId, functionName))
    cdef JavascriptCallback jsCallback = JavascriptCallback()
    jsCallback.callbackId = callbackId
    cdef PyBrowser browser = GetPyBrowser(cefBrowser)
    jsCallback.frame = browser.GetFrameByIdentifier(frameId)
    jsCallback.inMainFrameProcess = inMainFrameProcess
    jsCallback.functionName = functionName

    return jsCallback

cdef class JavascriptCallback:
    """A javascript callback object may still live while browser/frame
    are destroyed. Always check frame/browser for None value."""
    cdef int callbackId
    cdef PyFrame frame
    # Whether the callback's frame runs in the main frame's renderer
    # process.
    cdef py_bool inMainFrameProcess
    cdef py_string functionName

    def Call(self, *args):
        # Send process message "ExecuteJavascriptCallback".
        cdef CefRefPtr[CefBrowser] cefBrowser
        cdef CefRefPtr[CefFrame] cefMainFrame
        cdef CefRefPtr[CefFrame] cefParent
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
            # Callback ids are unique only within a renderer process, so the
            # message must reach the callback frame's process. Messages sent
            # from one thread and delivered over the same frame's IPC
            # connection arrive in send order; messages sent through
            # different frames (the main frame and a subframe) may not. The
            # bindings for the main frame's process are sent through the main
            # frame, so a frame in that process is called through the main
            # frame of its page too. A frame in another renderer process (site
            # isolation) is called through its own frame (Issue #468).
            # route only chooses the frame that sends the message;
            # self.frame.GetIdentifier() associates Python callbacks in the
            # arguments with the callback's frame.
            route = self.frame
            if self.inMainFrameProcess:
                # The main frame of the callback's page, not the browser's
                # current main frame, which can already belong to another page.
                cefMainFrame = self.frame.cefFrame
                while not cefMainFrame.get().IsMain():
                    cefParent = cefMainFrame.get().GetParent()
                    if cefParent.get() == NULL:
                        Debug("JavascriptCallback.Call(): the frame was"
                              " removed, callbackId = %s" % self.callbackId)
                        return
                    cefMainFrame = cefParent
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
