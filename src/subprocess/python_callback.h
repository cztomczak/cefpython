// Copyright (c) 2026 CEF Python, see the Authors file.
// All rights reserved. Licensed under BSD 3-clause license.
// Project website: https://github.com/cztomczak/cefpython

#pragma once
#include "include/cef_v8.h"

void PythonCallbacksContextCreated(CefRefPtr<CefFrame> frame,
                                   CefRefPtr<CefV8Context> context);

void PythonCallbacksContextReleased(CefRefPtr<CefFrame> frame,
                                    CefRefPtr<CefV8Context> context);

// Creates the javascript function for a python callback, inside the
// current V8 context. With |releasable| the browser drops the python
// callback when V8 collects the function. Use it only when this is the
// only javascript function for the callback id.
CefRefPtr<CefV8Value> CreatePythonCallbackFunction(int callbackId,
                                                   bool releasable);
