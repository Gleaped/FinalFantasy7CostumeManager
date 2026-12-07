"""Rebuild the bundled NPC body-physics containers (physics/npc) from one base container.

Each strength gets the chest (and, where the body has them, hips, thighs and belly) tuning of
the matching bundled physics model, so NPC bodies move like the costumes that use that model:

    natural -> Natural Bounce, full -> Springy Bounce, heavy -> Heavy Bounce

NPC breast bodies also get the playable outfits' wind settings (no wind drag, no extra lift
force), which otherwise keep them drifting when the character stands still.

The base is the Natural container as first bundled (commit cf3b93b): the game's own NPC BNMs
with the breast chain set to the body-physics base values. Run it with the Mesh Patcher lib
(WARDROBE_PATCHER_LIB) and Oodle available:

    python tools/build_npc_physics.py <base .utoc> <output dir>
"""
import json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "py"))

import physics, bonamik                       # noqa: E402  (physics sets up the patcher lib path)
from convert import iostore, rename           # noqa: E402

LEVELS = {"natural": ("Natural", "bust_subtle"), "full": ("Full", "bust_medium"), "heavy": ("Heavy", "bust_strong")}
NPC_CHEST = {"m_WindDrag": {"scale": 0.0, "add": 0.002}, "m_MaxLF": {"scale": 0.0}}


def tuning_for(model_dir):
    with open(os.path.join(ROOT, "physics", "models", model_dir, "model.json"), encoding="utf-8") as fh:
        tuning = json.load(fh)["tuning"]
    physics._check_tuning(tuning, model_dir)
    tuning = json.loads(json.dumps(tuning))
    tuning["fields"].update(NPC_CHEST)
    return tuning


def build(base_utoc, out_root):
    for level, (label, model_dir) in LEVELS.items():
        tuning = tuning_for(model_dir)
        out_dir = os.path.join(out_root, level)
        os.makedirs(out_dir, exist_ok=True)
        base = f"z_WardrobeVII_NPCPhysics_{label}_P"
        toc = iostore.Toc(base_utoc)
        try:
            packages = rename.read_packages(toc)
            names = [p["name"] for p in packages.values()]
            post_edit = {n.casefold(): (lambda raw, t=tuning: physics._tune_package(raw, t)) for n in names}
            written = rename.rename_container(
                toc, {n.casefold(): n for n in names}, toc.mount, physics._container_path_for(toc, packages),
                out_dir, base, container_name="WardrobeVII_NPCPhysics_" + label, quiet=True, post_edit=post_edit)
        finally:
            toc.close()
        problems = rename.verify(written)
        if problems: raise RuntimeError(f"{level}: " + "; ".join(map(str, problems[:8])))
        shutil.copy2(base_utoc[:-5] + ".pak", os.path.join(out_dir, base + ".pak"))
        print(level, "->", written)


if __name__ == "__main__":
    if len(sys.argv) != 3: sys.exit(__doc__)
    build(sys.argv[1], sys.argv[2])
