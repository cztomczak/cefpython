# Copyright (c) 2013 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

include "cefpython.pyx"
include "utils.pyx"
from cpython.long cimport PyLong_AsLongAndOverflow
from libc.limits cimport INT_MIN, INT_MAX
from libc.stdint cimport int64_t, uint32_t

# -----------------------------------------------------------------------------
# CEF values to Python values
# -----------------------------------------------------------------------------

cdef object CheckForCefPythonMessageHash(
        const CefRefPtr[CefBrowser]& cefBrowser,
        py_string pyString):
    # A javascript callback from the Renderer process is sent as a string.
    # TODO: this could be sent using CefBinaryNamedString in the future,
    #       see this topic "Sending custom data types using process messaging":
    #       http://www.magpcss.org/ceforum/viewtopic.php?f=6&t=10881
    cdef py_string cefPythonMessageHash = "####cefpython####"
    cdef JavascriptCallback jsCallback
    cdef py_string jsonData
    cdef object message
    if pyString.startswith(cefPythonMessageHash):
        jsonData = pyString[len(cefPythonMessageHash):]
        message = json.loads(jsonData)
        if message and type(message) == dict and ("what" in message) \
                and message["what"] == "javascript-callback":
            jsCallback = CreateJavascriptCallback(
                    message["callbackId"], cefBrowser,
                    message["frameId"], message["inMainFrameProcess"],
                    message["functionName"])
            return jsCallback
    return pyString

# The callback argument list starts at level 0; depth increments when
# entering each nested list or dictionary.
cdef enum:
    MAX_NESTING_LEVEL = 8

# Cython specializes these converters for the list index and dictionary key
# at compile time. The accessibility callbacks also supply a root CefValue.
cdef extern from "common/cef_value_slot.h":
    cdef cppclass ValueSlot[Container, Key]:
        ValueSlot()
        ValueSlot(Container* container, const Key& key)
        cef_types.cef_value_type_t GetType()
        cpp_bool GetBool()
        int GetInt()
        double GetDouble()
        CefString GetString()
        CefRefPtr[CefBinaryValue] GetBinary()
        CefRefPtr[CefDictionaryValue] GetDictionary()
        CefRefPtr[CefListValue] GetList()
        cpp_bool SetNull()
        cpp_bool SetBool(cpp_bool value)
        cpp_bool SetInt(int value)
        cpp_bool SetDouble(double value)
        cpp_bool SetString(const CefString& value)
        cpp_bool SetBinary(CefRefPtr[CefBinaryValue] value)
        cpp_bool SetDictionary(CefRefPtr[CefDictionaryValue] value)
        cpp_bool SetList(CefRefPtr[CefListValue] value)

ctypedef ValueSlot[CefListValue, size_t] ListItem
ctypedef ValueSlot[CefDictionaryValue, CefString] DictItem

ctypedef fused WriteItem:
    ListItem
    DictItem

ctypedef fused ReadItem:
    ListItem
    DictItem
    CefValue

