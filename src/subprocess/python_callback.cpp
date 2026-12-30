// Copyright (c) 2026 CEF Python, see the Authors file.
// All rights reserved. Licensed under BSD 3-clause license.
// Project website: https://github.com/cztomczak/cefpython

// A releasable python callback is dispatcher.bind(null, token). The token is
// a javascript object that only this bound function references, and its user
// data is a PythonCallbackToken. When V8 frees the function and the token,
// CEF drops the user data, and its destructor tells the browser to drop the
// python callback. There is one dispatcher per V8 context. A
// CefV8Value::CreateFunction() per callback would not do: it makes a
// FunctionTemplate each time, and V8 keeps the instances of templates until
// their context is released.

#include "python_callback.h"
#include <map>
#include <string>
#include "cefpython_app.h"
#include "v8function_handler.h"
#include "v8utils.h"
#include "include/base/cef_bind.h"
#include "include/base/cef_callback.h"
#include "include/base/cef_logging.h"
#include "include/cef_task.h"
#include "include/wrapper/cef_closure_task.h"

namespace {

void SendReleasePythonCallback(CefRefPtr<CefFrame> frame, int callbackId) {
    if (!frame->IsValid()) {
        return;
    }
    CefRefPtr<CefProcessMessage> message =
            CefProcessMessage::Create("ReleasePythonCallback");
    message->GetArgumentList()->SetInt(0, callbackId);
    frame->SendProcessMessage(PID_BROWSER, message);
}

// Messages for a callback go through the frame that it was created in, so
// that the browser gets a call before a later release.
class PythonCallbackToken : public CefBaseRefCounted {
public:
    PythonCallbackToken(CefRefPtr<CefFrame> frame, int callbackId)
            : frame_(frame), callbackId_(callbackId) {
    }
    ~PythonCallbackToken() override {
        // Called by V8's garbage collector, so the message is sent from a
        // task. Also called when the context is released, the browser then
        // ignores the ids that it has already dropped.
        CefPostTask(TID_RENDERER, CefCreateClosureTask(base::BindOnce(
                &SendReleasePythonCallback, frame_, callbackId_)));
    }
    CefRefPtr<CefFrame> GetFrame() const { return frame_; }
    int GetCallbackId() const { return callbackId_; }
private:
    CefRefPtr<CefFrame> frame_;
    const int callbackId_;
    IMPLEMENT_REFCOUNTING(PythonCallbackToken);
};

// The dispatcher. Page code can reach it (`new cb().constructor`), but it
// cannot reach a token or make one, so it cannot name a callback id.
class PythonCallbackHandler : public CefV8Handler {
public:
    PythonCallbackHandler() {}
    bool Execute(const CefString& name,
                 CefRefPtr<CefV8Value> object,
                 const CefV8ValueList& arguments,
                 CefRefPtr<CefV8Value>& retval,
                 CefString& exception) override {
        retval = CefV8Value::CreateNull();
        if (arguments.empty() || !arguments[0]->IsObject()) {
            return true;
        }
        // Only tokens have user data in this process.
        CefRefPtr<CefBaseRefCounted> userData = arguments[0]->GetUserData();
        if (!userData.get()) {
            return true;
        }
        PythonCallbackToken* token =
                static_cast<PythonCallbackToken*>(userData.get());
        CefRefPtr<CefFrame> frame = token->GetFrame();
        if (!frame->IsValid()) {
            return true;
        }
        CefV8ValueList functionArguments(arguments.begin() + 1,
                                         arguments.end());
        CefRefPtr<CefProcessMessage> message =
                CefProcessMessage::Create("ExecutePythonCallback");
        CefRefPtr<CefListValue> messageArguments = message->GetArgumentList();
        messageArguments->SetInt(0, token->GetCallbackId());
        messageArguments->SetList(1,
                V8ValueListToCefListValue(functionArguments));
        frame->SendProcessMessage(PID_BROWSER, message);
        return true;
    }
private:
    IMPLEMENT_REFCOUNTING(PythonCallbackHandler);
};

// Set up when the context is created, before page scripts run and could
// replace Function.prototype.bind.
struct ContextState {
    CefRefPtr<CefV8Context> context;
    CefRefPtr<CefV8Value> dispatcher;
    CefRefPtr<CefV8Value> bind;  // Function.prototype.bind
};

// Key: frame identifier.
std::map<std::string, ContextState> g_contexts;

CefRefPtr<CefV8Value> GetFunction(CefRefPtr<CefV8Value> object,
                                  const char* name) {
    if (!object.get() || !object->IsObject()) {
        return nullptr;
    }
    CefRefPtr<CefV8Value> value = object->GetValue(name);
    if (!value.get() || !value->IsFunction()) {
        return nullptr;
    }
    return value;
}

CefRefPtr<CefV8Value> CreateUnreleasedFunction(int callbackId) {
    // You must provide a function name to CefV8Value::CreateFunction(),
    // otherwise it fails.
    return CefV8Value::CreateFunction(
            "python_callback_" + std::to_string(callbackId),
            new V8FunctionHandler(nullptr, callbackId));
}

bool CreateContextState(CefRefPtr<CefV8Context> context,
                        ContextState& state) {
    CefRefPtr<CefV8Value> functionClass = GetFunction(context->GetGlobal(),
                                                      "Function");
    if (!functionClass.get()) {
        return false;
    }
    state.context = context;
    state.bind = GetFunction(functionClass->GetValue("prototype"), "bind");
    state.dispatcher = CefV8Value::CreateFunction(
            "python_callback", new PythonCallbackHandler());
    return state.bind.get() && state.dispatcher.get();
}

}  // namespace

