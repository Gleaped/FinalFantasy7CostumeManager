"""
tex.py -- cooked Texture2D platform data (UE 4.26), for both a Remake legacy
.uexp and a Rebirth zen package: locate it, list its mips, rewrite it.

The platform data is found by its pixel-format FString ("PF_..."), which sits
right after SizeX, SizeY, PackedData and the string length:

    FName PixelFormat (8)  int64 SkipOffset  SizeX SizeY Packed  FString PF
    int32 FirstMip  int32 NumMips  { int32 bCooked  BulkData  SizeX SizeY SizeZ } * NumMips
    ... (virtual flag etc.), then the next FName PixelFormat (None)

BulkData: u32 flags, i32 count, i32 sizeOnDisk, i64 offset, [inline payload].
"""
import re, struct

INLINE = 0x40          # BULKDATA_ForceInlinePayload
SEPARATE = 0x100       # BULKDATA_PayloadInSeperateFile (.ubulk)

def parse(d):
    # the FString form (length-prefixed, NUL-terminated); a zen name map also holds "PF_..."
    m = next((m for m in re.finditer(rb"PF_[A-Za-z0-9_]+\x00", d)
              if m.start() >= 4 and struct.unpack_from("<i", d, m.start() - 4)[0] == m.end() - m.start()), None)
    if not m: raise ValueError("no pixel format")
    pfo = m.start()
    base = pfo - 4 - 12
    sx, sy, packed = struct.unpack_from("<iii", d, base)
    t = dict(start=base - 16, skip_at=base - 8, skip=struct.unpack_from("<q", d, base - 8)[0],
             width=sx, height=sy, packed=packed, format=d[pfo:m.end() - 1].decode())
    o = m.end()
    t["firstMip"], n = struct.unpack_from("<ii", d, o); o += 8
    mips = []
    for _ in range(n):
        cooked = struct.unpack_from("<i", d, o)[0]; o += 4
        flags, count, size, off = struct.unpack_from("<Iiiq", d, o); o += 20
        mp = dict(cooked=cooked, flags=flags, count=count, size=size, offset=off)
        if flags & INLINE or not (flags & SEPARATE) and size and not (flags & 1):
            mp["inline"] = o; o += size
        mp["w"], mp["h"], mp["z"] = struct.unpack_from("<iii", d, o); o += 12
        mips.append(mp)
    t["mips"] = mips
    t["mipsEnd"] = o
    return t

def mip_bytes(d, t, k, ubulk=None):
    mp = t["mips"][k]
    if "inline" in mp: return d[mp["inline"]:mp["inline"] + mp["size"]]
    if ubulk is None: raise ValueError(f"mip {k} lives in the .ubulk")
    return ubulk[mp["offset"]:mp["offset"] + mp["size"]]

def describe(t):
    s = f"{t['format']:<8} {t['width']}x{t['height']} mips {len(t['mips'])}"
    inl = sum(1 for m in t["mips"] if "inline" in m)
    return s + f" ({len(t['mips']) - inl} in ubulk, {inl} inline) flags {sorted({hex(m['flags']) for m in t['mips']})}"

# ------------------------------------------------------------ FF7 Remake (FF7R)
BPP = {"PF_DXT1": 4, "PF_BC4": 4, "PF_BC5": 8, "PF_G8": 8, "PF_B8G8R8A8": 32, "PF_DXT5": 8, "PF_BC7": 8}
BLOCK = {"PF_DXT1": True, "PF_BC4": True, "PF_BC5": True, "PF_DXT5": True, "PF_BC7": True}

def mip_size(fmt, w, h):
    if BLOCK.get(fmt):
        return max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * BPP[fmt] * 2
    return w * h * BPP[fmt] // 8

