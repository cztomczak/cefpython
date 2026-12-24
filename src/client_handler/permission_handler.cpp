// Copyright (c) 2026 CEF Python, see the Authors file.
// All rights reserved. Licensed under BSD 3-clause license.
// Project website: https://github.com/cztomczak/cefpython

#include "permission_handler.h"


bool PermissionHandler::OnRequestMediaAccessPermission(
        CefRefPtr<CefBrowser> browser,
        CefRefPtr<CefFrame> frame,
        const CefString& requesting_origin,
        uint32_t requested_permissions,
        CefRefPtr<CefMediaAccessCallback> callback)
{
    REQUIRE_UI_THREAD();
    return PermissionHandler_OnRequestMediaAccessPermission(
            browser, frame, requesting_origin, requested_permissions,
            callback);
}


bool PermissionHandler::OnShowPermissionPrompt(
        CefRefPtr<CefBrowser> browser,
        uint64_t prompt_id,
        const CefString& requesting_origin,
        uint32_t requested_permissions,
        CefRefPtr<CefPermissionPromptCallback> callback)
{
    REQUIRE_UI_THREAD();
    return PermissionHandler_OnShowPermissionPrompt(
            browser, prompt_id, requesting_origin, requested_permissions,
            callback);
}


void PermissionHandler::OnDismissPermissionPrompt(
        CefRefPtr<CefBrowser> browser,
        uint64_t prompt_id,
        cef_permission_request_result_t result)
{
    REQUIRE_UI_THREAD();
    PermissionHandler_OnDismissPermissionPrompt(browser, prompt_id, result);
}
