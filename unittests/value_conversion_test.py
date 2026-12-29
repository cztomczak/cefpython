# Copyright (c) 2026 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

"""Test value conversion between Python, CEF, and V8.

Scenarios (run in one isolated browser session):
 1. Signed 32-bit integer boundary matrix across direct args, lists, dicts,
    tuples, and lists inside dicts.
 2. Bound window properties built from the same integer boundary matrix.
 3. Mixed scalar/container values, Unicode keys/values, existing str(bytes)
    and object fallback behavior, and strict [] vs {} vs null checks.
 4. Nested Python and JavaScript callbacks, including JS uint32 values and
    numbers above uint32 max.
 5. Zero-argument calls in both directions.
 6. Nesting limit 8 succeeds and 9 is rejected without hanging in both
    directions (lists, dicts, and alternating list/dict chains).
 7. Throwing V8 getters on arrays and objects substitute None without
    shifting indices or breaking subsequent calls.
 8. Sibling preservation across 200 adjacent nested list elements and 50
    nested dictionary entries.
"""

import unittest
# noinspection PyUnresolvedReferences
import _test_runner
from _common import *

from cefpython3 import cefpython as cef

import os
import sys

TIMEOUT = 20

INTEGER_CASES = (
    (-2147483648, "number", -2147483648),
    (-2147483649, "string", "-2147483649"),
    (-2147483647, "number", -2147483647),
    (-1, "number", -1),
    (0, "number", 0),
    (2147483647, "number", 2147483647),
    (2147483648, "string", "2147483648"),
    (-(10 ** 25), "string", str(-(10 ** 25))),
    (10 ** 25, "string", str(10 ** 25)),
)