cdef object ReadItemToPyValue(
        const CefRefPtr[CefBrowser]& cefBrowser,
        ReadItem& item,
        int nestingLevel):
    cdef cef_types.cef_value_type_t valueType = item.GetType()
    cdef CefRefPtr[CefBinaryValue] binaryValue
    cdef size_t binarySize
    cdef uint32_t uint32_value = 0
    cdef int64_t int64_value = 0

    if valueType == cef_types.VTYPE_NULL:
        return None
    elif valueType == cef_types.VTYPE_BOOL:
        return bool(item.GetBool())
    elif valueType == cef_types.VTYPE_INT:
        return item.GetInt()
    elif valueType == cef_types.VTYPE_DOUBLE:
        return item.GetDouble()
    elif valueType == cef_types.VTYPE_STRING:
        if cefBrowser.get():
            return CheckForCefPythonMessageHash(
                    cefBrowser,
                    CefToPyString(item.GetString()))
        return CefToPyString(item.GetString())
    elif valueType == cef_types.VTYPE_DICTIONARY:
        return CefDictionaryValueToPyDict(
                cefBrowser,
                item.GetDictionary(),
                nestingLevel + 1)
    elif valueType == cef_types.VTYPE_LIST:
        return CefListValueToPyList(
                cefBrowser,
                item.GetList(),
                nestingLevel + 1)
    elif valueType == cef_types.VTYPE_BINARY:
        binaryValue = item.GetBinary()
        if not binaryValue.get() or not binaryValue.get().IsValid():
            raise RuntimeError("Invalid CefBinaryValue")
        binarySize = binaryValue.get().GetSize()
        if binarySize == sizeof(uint32_value):
            binaryValue.get().GetData(
                    &uint32_value, sizeof(uint32_value), 0)
            return uint32_value
        elif binarySize == sizeof(int64_value):
            binaryValue.get().GetData(
                    &int64_value, sizeof(int64_value), 0)
            return int64_value
        else:
            Error("Unknown binary value, size=%s" % binarySize)
            return None
    else:
        raise Exception("Unknown CefValue type=%s" % valueType)

cdef object CefValueToPyValue(const CefRefPtr[CefValue]& cefValue):
    if not cefValue.get() or not cefValue.get().IsValid():
        raise RuntimeError("Invalid CefValue")
    return ReadItemToPyValue(<CefRefPtr[CefBrowser]>nullptr,
                             deref(cefValue.get()), 0)

cdef list CefListValueToPyList(
        const CefRefPtr[CefBrowser]& cefBrowser,
        const CefRefPtr[CefListValue]& cefListValue,
        int nestingLevel=0):
    if not cefListValue.get() or not cefListValue.get().IsValid():
        raise RuntimeError("Invalid CefListValue")
    if nestingLevel > MAX_NESTING_LEVEL:
        raise Exception("CefListValueToPyList(): max nesting level (%d)"
                " exceeded" % MAX_NESTING_LEVEL)
    cdef size_t size = cefListValue.get().GetSize()
    if size == 0:
        return []
    cdef list ret = [None] * size
    cdef size_t index
    cdef ListItem item
    for index in range(size):
        item = ListItem(cefListValue.get(), index)
        ret[index] = ReadItemToPyValue(cefBrowser, item, nestingLevel)
    return ret

cdef dict CefDictionaryValueToPyDict(
        const CefRefPtr[CefBrowser]& cefBrowser,
        const CefRefPtr[CefDictionaryValue]& cefDictionaryValue,
        int nestingLevel=0):
    if not cefDictionaryValue.get() or not cefDictionaryValue.get().IsValid():
        raise RuntimeError("Invalid CefDictionaryValue")
    if nestingLevel > MAX_NESTING_LEVEL:
        raise Exception("CefDictionaryValueToPyDict(): max nesting level (%d)"
                " exceeded" % MAX_NESTING_LEVEL)
    cdef cpp_vector[CefString] keyList
    cefDictionaryValue.get().GetKeys(keyList)
    cdef dict ret = {}
    # noinspection PyUnresolvedReferences
    cdef cpp_vector[CefString].iterator iterator = keyList.begin()
    cdef DictItem item
    while iterator != keyList.end():
        # noinspection PyUnresolvedReferences
        item = DictItem(cefDictionaryValue.get(), deref(iterator))
        # noinspection PyUnresolvedReferences
        ret[CefToPyString(deref(iterator))] = ReadItemToPyValue(
                cefBrowser, item, nestingLevel)
        # noinspection PyUnresolvedReferences
        preinc(iterator)
    return ret

# -----------------------------------------------------------------------------
# Python values to CEF values
# -----------------------------------------------------------------------------

