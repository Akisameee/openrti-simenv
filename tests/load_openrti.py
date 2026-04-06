import ctypes
import importlib
import os
import sys

OPENRTI_DEV_PATH = "/home/liusi/liusiming201407-openrti/build"


def _prepend_env_path(head: str, tail: str) -> str:
    if not tail:
        return head
    return f"{head}:{tail}"


def load_openrti(path: str = OPENRTI_DEV_PATH):
    py_version = f"python{sys.version_info.major}.{sys.version_info.minor}"
    build_bin_path = os.path.join(path, "bin")
    build_lib_path = os.path.join(path, "lib")
    build_site_packages = os.path.join(build_lib_path, py_version, "site-packages")

    # 有些调试环境还会判断 real_prefix，这里补一个兼容别名。
    if not hasattr(sys, "real_prefix"):
        sys.real_prefix = sys.base_prefix

    os.environ.pop("LD_PRELOAD", None)
    os.environ["PATH"] = _prepend_env_path(build_bin_path, os.environ.get("PATH", ""))
    os.environ["PYTHONPATH"] = build_site_packages
    os.environ["LD_LIBRARY_PATH"] = build_lib_path

    if build_site_packages not in sys.path:
        sys.path.insert(0, build_site_packages)

    for lib_name in ("libfedtime1516e.so", "libOpenRTI.so", "librti1516e.so"):
        lib_path = os.path.join(build_lib_path, lib_name)
        if os.path.exists(lib_path):
            ctypes.CDLL(lib_path, mode=ctypes.RTLD_GLOBAL)

    rti1516e = importlib.import_module("rti1516e")
    print("导入成功！模块位置：", rti1516e.__file__)
    return rti1516e
