"""
Compatibility shim for the `imp` module removed in Python 3.12.
s2protocol uses imp.find_module / imp.load_module to dynamically load
per-build protocol files, so we must implement those properly.
"""
import importlib.util
import os
import sys

PKG_DIRECTORY = 5
PY_SOURCE = 1
PY_COMPILED = 2
C_EXTENSION = 3


def find_module(name, path=None):
    """Locate a module file, returning (file, pathname, description) like the original."""
    search_paths = path if path is not None else sys.path
    for directory in search_paths:
        full = os.path.join(directory, name + ".py")
        if os.path.isfile(full):
            f = open(full, "r")
            return f, full, (".py", "r", PY_SOURCE)
    raise ImportError(f"No module named {name!r}")


def load_module(name, file, pathname, description):
    """Load a module from a file descriptor returned by find_module."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, pathname)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    if file is not None:
        file.close()
    return module


def load_source(name, pathname):
    spec = importlib.util.spec_from_file_location(name, pathname)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module
