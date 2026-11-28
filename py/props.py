"""
props.py -- just enough of UE 4.26 tagged-property serialisation to edit a
DressCode data asset in place: walk the tags, change a string, trim an array.

Every edit is a byte-range replacement; the size field of every tag whose
value encloses the range is moved by the same delta, so nesting stays valid.
"""
import struct

TAG = 24          # FName name, FName type, int32 size, int32 array index


class Props:
    def __init__(self, body, names):
        self.b = bytearray(body)
        self.names = names
        self.tags = []                      # flat list, every level
        self.root = self._walk(0, len(self.b))

    # ------------------------------------------------------------ reading
    def _name(self, o):
        i, n = struct.unpack_from("<II", self.b, o)
        s = self.names[i]
        return s if not n else f"{s}_{n - 1}"

    def _walk(self, o, end):
        out = []
        while o < end:
            name = self._name(o)
            if name == "None":
                return out
            typ = self._name(o + 8)
            size_at = o + 16
            size = struct.unpack_from("<i", self.b, size_at)[0]
            o += TAG
            t = dict(name=name, type=typ, size_at=size_at, sub=None, children=[], elements=[])
            if typ == "StructProperty":
                t["sub"] = self._name(o); o += 8 + 16 + 1
            elif typ in ("ArrayProperty", "SetProperty", "EnumProperty", "ByteProperty"):
                t["sub"] = self._name(o); o += 8 + 1
            elif typ == "MapProperty":
                t["sub"] = (self._name(o), self._name(o + 8)); o += 16 + 1
            elif typ == "BoolProperty":
                o += 2
            else:
                o += 1
            t["start"], t["end"] = o, o + size
            self.tags.append(t); out.append(t)
            if typ == "StructProperty" and t["sub"] not in ("SoftObjectPath", "Guid", "Vector", "LinearColor", "Color"):
                t["children"] = self._walk(o, o + size)
            elif typ == "ArrayProperty" and t["sub"] == "StructProperty":
                n = struct.unpack_from("<i", self.b, o)[0]
                inner_size_at = o + 4 + 16
                q = o + 4 + TAG + 8 + 16 + 1
                inner = dict(name="(inner)", type="StructProperty", size_at=inner_size_at,
                             start=q, end=o + size, children=[], elements=[], sub=None)
                self.tags.append(inner)
                t["count_at"] = o
                for _ in range(n):
                    a = q
                    kids = self._walk(q, o + size)
                    q = self._after_none(q, kids)
                    t["elements"].append(dict(start=a, end=q, children=kids))
            o += size
        return out

    def _after_none(self, o, kids):
        q = kids[-1]["end"] if kids else o
        assert self._name(q) == "None", f"element does not end in None at {q}: {self._name(q)} {[k['name'] for k in kids]}"
        return q + 8

    def find(self, name, within=None):
        """First tag whose name starts with `name` (GUID suffixes vary)."""
        for t in (within if within is not None else self.root):
            if t["name"].split("_")[0] == name.split("_")[0] and t["name"].startswith(name):
                return t
        raise KeyError(name)

    # ------------------------------------------------------------ editing
    def replace(self, a, b, new):
        delta = len(new) - (b - a)
        for t in self.tags:
            if t["start"] <= a and b <= t["end"]:
                struct.pack_into("<i", self.b, t["size_at"],
                                 struct.unpack_from("<i", self.b, t["size_at"])[0] + delta)
        self.b[a:b] = new
        return delta

    def set_str(self, tag, text):
        enc = (text + "\0").encode("ascii") if text.isascii() else (text + "\0").encode("utf-16-le")
        n = len(text) + 1 if text.isascii() else -(len(text) + 1)
        return self.replace(tag["start"], tag["end"], struct.pack("<i", n) + enc)

    def keep_elements(self, array_tag, keep):
        """Drop every element of an array of structs except indices `keep` (in order)."""
        els = array_tag["elements"]
        body = b"".join(bytes(self.b[els[k]["start"]:els[k]["end"]]) for k in keep)
        self.replace(els[0]["start"], els[-1]["end"], body)
        struct.pack_into("<i", self.b, array_tag["count_at"], len(keep))


def soft_path(p, tag):
    """The asset path a SoftObjectPath tag holds (FName + empty sub-path)."""
    return p._name(tag["start"])
