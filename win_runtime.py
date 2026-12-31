"""Use a private VC runtime before loading native AI modules on older Windows."""
import os
from pathlib import Path

if os.name == "nt":
    import ctypes
    folder = Path(__file__).resolve().parent / "runtime-local"
    if (folder / "msvcp140.dll").is_file():
        _search = os.add_dll_directory(str(folder))
        _runtime = ctypes.WinDLL(str(folder / "msvcp140.dll"))
