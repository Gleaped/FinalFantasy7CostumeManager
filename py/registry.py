"""
registry.py -- carry a template plugin's AssetRegistry.bin over to a new plugin.

DressCode (via the FF7R mod loader) finds a plugin's costumes through the
AssetRegistry.bin inside the small .pak beside the container; a plugin whose
.pak has none is invisible. We read the template's registry, keep the rows for
packages that made it into the new container, rename /Old/ -> /New/, and write
a plugin .pak holding it with the template's two .ini files.
"""
import struct

import assetreg, iostore, pakfile


def read_pak(path):
    mount, seed, files = pakfile.read_entries(open(path, "rb").read(), iostore.oodle_decompress)
    return mount, dict(files)


def parse(data):
    """Inverse of assetreg.build: [{object_path, package_path, class_name,
    package_name, asset_name, tags, flags}]."""
    assert data[:16] == assetreg.VERSION_GUID, "unknown registry version"
    ver, names_at = struct.unpack_from("<Iq", data, 16)
    o = names_at
    n = struct.unpack_from("<i", data, o)[0]; o += 4
    names = []
    for _ in range(n):
        ln = struct.unpack_from("<i", data, o)[0]; o += 4
        if ln < 0:
            s = data[o:o - 2 * ln].decode("utf-16-le")[:-1]; o += -2 * ln
        else:
            s = data[o:o + ln].decode("utf-8")[:-1]; o += ln
        o += 4
        names.append(s)

    def fname(o):
        i, num = struct.unpack_from("<II", data, o)
        return (names[i] if not num else f"{names[i]}_{num - 1}"), o + 8

    def fstring(o):
        ln = struct.unpack_from("<i", data, o)[0]; o += 4
        if ln < 0:
            return data[o:o - 2 * ln].decode("utf-16-le")[:-1], o - 2 * ln
        return data[o:o + ln].decode("utf-8")[:-1] if ln else "", o + ln

    o = 28
    count = struct.unpack_from("<i", data, o)[0]; o += 4
    out = []
    for _ in range(count):
        a = {}
        for k in ("object_path", "package_path", "class_name", "package_name", "asset_name"):
            a[k], o = fname(o)
        nt = struct.unpack_from("<i", data, o)[0]; o += 4
        tags = []
        for _ in range(nt):
            key, o = fname(o)
            val, o = fstring(o)
            tags.append((key, val))
        a["tags"] = tags
        nchunks = struct.unpack_from("<i", data, o)[0]; o += 4 + 4 * nchunks
        a["flags"] = struct.unpack_from("<I", data, o)[0]; o += 4
        out.append(a)
    return out


def carry_over(template_pak, old, new, keep_packages, copies=None):
    """Bytes of the new plugin .pak. `keep_packages`: lower-cased package names
    (already renamed to /New/) present in the new container. `copies` maps a
    new package name to the template package it was cloned from; it gets a
    copy of that package's row."""
    mount, files = read_pak(template_pak)
    reg_name = next(k for k in files if k.lower().endswith("assetregistry.bin"))
    rows = []

    def ren(s):
        return s.replace(f"/{old}/", f"/{new}/").replace(f"/{old}.", f"/{new}.") if isinstance(s, str) else s

    for a in parse(files[reg_name]):
        b = {k: ren(v) for k, v in a.items() if k != "tags"}
        b["tags"] = [(k, ren(v)) for k, v in a["tags"]]
        if b["package_name"].lower() in keep_packages:
            rows.append(b)
        for nn, src in (copies or {}).items():
            if b["package_name"].lower() == src.lower():
                leaf = nn.rsplit("/", 1)[1]
                rows.append(dict(b, object_path=f"{nn}.{leaf}", package_path=nn.rsplit("/", 1)[0],
                                 package_name=nn, asset_name=leaf))
    rows.sort(key=lambda r: r["package_name"].lower())
    ordered = [(reg_name, assetreg.build(rows))] + [(k, v) for k, v in files.items() if k != reg_name]
    return pakfile.build_plugin(f"../../../End/Mods/{new}/", ordered, compressor=iostore.oodle_compress), rows
