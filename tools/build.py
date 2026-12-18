#!/usr/bin/env python3
# Copyright (c) 2017 CEF Python, see the Authors file.
# All rights reserved. Licensed under BSD 3-clause license.
# Project website: https://github.com/cztomczak/cefpython

"""Build cefpython3.

Dev workflow (no wheel; `import cefpython3` loads build/package/cefpython3/):
    python tools/build.py
    python tools/build.py --unittests

Wheel workflow (what CI runs; add --version for a release):
    python tools/build.py --wheel
    python tools/build.py --wheel --version 147.1
"""
import argparse
import importlib.metadata
import os
import re
import shutil
import subprocess
import sys
import sysconfig

import abi3_version
import cef_version

PYVERSION = "{0}{1}".format(*sys.version_info[:2])
BUILD_DIR = os.path.join("build", "_cmake_build_py" + PYVERSION)
PACKAGE_ROOT = os.path.join("build", "package")
PKG_DIR = os.path.join(PACKAGE_ROOT, "cefpython3")
PKG_SRC_DIR = os.path.join("src", "cefpython3")
CEF_RUNTIME_STAMP = os.path.join("build", "cef_runtime_installed.txt")

WINDOWS = sys.platform == "win32"
LINUX = sys.platform.startswith("linux")
MAC = sys.platform == "darwin"

MAC_HELPER_APP_NAMES = [
    "cefpython Helper.app",
    "cefpython Helper (Alerts).app",
    "cefpython Helper (GPU).app",
    "cefpython Helper (Plugin).app",
    "cefpython Helper (Renderer).app",
]


def run(cmd, **kwargs):
    print("[build.py]", " ".join(str(a) for a in cmd))
    ret = subprocess.run(cmd, **kwargs)
    if ret.returncode != 0:
        sys.exit(ret.returncode)


def extension_module_name(abi3):
    """File name of the extension module built by CMakeLists.txt."""
    if abi3:
        return "cefpython.pyd" if WINDOWS else "cefpython.abi3.so"
    return "cefpython" + sysconfig.get_config_var("EXT_SUFFIX")


def cmake_build(clean=False, profiling=False, line_tracing=False):
    if clean and os.path.exists(BUILD_DIR):
        print("[build.py] Removing", BUILD_DIR)
        shutil.rmtree(BUILD_DIR)
    # Configure on every build and pass every option, as CMake keeps cached
    # options: a build dir configured by an older checkout, or by a build with
    # other --enable-* flags, would otherwise build a different module.
    # Reconfiguring with unchanged options doesn't rebuild anything.
    # CMakeLists.txt ignores SKBUILD_SABI_VERSION when profiling or line
    # tracing is enabled, as Cython doesn't support these with the Limited API.
    cmake_args = ["cmake", "-S", ".", "-B", BUILD_DIR,
                  "-DPython_EXECUTABLE=" + sys.executable,
                  "-DSKBUILD_SABI_VERSION=" + abi3_version.sabi_version(),
                  "-DENABLE_PROFILING=" + ("ON" if profiling else "OFF"),
                  "-DENABLE_LINE_TRACING=" + ("ON" if line_tracing else "OFF")]
    if WINDOWS:
        cmake_args += ["-A", "x64"]
    else:
        cmake_args += ["-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release"]
    run(cmake_args)

    build_args = ["cmake", "--build", BUILD_DIR, "--parallel"]
    if WINDOWS:
        build_args += ["--config", "Release"]
    run(build_args)


def remove_stale_modules(module):
    """Remove extension modules of earlier builds from build/package/cefpython3/.
    Python imports cefpython.cpython-3XX-*.so (from a profiling build) instead
    of cefpython.abi3.so when both exist, so a leftover module would be loaded
    instead of the one just built."""
    if not os.path.isdir(PKG_DIR):
        return
    for filename in sorted(os.listdir(PKG_DIR)):
        if (filename != module and filename.startswith("cefpython")
                and filename.endswith((".so", ".pyd"))):
            print("[build.py] Removing stale module:", filename)
            os.remove(os.path.join(PKG_DIR, filename))


