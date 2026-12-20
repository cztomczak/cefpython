"""
Shows how to create a browser in incognito mode. The cookies, localStorage
and other data of the browser are kept in memory only, and are discarded
when the context is released, nothing is saved to disk. By default the data
of browsers is stored on disk. See the RequestContext API for more details.
"""

from cefpython3 import cefpython as cef
import shutil
import tempfile


def main():
    # CEF keeps some data of its own in root_cache_path, also when the browser
    # is in incognito mode. A new temporary directory leaves nothing behind,
    # and lets several instances of the application run at the same time.
    root_cache_path = tempfile.mkdtemp(prefix="cefpython_incognito_")
    if not cef.Initialize({"root_cache_path": root_cache_path}):
        shutil.rmtree(root_cache_path, ignore_errors=True)
        return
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
    shutil.rmtree(root_cache_path, ignore_errors=True)


if __name__ == '__main__':
    main()
