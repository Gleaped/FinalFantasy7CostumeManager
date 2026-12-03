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

    def _summary_offsets(self):
        """[(byte position, size)] of every summary field that holds a header offset (i32, or i64 for
        BulkDataStartOffset), for a cooked UE4.18-era package. Raises if the summary doesn't parse."""
        d = self.data
        legacy = struct.unpack_from("<i", d, 4)[0]; o = 8
        if legacy != -4: o += 4
        o += 8
        ncv = struct.unpack_from("<i", d, o)[0]; o += 4 + ncv * 20
        out = [(o, 4)]; o += 4                                    # TotalHeaderSize
        _, o = _fstr(d, o); o += 4                                # FolderName, PackageFlags
        out.append((o + 4, 4)); o += 8                            # NameCount, NameOffset
        if self.ver >= 459: out.append((o + 4, 4)); o += 8        # GatherableTextData count, offset
        out += [(o + 4, 4), (o + 12, 4), (o + 16, 4)]; o += 20    # Export/Import offsets, DependsOffset
        if self.ver >= 384: out.append((o + 4, 4)); o += 8        # SoftPackageReferences count, offset
        if self.ver >= 510: out.append((o, 4)); o += 4            # SearchableNamesOffset
        out.append((o, 4)); o += 4                                # ThumbnailTableOffset
        o += 16                                                   # Guid
        ng = struct.unpack_from("<i", d, o)[0]; o += 4
        if not 0 <= ng < 1000: raise ValueError("unexpected package summary (generations)")
        self.generations_at = o; self.generation_count = ng; o += 8 * ng
        for _ in range(2):                                        # SavedBy / CompatibleWith engine versions
            o += 10; _, o = _fstr(d, o)
        o += 4                                                    # CompressionFlags
        nc = struct.unpack_from("<i", d, o)[0]; o += 4
        if nc: raise ValueError("compressed packages are not supported")
        o += 4                                                    # PackageSource
        na = struct.unpack_from("<i", d, o)[0]; o += 4
        for _ in range(na): _, o = _fstr(d, o)
        if legacy > -7: o += 4                                    # NumTextureAllocations
        out.append((o, 4)); o += 4                                # AssetRegistryDataOffset
        if self.bulk_at is not None and o != self.bulk_at: raise ValueError("unexpected package summary (bulk offset)")
        out.append((o, 8)); o += 8                                # BulkDataStartOffset
        out.append((o, 4)); o += 4                                # WorldTileInfoDataOffset
        nch = struct.unpack_from("<i", d, o)[0]; o += 4 + 4 * nch
        out.append((o + 4, 4))                                    # PreloadDependency count, offset
        return out

    def add_names(self, new):
        """Append names to the name table (existing indices stay valid) and fix every offset after it.
        Returns the indices of `new` (names already present keep their index)."""
        d = self.data
        nn_at = None
        legacy = struct.unpack_from("<i", d, 4)[0]; o = 8 + (4 if legacy != -4 else 0) + 8
        ncv = struct.unpack_from("<i", d, o)[0]; o += 4 + ncv * 20 + 4
        _, o = _fstr(d, o); o += 4; nn_at = o
        nn, no = struct.unpack_from("<ii", d, nn_at)
        fields = self._summary_offsets()
        end = no
        for _ in range(nn):
            _, end = _fstr(d, end)
            if self.ver >= 504: end += 4
        idx, blob = [], bytearray()
        have = {n: i for i, n in enumerate(self.names)}
        for n in new:
            if n in have: idx.append(have[n]); continue
            b = n.encode("latin-1") + b"\0"
            blob += struct.pack("<i", len(b)) + b + (b"\0\0\0\0" if self.ver >= 504 else b"")
            have[n] = len(self.names); self.names.append(n); idx.append(have[n])
        if not blob: return idx
        delta = len(blob)
        for at, size in fields:
            f = "<i" if size == 4 else "<q"
            v = struct.unpack_from(f, d, at)[0]
            if v >= end or (at == fields[0][0]): struct.pack_into(f, d, at, v + delta)
        struct.pack_into("<i", d, nn_at, len(self.names))
        if self.generation_count:                                 # the newest generation's name count
            struct.pack_into("<i", d, self.generations_at + 8 * (self.generation_count - 1) + 4, len(self.names))
        for e in self.exports:
            e["serial_offset"] += delta; struct.pack_into("<q", d, e["at"] + 28 + 8, e["serial_offset"])
        d[end:end] = blob
        shift = lambda q: q + delta if q >= end else q
        for e in self.exports: e["at"] = shift(e["at"])
        if self.bulk_at is not None: self.bulk_at = shift(self.bulk_at)
        self.header_size += delta
        self.summary_tail = shift(self.summary_tail)
        return idx

    def export_range(self, i):
        """(start, end) of export i inside the .uexp."""
        e = self.exports[i]; a = e["serial_offset"] - self.header_size
        return a, a + e["serial_size"]


if __name__ == "__main__":
    import sys
    p = Pkg(open(sys.argv[1], "rb").read())
    print("ver", p.ver, "header", p.header_size, "names", len(p.names), "imports", len(p.imports), "bulk_at", p.bulk_at, "stride", p.export_stride)
    for i, e in enumerate(p.exports): print(i, e["class"], e["name"], e["serial_size"], e["serial_offset"], p.export_range(i))