def parse_remake(d, ubulk=None):
    """
    FF7 Remake texture platform data. Two layouts follow the PF FString:

      single mip :  0  1  {bCooked flags count size i64 offset [data] sx sy sz}
      streamed   :  0  0  numStreamed  0  numMips
                    {bCooked 0x40 count size i64 offset [all tail mips] sx sy sz}  numTail  pad4
                    numMips * {flags count size i64 offset sx sy sz}   (no bCooked)

    Returns {format, mips: [(w, h, bytes)], largest first} -- only the mips that
    have data (streamed ones need the .ubulk).
    """
    m = next((m for m in re.finditer(rb"PF_[A-Za-z0-9_]+\x00", d)
              if m.start() >= 4 and struct.unpack_from("<i", d, m.start() - 4)[0] == m.end() - m.start()))
    fmt = d[m.start():m.end() - 1].decode()
    o = m.end()
    a, b = struct.unpack_from("<ii", d, o)
    if b == 1:            # one inline mip
        o += 8
        cooked, flags, count, size, off = struct.unpack_from("<iIiiq", d, o); o += 24
        data = d[o:o + size]; o += size
        w, h, z = struct.unpack_from("<iii", d, o)
        assert len(data) == mip_size(fmt, w, h), (fmt, w, h, len(data))
        return dict(format=fmt, mips=[(w, h, data)])
    if b > 1:             # small texture: b mips packed into one inline payload
        o += 8
        cooked, flags, count, size, off = struct.unpack_from("<iIiiq", d, o); o += 24
        data = d[o:o + size]; o += size
        w, h, z = struct.unpack_from("<iii", d, o)
        mips, to = [], 0
        for mw, mh in full_chain_dims(w, h)[:b]:
            n = mip_size(fmt, mw, mh); mips.append((mw, mh, data[to:to + n])); to += n
        assert to == len(data), (fmt, w, h, b, len(data), to)
        return dict(format=fmt, mips=mips)
    nstream, _, nmips = struct.unpack_from("<iii", d, o + 8); o += 20
    cooked, flags, count, size, off = struct.unpack_from("<iIiiq", d, o); o += 24
    tail = d[o:o + size]; o += size
    o += 12                                   # dims of the first tail mip
    ntail = struct.unpack_from("<i", d, o)[0]; o += 8
    entries = []
    for _ in range(nmips):
        flags, count, size, off = struct.unpack_from("<Iiiq", d, o); o += 20
        w, h, z = struct.unpack_from("<iii", d, o); o += 12
        entries.append((flags, size, off, w, h))
    mips = []; to = 0
    for flags, size, off, w, h in entries:
        n = mip_size(fmt, w, h)
        if flags & SEPARATE:
            if ubulk is None: raise ValueError("streamed mip needs the .ubulk")
            mips.append((w, h, ubulk[off:off + n]))
        else:
            mips.append((w, h, tail[to:to + n])); to += n
    assert all(len(x[2]) == mip_size(fmt, x[0], x[1]) for x in mips), "mip size mismatch"
    return dict(format=fmt, mips=mips)

def load_remake(uexp_path):
    d = open(uexp_path, "rb").read()
    ub = uexp_path[:-5] + ".ubulk"
    import os
    return parse_remake(d, open(ub, "rb").read() if os.path.exists(ub) else None)

# ------------------------------------------------------- Rebirth (zen) writer
STREAMED = 0x10501     # cooked into the package's bulk chunk (.ubulk)
INLINE_FLAGS = 0x48    # ForceInlinePayload | SingleUse
N_INLINE = 7           # Rebirth keeps the 64x64-and-smaller mips inline