HTML = """<!DOCTYPE html>
<html><head><title>Value conversion</title></head>
<body>
<script>
function describe(value) {
    return [typeof value, value];
}

function isEmptyObject(value) {
    return value !== null &&
           typeof value === "object" &&
           !Array.isArray(value) &&
           Object.keys(value).length === 0;
}

function assert(cond, message) {
    if (!cond) {
        throw new Error(message);
    }
}

function runCase(id, fn) {
    try {
        fn();
    } catch (error) {
        failCase(id, String((error && error.stack) || error));
        return;
    }
    finishCase(id);
}

function receiveBounds(direct, list, dict, tuple, nested, id) {
    runCase(id, function () {
        report(id, {
            direct: describe(direct),
            list: describe(list[0]),
            dict: describe(dict.a),
            tuple: describe(tuple[0]),
            dictList: describe(nested.list[0])
        });
    });
}

function inspectBoundProperties(id) {
    runCase(id, function () {
        report(id, {
            direct: describe(bound_int_min),
            list: bound_list.map(describe),
            dict: bound_dict_keys.map(function (k) {
                return describe(bound_dict[k]);
            }),
            dictList: bound_dict_list.list.map(describe)
        });
    });
}

function receiveNestedValues(data, afterValue, emptyList, emptyDict, id) {
    runCase(id, function () {
        assert(Array.isArray(emptyList) && emptyList.length === 0,
               "emptyList must be empty array");
        assert(isEmptyObject(emptyDict),
               "emptyDict must be empty object");
        assert(Array.isArray(data.first) && data.first.length === 3,
               "data.first must have length 3");
        assert(data.first[0] === 1 && data.first[1] === -2147483648,
               "data.first prefix mismatch");
        var inner = data.first[2];
        assert(inner !== null && typeof inner === "object" &&
               !Array.isArray(inner) && Array.isArray(inner.k) &&
               inner.k.length === 7,
               "data.first[2].k must have length 7");
        // "b'xy'" locks in existing str(bytes) conversion behavior.
        report(id, {
            after: describe(afterValue),
            emptyListIsArray: Array.isArray(emptyList),
            emptyListLen: emptyList.length,
            emptyDictIsEmptyObj: isEmptyObject(emptyDict),
            innerEmptyArrIsArray: Array.isArray(data.emptyArr),
            innerEmptyArrLen: data.emptyArr.length,
            innerEmptyObjIsEmptyObj: isEmptyObject(data.emptyObj),
            k: inner.k.map(describe),
            unicodeVal: describe(data["cl\\u00e9_\\u952e"]),
            fallback: describe(data.fallback)
        });
    });
}

function exerciseCallbacks(holder, id) {
    runCase(id, function () {
        var nestedCb = holder.cb;
        assert(typeof nestedCb === "function", "holder.cb must be a function");
        assert(holder.before === 7 && holder.after === 42,
               "callback neighbor values mismatch");
        nestedCb(
            undefined,
            null,
            true,
            false,
            -2147483648,
            2147483647,
            2147483648,
            4294967295,
            4294967296.0,
            3.25,
            "from_js",
            "\\u65e5\\u672c\\u8a9e",
            [],
            {},
            {
                arr: [1, {b: "ok", c: null, d: -2147483648, e: 4294967295}],
                "\\u952e": "\\u503c",
                empty: [],
                emptyObj: {},
                fn: function (val, cbId) {
                    runCase(cbId, function () {
                        report(cbId, describe(val));
                    });
                }
            }
        );
    });
}

function receiveEmpty() {
    var count = arguments.length;
    runCase("empty-py2js", function () {
        report("empty-py2js", count);
    });
}

function triggerEmptyFromJs(id) {
    runCase(id, function () {
        emptyFromJs();
    });
}

function receiveNested(value, mode, id) {
    runCase(id, function () {
        var depth = 0;
        var cur = value;
        if (mode === "list") {
            while (Array.isArray(cur)) {
                depth += 1;
                cur = cur[0];
            }
        } else if (mode === "dict") {
            while (cur !== null && typeof cur === "object" &&
                   !Array.isArray(cur)) {
                depth += 1;
                cur = cur.d;
            }
        } else {
            while (cur !== null && typeof cur === "object") {
                if (Array.isArray(cur)) {
                    depth += 1;
                    cur = cur[0];
                } else {
                    depth += 1;
                    cur = cur.d;
                }
            }
        }
        report(id, {depth: depth, leaf: describe(cur)});
    });
}

function buildNested(mode, depth, leaf) {
    var cur = leaf;
    for (var i = 0; i < depth; ++i) {
        if (mode === "list" || (mode === "mixed" && i % 2 === 0)) {
            cur = [cur];
        } else {
            cur = {d: cur};
        }
    }
    return cur;
}

function triggerJsNesting(mode, sentinelId) {
    runCase(sentinelId, function () {
        jsNested(buildNested(mode, 8, -2147483648));
        jsNested(buildNested(mode, 9, -2147483648));
        jsSentinel(sentinelId);
    });
}

function triggerThrowingGetters(id) {
    runCase(id, function () {
        var badArr = [1, 2, 3];
        Object.defineProperty(badArr, 1, {
            get: function () { throw new Error("boom"); }
        });
        var badObj = {a: 1, b: 2, c: 3};
        Object.defineProperty(badObj, "b", {
            get: function () { throw new Error("boom"); }
        });
        jsThrowing(badArr, badObj, id);
        jsAfterThrowing(id);
    });
}

function echoAdjacent(listVal, dictVal, id) {
    runCase(id, function () {
        report(id, {list: listVal, dict: dictVal});
    });
}

function start() {
    if (typeof register !== "function" ||
            typeof bound_dict_list === "undefined") {
        setTimeout(start, 10);
        return;
    }
    register({
        bounds: receiveBounds,
        inspectBounds: inspectBoundProperties,
        nestedValues: receiveNestedValues,
        callbacks: exerciseCallbacks,
        empty: receiveEmpty,
        triggerEmptyFromJs: triggerEmptyFromJs,
        nested: receiveNested,
        triggerJsNesting: triggerJsNesting,
        triggerThrowingGetters: triggerThrowingGetters,
        echoAdjacent: echoAdjacent
    });
}
start();
</script>
</body></html>
"""

