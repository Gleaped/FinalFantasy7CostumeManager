"""FF7 Remake (UE4.18, cooked) skeletal mesh .uexp reader/writer.

Layout (decoded from vanilla PC0000..PC0005 meshes):
  ... header | strip 0100 | bounds 28 | materials (u32 n, 36 B each) | bone info (n, 12 B) | pose (n, 40 B)
  | name map (n, 12 B) | u32 LOD count | LODs | trailing data (kept as is)
LOD:
  strip(2) | u32 nsec | sections | index container (u8 size, u32 es, u32 n, data)
  | active bones (u32 n, u16) | u32 unk | u32 numVerts | required bones (u32 n, u16)
  | 12 B opaque | vertex buffer: strip(2) u32 numUV u32 fullUV f32x3 ext f32x3 origin u32 es u32 n data(32 B:
    packed tangentX, packed tangentZ, f32x3 pos, half2 x numUV)
  | skin weights: strip(2) u32 extraInf u32 nv u32 es u32 n data (bones u8 x K, weights u8 x K)
  | adjacency index container | [cloth buffer: strip(2) u32 es(16) u32 n data] | [per-vertex u32 buffer: strip(2) u32 4 u32 nv]
Section:
  strip(2) u16 mat u32 baseIndex u32 tris 16 B pre u32 baseVertex u32 nbm u16[nbm] u32 nv u32 maxInf 34 B tail
  u32 hasCloth (then u32 n + n*16 B cloth mapping) else u32 0
"""
import struct
import numpy as np

import modmesh


class Sec:
    pass


class Lod:
    pass


def _u32(d, o): return struct.unpack_from("<I", d, o)[0]


def parse(d):
    m = {"d": d}
    b = modmesh.find_bounds(d)
    r = modmesh.R(d, b); r.raw(2); r.raw(28)
    m["mat_at"] = r.o
    nm = r.u32(); r.o += nm * 36; m["nmat"] = nm
    sk = []
    for size in (12, 40, 12):
        n = r.u32(); sk.append(n); r.o += n * size
    m["nbones"] = sk[0]
    nl = r.u32(); m["lod_count_at"] = r.o - 4
    m["lods"] = []
    for _ in range(nl):
        L = Lod(); L.start = r.o
        assert r.raw(2) == b"\x01\x00", f"LOD strip at {r.o}"
        ns = r.u32(); L.secs = []
        for i in range(ns):
            s = Sec(); s.start = r.o
            s.strip = r.raw(2); s.mat = r.u16(); s.base = r.u32(); s.tris = r.u32(); s.pre = r.raw(16)
            s.bv = r.u32(); nbm = r.u32(); s.bonemap = list(struct.unpack_from(f"<{nbm}H", d, r.o)); r.o += 2 * nbm
            s.nv = r.u32(); s.maxinf = r.u32(); s.tail = r.raw(34); s.cloth = r.u32()
            if s.cloth:
                n = r.u32(); s.cloth_map = r.raw(n * 16); s.cloth_n = n
            else:
                assert r.u32() == 0
            s.end = r.o
            L.secs.append(s)
        L.idx_size = d[r.o]; r.o += 1; es = r.u32(); n = r.u32(); L.idx_at = r.o
        L.idx = np.frombuffer(d, np.uint32 if es == 4 else np.uint16, n, r.o); r.o += es * n
        n = r.u32(); L.active = list(struct.unpack_from(f"<{n}H", d, r.o)); r.o += 2 * n
        L.unk = r.u32(); L.nverts = r.u32()
        n = r.u32(); L.required = list(struct.unpack_from(f"<{n}H", d, r.o)); r.o += 2 * n
        L.opaque = r.raw(12)
        assert r.raw(2) == b"\x01\x00"
        L.nuv = r.u32(); L.fulluv = r.u32(); L.ext = r.raw(12); L.origin = r.raw(12)
        es = r.u32(); n = r.u32(); assert n == L.nverts
        L.vstride = es
        L.vbuf = np.frombuffer(d, np.uint8, es * n, r.o).reshape(n, es); r.o += es * n
        assert r.raw(2) == b"\x01\x00"
        L.extra = r.u32(); assert r.u32() == n
        es = r.u32(); n2 = r.u32(); assert n2 == n
        L.wstride = es
        L.wbuf = np.frombuffer(d, np.uint8, es * n, r.o).reshape(n, es); r.o += es * n
        L.adj_size = d[r.o]; r.o += 1; es = r.u32(); n = r.u32()
        L.adj = np.frombuffer(d, np.uint32 if es == 4 else np.uint16, n, r.o); r.o += es * n
        L.clothbuf = None
        if d[r.o:r.o + 6] == b"\x01\x00\x10\x00\x00\x00":
            r.o += 2; es = r.u32(); n = r.u32(); L.clothbuf = d[r.o:r.o + es * n]; r.o += es * n
        L.perv = None
        if d[r.o:r.o + 6] == b"\x01\x00\x04\x00\x00\x00" and _u32(d, r.o + 6) == L.nverts:
            r.o += 10; L.perv = np.frombuffer(d, np.uint32, L.nverts, r.o); r.o += 4 * L.nverts
        L.end = r.o
        m["lods"].append(L)
    m["tail_at"] = r.o
    return m