cdef void PyToCefValue(
        int browserId,
        object frameId,
        object value,
        WriteItem item,
        int nestingLevel,
        list callbackIds) except *:
    cdef type valueType = type(value)
    cdef long longValue
    cdef int overflow = 0
    cdef CefString cefString
    cdef CefRefPtr[CefDictionaryValue] newCefDictValue
    cdef CefRefPtr[CefListValue] newCefListValue

    if value is None:
        item.SetNull()
    elif valueType is bool:
        item.SetBool(value is True)
    elif valueType is int:
        # Int32 range is -2147483648..2147483647.
        longValue = PyLong_AsLongAndOverflow(value, &overflow)
        if overflow == 0 and INT_MIN <= longValue <= INT_MAX:
            item.SetInt(<int>longValue)
        else:
            # Long values become strings.
            PyToCefString(str(value), cefString)
            item.SetString(cefString)
    elif valueType is float:
        item.SetDouble(<double>value)
    elif valueType is str:
        PyToCefString(value, cefString)
        item.SetString(cefString)
    elif valueType is bytes \
            or (PY_MAJOR_VERSION < 3 and valueType == unicode):
        # The unicode type is not defined in Python 3.
        PyToCefString(str(value), cefString)
        item.SetString(cefString)
    elif valueType is dict:
        newCefDictValue = CefDictionaryValue_Create()
        FillCefDict(
                browserId, frameId, value, newCefDictValue,
                nestingLevel + 1, callbackIds)
        item.SetDictionary(newCefDictValue)
    elif valueType is list or valueType is tuple:
        newCefListValue = CefListValue_Create()
        FillCefList(
                browserId, frameId, value, newCefListValue,
                nestingLevel + 1, callbackIds)
        item.SetList(newCefListValue)
    elif IsFunctionOrMethod(valueType):
        item.SetBinary(PutPythonCallback(
                browserId, frameId, value, callbackIds))
    else:
        # Raising an exception probably not a good idea, why
        # terminate application when we can cast it to string,
        # the data may contain some non-standard object that is
        # probably redundant, but casting to string will do no harm.
        # This will handle the "type" type.
        PyToCefString(str(value), cefString)
        item.SetString(cefString)

cdef void FillCefList(
        int browserId,
        object frameId,
        object pySeq,
        const CefRefPtr[CefListValue]& cefListValue,
        int nestingLevel,
        list callbackIds) except *:
    if not cefListValue.get() or not cefListValue.get().IsValid():
        raise RuntimeError("Invalid CefListValue")
    if nestingLevel > MAX_NESTING_LEVEL:
        raise Exception("FillCefList(): max nesting level (%d)"
                " exceeded" % MAX_NESTING_LEVEL)
    cdef size_t index = 0
    for value in pySeq:
        PyToCefValue(browserId, frameId, value,
                     ListItem(cefListValue.get(), index),
                     nestingLevel, callbackIds)
        index += 1

cdef void FillCefDict(
        int browserId,
        object frameId,
        dict pyDict,
        const CefRefPtr[CefDictionaryValue]& cefDictValue,
        int nestingLevel,
        list callbackIds) except *:
    if not cefDictValue.get() or not cefDictValue.get().IsValid():
        raise RuntimeError("Invalid CefDictionaryValue")
    if nestingLevel > MAX_NESTING_LEVEL:
        raise Exception("FillCefDict(): max nesting level (%d)"
                " exceeded" % MAX_NESTING_LEVEL)
    cdef CefString cefKey
    for pyKey, value in pyDict.items():
        PyToCefString(pyKey, cefKey)
        PyToCefValue(browserId, frameId, value,
                     DictItem(cefDictValue.get(), cefKey),
                     nestingLevel, callbackIds)

cdef void PyListToExistingCefListValue(
        int browserId,
        object frameId,
        list pyList,
        const CefRefPtr[CefListValue]& cefListValue) except *:
    # Fills the existing argument list of a message (see browser.pyx >
    # SendProcessMessage()). On failure the message is not sent, so the
    # python callbacks that this conversion registered are discarded.
    cdef list callbackIds = []
    try:
        FillCefList(browserId, frameId, pyList, cefListValue, 0, callbackIds)
    except:
        DiscardPythonCallbacks(callbackIds)
        raise