def install_into_package(module):
    """Install into build/package/cefpython3/ using the install() rules in
    CMakeLists.txt. The CEF runtime is installed only once per CEF version."""
    remove_stale_modules(module)
    install_args = ["cmake", "--install", BUILD_DIR, "--prefix", PACKAGE_ROOT]
    if WINDOWS:
        install_args += ["--config", "Release"]
    run(install_args + ["--component", "cefpython"])

    cef_ver = cef_version.read()["CEF_VERSION"]
    if WINDOWS:
        sentinel = os.path.join(PKG_DIR, "libcef.dll")
    elif MAC:
        sentinel = os.path.join(PKG_DIR, "Chromium Embedded Framework.framework")
    else:
        sentinel = os.path.join(PKG_DIR, "libcef.so")
    installed_ver = None
    if os.path.exists(CEF_RUNTIME_STAMP):
        with open(CEF_RUNTIME_STAMP) as f:
            installed_ver = f.read().strip()
    if os.path.exists(sentinel) and installed_ver == cef_ver:
        return
    run(install_args + ["--component", "cef_runtime"])
    with open(CEF_RUNTIME_STAMP, "w") as f:
        f.write(cef_ver + "\n")


def copy_package_sources():
    for name in os.listdir(PKG_SRC_DIR):
        if name.endswith(".py"):
            shutil.copy2(os.path.join(PKG_SRC_DIR, name), PKG_DIR)


def write_version_file(version):
    path = os.path.join(PKG_DIR, "_version.py")
    content = '__version__ = "{0}"\n'.format(version)
    if os.path.exists(path):
        with open(path) as f:
            if f.read() == content:
                return
    with open(path, "w") as f:
        f.write(content)
    print("[build.py] Wrote version file:", path)


def _codesign_macos(pkg_dir, module):
    # automate.py changes the framework install name, invalidating its upstream
    # signature. Sign staged code inside-out and verify every final bundle.
    framework = os.path.join(
        pkg_dir, "Chromium Embedded Framework.framework")
    if not os.path.isdir(framework):
        print("[build.py] ERROR: CEF framework is missing:", framework)
        sys.exit(1)
    _codesign_if_invalid(framework, deep=True)

    module = os.path.join(pkg_dir, module)
    if not os.path.isfile(module):
        print("[build.py] ERROR: extension module is missing:", module)
        sys.exit(1)
    _codesign_if_invalid(module)

    for name in MAC_HELPER_APP_NAMES:
        app = os.path.join(pkg_dir, name)
        executable = os.path.join(
            app, "Contents", "MacOS", os.path.splitext(name)[0])
        if not os.path.isfile(executable):
            print("[build.py] ERROR: helper executable is missing:", executable)
            sys.exit(1)
        os.chmod(executable, 0o755)
        _codesign_if_invalid(app, deep=True)


def _codesign_if_invalid(target, deep=False):
    deep_flag = ["--deep"] if deep else []
    verify_cmd = ["codesign", "--verify"] + deep_flag + ["--strict", target]
    if subprocess.run(verify_cmd, capture_output=True).returncode == 0:
        return
    print("[build.py] codesign:", os.path.basename(target))
    run(["codesign", "--force"] + deep_flag + ["--sign", "-", target])
    run(verify_cmd[:-1] + ["--verbose=2", target])


def remove_installed_wheel():
    try:
        version = importlib.metadata.version("cefpython3")
    except importlib.metadata.PackageNotFoundError:
        return
    print("[build.py] Uninstalling cefpython3", version)
    run([sys.executable, "-m", "pip", "uninstall", "-y", "cefpython3"])


def write_dev_pth():
    # Put build/package/ on sys.path so `import cefpython3` works in any script
    # without setting PYTHONPATH.
    pth = _dev_pth_path()
    package_root = os.path.abspath(PACKAGE_ROOT)
    if not os.path.exists(pth) or open(pth).read().strip() != package_root:
        with open(pth, "w") as f:
            f.write(package_root + "\n")
        print("[build.py] Dev install: wrote", pth)


