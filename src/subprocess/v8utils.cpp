// Copyright (c) 2013 CEF Python, see the Authors file.
// All rights reserved. Licensed under BSD 3-clause license.
// Project website: https://github.com/cztomczak/cefpython

#include "v8utils.h"
#include "javascript_callback.h"
#include "include/base/cef_logging.h"
#include "cefpython_app.h"
#include <cstdio>

// ----------------------------------------------------------------------------
// V8 values to CEF values.
// ----------------------------------------------------------------------------

// The callback argument list starts at level 0; depth increments when
// entering each nested array or object.
static const int kMaxNestingLevel = 8;

static CefRefPtr<CefDictionaryValue> V8ObjectToCefDictionaryValue(
        const CefRefPtr<CefV8Value>& v8Object,
        int nestingLevel);

template<class Container, class Key>
static void V8ValueToCefValue(
        const CefRefPtr<Container>& dest, const Key& key,
        const CefRefPtr<CefV8Value>& v8Value,
        int nestingLevel) {
    if (!v8Value) {
        LOG(ERROR) << "[renderer] V8ValueToCefValue():"
                      " v8Value is null";
        dest->SetNull(key);
        return;
    }
    if (!v8Value->IsValid()) {
        LOG(ERROR) << "[renderer] V8ValueToCefValue():"
                      " IsValid() failed";
        dest->SetNull(key);
        return;
    }
    if (v8Value->IsUndefined() || v8Value->IsNull()) {
        dest->SetNull(key);
    } else if (v8Value->IsBool()) {
        dest->SetBool(key, v8Value->GetBoolValue());
    } else if (v8Value->IsInt()) {
        dest->SetInt(key, v8Value->GetIntValue());
    } else if (v8Value->IsUInt()) {
        uint32_t uint32_value = v8Value->GetUIntValue();
        dest->SetBinary(key, CefBinaryValue::Create(
                &uint32_value, sizeof(uint32_value)));
    } else if (v8Value->IsDouble()) {
        dest->SetDouble(key, v8Value->GetDoubleValue());
    } else if (v8Value->IsDate()) {
        // TODO: convert CefBaseTime / CefTime from GetDateValue().
        dest->SetNull(key);
    } else if (v8Value->IsString()) {
        dest->SetString(key, v8Value->GetStringValue());
    } else if (v8Value->IsArray()) {
        // Check for IsArray() must happen before the IsObject() check.
        CefRefPtr<CefListValue> newListValue = CefListValue::Create();
        if (nestingLevel + 1 > kMaxNestingLevel) {
            // Attach the empty depth-9 container so the browser raises the
            // nesting limit error (matching V8ObjectToCefDictionaryValue).
            LOG(ERROR) << "[renderer] V8ValueToCefValue():"
                          " max nesting level (" << kMaxNestingLevel
                       << ") exceeded";
        } else {
            int length = v8Value->GetArrayLength();
            for (int i = 0; i < length; ++i) {
                V8ValueToCefValue(newListValue, static_cast<size_t>(i),
                                  v8Value->GetValue(i),
                                  nestingLevel + 1);
            }
        }
        dest->SetList(key, newListValue);
    } else if (v8Value->IsFunction()) {
        // Check for IsFunction() must happen before the IsObject() check.
        if (CefV8Context::InContext()) {
            CefRefPtr<CefV8Context> context =
                    CefV8Context::GetCurrentContext();
            CefRefPtr<CefFrame> frame = context->GetFrame();
            std::string strCallbackId = PutJavascriptCallback(frame, v8Value);
            /* strCallbackId = '####cefpython####' \
                               '{"what"=>"javascript-callback", ..}' */
            dest->SetString(key, strCallbackId);
        } else {
            dest->SetNull(key);
            LOG(ERROR) << "[renderer] V8ValueToCefValue():"
                          " not in V8 context";
        }
    } else if (v8Value->IsObject()) {
        // Check for IsObject() must happen after the IsArray()
        // and IsFunction() checks.
        dest->SetDictionary(key, V8ObjectToCefDictionaryValue(
                v8Value, nestingLevel + 1));
    } else {
        dest->SetNull(key);
        LOG(ERROR) << "[renderer] V8ValueToCefValue():"
                      " unknown V8 type";
    }
}

