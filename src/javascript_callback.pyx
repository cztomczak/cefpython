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

# Releases whose route frame is detached, for a page in the back/forward
# cache. [browserId][route frameId] = [callbackId, ..]
cdef dict g_deferredReleases = {}

cdef public void DeferJavascriptRelease(
        int browserId,
        CefString frameId,
        int callbackId
        ) noexcept with gil:
    # Called from the UI task of PostReleaseJavascriptCallback(). A route
    # that CefBrowser no longer finds is gone with its renderer context.
    cdef PyBrowser owner
    cdef dict pending
    try:
        if g_shutdown_called:
            return
        owner = GetPyBrowserById(browserId)
        if owner is None or not owner.cefBrowser.get():
            return
        pending = g_deferredReleases.setdefault(browserId, {})
        pending.setdefault(CefToPyString(frameId), []).append(callbackId)
        # Nothing reports that a page was evicted from the cache.
        for pendingId in list(pending):
            if not owner.cefBrowser.get().GetFrameByIdentifier(
                    PyToCefStringValue(pendingId)).get():
                del pending[pendingId]
    except:
        sys.excepthook(*sys.exc_info())

cdef public void SendDeferredJavascriptReleases(
        int browserId,
        CefRefPtr[CefFrame] frame
        ) noexcept with gil:
    # Called from ClientHandler::OnFrameAttached() when the frame's page is
    # restored from the back/forward cache.
    cdef dict pending
    cdef int callbackId
    try:
        pending = g_deferredReleases.get(browserId)
        if not pending:
            return
        for callbackId in pending.pop(
                CefToPyString(frame.get().GetIdentifier()), []):
            with nogil:
                PostReleaseJavascriptCallback(frame, browserId, callbackId)
    except:
        sys.excepthook(*sys.exc_info())

cdef void RemoveDeferredJavascriptReleases(int browserId) except *:
    g_deferredReleases.pop(browserId, None)

cdef CefRefPtr[CefFrame] GetRouteFrame(
        CefRefPtr[CefFrame] cefFrame,
        py_bool inMainFrameProcess) except *:
    # The frame through which a call or a release for a callback of cefFrame
    # is sent. The bindings of the main frame's renderer process are sent
    # through the main frame, so a frame in that process is reached through
    # the main frame of its own page, not the browser's current main frame,
    # which can already belong to another page. A frame in another renderer
    # process (site isolation) is reached through itself (Issue #468). Null
    # when a parent was removed.
    cdef CefRefPtr[CefFrame] route = cefFrame
    cdef CefRefPtr[CefFrame] parent
    if inMainFrameProcess:
        while not route.get().IsMain():
            parent = route.get().GetParent()
            if parent.get() == NULL:
                route.Assign(nullptr)
                return route
            route = parent
    return route

# no_gc_clear: __dealloc__ needs self.frame also when a reference
# cycle is collected.
@cython.no_gc_clear
cdef class JavascriptCallback:
    """A javascript callback object may still live while browser/frame
    are destroyed. Always check frame/browser for None value."""
    cdef int callbackId
    cdef PyFrame frame
    # Whether the callback's frame runs in the main frame's renderer
    # process.
    cdef py_bool inMainFrameProcess
    cdef py_string functionName

    def __dealloc__(self):
        # The renderer keeps the javascript function until it gets
        # this release or the frame's V8 context is released.
        # After Shutdown() starts the renderer processes are going away.
        if g_shutdown_called or self.frame is None:
            return
        # cefFrame is cleared when the frame's V8 context was released or the
        # browser closed, and the renderer dropped the function then. There
        # is no IsValid() check: a page in the back/forward cache is not
        # valid until it is restored, see DeferJavascriptRelease().
        if not self.frame.cefFrame.get():
            return
        # Same route as Call(), so that the release follows earlier calls.
        cdef CefRefPtr[CefFrame] cefRoute = GetRouteFrame(
                self.frame.cefFrame, self.inMainFrameProcess)
        cdef int browserId = self.frame.browserId
        cdef int callbackId = self.callbackId
        if cefRoute.get():
            with nogil:
                PostReleaseJavascriptCallback(cefRoute, browserId, callbackId)

    def __copy__(self):
        # A copy would share callbackId, and freeing it would release the
        # function that the original still uses.
        return self

    def Call(self, *args):
        # Send process message "ExecuteJavascriptCallback".
        cdef CefRefPtr[CefBrowser] cefBrowser
        cdef CefRefPtr[CefFrame] cefRoute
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
            # different frames (the main frame and a subframe) may not, see
            # GetRouteFrame().
            # route only chooses the frame that sends the message;
            # self.frame.GetIdentifier() associates Python callbacks in the
            # arguments with the callback's frame.
            cefRoute = GetRouteFrame(self.frame.cefFrame,
                                     self.inMainFrameProcess)
            if not cefRoute.get():
                Debug("JavascriptCallback.Call(): the frame was"
                      " removed, callbackId = %s" % self.callbackId)
                return
            route = self.frame
            if cefRoute.get() != self.frame.cefFrame.get():
                route = GetPyFrame(cefBrowser, cefRoute)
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