DATA_URL = cef.GetDataUrl(HTML)


class DummyObject(object):
    def __str__(self):
        return "dummy-object"


class External(object):
    def __init__(self):
        self.callbacks = None
        self.reports = {}
        self.finished = set()
        self.errors = []
        self.console_errors = []
        self.load_errors = []
        self.js_to_py = None
        self.returned_js_cb = None
        self.empty_js_called = False
        self.js_nested = []
        self.sentinels = []
        self.throwing = []
        self.after_throwing = []

    def register(self, callbacks):
        self.callbacks = callbacks

    def report(self, case_id, payload):
        if case_id in self.finished:
            self.errors.append((case_id, "late report after finish"))
            return
        self.reports.setdefault(case_id, []).append(payload)

    def fail_case(self, case_id, message):
        self.errors.append((case_id, message))

    def finish_case(self, case_id):
        if case_id in self.finished:
            self.errors.append((case_id, "duplicate finish"))
            return
        self.finished.add(case_id)

    def py_cb_from_dict(self, *args):
        obj = args[-1]
        self.returned_js_cb = obj["fn"]
        self.js_to_py = (
            args[:-1],
            {k: v for k, v in obj.items() if k != "fn"},
        )

    def empty_from_js(self):
        self.empty_js_called = True

    def js_nested_cb(self, value):
        self.js_nested.append(value)

    def js_sentinel(self, sentinel_id):
        self.sentinels.append(sentinel_id)

    def js_throwing(self, arr, obj, case_id):
        self.throwing.append((case_id, arr, obj))

    def js_after_throwing(self, case_id):
        self.after_throwing.append(case_id)


class Handler(object):
    def __init__(self, external):
        self.external = external

    def OnLoadError(self, frame, error_code, failed_url, **_):
        self.external.load_errors.append((failed_url, error_code))

    def OnConsoleMessage(self, level, message, source, line, **_):
        if level >= cef.LOGSEVERITY_ERROR:
            self.external.console_errors.append(
                (level, message, source, line))


def build_nested(mode, depth, leaf):
    cur = leaf
    for i in range(depth):
        if mode == "list" or (mode == "mixed" and i % 2 == 0):
            cur = [cur]
        else:
            cur = {"d": cur}
    return cur


