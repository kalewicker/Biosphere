"""The native reader returns a detached copy with no live simulator references."""

import ctypes
import json
import os
import sys
from functools import cache
from pathlib import Path


@cache
def _reader():
    extension = "dylib" if sys.platform == "darwin" else "so"
    name = (
        "biosphere_analysis.dll"
        if sys.platform == "win32"
        else "libbiosphere_analysis." + extension
    )
    lib = ctypes.CDLL(str(Path(__file__).resolve().with_name(name)))
    read = lib.biosphere_read_segment_v1
    read.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_void_p)]
    read.restype = ctypes.c_int
    release = lib.biosphere_analysis_free_v1
    release.argtypes = [ctypes.c_void_p]
    release.restype = None
    return read, release


def read_segment(root, descriptor):
    """Load a single observations.v1 descriptor from a trusted campaign inventory."""
    folder = os.fsencode(root)
    if b"\0" in folder:
        raise ValueError("invalid recording path")
    read, release = _reader()
    output = ctypes.c_void_p()
    raw = json.dumps(descriptor, allow_nan=False).encode()
    status = read(folder, raw, ctypes.byref(output))
    if not output.value:
        raise MemoryError("segment reader returned no data")
    try:
        data = ctypes.string_at(output)
        if status:
            raise ValueError(data.decode(errors="replace"))
        return json.loads(data)
    finally:
        release(output)
