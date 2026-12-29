[API categories](API-categories.md) | [API index](API-index.md)


# Request context settings


Table of contents:
* [Introduction](#introduction)
* [Settings](#settings)
  * [accept_language_list](#accept_language_list)
  * [cache_path](#cache_path)
  * [cookieable_schemes_exclude_defaults](#cookieable_schemes_exclude_defaults)
  * [cookieable_schemes_list](#cookieable_schemes_list)
  * [persist_session_cookies](#persist_session_cookies)


## Introduction

This dictionary of settings can be passed to
[RequestContext](RequestContext.md).CreateContext(). All the settings are
optional, and with none of them the context is an in-memory one, see
[Incognito mode](RequestContext.md#incognito-mode).

An unknown key raises ValueError, a wrong type for a string setting raises
TypeError, and bool settings are converted with `bool()`.


## Settings


### accept_language_list

(string) Default: "en-US,en".

Comma delimited ordered list of language codes without any whitespace that
will be used in the "Accept-Language" HTTP request header and the
"navigator.language" JavaScript attribute. If all the values are empty then
"en-US,en" will be used. This value is ignored if the context shares its
storage with the global context, see [cache_path](#cache_path).


### cache_path

(string) Default: "".

The directory where the data of this context will be stored on disk. If this
value is empty then the context is in [incognito mode](RequestContext.md#incognito-mode):
in-memory caches are used for storage and nothing is persisted to disk.
HTML5 databases such as localStorage will only persist across sessions if
a cache path is specified.

If this value is not empty then it must be an absolute path to a direct child
directory of [root_cache_path](ApplicationSettings.md#root_cache_path), for
example `os.path.join(root_cache_path, "Profile 1")`, and `root_cache_path`
must be set. The global context is stored in the "Default" child directory, so
a context with that path uses the same data as it, and so does one with the
`root_cache_path` itself. A `pathlib.Path` is accepted, and a relative path is
converted to an absolute one.

CEF does not store the data of a context with any other path. It logs an error
and uses in-memory storage instead, so the data is lost when the context is
released. Watch for the "not a child of the root_cache_path" and
"Cannot create profile at path" errors. For a path outside of
`root_cache_path` RequestContext.[GetCachePath](RequestContext.md#getcachepath)
returns an empty string, but it does not for a deeper directory, or when
`root_cache_path` is not set.

A context with its own directory may need some time to initialize,
see [RequestContext](RequestContext.md).CreateContext().


### cookieable_schemes_exclude_defaults

(bool) Default: False.

If this value is False the default schemes ("http", "https", "ws" and "wss")
are supported by the cookie manager of the context, in addition to the schemes
of [cookieable_schemes_list](#cookieable_schemes_list). Not specifying a
`cookieable_schemes_list` value and setting this value to True disables all
loading and saving of cookies. This value is ignored if the context shares its
storage with the global context, see [cache_path](#cache_path).


### cookieable_schemes_list

(string) Default: "".

Comma delimited list of schemes supported by the cookie manager of the context.
See [cookieable_schemes_exclude_defaults](#cookieable_schemes_exclude_defaults).
This value is ignored if the context shares its storage with the global
context, see [cache_path](#cache_path).


### persist_session_cookies

(bool) Default: False.

To persist session cookies (cookies without an expiry date or validity
interval) across restarts set this value to True. Session cookies are generally
intended to be transient and most Web browsers do not persist them. On CEF 147
this controls whether Chromium restores session state on the next startup
rather than whether session cookies are written to the profile's cookie
database during the run. A [cache_path](#cache_path) value must also be
specified to enable this feature, and the value is ignored if the context
shares its storage with the global context. See also the
[persist_session_cookies](ApplicationSettings.md#persist_session_cookies)
application setting.