CefRefPtr<CefListValue> V8ValueListToCefListValue(
        const CefV8ValueList& v8List) {
    // typedef std::vector<CefRefPtr<CefV8Value> > CefV8ValueList;
    CefRefPtr<CefListValue> listValue = CefListValue::Create();
    for (size_t i = 0; i < v8List.size(); ++i) {
        V8ValueToCefValue(listValue, i, v8List[i], 0);
    }
    return listValue;
}

static CefRefPtr<CefDictionaryValue> V8ObjectToCefDictionaryValue(
        const CefRefPtr<CefV8Value>& v8Object,
        int nestingLevel) {
    CefRefPtr<CefDictionaryValue> ret = CefDictionaryValue::Create();
    if (nestingLevel > kMaxNestingLevel) {
        // Return an empty depth-9 container so the browser raises the nesting
        // limit error (matching the IsArray() branch in V8ValueToCefValue).
        LOG(ERROR) << "[renderer] V8ObjectToCefDictionaryValue():"
                      " max nesting level (" << kMaxNestingLevel
                   << ") exceeded";
        return ret;
    }
    std::vector<CefString> keys;
    if (!v8Object->GetKeys(keys)) {
        LOG(ERROR) << "[renderer] V8ObjectToCefDictionaryValue():"
                      " GetKeys() failed";
        return ret;
    }
    for (const CefString& key : keys) {
        V8ValueToCefValue(ret, key, v8Object->GetValue(key), nestingLevel);
    }
    return ret;
}

// ----------------------------------------------------------------------------
// CEF values to V8 values.
// ----------------------------------------------------------------------------

// TODO: send callbackId using CefBinaryNamedValue, see:
// http://www.magpcss.org/ceforum/viewtopic.php?f=6&t=10881
struct PythonCallback {
    int callbackId;
    char uniqueCefBinaryValueSize[16];
};

static CefRefPtr<CefV8Value> CefListValueToV8Value(
        const CefRefPtr<CefListValue>& listValue,
        int nestingLevel);

template<class Container, class Key>
static CefRefPtr<CefV8Value> CefValueToV8Value(
        const CefRefPtr<Container>& source, const Key& key,
        int nestingLevel) {
    cef_value_type_t valueType = source->GetType(key);
    if (valueType == VTYPE_NULL) {
        return CefV8Value::CreateNull();
    } else if (valueType == VTYPE_BOOL) {
        return CefV8Value::CreateBool(source->GetBool(key));
    } else if (valueType == VTYPE_INT) {
        return CefV8Value::CreateInt(source->GetInt(key));
    } else if (valueType == VTYPE_DOUBLE) {
        return CefV8Value::CreateDouble(source->GetDouble(key));
    } else if (valueType == VTYPE_STRING) {
        return CefV8Value::CreateString(source->GetString(key));
    } else if (valueType == VTYPE_BINARY) {
        CefRefPtr<CefBinaryValue> binaryValue = source->GetBinary(key);
        if (!binaryValue || !binaryValue->IsValid()) {
            LOG(ERROR) << "[renderer] CefValueToV8Value():"
                          " invalid binary value, setting value to null";
            return CefV8Value::CreateNull();
        }
        PythonCallback pyCallback;
        if (binaryValue->GetSize() == sizeof(pyCallback) &&
                binaryValue->GetData(&pyCallback, sizeof(pyCallback), 0) ==
                    sizeof(pyCallback)) {
            CefRefPtr<CefV8Handler> v8FunctionHandler =
                    new V8FunctionHandler(nullptr, pyCallback.callbackId);
            // You must provide a function name to
            // CefV8Value::CreateFunction(), otherwise it fails.
            char callbackName[32];
            std::snprintf(callbackName, sizeof(callbackName),
                          "python_callback_%d", pyCallback.callbackId);
            return CefV8Value::CreateFunction(
                    callbackName, v8FunctionHandler);
        } else {
            LOG(ERROR) << "[renderer] CefValueToV8Value():"
                          " unknown binary value, setting value to null";
            return CefV8Value::CreateNull();
        }
    } else if (valueType == VTYPE_DICTIONARY) {
        return CefDictionaryValueToV8Value(
                source->GetDictionary(key), nestingLevel + 1);
    } else if (valueType == VTYPE_LIST) {
        return CefListValueToV8Value(
                source->GetList(key), nestingLevel + 1);
    } else {
        LOG(ERROR) << "[renderer] CefValueToV8Value():"
                      " unknown type, setting value to null";
        return CefV8Value::CreateNull();
    }
}

