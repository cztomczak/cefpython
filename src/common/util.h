// Copyright (c) 2011 The Chromium Embedded Framework Authors. All rights
// reserved. Use of this source code is governed by a BSD-style license that
// can be found in the LICENSE file.

#pragma once

#include "include/base/cef_logging.h"
#include "include/cef_task.h"

// Use CEF's CHECK() instead of assert()/DCHECK() so these thread checks stay
// active in Release builds (where NDEBUG is defined).
#define REQUIRE_UI_THREAD() \
    CHECK(CefCurrentlyOn(TID_UI)) << "Must be called on the UI thread (TID_UI)."
#define REQUIRE_IO_THREAD() \
    CHECK(CefCurrentlyOn(TID_IO)) << "Must be called on the IO thread (TID_IO)."
