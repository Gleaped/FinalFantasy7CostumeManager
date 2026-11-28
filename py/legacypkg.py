"""Legacy (UE4.18, cooked, split .uasset/.uexp) package header reader/patcher, as used by FF7 Remake.

    p = Pkg(open("X.uasset","rb").read())
    p.names, p.imports, p.exports       # exports: dicts with class/name/serial_size/serial_offset (+ field offsets)
    p.set_export_size(i, new_size)      # fixes that export's SerialSize, later SerialOffsets and BulkDataStartOffset
    p.data                              # patched header bytes
"""
import struct

TAG = 0x9E2A83C1


def _fstr(d, o):
    n = struct.unpack_from("<i", d, o)[0]; o += 4
    if n == 0: return "", o
    if n > 0: return d[o:o + n - 1].decode("latin-1"), o + n
    n = -n; return d[o:o + 2 * n - 2].decode("utf-16-le"), o + 2 * n


class Pkg:
    def __init__(self, data):
        d = self.data = bytearray(data)
        assert struct.unpack_from("<I", d, 0)[0] == TAG, "not a UE4 package"
        legacy = struct.unpack_from("<i", d, 4)[0]; o = 8
        if legacy != -4: o += 4
        self.ver, self.lic = struct.unpack_from("<ii", d, o); o += 8
        self.ver = self.ver or 518                      # unversioned cooked package: UE4.18
        ncv = struct.unpack_from("<i", d, o)[0]; o += 4 + ncv * 20
        self.header_size_at = o; self.header_size = struct.unpack_from("<i", d, o)[0]; o += 4
        _, o = _fstr(d, o)
        self.flags = struct.unpack_from("<I", d, o)[0]; o += 4
        nn, no = struct.unpack_from("<ii", d, o); o += 8
        if self.ver >= 459: o += 8                      # gatherable text data
        ne, eo, ni, io_, dep = struct.unpack_from("<iiiii", d, o); o += 20
        self.summary_tail = o
        self.names = []
        p = no
        for _ in range(nn):
            s, p = _fstr(d, p)
            if self.ver >= 504: p += 4
            self.names.append(s)
        self.imports = []
        for i in range(ni):
            q = io_ + 28 * i
            cp, cpn, cl, cln, outer, on, onn = struct.unpack_from("<iiiiiii", d, q)
            self.imports.append({"class_package": self.names[cp], "class": self.names[cl], "outer": outer, "name": self.names[on]})
        self.exports = []
        es = (dep - eo) // ne if ne and dep > eo else 104
        self.export_stride = es
        for i in range(ne):
            q = eo + es * i
            cls, sup, tmpl, outer, nm, nnum, fl = struct.unpack_from("<iiiiiiI", d, q)
            size, off = struct.unpack_from("<qq", d, q + 28)
            self.exports.append({"class_index": cls, "outer": outer, "name": self.names[nm], "flags": fl,
                                 "serial_size": size, "serial_offset": off, "at": q})
        for e in self.exports:
            c = e["class_index"]
            e["class"] = self.imports[-c - 1]["name"] if c < 0 else (self.exports[c - 1]["name"] if c > 0 else "Class")
        # BulkDataStartOffset (i64) sits later in the summary; it equals header + all export data
        end = self.header_size + sum(e["serial_size"] for e in self.exports)
        self.bulk_at = None
        for q in range(self.summary_tail, min(self.summary_tail + 200, len(d) - 8)):
            if struct.unpack_from("<q", d, q)[0] == end: self.bulk_at = q; break

    def main_export(self, cls=None):
        c = [i for i, e in enumerate(self.exports) if cls is None or e["class"] == cls]
        return max(c, key=lambda i: self.exports[i]["serial_size"])

    def set_export_size(self, i, new):
        d = self.data; e = self.exports[i]; delta = new - e["serial_size"]
        if not delta: return
        e["serial_size"] = new; struct.pack_into("<q", d, e["at"] + 28, new)
        for f in self.exports:
            if f["serial_offset"] > e["serial_offset"]:
                f["serial_offset"] += delta; struct.pack_into("<q", d, f["at"] + 36, f["serial_offset"])
        if self.bulk_at is not None:
            struct.pack_into("<q", d, self.bulk_at, struct.unpack_from("<q", d, self.bulk_at)[0] + delta)

    def export_range(self, i):
        """(start, end) of export i inside the .uexp."""
        e = self.exports[i]; a = e["serial_offset"] - self.header_size
        return a, a + e["serial_size"]


if __name__ == "__main__":
    import sys
    p = Pkg(open(sys.argv[1], "rb").read())
    print("ver", p.ver, "header", p.header_size, "names", len(p.names), "imports", len(p.imports), "bulk_at", p.bulk_at, "stride", p.export_stride)
    for i, e in enumerate(p.exports): print(i, e["class"], e["name"], e["serial_size"], e["serial_offset"], p.export_range(i))