void PythonCallbacksContextCreated(CefRefPtr<CefFrame> frame,
                                   CefRefPtr<CefV8Context> context) {
    std::string key = frame->GetIdentifier().ToString();
    g_contexts.erase(key);
    if (!context->Enter()) {
        return;
    }
    ContextState state;
    bool created = CreateContextState(context, state);
    context->Exit();
    if (!created) {
        LOG(ERROR) << "[renderer] PythonCallbacksContextCreated():"
                      " setup failed, python callbacks in this context"
                      " are released only with the context";
        return;
    }
    g_contexts[key] = state;
}

void PythonCallbacksContextReleased(CefRefPtr<CefFrame> frame,
                                    CefRefPtr<CefV8Context> context) {
    auto it = g_contexts.find(frame->GetIdentifier().ToString());
    if (it != g_contexts.end() && it->second.context->IsSame(context)) {
        g_contexts.erase(it);
    }
}

CefRefPtr<CefV8Value> CreatePythonCallbackFunction(int callbackId,
                                                   bool releasable) {
    if (!releasable || !CefV8Context::InContext()) {
        return CreateUnreleasedFunction(callbackId);
    }
    CefRefPtr<CefV8Context> context = CefV8Context::GetCurrentContext();
    CefRefPtr<CefFrame> frame = context->GetFrame();
    if (!frame.get()) {
        return CreateUnreleasedFunction(callbackId);
    }
    auto it = g_contexts.find(frame->GetIdentifier().ToString());
    if (it == g_contexts.end() || !it->second.context->IsSame(context)) {
        return CreateUnreleasedFunction(callbackId);
    }
    // A copy, not a reference into g_contexts, for the calls below.
    ContextState state = it->second;
    CefRefPtr<CefV8Value> token = CefV8Value::CreateObject(nullptr, nullptr);
    token->SetUserData(new PythonCallbackToken(frame, callbackId));
    CefV8ValueList bindArguments;
    bindArguments.push_back(CefV8Value::CreateNull());
    bindArguments.push_back(token);
    CefRefPtr<CefV8Value> function = state.bind->ExecuteFunction(
            state.dispatcher, bindArguments);
    if (!function.get() || !function->IsFunction()) {
        // bind() reads the dispatcher's name and length, which page code can
        // make throw. The token is freed and releases the python callback,
        // so another function for this id would not work.
        LOG(ERROR) << "[renderer] CreatePythonCallbackFunction():"
                      " bind failed, passing null";
        return CefV8Value::CreateNull();
    }
    return function;
}
