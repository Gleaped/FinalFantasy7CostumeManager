import os, struct, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "py"))
import legacypkg  # noqa: E402


def fstr(s):
    b = s.encode() + b"\0"; return struct.pack("<i", len(b)) + b


def build(names, export_size=50):
    """A minimal cooked UE4.18 package header: names, one import, one export, depends."""
    def summary(th, no, io, eo, dep, asset_reg, bulk, preload):
        s = struct.pack("<Iiiii", legacypkg.TAG, -7, 0, 518, 0) + struct.pack("<i", 0)
        s += struct.pack("<i", th) + fstr("None") + struct.pack("<I", 0x80000000)
        s += struct.pack("<ii", len(names), no) + struct.pack("<ii", 0, 0)
        s += struct.pack("<iiiii", 1, eo, 1, io, dep) + struct.pack("<ii", 0, 0) + struct.pack("<i", 0) + struct.pack("<i", 0)
        s += b"G" * 16 + struct.pack("<i", 1) + struct.pack("<ii", 1, len(names))
        for _ in range(2): s += b"\0" * 10 + fstr("4.18")
        s += struct.pack("<ii", 0, 0) + struct.pack("<I", 0) + struct.pack("<i", 0)
        s += struct.pack("<i", asset_reg) + struct.pack("<q", bulk) + struct.pack("<i", 0) + struct.pack("<i", 0)
        s += struct.pack("<ii", 0, preload)
        return s
    n = len(summary(0, 0, 0, 0, 0, 0, 0, 0))
    nt = b"".join(fstr(x) + b"\0\0\0\0" for x in names)
    no = n; io = no + len(nt); eo = io + 28; dep = eo + 104; th = dep + 4 + 8
    imp = struct.pack("<iiiiiii", 0, 0, 2, 0, 0, 3, 0)
    exp = struct.pack("<iiiiiiI", -1, 0, 0, 0, 3, 0, 0) + struct.pack("<qq", export_size, th) + b"\0" * (104 - 44)
    data = summary(th, no, io, eo, dep, th - 8, th + export_size, th - 4) + nt + imp + exp + struct.pack("<i", 0) + b"\0" * 8
    assert len(data) == th
    return data


class AddNamesTests(unittest.TestCase):
    def test_names_are_appended_and_offsets_follow(self):
        names = ["/Script/Engine", "Package", "SkeletalMesh", "PC0002_00"]
        p = legacypkg.Pkg(build(names))
        old_off = p.exports[0]["serial_offset"]; old_header = p.header_size
        idx = p.add_names(["L_Breast_Spo", "PC0002_00", "R_Breast_Spo"])
        self.assertEqual(idx, [4, 3, 5])
        q = legacypkg.Pkg(bytes(p.data))
        self.assertEqual(q.names, names + ["L_Breast_Spo", "R_Breast_Spo"])
        grow = q.header_size - old_header
        self.assertEqual(grow, len(bytes(p.data)) - len(build(names)))
        self.assertEqual(q.exports[0]["serial_offset"], old_off + grow)
        self.assertEqual(q.exports[0]["name"], "PC0002_00")
        self.assertEqual(q.imports[0]["class"], "SkeletalMesh")
        self.assertIsNotNone(q.bulk_at)
        self.assertEqual(q.export_range(0), (0, 50))

    def test_nothing_new_changes_nothing(self):
        data = build(["A", "B", "C", "D"])
        p = legacypkg.Pkg(data)
        self.assertEqual(p.add_names(["B"]), [1])
        self.assertEqual(bytes(p.data), data)


if __name__ == "__main__":
    unittest.main()
