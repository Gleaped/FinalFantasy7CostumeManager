# PyInstaller build of WardrobeVII.exe (no console window):  python -m PyInstaller WardrobeVII.spec
# Put the exe next to HELP.md, physics\ and reader\ (the folder layout of the release zip).
import os

SRC = os.path.join(os.environ.get("WARDROBE_SRC", SPECPATH), "py")
# The Mesh Patcher lives in the game folder and is imported at run time, so the standard
# library modules it uses are listed here.
STDLIB = ["argparse", "base64", "concurrent.futures", "contextlib", "copy", "ctypes", "functools", "gc",
          "glob", "hashlib", "io", "json", "math", "queue", "shutil", "struct", "subprocess", "tempfile",
          "threading", "time", "traceback", "urllib.request", "winreg", "zipfile", "zlib"]

# Data files the code reads from its own folder (bonamik.py reads bnm_schema.json). Every
# non-Python file in py\ is bundled; tests/test_build_spec.py checks this stays true.
DATAS = [(os.path.join(SRC, f), ".") for f in sorted(os.listdir(SRC))
         if os.path.isfile(os.path.join(SRC, f)) and not f.endswith((".py", ".pyc"))]

a = Analysis([os.path.join(SRC, "launcher.py")], pathex=[SRC], hiddenimports=STDLIB + ["crashguard", "loadguard"],
             datas=DATAS, excludes=["matplotlib", "PIL", "pytest"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="WardrobeVII", console=False, upx=False)
