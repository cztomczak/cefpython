// Copyright (c) 2026 CEF Python, see the Authors file.
// All rights reserved. Licensed under BSD 3-clause license.
// Project website: https://github.com/cztomczak/cefpython

#pragma once
#include <utility>

#include "include/cef_values.h"

// Non-owning reference to one list or dictionary element. The caller must keep
// the container and any referenced key alive until the conversion returns.
// A default-constructed ValueSlot (for Cython local declarations) holds null
// pointers and must be assigned before calling any method.
template <class Container, class Key>
class ValueSlot {
 public:
    ValueSlot() = default;
    ValueSlot(Container* values, const Key& key)
        : values_(values), key_(&key) {}
    ValueSlot(Container* values, const Key&& key) = delete;

    CefValueType GetType() const { return values_->GetType(*key_); }
    bool GetBool() const { return values_->GetBool(*key_); }
    int GetInt() const { return values_->GetInt(*key_); }
    double GetDouble() const { return values_->GetDouble(*key_); }
    CefString GetString() const { return values_->GetString(*key_); }
    CefRefPtr<CefBinaryValue> GetBinary() const {
        return values_->GetBinary(*key_);
    }
    CefRefPtr<CefListValue> GetList() const {
        return values_->GetList(*key_);
    }
    CefRefPtr<CefDictionaryValue> GetDictionary() const {
        return values_->GetDictionary(*key_);
    }

    bool SetNull() const { return values_->SetNull(*key_); }
    bool SetBool(bool v) const { return values_->SetBool(*key_, v); }
    bool SetInt(int v) const { return values_->SetInt(*key_, v); }
    bool SetDouble(double v) const { return values_->SetDouble(*key_, v); }
    bool SetString(const CefString& v) const {
        return values_->SetString(*key_, v);
    }
    bool SetBinary(CefRefPtr<CefBinaryValue> v) const {
        return values_->SetBinary(*key_, std::move(v));
    }
    bool SetList(CefRefPtr<CefListValue> v) const {
        return values_->SetList(*key_, std::move(v));
    }
    bool SetDictionary(CefRefPtr<CefDictionaryValue> v) const {
        return values_->SetDictionary(*key_, std::move(v));
    }

 private:
    Container* values_ = nullptr;
    const Key* key_ = nullptr;
};
