# Copyright (c) 2026 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

"""Read the Stable ABI target from [tool.scikit-build].wheel.py-api in
pyproject.toml.

Matches scikit-build-core's configuration convention so pyproject.toml and
CMakeLists.txt stay unchanged when moving to scikit-build-core later.
"""

import os
import re

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_pyproject():
    """Return the parsed pyproject.toml dict."""
    with open(os.path.join(_ROOT, "pyproject.toml"), "rb") as f:
        return tomllib.load(f)


def py_api_tag(pyproject=None):
    """Return the wheel python tag from tool.scikit-build.wheel.py-api (e.g. 'cp310')."""
    data = read_pyproject() if pyproject is None else pyproject
    tag = (data.get("tool", {})
           .get("scikit-build", {})
           .get("wheel", {})
           .get("py-api", ""))
    if not re.match(r"^cp3\d+$", tag):
        raise RuntimeError(
            "expected [tool.scikit-build] wheel.py-api = 'cp3X' in"
            " pyproject.toml, got {0!r}".format(tag))
    return tag


def sabi_version(pyproject=None):
    """Return the dotted Stable ABI version for CMake's SKBUILD_SABI_VERSION (e.g. '3.10')."""
    tag = py_api_tag(pyproject)
    return "{0}.{1}".format(tag[2], tag[3:])
