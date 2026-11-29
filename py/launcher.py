"""WardrobeVII.exe entry point: opens the window, or runs a command when given arguments."""
import sys


def _console():
    """The windowed exe has no console of its own. For a command, write to wherever its output
    was redirected, or else to the console it was started from."""
    import ctypes, msvcrt, os
    k = ctypes.windll.kernel32
    k.GetStdHandle.restype = ctypes.c_void_p

    def wrap(h, mode):
        try: return os.fdopen(msvcrt.open_osfhandle(h, os.O_TEXT), mode, buffering=1, encoding="utf-8", errors="replace")
        except OSError: return None
    hs = [k.GetStdHandle(n) for n in (-10, -11, -12)]
    if hs[1] not in (None, 0, ctypes.c_void_p(-1).value) and k.GetFileType(ctypes.c_void_p(hs[1])) in (1, 3):
        sys.stdout = wrap(hs[1], "w") or sys.stdout
        sys.stderr = (wrap(hs[2], "w") if hs[2] not in (None, 0) else None) or sys.stdout
    elif k.AttachConsole(-1):
        sys.stdout = sys.stderr = open("CONOUT$", "w", buffering=1, encoding="utf-8", errors="replace")
        sys.stdin = open("CONIN$", encoding="utf-8")
        print()


if sys.argv[1:2] == ["crashguard"]:          # started by the CrashGuard UE4SS mod: no window, no console
    import crashguard
    crashguard.main(sys.argv[2:]); sys.exit(0)

if len(sys.argv) > 1 and getattr(sys, "frozen", False):
    _console()

import wardrobe

if __name__ == "__main__":
    wardrobe.main(sys.argv[1:] or ["gui"])
