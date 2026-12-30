[API categories](API-categories.md) | [API index](API-index.md)


# JavascriptCallback (object)

You can pass a callback function from Javascript to Python, when you do that, what you get in Python is a `JavascriptCallback` object that you can use to call javascript function back.

If you call the javascript callback and it fails, instead of js exception what you get is a python exception that exits the application by default (see sys.excepthook in examples). 

A JavascriptCallback can be called more than once. When its last Python reference is dropped, the renderer is told to release the javascript function (a page in the back/forward cache is told when it is restored). A Python function passed to [Call](#call) is released after javascript no longer references it and V8 has garbage-collected it, which may take a while, or shortly after its page is unloaded (a page in the back/forward cache is unloaded when it leaves the cache). If a Python function keeps a JavascriptCallback and that javascript function keeps the Python function, neither is released until the page is unloaded or the browser is closed. Clear one of the references when you unsubscribe.

See also [JavascriptBindings](JavascriptBindings.md).

See also [Issue #11](../issues/11) (Throw JS / Python exceptions according to execution context).


Table of contents:
* [Methods](#methods)
  * [Call](#call)
  * [GetFrame](#getframe)
  * [GetId](#getid)
  * [GetFunctionName](#getfunctionname)


## Methods


### Call

| Parameter | Type |
| --- | --- |
| [params..] (optional) | mixed |
| __Return__ | void |

Call the javascript callback function. Pass arguments optionally. Does nothing
if the callback's frame is no longer valid (see Frame.IsValid) or if the
frame's page is not the current page (for example, a page stored in the
back/forward cache). Because the call is sent asynchronously via IPC, execution
is also not guaranteed if the frame or its V8 context is destroyed before the
message is processed; if you need confirmation that the callback ran, pass a
Python callback as an argument.

For a list of allowed types for `mixed` see JavascriptBindings.[IsValueAllowed()](JavascriptBindings.md#isvalueallowed).


### GetFrame

| | |
| --- | --- |
| __Return__ | [Frame](Frame.md) |

Get Frame object associated with this callback. If Browser was destroyed
then Frame may be None.


### GetId

| | |
| --- | --- |
| __Return__ | int |

Get this callback's identifier.


### GetFunctionName

| | |
| --- | --- |
| __Return__ | string |

Get the javascript function's name. If that is an anonymous function you will get some random name like "É☺«". If that is a Python function that was passed to [Call](#call) and that javascript passes back, the name is "bound python_callback".