def full_chain_dims(w, h):
    out = [(w, h)]
    while out[-1] != (1, 1):
        a, b = out[-1]; out.append((max(1, a // 2), max(1, b // 2)))
    return out

def rebuild_rebirth(d, mips, export_start):
    """
    Put a new mip chain into a Rebirth texture package `d` (zen bytes).

        mips          [(w, h, bytes)] largest first, down to 1x1, in the
                      package's own pixel format
        export_start  where the texture export's serial data begins in d

    Returns (new package bytes, new bulk chunk bytes, delta in export size).
    The texture's tagged properties (sRGB, compression, LOD group) are kept.
    """
    t = parse(d)
    fmt = t["format"]
    for w, h, b in mips:
        assert len(b) == mip_size(fmt, w, h), f"{fmt} {w}x{h}: {len(b)} bytes"
    # inline mips record an offset that is their position plus a constant
    # (the cooked file's header size); keep that constant
    inl = [m for m in t["mips"] if "inline" in m]
    const = inl[0]["offset"] - (inl[0]["inline"] - export_start) if inl else 0
    head_end = t["skip_at"] + 8 + 12 + 4 + len(fmt) + 1     # through the PF FString
    out = bytearray(d[:head_end])
    struct.pack_into("<ii", out, t["skip_at"] + 8, mips[0][0], mips[0][1])
    out += struct.pack("<ii", 0, len(mips))
    bulk = bytearray()
    n_inline = min(N_INLINE, len(mips))
    for k, (w, h, b) in enumerate(mips):
        out += struct.pack("<i", 1)
        if k >= len(mips) - n_inline:
            pos = len(out) + 20
            out += struct.pack("<Iiiq", INLINE_FLAGS, len(b), len(b), pos - export_start + const) + b
        else:
            out += struct.pack("<Iiiq", STREAMED, len(b), len(b), len(bulk)); bulk += b
        out += struct.pack("<iii", w, h, 1)
    out += d[t["mipsEnd"]:]
    delta = len(out) - len(d)
    skip = struct.unpack_from("<q", d, t["skip_at"])[0]
    struct.pack_into("<q", out, t["skip_at"], skip + delta)
    return bytes(out), bytes(bulk), delta


# ------------------------------------------------------- Remake (legacy) writer
def rebuild_remake(uasset, uexp, mips, n_stream=None):
    """New mip chain into a streamed FF7 Remake Texture2D: -> (uasset, uexp, ubulk).

    mips: [(w, h, bytes)] largest first, down to 1x1, in the texture's own pixel format
    (the format FName lives in the name table, so it can't change here). Layout written,
    as measured on vanilla PC00xx textures (rebuilding one from its own mips is byte-identical):

      ... FName PF | i32 skip (abs end of platform data) | SizeX SizeY Packed | FString PF
      0 0 nStream 0 nMips
      tail: 1 0x40 n n i64 abs | data (every non-streamed mip) | w h 1 of the first tail mip | nTail
      nMips * {1, flags, count, size, i64 offset, w, h}     streamed: 0x10501, offset in .ubulk;
                                                           tail: 0x20 0 0, offset = abs end of this field
      FName None | magic
    Dimensions are clamped to 4 (a BCn block), as the game's own textures list them.
    """
    import legacypkg
    p = legacypkg.Pkg(uasset); H = p.header_size
    d = uexp
    m = next(m for m in re.finditer(rb"PF_[A-Za-z0-9_]+\x00", d)
             if m.start() >= 4 and struct.unpack_from("<i", d, m.start() - 4)[0] == m.end() - m.start())
    fmt = d[m.start():m.end() - 1].decode()
    base = m.start() - 4 - 12                       # SizeX SizeY Packed
    skip_at = base - 4
    a, b, ns0, c, nm0 = struct.unpack_from("<5i", d, m.end())
    assert b == 0 and ns0 >= 1, "only streamed Remake textures can be rebuilt"
    for w, h, data in mips:
        assert len(data) == mip_size(fmt, max(w, 4) if BLOCK.get(fmt) else w, max(h, 4) if BLOCK.get(fmt) else h) or \
            len(data) == mip_size(fmt, w, h), (fmt, w, h, len(data))
    if n_stream is None:                            # the game's rule: the top two mips of 128 px or more
        n_stream = min(2, sum(1 for w, h, _ in mips if max(w, h) >= 128))
    n_stream = max(0, min(n_stream, len(mips) - 1))
    clamp = (lambda v: max(4, v)) if BLOCK.get(fmt) else (lambda v: v)
    out = bytearray(d[:m.end()])
    W, Hh = mips[0][0], mips[0][1]
    struct.pack_into("<ii", out, base, W, Hh)
    out += struct.pack("<5i", a, 0, n_stream, c, len(mips))
    tail = b"".join(x[2] for x in mips[n_stream:])
    rec = len(out) + 24
    out += struct.pack("<iIiiq", 1, 0x40, len(tail), len(tail), H + rec) + tail
    tw, th = mips[n_stream][:2]
    out += struct.pack("<iiii", clamp(tw), clamp(th), 1, len(mips) - n_stream)
    ubulk = bytearray()
    for k, (w, h, data) in enumerate(mips):
        if k < n_stream:
            out += struct.pack("<iIiiq", 1, 0x10501, len(data), len(data), len(ubulk)); ubulk += data
        else:
            out += struct.pack("<iIii", 1, 0x20, 0, 0); out += struct.pack("<q", H + len(out) + 8)
        out += struct.pack("<ii", clamp(w), clamp(h))
    struct.pack_into("<i", out, skip_at, H + len(out))
    out += d[-12:]                                  # FName None + package magic
    p.set_export_size(p.main_export(), len(out) - 4)
    return bytes(p.data), bytes(out), bytes(ubulk)
