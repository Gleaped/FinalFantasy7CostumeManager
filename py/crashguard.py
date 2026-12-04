"""Costume-change crash fix for FF7 Rebirth, applied in the game's memory (no game file changes).

The crash: after a costume change (usually as the DressCode menu closes), the game's physics
wind update calls a small function that sets a flag on an object it holds through a weak
pointer. When that object is already gone, the pointer gives back null and the function
writes the flag anyway: an access violation writing address 0x488.

The fix: the seven branches in that function that handle "the object is gone" jump to the
write. They are pointed at the function's return instead, one byte each. Nothing else
changes. The bytes are checked first, so after a game update that moves the function, the
guard leaves everything alone and logs why.

It also applies the weapon-swap / asset-load crash fix in loadguard.py (a null export read at
+794ec4 while a package finishes loading), from the same process.

How it runs: a tiny UE4SS Lua mod (Mods/CrashGuard) starts `WardrobeVII.exe crashguard` once
when the game starts. That one short-lived process applies both fixes and exits; nothing else is
started. Setup rewrites a main.lua that differs from this (for example a hand-added second launch).
"""
import ctypes, os, sys, time, shutil, re
import loadguard

EXE = "ff7rebirth_.exe"
FUNC = 0x8af618
EXPECT = bytes.fromhex(
    "40 53 b8 20 00 00 00 e8 5c c5 8b 01 48 2b e0 48 8b d9 e8 cd 12 00 00 88"
    "43 3a 45 33 c0 44 8b 4b 2c 44 8a d0 45 85 c9 74 50 8b 43 28 85 c0 78 49"
    "3b 05 fe f4 e6 07 7d 41 99 b9 00 00 01 00 f7 f9 48 63 c8 48 63 c2 48 8d"
    "14 40 48 8b 05 cf f4 e6 07 48 8b 0c c8 48 8d 04 d1 48 85 c0 74 1b 44 39"
    "48 10 75 15 f7 40 08 00 00 00 10 75 0c f7 40 08 00 00 00 20 75 03 4c 8b"
    "00 45 88 90 88 04 00 00 48 83 c4 20 5b c3")
# displacement byte offset -> new displacement: target moves from +0x79 (the write)
# to +0x80 (add rsp,20 / pop rbx / ret)
PATCH = {0x28: 0x57, 0x2f: 0x50, 0x37: 0x48, 0x5d: 0x22, 0x63: 0x1c, 0x6c: 0x13, 0x75: 0x0a}
EPILOGUE = 0x80
MOD = "CrashGuard"


def patched():
    out = bytearray(EXPECT)
    for o, v in PATCH.items(): out[o] = v
    return bytes(out)


def _check_table():
    b = patched()
    assert all(o + 1 + b[o] == EPILOGUE and EXPECT[o + 1 + EXPECT[o]:][:7] == bytes.fromhex("45889088040000")
               for o in PATCH), "patch table is inconsistent"


def exe_matches(game):
    """True / False (game updated) / None (exe not found) for the game's exe on disk."""
    import struct
    p = os.path.join(game, "End", "Binaries", "Win64", EXE)
    try: f = open(p, "rb")
    except OSError: return None
    with f:
        h = f.read(0x1000); pe = struct.unpack_from("<I", h, 0x3c)[0]
        n = struct.unpack_from("<H", h, pe + 6)[0]; opt = struct.unpack_from("<H", h, pe + 20)[0]
        for i in range(n):
            o = pe + 24 + opt + 40 * i
            vs, va, rs, ra = struct.unpack_from("<IIII", h, o + 8)
            if va <= FUNC < va + vs:
                f.seek(FUNC - va + ra); return f.read(len(EXPECT)) == EXPECT
    return False