CefV8ValueList CefListValueToCefV8ValueList(
        const CefRefPtr<CefListValue>& listValue) {
    // CefV8ValueList = typedef std::vector<CefRefPtr<CefV8Value> >
    CefV8ValueList v8ValueVector;
    if (!listValue || !listValue->IsValid()) {
        LOG(ERROR) << "[renderer] CefListValueToCefV8ValueList():"
                      " CefListValue is invalid";
        return v8ValueVector;
    }
    size_t listSize = listValue->GetSize();
    v8ValueVector.reserve(listSize);
    for (size_t i = 0; i < listSize; ++i) {
        v8ValueVector.push_back(
                CefValueToV8Value(listValue, i, 0));
    }
    return v8ValueVector;
}

static CefRefPtr<CefV8Value> CefListValueToV8Value(
        const CefRefPtr<CefListValue>& listValue,
        int nestingLevel) {
    if (!listValue || !listValue->IsValid()) {
        LOG(ERROR) << "[renderer] CefListValueToV8Value():"
                      " CefListValue is invalid";
        return CefV8Value::CreateNull();
    }
    if (nestingLevel > kMaxNestingLevel) {
        LOG(ERROR) << "[renderer] CefListValueToV8Value():"
                      " max nesting level (" << kMaxNestingLevel
                   << ") exceeded";
        return CefV8Value::CreateNull();
    }
    size_t listSize = listValue->GetSize();
    CefRefPtr<CefV8Value> ret = CefV8Value::CreateArray(
            static_cast<int>(listSize));
    for (size_t i = 0; i < listSize; ++i) {
        if (!ret->SetValue(static_cast<int>(i),
                           CefValueToV8Value(listValue, i, nestingLevel))) {
            LOG(ERROR) << "[renderer] CefListValueToV8Value():"
                          " ret->SetValue() failed";
        }
    }
    return ret;
}

CefRefPtr<CefV8Value> CefDictionaryValueToV8Value(
        const CefRefPtr<CefDictionaryValue>& dictValue,
        int nestingLevel) {
    if (!dictValue || !dictValue->IsValid()) {
        LOG(ERROR) << "[renderer] CefDictionaryValueToV8Value():"
                      " CefDictionaryValue is invalid";
        return CefV8Value::CreateNull();
    }
    if (nestingLevel > kMaxNestingLevel) {
        LOG(ERROR) << "[renderer] CefDictionaryValueToV8Value():"
                      " max nesting level (" << kMaxNestingLevel
                   << ") exceeded";
        return CefV8Value::CreateNull();
    }
    std::vector<CefString> keys;
    if (!dictValue->GetKeys(keys)) {
        LOG(ERROR) << "[renderer] CefDictionaryValueToV8Value():"
                      " dictValue->GetKeys() failed";
        return CefV8Value::CreateNull();
    }
    CefRefPtr<CefV8Value> ret = CefV8Value::CreateObject(nullptr, nullptr);
    for (const CefString& key : keys) {
        if (!ret->SetValue(key,
                           CefValueToV8Value(dictValue, key, nestingLevel),
                           V8_PROPERTY_ATTRIBUTE_NONE)) {
            LOG(ERROR) << "[renderer] CefDictionaryValueToV8Value():"
                          " ret->SetValue() failed";
        }
    }
    return ret;
}
