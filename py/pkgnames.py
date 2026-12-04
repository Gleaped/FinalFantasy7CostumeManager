"""pkgnames.py -- package names from IoStore container directory indexes (no game files needed)."""


def package_name(mount, path):
    """Package name from a container's mount point and directory-index path:
    ../../../End/Content/ + Character/X.uasset -> /Game/Character/X,
    ../../../End/Mods/Outfit/Content/ + Assets/Y.uasset -> /Outfit/Assets/Y."""
    full = (mount.replace("\\", "/").rstrip("/") + "/" + path).split("/")
    full = [x for x in full if x not in ("", "..", ".")]
    if full[:1] == ["End"]: full = full[1:]
    if full[:1] == ["Content"]: root, rest = "Game", full[1:]
    elif full[:1] == ["Mods"] and len(full) > 3 and full[2] == "Content": root, rest = full[1], full[3:]
    elif len(full) > 1 and full[1] == "Content": root, rest = full[0], full[2:]
    else: return None
    leaf = rest[-1] if rest else ""
    if not leaf.endswith(".uasset"): return None
    return "/" + "/".join([root] + rest[:-1] + [leaf[:-len(".uasset")]])
