"""
Shows how to create a browser in incognito mode. The cookies, localStorage
and other session data of the browser are kept in memory only, and are
discarded when the context is released; the temporary root_cache_path is
removed on exit. By default the data of browsers is stored on disk, and this
example shows how to keep it in memory. See the RequestContext API for more
details.
"""

from cefpython3 import cefpython as cef
import contextlib
import shutil
import sys
import tempfile


@contextlib.contextmanager
def temp_root_cache():
    # CEF still writes installation state and a process singleton lock to
    # root_cache_path. A temporary directory lets multiple instances run at
    # the same time. On Windows, a few non-sensitive CEF files may stay locked
    # after Shutdown() (chromiumembedded/cef#3726, cefpython#792); all
    # unlocked files are removed and no incognito session data is left behind.
    path = tempfile.mkdtemp(prefix="cefpython_incognito_")
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def main():
    with temp_root_cache() as root_cache_path:
        if not cef.Initialize({"root_cache_path": root_cache_path}):
            return 1
        # A request context without a cache_path is in incognito mode. Keep
        # a reference to it for as long as the browser is used.
        context = cef.RequestContext.CreateContext()
        print("Incognito mode: {}".format(context.GetCachePath() == ""))
        browser = cef.CreateBrowserSync(
            url="https://www.google.com/",
            window_title="Incognito",
            request_context=context)
        # The cookies of this browser are returned by the cookie manager of
        # its context, context.GetCookieManager(), and not by the global one.
        cef.MessageLoop()
        del browser, context
        cef.Shutdown()


if __name__ == '__main__':
    sys.exit(main())
