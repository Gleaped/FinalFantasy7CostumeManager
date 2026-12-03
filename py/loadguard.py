"""Weapon-swap and asset-load crash fix for FF7 Rebirth, applied in the game's memory.

Part of CrashGuard: crashguard.run applies it right after the costume-change fix.

The crash: a null read at ff7rebirth_+794ec4 on the game thread. When a package finishes
loading, the game walks the package's export table and calls CanBeClusterRoot() on every
export that is not filtered or failed. If an export was never created (its class or outer
could not be resolved, for example a modded asset that references something missing), the
object is null and the virtual call reads address 0. An earlier loop over the same table
checks for null; this one does not.

The fix: the two instructions at +794ec1 (mov rcx,[rsi] / mov rax,[rcx]) become a jump to a
small stub. The stub loads the object; when it is null it returns "not a cluster root" to
+794eca, which is what the game does for a filtered export. Other objects go back to the
original call at +794ec7. The surrounding bytes are checked first; after a game update, or
when another mod already patched the site, nothing is changed.
"""
import ctypes, struct, time

EXE = "ff7rebirth_.exe"
SITE = 0x794ec1                       # mov rcx,[rsi] ; mov rax,[rcx]
CALL = 0x794ec7                       # call [rax+18h]  (CanBeClusterRoot)
AFTER = 0x794eca                      # mov ecx,1 ; test al,al ; jne +794ee1
# +794eb9 .. +794ed3, the whole loop body, checked before anything is written
CTX = 0x794eb9
EXPECT = bytes.fromhex("8a4619 0a4618 7512 488b0e 488b01 ff5018 b901000000 84c0 750e".replace(" ", ""))
ORIG_SITE = bytes.fromhex("488b0e488b01")


def stub(cave, base):
    """Code for the stub at address `cave` (game loaded at `base`)."""
    s = bytearray()
    s += bytes.fromhex("488b0e")          # mov rcx,[rsi]        Export.Object
    s += bytes.fromhex("4885c9")          # test rcx,rcx
    s += bytes.fromhex("7408")            # je null
    s += bytes.fromhex("488b01")          # mov rax,[rcx]        vtable
    s += b"\xe9" + struct.pack("<i", base + CALL - (cave + len(s) + 5))    # jmp game: call [rax+18h]
    assert len(s) == 16
    s += bytes.fromhex("31c0")            # null: xor eax,eax    "not a cluster root"
    s += b"\xe9" + struct.pack("<i", base + AFTER - (cave + len(s) + 5))   # jmp game: mov ecx,1 ...
    return bytes(s)


def site(cave, base):
    return b"\xe9" + struct.pack("<i", cave - (base + SITE + 5)) + b"\x90"


def patched_ctx(cave, base):
    b = bytearray(EXPECT); o = SITE - CTX
    b[o:o + 6] = site(cave, base)
    return bytes(b)


# ------------------------------------------------------------------ process access
def _api():
    import ctypes.wintypes as wt
    k32 = ctypes.WinDLL("kernel32", use_last_error=True); ps = ctypes.WinDLL("psapi", use_last_error=True)
    k32.OpenProcess.restype = wt.HANDLE
    k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    k32.WriteProcessMemory.argtypes = k32.ReadProcessMemory.argtypes
    k32.VirtualProtectEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, ctypes.POINTER(wt.DWORD)]
    k32.VirtualAllocEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, wt.DWORD]
    k32.VirtualAllocEx.restype = ctypes.c_void_p
    k32.VirtualFreeEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD]
    k32.FlushInstructionCache.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t]
    k32.CloseHandle.argtypes = [wt.HANDLE]
    ps.EnumProcessModulesEx.argtypes = [wt.HANDLE, ctypes.POINTER(ctypes.c_void_p), wt.DWORD, ctypes.POINTER(wt.DWORD), wt.DWORD]
    ps.GetModuleBaseNameW.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.LPWSTR, wt.DWORD]
    return k32, ps, wt