# ------------------------------------------------------------------ the guard process
def _api():
    import ctypes.wintypes as wt
    k32 = ctypes.WinDLL("kernel32", use_last_error=True); ps = ctypes.WinDLL("psapi", use_last_error=True)
    k32.OpenProcess.restype = wt.HANDLE
    k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    k32.WriteProcessMemory.argtypes = k32.ReadProcessMemory.argtypes
    k32.VirtualProtectEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, ctypes.POINTER(wt.DWORD)]
    k32.FlushInstructionCache.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t]
    k32.CloseHandle.argtypes = [wt.HANDLE]
    ps.EnumProcessModulesEx.argtypes = [wt.HANDLE, ctypes.POINTER(ctypes.c_void_p), wt.DWORD, ctypes.POINTER(wt.DWORD), wt.DWORD]
    ps.GetModuleBaseNameW.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.LPWSTR, wt.DWORD]
    return k32, ps, wt


def _find_pid(k32, ps, wt):
    arr = (wt.DWORD * 8192)(); got = wt.DWORD()
    ps.EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(got))
    name = ctypes.create_unicode_buffer(260)
    for pid in arr[:got.value // 4]:
        h = k32.OpenProcess(0x0410, False, pid)
        if not h: continue
        try:
            if ps.GetModuleBaseNameW(h, None, name, 260) and name.value.lower() == EXE: return pid
        finally: k32.CloseHandle(h)
    return None


def _base(h, ps, wt):
    mods = (ctypes.c_void_p * 2048)(); need = wt.DWORD(); name = ctypes.create_unicode_buffer(260)
    if not ps.EnumProcessModulesEx(h, mods, ctypes.sizeof(mods), ctypes.byref(need), 3): return None
    for m in mods[:min(need.value // ctypes.sizeof(ctypes.c_void_p), 2048)]:
        if m and ps.GetModuleBaseNameW(h, m, name, 260) and name.value.lower() == EXE: return m
    return None


def _read(k32, h, a, n):
    b = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
    return b.raw[:got.value] if k32.ReadProcessMemory(h, a, b, n, ctypes.byref(got)) else None


def patch_process(pid, log):
    """Apply the fix to a running game. Returns a short result string."""
    k32, ps, wt = _api()
    h = k32.OpenProcess(0x0438 | 0x0400, False, pid)
    if not h: return f"could not open the game ({ctypes.get_last_error()})"
    try:
        base = None
        for _ in range(100):
            base = _base(h, ps, wt)
            if base: break
            time.sleep(0.1)
        if not base: return "game module not found"
        a = base + FUNC; cur = _read(k32, h, a, len(EXPECT))
        if cur == patched(): return "already applied"
        if cur != EXPECT: return "not applied: the game's code is different (game update?); nothing changed"
        old = wt.DWORD()
        if not k32.VirtualProtectEx(h, a, len(EXPECT), 0x40, ctypes.byref(old)):
            return f"not applied: VirtualProtectEx failed ({ctypes.get_last_error()})"
        try:
            for o, v in PATCH.items():
                k32.WriteProcessMemory(h, a + o, bytes([v]), 1, ctypes.byref(ctypes.c_size_t()))
        finally:
            k32.VirtualProtectEx(h, a, len(EXPECT), old.value, ctypes.byref(wt.DWORD()))
            k32.FlushInstructionCache(h, a, len(EXPECT))
        return "applied" if _read(k32, h, a, len(EXPECT)) == patched() else "FAILED (the write did not stick)"
    finally:
        k32.CloseHandle(h)


def run(logfile=None, wait=180):
    """Wait for the game (up to `wait` seconds), apply the fix, exit."""
    _check_table()
    def log(m):
        if not logfile: print(m); return
        try:
            with open(logfile, "a", encoding="utf-8") as f: f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + m + "\n")
        except OSError: pass
    k32, ps, wt = _api()
    end = time.time() + wait
    while time.time() < end:
        pid = _find_pid(k32, ps, wt)
        if pid:
            log(f"game pid {pid}: costume-change crash fix {patch_process(pid, log)}")
            try:
                r = loadguard.patch_process(pid)
            except Exception as e:
                r = f"error: {e!r}"
            log(f"game pid {pid}: weapon-swap/asset-load crash fix {r}")
            return
        time.sleep(0.5)
    log("the game did not start in time; nothing done")


# ------------------------------------------------------------------ UE4SS launcher mod
def _ue4ss(game):
    return os.path.join(game, "End", "Binaries", "Win64", "ue4ss", "Mods")


def _command():
    """What the Lua mod runs: this exe, or python + the source launcher."""
    if getattr(sys, "frozen", False): return [sys.executable, "crashguard"]
    py = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.isfile(py): py = sys.executable
    return [py, os.path.join(os.path.dirname(os.path.abspath(__file__)), "launcher.py"), "crashguard"]


def _lua(cmd, logfile):
    q = lambda s: '"' + s + '"'
    line = " ".join(q(c) if (" " in c or "\\" in c) else c for c in cmd) + " --log " + q(logfile)
    return ("-- Written by Wardrobe VII (Setup). Starts the costume-change and weapon-swap crash fixes when the game starts.\n"
            "-- They patch game code in memory only; no game file is changed. Turn off in mods.txt.\n"
            f"local cmd = [=[start \"\" /b {line}]=]\n"
            "local ok, err = pcall(os.execute, cmd)\n"
            "print(\"[CrashGuard] \" .. (ok and \"started\" or (\"could not start: \" .. tostring(err))) .. \"\\n\")\n")


def status(game):
    """'ok' / 'missing' / 'stale' (points at another copy of the tool) / 'no-ue4ss' / 'game-updated'."""
    if exe_matches(game) is False: return "game-updated"
    mods = _ue4ss(game)
    if not os.path.isdir(mods): return "no-ue4ss"
    main = os.path.join(mods, MOD, "Scripts", "main.lua")
    try: cur = open(main, encoding="utf-8").read()
    except OSError: return "missing"
    if _lua(_command(), logfile(game)) != cur: return "stale"
    try: txt = open(os.path.join(mods, "mods.txt"), encoding="utf-8-sig").read()
    except OSError: txt = ""
    m = re.search(rf"^\s*{MOD}\s*:\s*(\d)", txt, re.M)
    return "ok" if (m is None or m.group(1) == "1") else "off"


def logfile(game):
    return os.path.join(_ue4ss(game), MOD, "crashguard.log")


def install(game, backups, log=print):
    """Write Mods/CrashGuard (main.lua + enabled.txt) and make sure mods.txt lists it as on."""
    mods = _ue4ss(game)
    if not os.path.isdir(mods): raise RuntimeError(f"UE4SS is not installed ({mods} is missing)")
    d = os.path.join(mods, MOD, "Scripts"); os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "main.lua"), "w", encoding="utf-8").write(_lua(_command(), logfile(game)))
    open(os.path.join(mods, MOD, "enabled.txt"), "w").close()
    mt = os.path.join(mods, "mods.txt")
    try: txt = open(mt, encoding="utf-8-sig").read()
    except OSError: txt = None
    if txt is not None:
        new = re.sub(rf"^(\s*{MOD}\s*:\s*)\d", r"\g<1>1", txt, flags=re.M)
        if not re.search(rf"^\s*{MOD}\s*:", new, re.M):
            # before the built-in Keybinds line when there is one, the way UE4SS lists them
            new = re.sub(r"^(\s*Keybinds\s*:)", f"{MOD} : 1\n\\1", new, count=1, flags=re.M) if re.search(r"^\s*Keybinds\s*:", new, re.M) \
                  else new.rstrip("\n") + f"\n{MOD} : 1\n"
        if new != txt:
            bk = os.path.join(backups, f"ue4ss_mods_txt_before_crashguard_{time.strftime('%Y%m%d_%H%M%S')}")
            os.makedirs(bk, exist_ok=True); shutil.copy2(mt, bk)
            open(mt, "w", encoding="utf-8").write(new)
            log(f"Turned on {MOD} in {mt} (backup in {bk})")
    log(f"Installed the costume-change crash fix to {os.path.join(mods, MOD)}")


def main(argv):
    lf = argv[argv.index("--log") + 1] if "--log" in argv else None
    run(lf)