def remove_dev_pth():
    pth = _dev_pth_path()
    if os.path.exists(pth):
        os.remove(pth)
        print("[build.py] Removed dev install", pth)


def verify_dev_import():
    # Locate the package as an example script would, without loading CEF.
    code = ("import importlib.util as u, sys; sys.path[0] = sys.argv[1]; "
            "s = u.find_spec('cefpython3'); print(s.origin if s else '')")
    ret = subprocess.run([sys.executable, "-c", code, os.path.abspath("examples")],
                         capture_output=True, text=True)
    origin = ret.stdout.strip()
    expected = os.path.join(PKG_DIR, "__init__.py")
    try:
        matches = ret.returncode == 0 and origin and os.path.samefile(origin, expected)
    except OSError:
        matches = False
    if not matches:
        print("[build.py] ERROR: import cefpython3 resolves to",
              origin or ret.stderr.strip() or "nothing", "instead of",
              os.path.abspath(expected))
        print("[build.py] Remove the conflicting copy or adjust PYTHONPATH"
              " and run build.py again")
        sys.exit(1)

    # Read package version.
    version_file = os.path.join(os.path.dirname(origin), "_version.py")
    with open(version_file) as f:
        version = re.search(r'^__version__\s*=\s*"([^"]+)"$', f.read(), re.MULTILINE).group(1)

    print("[build.py] import cefpython3 ->", origin)
    print("[build.py] Version", version)


def _dev_pth_path():
    return os.path.join(sysconfig.get_paths()["purelib"], "cefpython3-dev.pth")


def wheel_build():
    # Package the already staged (and, on macOS, signed) tree. Calling
    # ``pip wheel .`` here would rebuild in an isolated CMake tree and bypass
    # _codesign_macos(), producing helpers and a modified CEF framework with
    # invalid or missing signatures.
    run([sys.executable, "tools/build_distrib.py",
         "--out-dir", os.path.join("build", "dist")])


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--clean", action="store_true",
        help="delete the CMake build directory before building (full rebuild)")
    parser.add_argument(
        "--unittests", action="store_true",
        help="run the unit tests after building")
    parser.add_argument(
        "--wheel", action="store_true",
        help="also build a wheel in build/dist/ (it is not installed)")
    parser.add_argument(
        "--version",
        help="release version, e.g. 147.0, 147.1 or 147.0.1"
             " (default: a development version derived from git)")
    parser.add_argument(
        "--enable-profiling", action="store_true",
        help="Cython: enable cProfile instrumentation (profile=True)")
    parser.add_argument(
        "--enable-line-tracing", action="store_true",
        help="Cython: enable line-level tracing/coverage (linetrace=True)")
    args = parser.parse_args()

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    os.chdir(repo_root)

    try:
        version = cef_version.package_version(args.version)
    except ValueError as exc:
        parser.error(str(exc))

    abi3 = not (args.enable_profiling or args.enable_line_tracing)
    if args.wheel and not abi3:
        parser.error("--wheel cannot be combined with --enable-profiling"
                     " or --enable-line-tracing (Limited API required)")

    module = extension_module_name(abi3)

    cmake_build(clean=args.clean, profiling=args.enable_profiling,
                line_tracing=args.enable_line_tracing)
    install_into_package(module)
    copy_package_sources()
    write_version_file(version)
    if MAC:
        _codesign_macos(PKG_DIR, module)

    if args.wheel:
        remove_dev_pth()
        wheel_build()
    else:
        remove_installed_wheel()
        write_dev_pth()
        verify_dev_import()

    if args.unittests:
        env = os.environ.copy()
        env["PYTHONPATH"] = os.path.abspath(PACKAGE_ROOT)
        run([sys.executable, "unittests/_test_runner.py"], env=env)


if __name__ == "__main__":
    main()
