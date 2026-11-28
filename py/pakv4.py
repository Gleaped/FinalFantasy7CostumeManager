"""pakv4.py -- write an uncompressed, unencrypted UE4 .pak (version 4), the format FF7 Remake mods use.

    write(path, mount, {relative name: bytes})

Layout (matches the community mods in Remake's ~mods folder):
  per file : record header (offset 0, size, size, comp 0, sha1, enc 0, block 0) + data
  index    : FString mount, i32 count, per file FString name + the same header with the real offset
  footer   : u8 encrypted-index 0, magic 0x5A6F12E1, i32 4, u64 index offset, u64 index size, sha1(index)
"""
import hashlib, os, struct

MAGIC = 0x5A6F12E1


def _fstr(s):
    b = s.encode("utf-8") + b"\0"
    return struct.pack("<i", len(b)) + b


def _entry(off, data):
    return struct.pack("<qqqi", off, len(data), len(data), 0) + hashlib.sha1(data).digest() + struct.pack("<BI", 0, 0)


def write(path, mount, files):
    """files: {name relative to mount ('Character/Player/.../X.uasset'): bytes}."""
    if not mount.endswith("/"): mount += "/"
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    index = bytearray(_fstr(mount) + struct.pack("<i", len(files)))
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        for name in sorted(files):
            data = files[name]
            off = f.tell()
            f.write(_entry(0, data)); f.write(data)
            index += _fstr(name.replace("\\", "/")) + _entry(off, data)
        io = f.tell()
        f.write(index)
        f.write(struct.pack("<BIiQQ", 0, MAGIC, 4, io, len(index)) + hashlib.sha1(index).digest())
    os.replace(tmp, path)
    return path


def read_index(path):
    """[(name, offset, size)] of a pak this module wrote (or any uncompressed v4 pak with a plain index)."""
    d = open(path, "rb").read()
    enc, magic, ver, io, n = struct.unpack_from("<BIiQQ", d, len(d) - 45)
    assert magic == MAGIC and not enc, "not a plain v4 pak"
    idx = d[io:io + n]; o = 0
    ln = struct.unpack_from("<i", idx, o)[0]; mount = idx[o + 4:o + 3 + ln].decode(); o += 4 + ln
    cnt = struct.unpack_from("<i", idx, o)[0]; o += 4
    out = []
    for _ in range(cnt):
        ln = struct.unpack_from("<i", idx, o)[0]; nm = idx[o + 4:o + 3 + ln].decode(); o += 4 + ln
        off, sz, usz, comp = struct.unpack_from("<qqqi", idx, o); o += 28 + 20
        if comp: nb = struct.unpack_from("<i", idx, o)[0]; o += 4 + 16 * nb
        o += 5
        out.append((mount + nm, off, sz))
    return out
