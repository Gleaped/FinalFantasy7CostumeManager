# NPC body physics

One IoStore container per strength. Each replaces three NPC physics assets at the game's own paths:

- `/Game/Character/NonPlayer/NP0019_00_Kyrie_Standard/Model/NP0019_00_BNM` (Kyrie)
- `/Game/Character/NonPlayer/NP0019_01_Kyrie_Backpack/Model/NP0019_01_BNM` (Kyrie, backpack outfit)
- `/Game/Character/NonPlayer/NP0013_00_MadamMom_Standard/Model/NP0013_00_BNM` (Madam M)

Built from the game's own cooked files (FINAL FANTASY VII REBIRTH 1.005), not from another mod. Every body, collision and cone keeps the game's values except the breast chain: bodies whose parent bone is `L_Breast_b_Phy` or `R_Breast_b_Phy` and the cones that link them. The packages are rebuilt in the game's unversioned layout, so values the game leaves at zero can be set.

Each strength uses the chest tuning of a bundled physics model, so NPC bodies move like the costumes that use it. The breast bodies also get the playable outfits' wind settings (no wind drag, no extra lift force).

| Folder | Moves like |
|---|---|
| natural | Natural Bounce |
| full | Springy Bounce |
| heavy | Heavy Bounce |

All three start from the same base (mass 1.5, gravity 1.35, the outfits' body-physics values), so the chest hangs the same at every strength. Rebuild them with `tools/build_npc_physics.py` after changing a model's tuning.

Installed and removed by `py/npcphysics.py`.
