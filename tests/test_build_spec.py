import os, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


class BuildSpecTests(unittest.TestCase):
    def test_every_data_file_the_code_reads_is_bundled(self):
        # the exe runs from a temporary folder: a data file missing from the spec's datas is
        # missing at run time ("No such file or directory ... _MEI...\\bnm_schema.json")
        spec = {"SPECPATH": ROOT, "os": os, "__file__": os.path.join(ROOT, "WardrobeVII.spec")}
        src = open(os.path.join(ROOT, "WardrobeVII.spec"), encoding="utf-8").read()
        head = src.split("a = Analysis(")[0]
        exec(compile(head, "WardrobeVII.spec", "exec"), spec)
        bundled = {os.path.basename(path) for path, _ in spec["DATAS"]}
        self.assertIn("bnm_schema.json", bundled)
        data = {f for f in os.listdir(os.path.join(ROOT, "py"))
                if os.path.isfile(os.path.join(ROOT, "py", f)) and not f.endswith((".py", ".pyc"))}
        self.assertEqual(data - bundled, set())
        self.assertIn("datas=DATAS", src)


if __name__ == "__main__":
    unittest.main()
