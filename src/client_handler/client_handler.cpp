// Copyright (c) 2012 CEF Python, see the Authors file.
// All rights reserved. Licensed under BSD 3-clause license.
// Project website: https://github.com/cztomczak/cefpython

// NOTE: clienthandler code is running only in the BROWSER PROCESS.
//       cefpythonapp code is running in both BROWSER PROCESS and subprocess
//       (see the subprocess/ directory).

#include "client_handler.h"
#include "common/cefpython_public_api.h"
#include "include/base/cef_bind.h"
#include "include/base/cef_callback.h"
#include "include/base/cef_logging.h"
#include "include/cef_task.h"
#include "include/wrapper/cef_closure_task.h"

#if defined(OS_WIN)
#include <Shellapi.h>
#pragma comment(lib, "Shell32.lib")
#elif defined(OS_LINUX)
#include <unistd.h>
#include <stdlib.h>
#endif // OS_WIN


// ----------------------------------------------------------------------------
// CefClient
// ----------------------------------------------------------------------------


bool ClientHandler::OnProcessMessageReceived(
                                        CefRefPtr<CefBrowser> browser,
                                        CefRefPtr<CefFrame> frame,
                                        CefProcessId source_process,
                                        CefRefPtr<CefProcessMessage> message)
{
    // Return true if message was handled.
    if (source_process != PID_RENDERER) {
        return false;
    }
    const std::string& messageName = message->GetName();
    std::string logMessage = "OnProcessMessageReceived(): ";
    logMessage.append(messageName.c_str());
    LOG(INFO) << logMessage.c_str();
    if (messageName == "OnContextCreated") {
        CefRefPtr<CefListValue> arguments = message->GetArgumentList();
        if (arguments->GetSize() == 2 && arguments->GetType(0) == VTYPE_STRING
                && arguments->GetType(1) == VTYPE_BOOL) {
           if (!frame.get()) {
                // Frame was already destroyed while IPC messaging was
                // executing. Issue #431. User callback will not be
                // executed in such case.
                return true;
            }
            V8ContextHandler_OnContextCreated(browser, frame,
                                              arguments->GetBool(1));
            return true;
        } else {
            LOG(ERROR) << "OnProcessMessageReceived():"
                          " invalid arguments, messageName=OnContextCreated";
            return false;
        }
    } else if (messageName == "OnContextReleased") {
        CefRefPtr<CefListValue> arguments = message->GetArgumentList();
        if (arguments->GetSize() == 2 \
                && arguments->GetType(0) == VTYPE_INT \
                && arguments->GetType(1) == VTYPE_STRING) {
            int browserId = arguments->GetInt(0);
            CefString frameId = arguments->GetString(1);
            // Even if frame was alrady destroyed (Issue #431) you still
            // want to call V8ContextHandler_OnContextReleased as it releases
            // some resources. Thus passing IDs instead of actual
            // objects. Cython code in V8ContextHandler_OnContextReleased
            // will handle a case when frame is already destroyed.
            V8ContextHandler_OnContextReleased(browserId, frameId);
            return true;
        } else {
            LOG(ERROR) << "OnProcessMessageReceived():"
                          " invalid arguments, messageName=OnContextReleased";
            return false;
        }
    } else if (messageName == "V8FunctionHandler::Execute") {
        CefRefPtr<CefListValue> arguments = message->GetArgumentList();
        if (arguments->GetSize() == 3
                    // frameId
                    && arguments->GetType(0) == VTYPE_STRING
                    // functionName
                    && arguments->GetType(1) == VTYPE_STRING
                    // functionArguments
                    && arguments->GetType(2) == VTYPE_LIST) {
            CefString frameId = arguments->GetString(0);
            CefString functionName = arguments->GetString(1);
            CefRefPtr<CefListValue> functionArguments = arguments->GetList(2);
            // Even if frame was already destroyed (Issue #431) you still
            // want to call V8FunctionHandler_Execute, as it can run
            // Python code without issues and doesn't require an actual
            // frame. Thus passing IDs instead of actual objects. Cython
            // code in V8FunctionHandler_Execute will handle a case when
            // frame is already destroyed.
            V8FunctionHandler_Execute(browser, frameId, functionName,
                                      functionArguments);
            return true;
        } else {
            LOG(ERROR) << "OnProcessMessageReceived():"
                          " invalid arguments,"
                          " messageName=V8FunctionHandler::Execute";
            return false;
        }
    } else if (messageName == "ExecutePythonCallback") {
        CefRefPtr<CefListValue> arguments = message->GetArgumentList();
        if (arguments->GetSize() == 2
                && arguments->GetType(0) == VTYPE_INT // callbackId
                && arguments->GetType(1) == VTYPE_LIST) { // functionArguments
            int callbackId = arguments->GetInt(0);
            CefRefPtr<CefListValue> functionArguments = arguments->GetList(1);
            ExecutePythonCallback(browser, callbackId, functionArguments);
            return true;
        } else {
            LOG(ERROR) << "OnProcessMessageReceived():"
                          " invalid arguments,"
                          " messageName=ExecutePythonCallback";
            return false;
        }
    } else if (messageName == "ReleasePythonCallback") {
        CefRefPtr<CefListValue> arguments = message->GetArgumentList();
        if (arguments->GetSize() == 1
                && arguments->GetType(0) == VTYPE_INT) { // callbackId
            RemovePythonCallback(browser->GetIdentifier(),
                                 frame->GetIdentifier(),
                                 arguments->GetInt(0));
            return true;
        } else {
            LOG(ERROR) << "OnProcessMessageReceived():"
                          " invalid arguments,"
                          " messageName=ReleasePythonCallback";
            return false;
        }
    }
    return false;
}


// ----------------------------------------------------------------------------
// CefFrameHandler
// ----------------------------------------------------------------------------


// A replaced main frame leaves CefBrowser some time after OnFrameDestroyed()
// and without another event: soon, once its page is unloaded, or minutes
// later, once its page is evicted from the back/forward cache.
const int64_t kUnloadedFrameCheckDelayMs = 2000;
const int64_t kCachedFrameCheckDelayMs = 60000;

static void CheckDestroyedFrame(int browserId, const CefString& frameId,
                                int64_t nextDelayMs) {
    if (RemoveDestroyedFrameCallbacks(browserId, frameId)) {
        CefPostDelayedTask(TID_UI, CefCreateClosureTask(base::BindOnce(
                &CheckDestroyedFrame, browserId, frameId,
                kCachedFrameCheckDelayMs)), nextDelayMs);
    }
}

void ClientHandler::OnFrameAttached(CefRefPtr<CefBrowser> browser,
                                    CefRefPtr<CefFrame> frame,
                                    bool reattached)
{
    REQUIRE_UI_THREAD();
    if (reattached) {
        // The page was restored from the back/forward cache.
        SendDeferredJavascriptReleases(browser->GetIdentifier(), frame);
    }
}

void ClientHandler::OnFrameDestroyed(CefRefPtr<CefBrowser> browser,
                                     CefRefPtr<CefFrame> frame)
{
    REQUIRE_UI_THREAD();
    // Not valid after OnBeforeClose(), which drops all the callbacks.
    if (browser->IsValid()) {
        CheckDestroyedFrame(browser->GetIdentifier(), frame->GetIdentifier(),
                            kUnloadedFrameCheckDelayMs);
    }
}
