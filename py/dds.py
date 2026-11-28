"""
dds.py -- raw mip data <-> .dds files, and BCn decode/encode through DirectXTex texconv.
"""
import os, struct, subprocess, tempfile
import numpy as np

TEXCONV = os.environ.get("WARDROBE_TEXCONV", "texconv.exe")   # wardrobe.py points this at the tools folder
DXGI = {"PF_DXT1": 71, "PF_BC4": 80, "PF_BC5": 83, "PF_G8": 61, "PF_B8G8R8A8": 87, "PF_DXT5": 77, "PF_BC7": 98}
DXGI_NAME = {"PF_DXT1": "BC1_UNORM", "PF_BC4": "BC4_UNORM", "PF_BC5": "BC5_UNORM", "PF_G8": "R8_UNORM",
             "PF_B8G8R8A8": "B8G8R8A8_UNORM", "PF_DXT5": "BC3_UNORM", "PF_BC7": "BC7_UNORM"}
FMT_OF_DXGI = {v: k for k, v in DXGI.items()}

def write(path, fmt, mips):
    """mips: [(w, h, bytes)] largest first."""
    w, h = mips[0][:2]
    hdr = bytearray(124)
    struct.pack_into("<IIIIIII", hdr, 0, 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000, h, w, 0, 0, len(mips))
    struct.pack_into("<II4s", hdr, 72, 32, 0x4, b"DX10")              # pixel format: FOURCC DX10
    struct.pack_into("<I", hdr, 104, 0x1000 | 0x400000 | 0x8)         # caps: texture, mipmap, complex
    dx10 = struct.pack("<IIIII", DXGI[fmt], 3, 0, 1, 0)
    with open(path, "wb") as f:
        f.write(b"DDS " + hdr + dx10)
        for m in mips: f.write(m[2])

def read(path):
    """-> (fmt, [(w, h, bytes)])"""
    d = open(path, "rb").read()
    h, w, _, _, n = struct.unpack_from("<IIIII", d, 12)
    n = max(n, 1)
    four = d[84:88]
    if four == b"DX10":
        dxgi = struct.unpack_from("<I", d, 128)[0]; o = 148
    else:
        o = 128
        dxgi = {b"DXT1": 71, b"ATI1": 80, b"BC4U": 80, b"ATI2": 83, b"BC5U": 83, b"DXT5": 77}.get(four)
        if dxgi is None:
            bits, rm = struct.unpack_from("<II", d, 88)
            dxgi = 61 if bits == 8 else 87 if rm == 0xFF0000 else 28
    fmt = FMT_OF_DXGI.get(dxgi, "PF_R8G8B8A8" if dxgi == 28 else None)
    import tex
    mips = []
    for k in range(n):
        mw, mh = max(1, w >> k), max(1, h >> k)
        size = mw * mh * 4 if fmt == "PF_R8G8B8A8" else tex.mip_size(fmt, mw, mh)
        mips.append((mw, mh, d[o:o + size])); o += size
    return fmt, mips

def run(*args):
    if "-o" in args: os.makedirs(args[list(args).index("-o") + 1], exist_ok=True)
    r = subprocess.run([TEXCONV, "-nologo", "-y", *args], capture_output=True, text=True)
    if r.returncode: raise RuntimeError("texconv failed: " + (r.stdout + r.stderr)[-800:])

def decode(fmt, w, h, data):
    """One BCn/G8 mip -> RGBA uint8 array (h, w, 4)."""
    with tempfile.TemporaryDirectory() as t:
        src = os.path.join(t, "in.dds"); write(src, fmt, [(w, h, data)])
        run("-f", "R8G8B8A8_UNORM", "-m", "1", "-o", os.path.join(t, "o"), src)
        f2, mips = read(os.path.join(t, "o", "in.dds"))
        return np.frombuffer(mips[0][2], np.uint8).reshape(h, w, 4).copy()

def encode(rgba, fmt, size=None, srgb=False):
    """RGBA array -> full mip chain [(w, h, bytes)] in fmt, optionally resized to size x size."""
    h, w = rgba.shape[:2]
    with tempfile.TemporaryDirectory() as t:
        src = os.path.join(t, "in.dds")
        with open(src, "wb") as f:
            hdr = bytearray(124)
            struct.pack_into("<IIIIIII", hdr, 0, 124, 0x100F, h, w, w * 4, 0, 1)
            struct.pack_into("<II4sIIIII", hdr, 72, 32, 0x41, b"\0\0\0\0", 32, 0xFF, 0xFF00, 0xFF0000, 0xFF000000)
            struct.pack_into("<I", hdr, 104, 0x1000)
            f.write(b"DDS " + hdr + np.ascontiguousarray(rgba, np.uint8).tobytes())
        args = ["-f", DXGI_NAME[fmt], "-m", "0", "-o", os.path.join(t, "o")]
        if size and max(w, h) > size:   # cap the longest side, keep the aspect ratio
            s = size / max(w, h)
            args += ["-w", str(max(1, round(w * s))), "-h", str(max(1, round(h * s)))]
        run(*args, src)
        f2, mips = read(os.path.join(t, "o", "in.dds"))
        return mips