def _find_pid(k32, ps, wt, exe):
    arr = (wt.DWORD * 8192)(); got = wt.DWORD()
    ps.EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(got))
    name = ctypes.create_unicode_buffer(260)
    for pid in arr[:got.value // 4]:
        h = k32.OpenProcess(0x0410, False, pid)
        if not h: continue
        try:
            if ps.GetModuleBaseNameW(h, None, name, 260) and name.value.lower() == exe: return pid
        finally: k32.CloseHandle(h)
    return None


def _base(h, ps, wt, exe):
    mods = (ctypes.c_void_p * 2048)(); need = wt.DWORD(); name = ctypes.create_unicode_buffer(260)
    if not ps.EnumProcessModulesEx(h, mods, ctypes.sizeof(mods), ctypes.byref(need), 3): return None
    for m in mods[:min(need.value // ctypes.sizeof(ctypes.c_void_p), 2048)]:
        if m and ps.GetModuleBaseNameW(h, m, name, 260) and name.value.lower() == exe: return m
    return None


def _read(k32, h, a, n):
    b = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
    return b.raw[:got.value] if k32.ReadProcessMemory(h, a, b, n, ctypes.byref(got)) else None


def _write(k32, h, a, data):
    n = ctypes.c_size_t()
    return k32.WriteProcessMemory(h, a, data, len(data), ctypes.byref(n)) and n.value == len(data)


def _alloc_near(k32, h, target):
    """One page of executable memory within +-1.5 GB of `target` (rel32 jumps need +-2 GB)."""
    MEM, RWX = 0x3000, 0x40
    step = 0x10000
    start = target & ~(step - 1)
    for i in range(1, 0x6000):                    # 0x6000 * 64 KB = 1.5 GB each way
        for a in (start - i * step, start + i * step):
            if a <= 0: continue
            p = k32.VirtualAllocEx(h, a, 0x1000, MEM, RWX)
            if p: return p
    return None


def _cave_of(cur, base):
    """If `cur` (bytes at CTX) carries our jump, return the stub address it points at."""
    o = SITE - CTX
    if cur[:o] != EXPECT[:o] or cur[o] != 0xE9 or cur[o + 5] != 0x90 or cur[o + 6:] != EXPECT[o + 6:]: return None
    return base + SITE + 5 + struct.unpack_from("<i", cur, o + 1)[0]


def patch_process(pid, exe=EXE):
    k32, ps, wt = _api()
    h = k32.OpenProcess(0x0438 | 0x0400, False, pid)
    if not h: return f"could not open the game ({ctypes.get_last_error()})"
    try:
        base = None
        for _ in range(100):
            base = _base(h, ps, wt, exe)
            if base: break
            time.sleep(0.1)
        if not base: return "game module not found"
        cur = _read(k32, h, base + CTX, len(EXPECT))
        if cur is None: return "could not read the game's code"
        cave = _cave_of(cur, base)
        if cave is not None:
            return "already applied" if _read(k32, h, cave, 23) == stub(cave, base) else \
                   "not applied: the site already jumps somewhere else (another mod?); nothing changed"
        if cur != EXPECT: return "not applied: the game's code is different (game update?); nothing changed"
        cave = _alloc_near(k32, h, base + SITE)
        if not cave: return "not applied: no memory near the game module"
        code = stub(cave, base)
        if not _write(k32, h, cave, code) or _read(k32, h, cave, len(code)) != code:
            k32.VirtualFreeEx(h, cave, 0, 0x8000); return "not applied: could not write the stub"
        k32.VirtualProtectEx(h, cave, 0x1000, 0x20, ctypes.byref(wt.DWORD()))      # PAGE_EXECUTE_READ
        k32.FlushInstructionCache(h, cave, len(code))
        old = wt.DWORD(); a = base + SITE
        if not k32.VirtualProtectEx(h, a, 6, 0x40, ctypes.byref(old)):
            return f"not applied: VirtualProtectEx failed ({ctypes.get_last_error()})"
        try:
            _write(k32, h, a, site(cave, base))
        finally:
            k32.VirtualProtectEx(h, a, 6, old.value, ctypes.byref(wt.DWORD()))
            k32.FlushInstructionCache(h, a, 6)
        return "applied" if _read(k32, h, base + CTX, len(EXPECT)) == patched_ctx(cave, base) else "FAILED (the write did not stick)"
    finally:
        k32.CloseHandle(h)