class ValueConversionTest_IsolatedTest(unittest.TestCase):
    def test_value_conversion(self):
        print("")
        print("CEF Python {ver}".format(ver=cef.__version__))
        print("Python {ver}".format(ver=sys.version[:6]))

        self.external = External()
        self.initialize_browser()
        self.wait_for_registration()

        self.check_integer_boundaries()
        self.check_bound_properties()
        self.check_nested_values()
        self.check_callbacks()
        self.check_empty_arguments()
        self.check_nesting_limits()
        self.check_throwing_getters()
        self.check_adjacent_containers()

        show_test_summary(__file__)

    def initialize_browser(self):
        settings = {
            "log_severity": cef.LOGSEVERITY_ERROR,
            "log_file": "",
            "root_cache_path": ROOT_CACHE_PATH,
        }
        cef.Initialize(settings)
        cef_active = True

        def shutdown_cef():
            nonlocal cef_active
            if cef_active:
                cef_active = False
                cef.Shutdown()

        self.addCleanup(shutdown_cef)

        self.browser = cef.CreateBrowserSync(url=DATA_URL,
                                             window_title="Value conversion")

        def cleanup_browser():
            self.external.returned_js_cb = None
            self.external.callbacks = None
            if getattr(self, "browser", None) is not None:
                self.browser.CloseBrowser(True)
                self.browser = None
                do_message_loop_work(25)

        self.addCleanup(cleanup_browser)
        self.browser.SetClientHandler(Handler(self.external))

        int_list = [num for num, _, _ in INTEGER_CASES]
        dict_keys = ["k{0}".format(i) for i in range(len(INTEGER_CASES))]
        dict_vals = dict(zip(dict_keys, int_list))

        bindings = cef.JavascriptBindings(bindToFrames=False,
                                          bindToPopups=False)
        bindings.SetFunction("register", self.external.register)
        bindings.SetFunction("report", self.external.report)
        bindings.SetFunction("failCase", self.external.fail_case)
        bindings.SetFunction("finishCase", self.external.finish_case)
        bindings.SetFunction("emptyFromJs", self.external.empty_from_js)
        bindings.SetFunction("jsNested", self.external.js_nested_cb)
        bindings.SetFunction("jsSentinel", self.external.js_sentinel)
        bindings.SetFunction("jsThrowing", self.external.js_throwing)
        bindings.SetFunction("jsAfterThrowing", self.external.js_after_throwing)
        bindings.SetProperty("bound_int_min", -2147483648)
        bindings.SetProperty("bound_list", int_list)
        bindings.SetProperty("bound_dict_keys", dict_keys)
        bindings.SetProperty("bound_dict", dict_vals)
        bindings.SetProperty("bound_dict_list", {"list": int_list})
        self.browser.SetJavascriptBindings(bindings)

    def wait_for_registration(self):
        ext = self.external
        ready = run_message_loop_until(
            lambda: (ext.callbacks is not None
                     or bool(ext.errors)
                     or bool(ext.console_errors)
                     or bool(ext.load_errors)),
            TIMEOUT,
        )
        self.assertFalse(ext.load_errors, ext.load_errors)
        self.assertFalse(ext.console_errors, ext.console_errors)
        self.assertFalse(ext.errors, ext.errors)
        self.assertTrue(ready, "Timed out waiting for JS registration")

    def wait_for_case(self, case_id, allow_console_errors=False):
        ext = self.external
        complete = run_message_loop_until(
            lambda: (case_id in ext.finished
                     or bool(ext.errors)
                     or bool(ext.load_errors)),
            TIMEOUT,
        )
        self.assertFalse(ext.load_errors, ext.load_errors)
        if not allow_console_errors:
            self.assertFalse(ext.console_errors, ext.console_errors)
        self.assertFalse(ext.errors, ext.errors)
        self.assertTrue(
            complete,
            "{id} timed out, reports={rep!r}, console_errors={con!r}".format(
                id=case_id,
                rep=ext.reports.get(case_id, []),
                con=ext.console_errors,
            ),
        )
        return ext.reports.get(case_id, [])

    def assertExactEqual(self, actual, expected, path="root"):
        self.assertIs(
            type(actual), type(expected),
            "{path}: expected type {exp}, got {act} ({val!r})".format(
                path=path,
                exp=type(expected).__name__,
                act=type(actual).__name__,
                val=actual,
            ),
        )
        if type(expected) in (list, tuple):
            self.assertEqual(len(actual), len(expected), path)
            for i, (a, e) in enumerate(zip(actual, expected)):
                self.assertExactEqual(a, e, "{path}[{i}]".format(path=path,
                                                                 i=i))
        elif type(expected) is dict:
            self.assertEqual(set(actual.keys()), set(expected.keys()), path)
            for key in expected:
                self.assertExactEqual(
                    actual[key], expected[key],
                    "{path}[{k!r}]".format(path=path, k=key),
                )
        else:
            self.assertEqual(actual, expected, path)

    def check_integer_boundaries(self):
        positions = ("direct", "list", "dict", "tuple", "dictList")
        for number, js_type, expected in INTEGER_CASES:
            case_id = "bounds-{0}".format(number)
            self.external.callbacks["bounds"].Call(
                number, [number], {"a": number}, (number,), {"list": [number]},
                case_id,
            )
            reports = self.wait_for_case(case_id)
            self.assertEqual(len(reports), 1, case_id)
            observed = reports[0]
            self.assertEqual(set(observed.keys()), set(positions), case_id)
            for pos in positions:
                with self.subTest(number=number, position=pos):
                    self.assertExactEqual(
                        observed[pos], [js_type, expected],
                        "{0}.{1}".format(case_id, pos),
                    )
        subtest_message("Integer boundary matrix ok")

    def check_bound_properties(self):
        case_id = "bound-props"
        self.external.callbacks["inspectBounds"].Call(case_id)
        reports = self.wait_for_case(case_id)
        self.assertEqual(len(reports), 1, case_id)
        observed = reports[0]
        expected_pairs = [[js_type, val] for _, js_type, val in INTEGER_CASES]
        self.assertExactEqual(observed["direct"], ["number", -2147483648],
                              "bound.direct")
        self.assertExactEqual(observed["list"], expected_pairs, "bound.list")
        self.assertExactEqual(observed["dict"], expected_pairs, "bound.dict")
        self.assertExactEqual(observed["dictList"], expected_pairs,
                              "bound.dictList")
        subtest_message("Bound window properties ok")

    def check_nested_values(self):
        case_id = "nested-values"
        payload = {
            "first": (1, -2147483648, {
                "k": [2, None, True, False, 3.25, "hello", b"xy"],
            }),
            "emptyArr": [],
            "emptyObj": {},
            "cl\u00e9_\u952e": "\u4f60\u597d",
            "fallback": DummyObject(),
        }
        self.external.callbacks["nestedValues"].Call(
            payload, -2147483648, [], {}, case_id,
        )
        reports = self.wait_for_case(case_id)
        self.assertEqual(len(reports), 1, case_id)
        self.assertExactEqual(reports[0], {
            "after": ["number", -2147483648],
            "emptyListIsArray": True,
            "emptyListLen": 0,
            "emptyDictIsEmptyObj": True,
            "innerEmptyArrIsArray": True,
            "innerEmptyArrLen": 0,
            "innerEmptyObjIsEmptyObj": True,
            "k": [
                ["number", 2],
                ["object", None],
                ["boolean", True],
                ["boolean", False],
                ["number", 3.25],
                ["string", "hello"],
                ["string", "b'xy'"],
            ],
            "unicodeVal": ["string", "\u4f60\u597d"],
            "fallback": ["string", "dummy-object"],
        })
        subtest_message("Mixed nested values ok")

    def check_callbacks(self):
        case_id = "callbacks"
        holder = {
            "before": 7,
            "cb": self.external.py_cb_from_dict,
            "after": 42,
        }
        self.external.callbacks["callbacks"].Call(holder, case_id)
        reports = self.wait_for_case(case_id)
        self.assertEqual(len(reports), 0, case_id)
        self.assertIsNotNone(self.external.js_to_py)
        args, obj = self.external.js_to_py
        self.assertExactEqual(args, (
            None, None, True, False,
            -2147483648, 2147483647, 2147483648, 4294967295,
            4294967296.0, 3.25, "from_js", "\u65e5\u672c\u8a9e", [], {},
        ), "js_to_py.args")
        self.assertExactEqual(obj, {
            "arr": [1, {"b": "ok", "c": None,
                        "d": -2147483648, "e": 4294967295}],
            "\u952e": "\u503c",
            "empty": [],
            "emptyObj": {},
        }, "js_to_py.obj")

        cb_case = "nested-js-cb"
        self.external.returned_js_cb.Call(-2147483648, cb_case)
        cb_reports = self.wait_for_case(cb_case)
        self.assertEqual(len(cb_reports), 1, cb_case)
        self.assertExactEqual(cb_reports[0], ["number", -2147483648], cb_case)
        subtest_message("Nested callbacks and uint32 ok")

    def check_empty_arguments(self):
        self.external.callbacks["empty"].Call()
        reports = self.wait_for_case("empty-py2js")
        self.assertEqual(len(reports), 1)
        self.assertExactEqual(reports[0], 0, "empty-py2js")

        case_id = "empty-js2py"
        self.external.callbacks["triggerEmptyFromJs"].Call(case_id)
        reports = self.wait_for_case(case_id)
        self.assertEqual(len(reports), 0)
        self.assertTrue(self.external.empty_js_called)
        subtest_message("Empty argument calls ok")

    def check_nesting_limits(self):
        for mode in ("list", "dict", "mixed"):
            value_8 = build_nested(mode, 8, -2147483648)
            case_id = "py2js-nest-{0}".format(mode)
            self.external.callbacks["nested"].Call(value_8, mode, case_id)
            reports = self.wait_for_case(case_id)
            self.assertEqual(len(reports), 1, case_id)
            self.assertExactEqual(
                reports[0],
                {"depth": 8, "leaf": ["number", -2147483648]},
                case_id,
            )
            value_9 = build_nested(mode, 9, -2147483648)
            with self.assertRaisesRegex(Exception, r"max nesting level \(8\)"):
                self.external.callbacks["nested"].Call(value_9, mode,
                                                       case_id + "-9")

        ext = self.external
        for mode in ("list", "dict", "mixed"):
            ext.js_nested = []
            captured = []
            unexpected = []
            orig_hook = sys.excepthook

            def hook(exc_type, exc_value, exc_tb):
                msg = str(exc_value)
                if exc_type is Exception and "max nesting level (8)" in msg:
                    captured.append(msg)
                    return
                unexpected.append((exc_type, msg))
                orig_hook(exc_type, exc_value, exc_tb)

            sentinel_id = "js2py-nest-{0}".format(mode)
            sys.excepthook = hook
            try:
                ext.callbacks["triggerJsNesting"].Call(mode, sentinel_id)
                self.wait_for_case(sentinel_id)
                self.assertTrue(
                    run_message_loop_until(
                        lambda: sentinel_id in ext.sentinels, TIMEOUT),
                    "Renderer hung or dropped sentinel for " + sentinel_id,
                )
            finally:
                sys.excepthook = orig_hook

            self.assertEqual(unexpected, [], mode)
            self.assertEqual(len(captured), 1, mode)
            expected_8 = build_nested(mode, 8, -2147483648)
            self.assertExactEqual(ext.js_nested, [expected_8], sentinel_id)
        subtest_message("Nesting limits ok")

    def check_throwing_getters(self):
        case_id = "throwing-getters"
        ext = self.external
        ext.callbacks["triggerThrowingGetters"].Call(case_id)
        self.wait_for_case(case_id, allow_console_errors=True)
        self.assertTrue(
            run_message_loop_until(
                lambda: case_id in ext.after_throwing, TIMEOUT),
            "Subsequent call after throwing getters did not arrive",
        )
        self.assertTrue(
            run_message_loop_until(
                lambda: len(ext.console_errors) >= 2, TIMEOUT),
            "Expected throwing-getter console errors, got {0!r}".format(
                ext.console_errors),
        )
        self.assertEqual(len(ext.console_errors), 2, case_id)
        for _, msg, _, _ in ext.console_errors:
            self.assertIn("boom", msg, case_id)
        ext.console_errors.clear()
        self.assertEqual(len(ext.throwing), 1, case_id)
        got_id, arr, obj = ext.throwing[0]
        self.assertEqual(got_id, case_id)
        self.assertExactEqual(arr, [1, None, 3], "throwing.array")
        self.assertExactEqual(obj, {"a": 1, "b": None, "c": 3},
                              "throwing.object")
        subtest_message("Throwing getters ok")

    def check_adjacent_containers(self):
        case_id = "adjacent-containers"
        list_val = [[i, {"k": [i]}, "s", (i,)] for i in range(200)]
        dict_val = {"k{0}".format(i): [i, {"v": i}] for i in range(50)}
        self.external.callbacks["echoAdjacent"].Call(list_val, dict_val,
                                                     case_id)
        reports = self.wait_for_case(case_id)
        self.assertEqual(len(reports), 1, case_id)
        expected_list = [[i, {"k": [i]}, "s", [i]] for i in range(200)]
        self.assertExactEqual(reports[0]["list"], expected_list,
                              "adjacent.list")
        self.assertExactEqual(reports[0]["dict"], dict_val, "adjacent.dict")
        subtest_message("Adjacent container preservation ok")


if __name__ == "__main__":
    _test_runner.main(os.path.basename(__file__))
