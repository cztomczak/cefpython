[API categories](API-categories.md) | [API index](API-index.md)


# PermissionHandler (interface)

Implement this interface to handle events related to permission requests. The methods of this class will be called on the UI thread.

A page can ask for a permission in two ways. Access to the camera, microphone or screen (getUserMedia() and getDisplayMedia()) goes through [OnRequestMediaAccessPermission](#onrequestmediaaccesspermission). Other permissions, for example notifications, geolocation, MIDI with sysex, local fonts, window management and idle detection, go through [OnShowPermissionPrompt](#onshowpermissionprompt).

cefpython browsers use the Alloy runtime style, which has no permission UI of its own. If a callback is not implemented, or returns False, the request is handled by default:

* Media access requests are denied. The page's promise is rejected with NotAllowedError.
* Permission prompts are ignored. The page's promise stays pending until the page navigates away or the browser closes.

To grant a permission, implement the callbacks below.

A choice that is made with ACCEPT or DENY is remembered by Chromium for the requesting origin. Later requests for the same permission from that origin are decided without calling the handler again.

The "enable-media-stream" command line switch grants all media access requests and then OnRequestMediaAccessPermission is not called.


Table of contents:
* [Callbacks](#callbacks)
  * [OnRequestMediaAccessPermission](#onrequestmediaaccesspermission)
  * [OnShowPermissionPrompt](#onshowpermissionprompt)
  * [OnDismissPermissionPrompt](#ondismisspermissionprompt)
* [MediaAccessCallback](#mediaaccesscallback)
  * [Continue](#continue)
  * [Cancel](#cancel)
* [PermissionPromptCallback](#permissionpromptcallback)
  * [Continue](#continue-1)
* [Constants](#constants)


## Callbacks


### OnRequestMediaAccessPermission

| Parameter | Type |
| --- | --- |
| browser | [Browser](Browser.md) |
| frame | [Frame](Frame.md) |
| requesting_origin | str |
| requested_permissions | int |
| callback | MediaAccessCallback |
| __Return__ | bool |

Called when a page requests permission to access media. |requesting_origin|
is the URL origin requesting permission, for example "https://example.com/".
|requested_permissions| is a combination of the CEF_MEDIA_PERMISSION_*
constants that represent the requested permissions. |frame| is the frame
that made the request.

Return True and call a method of |callback| either in this method or at a
later time to continue or cancel the request. Return False to proceed with
default handling, which denies the request. The request is also denied if the
callback is released without being used.

An exception raised in this callback is passed to sys.excepthook and counts as
returning False. If the callback was already used, CEF only logs an error and
the answer stands.

Allowing media access gives the page access to the user's camera,
microphone or screen. Check |requesting_origin| before you allow it.

```python
class PermissionHandler(object):
    def OnRequestMediaAccessPermission(self, requesting_origin,
                                       requested_permissions, callback, **_):
        if requesting_origin == "https://trusted.example.com/":
            callback.Continue(requested_permissions)
            return True
        return False

browser.SetClientHandler(PermissionHandler())
```


### OnShowPermissionPrompt

| Parameter | Type |
| --- | --- |
| browser | [Browser](Browser.md) |
| prompt_id | int |
| requesting_origin | str |
| requested_permissions | int |
| callback | PermissionPromptCallback |
| __Return__ | bool |

Called when a page should show a permission prompt. |prompt_id| uniquely
identifies the prompt. |requesting_origin| is the URL origin requesting
permission. |requested_permissions| is a combination of the
CEF_PERMISSION_TYPE_* constants that represent the requested permissions.

Return True and call |callback|.Continue() either in this method or at a
later time to continue or cancel the request. Return False to proceed with
default handling, which ignores the request: the page's promise stays
pending. If you return True and release the callback without using it, the
prompt stays open until the page navigates away or the browser closes.

An exception raised in this callback is passed to sys.excepthook and counts as
returning False. If the callback was already used, CEF only logs an error and
the answer stands.

```python
class PermissionHandler(object):
    def OnShowPermissionPrompt(self, requesting_origin, requested_permissions,
                               callback, **_):
        if requested_permissions == cef.CEF_PERMISSION_TYPE_NOTIFICATIONS:
            callback.Continue(cef.CEF_PERMISSION_RESULT_ACCEPT)
            return True
        return False

browser.SetClientHandler(PermissionHandler())
```


### OnDismissPermissionPrompt

| Parameter | Type |
| --- | --- |
| browser | [Browser](Browser.md) |
| prompt_id | int |
| result | int |
| __Return__ | void |

Called when a permission prompt handled via OnShowPermissionPrompt is
dismissed. |prompt_id| will match the value that was passed to
OnShowPermissionPrompt. |result| will be the value passed to
PermissionPromptCallback.Continue(), or CEF_PERMISSION_RESULT_IGNORE if the
prompt was dismissed for other reasons such as navigation or browser closure.
This method is called also when Continue() was the reason. It will not be
called if OnShowPermissionPrompt returned False for |prompt_id|.


## MediaAccessCallback

Callback interface used for asynchronous continuation of media access
permission requests.

The methods of this object can be called on any thread, also after
OnRequestMediaAccessPermission has returned.

If you return True from OnRequestMediaAccessPermission and release the
callback without calling any of its methods, the request is denied.


### Continue

| Parameter | Type |
| --- | --- |
| allowed_permissions | int |
| __Return__ | void |

Allow or deny media access. |allowed_permissions| is a combination of the
CEF_MEDIA_PERMISSION_* constants. Pass CEF_MEDIA_PERMISSION_NONE to deny.

A request from getUserMedia() (CEF_MEDIA_PERMISSION_DEVICE_AUDIO_CAPTURE
and/or CEF_MEDIA_PERMISSION_DEVICE_VIDEO_CAPTURE is set in
|requested_permissions|) must be answered with exactly the permissions that
were requested, or with CEF_MEDIA_PERMISSION_NONE. Any other combination
makes the request fail. A getDisplayMedia() request
(CEF_MEDIA_PERMISSION_DESKTOP_VIDEO_CAPTURE) must always include video.


### Cancel

| | |
| --- | --- |
| __Return__ | void |

Cancel the media access request. The same as calling Continue() with
CEF_MEDIA_PERMISSION_NONE.


## PermissionPromptCallback

Callback interface used for asynchronous continuation of permission prompts.

The method of this object can be called on any thread, also after
OnShowPermissionPrompt has returned. Calling it after the prompt was
dismissed, see [OnDismissPermissionPrompt](#ondismisspermissionprompt), has no
effect.


### Continue

| Parameter | Type |
| --- | --- |
| result | int |
| __Return__ | void |

Complete the permission request with |result|, one of:

* CEF_PERMISSION_RESULT_ACCEPT: Accept the request as an explicit user
  action. The page's promise resolves with "granted".
* CEF_PERMISSION_RESULT_DENY: Deny the request as an explicit user action.
  The page's promise resolves with "denied", or is rejected, depending on
  the API.
* CEF_PERMISSION_RESULT_DISMISS: Dismiss the request as an explicit user
  action. The permission stays "default".
* CEF_PERMISSION_RESULT_IGNORE: Ignore the request. The permission stays
  "default".

Note that returning False from OnShowPermissionPrompt is not the same as
calling Continue() with CEF_PERMISSION_RESULT_IGNORE. In the first case the
page's promise stays pending. In the second case it is resolved, and a page
usually sees "default".

A result that is not one of the CEF_PERMISSION_RESULT_* constants raises
ValueError. So does a bool: CEF_PERMISSION_RESULT_ACCEPT is 0, so False would
otherwise grant the permission.


## Constants

The constants available in the cefpython module.

The media permissions, for OnRequestMediaAccessPermission() and
MediaAccessCallback.Continue():
* CEF_MEDIA_PERMISSION_NONE
* CEF_MEDIA_PERMISSION_DEVICE_AUDIO_CAPTURE
* CEF_MEDIA_PERMISSION_DEVICE_VIDEO_CAPTURE
* CEF_MEDIA_PERMISSION_DESKTOP_AUDIO_CAPTURE
* CEF_MEDIA_PERMISSION_DESKTOP_VIDEO_CAPTURE

The permission types, for OnShowPermissionPrompt(). Each one is a flag of its
own, and |requested_permissions| can combine several of them. Some of them are
specific to a platform:
* CEF_PERMISSION_TYPE_NONE
* CEF_PERMISSION_TYPE_AR_SESSION
* CEF_PERMISSION_TYPE_CAMERA_PAN_TILT_ZOOM
* CEF_PERMISSION_TYPE_CAMERA_STREAM
* CEF_PERMISSION_TYPE_CAPTURED_SURFACE_CONTROL
* CEF_PERMISSION_TYPE_CLIPBOARD
* CEF_PERMISSION_TYPE_TOP_LEVEL_STORAGE_ACCESS
* CEF_PERMISSION_TYPE_DISK_QUOTA
* CEF_PERMISSION_TYPE_LOCAL_FONTS
* CEF_PERMISSION_TYPE_GEOLOCATION
* CEF_PERMISSION_TYPE_HAND_TRACKING
* CEF_PERMISSION_TYPE_IDENTITY_PROVIDER
* CEF_PERMISSION_TYPE_IDLE_DETECTION
* CEF_PERMISSION_TYPE_MIC_STREAM
* CEF_PERMISSION_TYPE_MIDI_SYSEX
* CEF_PERMISSION_TYPE_MULTIPLE_DOWNLOADS
* CEF_PERMISSION_TYPE_NOTIFICATIONS
* CEF_PERMISSION_TYPE_KEYBOARD_LOCK
* CEF_PERMISSION_TYPE_POINTER_LOCK
* CEF_PERMISSION_TYPE_PROTECTED_MEDIA_IDENTIFIER
* CEF_PERMISSION_TYPE_REGISTER_PROTOCOL_HANDLER
* CEF_PERMISSION_TYPE_STORAGE_ACCESS
* CEF_PERMISSION_TYPE_VR_SESSION
* CEF_PERMISSION_TYPE_WEB_APP_INSTALLATION
* CEF_PERMISSION_TYPE_WINDOW_MANAGEMENT
* CEF_PERMISSION_TYPE_FILE_SYSTEM_ACCESS
* CEF_PERMISSION_TYPE_LOCAL_NETWORK_ACCESS
* CEF_PERMISSION_TYPE_LOCAL_NETWORK
* CEF_PERMISSION_TYPE_LOOPBACK_NETWORK
* CEF_PERMISSION_TYPE_SENSORS

The results, for PermissionPromptCallback.Continue() and
OnDismissPermissionPrompt():
* CEF_PERMISSION_RESULT_ACCEPT
* CEF_PERMISSION_RESULT_DENY
* CEF_PERMISSION_RESULT_DISMISS
* CEF_PERMISSION_RESULT_IGNORE
