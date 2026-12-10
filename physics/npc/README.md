# NPC body physics

The global NPC physics option replaces Kyrie and Madam M in three bundled IoStore containers and
builds a separate Scarlet overlay from the user's installed game files. Scarlet's package uses
the newer `SQEX_BonamikAsset_v2` format; no game-derived Scarlet package is distributed.

The bundled containers replace these NPC physics assets at the game's own paths:

- `/Game/Character/NonPlayer/NP0019_00_Kyrie_Standard/Model/NP0019_00_BNM` (Kyrie)
- `/Game/Character/NonPlayer/NP0019_01_Kyrie_Backpack/Model/NP0019_01_BNM` (Kyrie, backpack outfit)
- `/Game/Character/NonPlayer/NP0013_00_MadamMom_Standard/Model/NP0013_00_BNM` (Madam M)

Scarlet's overlay targets `/Game/Character/NonPlayer/NP0032_00_Scarlet_Standard/Model/NP0032_00_BNM`.
The existing bundled containers are built from the game's own cooked files (FINAL FANTASY VII
REBIRTH 1.005), not from another mod. The Scarlet overlay is instead built from the local game
container each time NPC physics is installed, and is verified against the source and output hashes.
Only the breast-chain bodies and links are tuned; the rest of each asset keeps the game's values.

Each strength uses the chest tuning of a bundled physics model, so NPC bodies move like the costumes that use it. The breast bodies also get the playable outfits' wind settings (no wind drag, no extra lift force).

| Folder | Moves like |
|---|---|
| natural | Natural Bounce |
| full | Springy Bounce |
| heavy | Heavy Bounce |

For Kyrie and Madam M, all three strengths start from the same base (mass 1.5, gravity 1.35, and
the outfits' body-physics values), so the chest hangs the same at every strength. Scarlet starts
from her local game asset and receives the selected profile. Rebuild the bundled assets with
`tools/build_npc_physics.py` after changing a model's tuning.

Installed and removed by `py/npcphysics.py`. The Scarlet parser supports the v2 export while leaving
the unused legacy export untouched.
