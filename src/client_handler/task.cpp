// Copyright (c) 2014 CEF Python, see the Authors file.
// All rights reserved. Licensed under BSD 3-clause license.
// Project website: https://github.com/cztomczak/cefpython

#include "task.h"
#include "include/wrapper/cef_closure_task.h"
#include "include/base/cef_bind.h"
#include "include/base/cef_callback.h"

void PostTaskWrapper(int threadId, int64_t taskId) {
    CefPostTask(
            static_cast<CefThreadId>(threadId),
            CefCreateClosureTask(base::BindOnce(
                    &PyTaskRunnable,
                    taskId
            ))
    );
}

void PostDelayedTaskWrapper(int threadId, int64_t delay_ms, int64_t taskId) {
    CefPostDelayedTask(
            static_cast<CefThreadId>(threadId),
            CefCreateClosureTask(base::BindOnce(
                    &PyTaskRunnable,
                    taskId
            )),
            delay_ms
    );
}

static void SendReleaseJavascriptCallback(CefRefPtr<CefFrame> frame,
                                          int browserId, int callbackId) {
    if (!frame->IsValid()) {
        // Sent when the frame is attached again, if it is.
        DeferJavascriptRelease(browserId, frame->GetIdentifier(), callbackId);
        return;
    }
    CefRefPtr<CefProcessMessage> message =
            CefProcessMessage::Create("ReleaseJavascriptCallback");
    message->GetArgumentList()->SetInt(0, callbackId);
    frame->SendProcessMessage(PID_RENDERER, message);
}

void PostReleaseJavascriptCallback(CefRefPtr<CefFrame> frame,
                                   int browserId, int callbackId) {
    // Posted even on the UI thread, so that it runs after a call that
    // another thread has already posted (CEF posts a send made off the UI
    // thread to the UI thread).
    CefPostTask(TID_UI, CefCreateClosureTask(base::BindOnce(
            &SendReleaseJavascriptCallback, frame, browserId, callbackId)));
}

CefRefPtr<CefTask> CreateTask_SetCookie(
        CefCookieManager* obj,
        const CefString& url,
        const CefCookie& cookie,
        CefRefPtr<CefSetCookieCallback> callback)
{
    return CefCreateClosureTask(base::BindOnce(
            base::IgnoreResult(&CefCookieManager::SetCookie), obj,
            url,
            cookie,
            callback
    ));
}

CefRefPtr<CefTask> CreateTask_DeleteCookies(
        CefCookieManager* obj,
        const CefString& url,
        const CefString& cookie_name,
        CefRefPtr<CefDeleteCookiesCallback> callback)
{
    return CefCreateClosureTask(base::BindOnce(
            base::IgnoreResult(&CefCookieManager::DeleteCookies), obj,
            url,
            cookie_name,
            callback
    ));
}
