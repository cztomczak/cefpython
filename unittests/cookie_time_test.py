# Copyright (c) 2026 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

"""Unit tests for Cookie timestamp conversions (Issue #788)."""

import datetime
import unittest

from cefpython3 import cefpython as cef


class _NoOffsetTzInfo(datetime.tzinfo):
    def utcoffset(self, dt):
        return None

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "NONE"


class CookieTimeTest(unittest.TestCase):
    def test_default_timestamps(self):
        cookie = cef.Cookie()
        epoch = datetime.datetime(1601, 1, 1)
        self.assertEqual(cookie.GetCreation(), epoch)
        self.assertEqual(cookie.GetLastAccess(), epoch)
        self.assertEqual(cookie.GetExpires(), epoch)

    def test_roundtrip_with_microseconds(self):
        cookie = cef.Cookie()
        creation = datetime.datetime(2026, 3, 15, 10, 20, 30, 123456)
        last_access = datetime.datetime(2026, 12, 28, 16, 55, 13, 654321)
        expires = datetime.datetime(2030, 1, 2, 3, 4, 5, 999999)

        cookie.SetCreation(creation)
        cookie.SetLastAccess(last_access)
        cookie.SetExpires(expires)

        self.assertEqual(cookie.GetCreation(), creation)
        self.assertEqual(cookie.GetLastAccess(), last_access)
        self.assertEqual(cookie.GetExpires(), expires)

    def test_dict_set_and_get(self):
        cookie = cef.Cookie()
        creation = datetime.datetime(2025, 6, 1, 12, 0, 0, 1)
        expires = datetime.datetime(2027, 6, 1, 12, 0, 0, 250007)
        cookie.Set({
            "creation": creation,
            "lastAccess": creation,
            "hasExpires": True,
            "expires": expires,
        })
        data = cookie.Get()
        self.assertEqual(data["creation"], creation)
        self.assertEqual(data["lastAccess"], creation)
        self.assertTrue(data["hasExpires"])
        self.assertEqual(data["expires"], expires)

    def test_pre_epoch_and_min_datetime(self):
        cookie = cef.Cookie()
        before_epoch = datetime.datetime(1600, 12, 31, 23, 59, 59, 999999)
        cookie.SetCreation(before_epoch)
        self.assertEqual(cookie.GetCreation(), before_epoch)

        cookie.SetExpires(datetime.datetime.min)
        self.assertEqual(cookie.GetExpires(), datetime.datetime.min)

        tz_plus_2 = datetime.timezone(datetime.timedelta(hours=2))
        aware_before_epoch = datetime.datetime(
                1601, 1, 1, 1, 0, 0, tzinfo=tz_plus_2)
        cookie.SetExpires(aware_before_epoch)
        self.assertEqual(cookie.GetExpires(),
                         datetime.datetime(1600, 12, 31, 23, 0, 0))

    def test_max_datetime(self):
        cookie = cef.Cookie()
        cookie.SetExpires(datetime.datetime.max)
        self.assertEqual(cookie.GetExpires(), datetime.datetime.max)

    def test_timezone_aware_datetime(self):
        cookie = cef.Cookie()
        tz_plus_2 = datetime.timezone(datetime.timedelta(hours=2))
        aware = datetime.datetime(2026, 7, 4, 14, 30, 0, 42123, tzinfo=tz_plus_2)
        expected_utc = datetime.datetime(2026, 7, 4, 12, 30, 0, 42123)
        cookie.SetCreation(aware)
        self.assertEqual(cookie.GetCreation(), expected_utc)

    def test_tzinfo_with_no_offset_treated_as_naive_utc(self):
        cookie = cef.Cookie()
        naive_like = datetime.datetime(2026, 7, 4, 12, 30, 0, 123,
                                       tzinfo=_NoOffsetTzInfo())
        expected = datetime.datetime(2026, 7, 4, 12, 30, 0, 123)
        cookie.SetCreation(naive_like)
        self.assertEqual(cookie.GetCreation(), expected)

    def test_invalid_type_raises(self):
        cookie = cef.Cookie()
        with self.assertRaises(Exception) as ctx:
            cookie.SetCreation("2026-01-01")
        self.assertEqual(str(ctx.exception),
                         "Expected object of type datetime.datetime")


if __name__ == "__main__":
    unittest.main()
