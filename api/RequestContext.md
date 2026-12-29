[API categories](API-categories.md) | [API index](API-index.md)


# RequestContext (class)

Table of contents:
* [Introduction](#introduction)
* [Incognito mode](#incognito-mode)
* [Methods](#methods)
  * [GetGlobalContext](#getglobalcontext)
  * [CreateContext](#createcontext)
  * [IsSame](#issame)
  * [IsSharingWith](#issharingwith)
  * [IsGlobal](#isglobal)
  * [GetCachePath](#getcachepath)
  * [GetCookieManager](#getcookiemanager)


## Introduction

A request context provides request handling and storage (cookies, the HTTP
cache, HTML5 databases such as localStorage and so on) for a set of related
[Browser](Browser.md) and [WebRequest](WebRequest.md) objects.

You cannot instantiate the RequestContext class directly, use its static
methods instead: `cefpython.RequestContext.GetGlobalContext()` and
`cefpython.RequestContext.CreateContext()`.

By default all browsers use the global request context. To use another
context pass it in the `request_context` parameter of
[cefpython](cefpython.md).CreateBrowserSync(). See also
[unique_request_context_per_browser](ApplicationSettings.md#unique_request_context_per_browser).

Browser objects with different request contexts will never be hosted in the
same render process. Browser objects with the same request context may or may
not be hosted in the same render process depending on the process model.
Browser objects created indirectly via the JavaScript window.open function or
targeted links will share the same render process and the same request
context as the source browser.

The methods of this class should be called on the UI thread, and the
object should be released on the UI thread as well.


## Incognito mode

The global request context stores its data on disk, in the "Default"
directory under [root_cache_path](ApplicationSettings.md#root_cache_path),
see [cache_path](ApplicationSettings.md#cache_path). Cookies with an expiry
date, localStorage, IndexedDB and so on are kept between runs of the
application, and with the default `root_cache_path` also shared with other
CEF applications.

A request context created with an empty `cache_path` is in "incognito mode":
its cookies, HTTP cache, browsing history and HTML5 databases are kept in
memory only, and are discarded when the context is released. Each such context
is isolated from the global context and from all other contexts.

Note that this does not stop CEF from using `root_cache_path`. Without a custom
`root_cache_path`, CEF still writes installation-specific data, creates its
"Default" profile directory, and holds a process singleton lock in the shared
default directory on disk, which prevents multiple instances of an application
from running at the same time. If the application must not leave anything
behind, or several instances must run concurrently, set `root_cache_path` to a
new temporary directory and delete it after
[cefpython](cefpython.md).Shutdown().

On Windows, CEF still holds open file handles in `root_cache_path` after
`cefpython.Shutdown()` until the process exits
([#792](https://github.com/cztomczak/cefpython/issues/792),
[chromiumembedded/cef#3726](https://github.com/chromiumembedded/cef/issues/3726)).
Production apps can clean up from a separate helper process after exit, or
remove stale temp directories on next startup (skipping ones in use by other
running instances).

See [examples/incognito.py](../examples/incognito.py) for a complete example
using an in-memory request context with a temporary `root_cache_path`.

Notes:

* Browsers that are created with the same context share one session. Create a
  separate context for each browser if they should not share cookies
  and other data.
* The data lives as long as the context. Keep a reference to the context
  object for as long as the session is needed. When all the browsers that use
  the context are closed and the object is garbage collected the data is gone.
* Only the browsers and URL requests that are given the context are in
  incognito mode. The objects that take no context use the global context:
  [CookieManager](CookieManager.md).GetGlobalManager() and
  [WebRequest](WebRequest.md).Create() without the `request_context`
  parameter. Use the context's own [GetCookieManager](#getcookiemanager),
  and pass the context to `WebRequest.Create()`.


## Methods


### GetGlobalContext

| | |
| --- | --- |
| __Return__ | static [RequestContext](RequestContext.md) |

Returns the global request context. It is used by default when a browser or
a URL request is created, and its data is stored on disk, see
[Incognito mode](#incognito-mode).

Call this function after [cefpython](cefpython.md).Initialize().


### CreateContext

| Parameter | Type |
| --- | --- |
| settings | [RequestContextSettings](RequestContextSettings.md) |
| __Return__ | static [RequestContext](RequestContext.md) |

All parameters are optional.

Creates a new request context with its own storage. If `settings` is not
given, or its `cache_path` is empty, the context is in
[incognito mode](#incognito-mode). A context with a non-empty `cache_path`
stores its data on disk in that directory instead, which is how an application
can have several profiles, for example one for each user. The data of such
a context is kept between runs of the application, and is separate from the
global context and from the other contexts.

An in-memory context is ready to use right after this call, so it can be
passed to CreateBrowserSync() right away. A context with a new directory in
`cache_path` may need some time to initialize, and CreateBrowserSync() logs an
error and returns None until it has. Run the message loop for a short time and
call CreateBrowserSync() again. A context with the "Default" directory of
`root_cache_path` shares its storage with the global context, and is ready
right away. See [cache_path](RequestContextSettings.md#cache_path) for the
requirements of the path.

Call this function after [cefpython](cefpython.md).Initialize(). To release
the context delete all references to it, after closing the browsers that use
it and before calling [cefpython](cefpython.md).Shutdown().


### IsSame

| Parameter | Type |
| --- | --- |
| other | [RequestContext](RequestContext.md) |
| __Return__ | bool |

Returns True if this object is pointing to the same context as `other`.


### IsSharingWith

| Parameter | Type |
| --- | --- |
| other | [RequestContext](RequestContext.md) |
| __Return__ | bool |

Returns True if this object is sharing the same storage as `other`.


### IsGlobal

| | |
| --- | --- |
| __Return__ | bool |

Returns True if this object is the global context.


### GetCachePath

| | |
| --- | --- |
| __Return__ | string |

Returns the cache path of this context. An empty string means that the context
is in [incognito mode](#incognito-mode). A path does not by itself mean that the
data is stored on disk, see
[cache_path](RequestContextSettings.md#cache_path).


### GetCookieManager

| | |
| --- | --- |
| __Return__ | [CookieManager](CookieManager.md) |

Returns the cookie manager of this context.