def write(m):
    """Serialise the parsed (and possibly edited) mesh back to .uexp bytes."""
    d = m["d"]
    out = bytearray(d[:m["lod_count_at"]])
    P = lambda f, *v: out.extend(struct.pack(f, *v))
    P("<I", len(m["lods"]))
    for L in m["lods"]:
        out += b"\x01\x00"; P("<I", len(L.secs))
        for s in L.secs:
            out += s.strip; P("<HII", s.mat, s.base, s.tris); out += s.pre
            P("<II", s.bv, len(s.bonemap)); out += struct.pack(f"<{len(s.bonemap)}H", *s.bonemap)
            P("<II", s.nv, s.maxinf); out += s.tail; P("<I", s.cloth)
            if s.cloth: P("<I", s.cloth_n); out += s.cloth_map
            else: P("<I", 0)
        idx = np.ascontiguousarray(L.idx); P("<BII", L.idx_size, idx.itemsize, len(idx)); out += idx.tobytes()
        P("<I", len(L.active)); out += struct.pack(f"<{len(L.active)}H", *L.active)
        P("<II", L.unk, L.nverts)
        P("<I", len(L.required)); out += struct.pack(f"<{len(L.required)}H", *L.required)
        out += L.opaque
        out += b"\x01\x00"; P("<II", L.nuv, L.fulluv); out += L.ext + L.origin
        P("<II", L.vstride, L.nverts); out += np.ascontiguousarray(L.vbuf).tobytes()
        out += b"\x01\x00"; P("<III", L.extra, L.nverts, L.wstride); P("<I", L.nverts); out += np.ascontiguousarray(L.wbuf).tobytes()
        adj = np.ascontiguousarray(L.adj); P("<BII", L.adj_size, adj.itemsize, len(adj)); out += adj.tobytes()
        if L.clothbuf is not None:
            out += b"\x01\x00"; P("<II", 16, len(L.clothbuf) // 16); out += L.clothbuf
        if L.perv is not None:
            out += b"\x01\x00"; P("<II", 4, L.nverts); out += np.ascontiguousarray(L.perv, np.uint32).tobytes()
    out += d[m["tail_at"]:]
    return bytes(out)


def bone_names(m, names):
    """Bone names in skeleton order. `names` = the .uasset's name table (list of str)."""
    d = m["d"]; o = m["mat_at"]; o += 4 + m["nmat"] * 36
    n = _u32(d, o); o += 4
    out = []
    for i in range(n):
        ni = _u32(d, o + 12 * i)
        out.append(names[ni])
    return out


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        d = open(p, "rb").read()
        m = parse(d)
        same = write(m) == d
        print(p.rsplit("\\", 1)[-1], "lods", len(m["lods"]), "verts", [L.nverts for L in m["lods"]],
              "cloth", [L.clothbuf is not None for L in m["lods"]], "roundtrip", "OK" if same else "DIFF")
