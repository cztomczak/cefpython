// Copyright (c) 2013 CEF Python, see the Authors file.
// All rights reserved. Licensed under BSD 3-clause license.
// Project website: https://github.com/cztomczak/cefpython

#pragma once
#include "include/cef_v8.h"
#include "include/cef_values.h"
#include "v8function_handler.h"

// ----------------------------------------------------------------------------
// V8 values to CEF values.
// ----------------------------------------------------------------------------

CefRefPtr<CefListValue> V8ValueListToCefListValue(
        const CefV8ValueList& v8List);

// ----------------------------------------------------------------------------
// CEF values to V8 values.
// ----------------------------------------------------------------------------

// The python callbacks in the list are releasable, see
// CreatePythonCallbackFunction().
CefV8ValueList CefListValueToCefV8ValueList(
        const CefRefPtr<CefListValue>& listValue);

// |releasable|: see CreatePythonCallbackFunction().
CefRefPtr<CefV8Value> CefDictionaryValueToV8Value(
        const CefRefPtr<CefDictionaryValue>& dictValue,
        int nestingLevel=0,
        bool releasable=false);
