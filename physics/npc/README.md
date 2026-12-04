# NPC body physics

One IoStore container per strength. Each replaces three NPC physics assets at the game's own paths:

- `/Game/Character/NonPlayer/NP0019_00_Kyrie_Standard/Model/NP0019_00_BNM` (Kyrie)
- `/Game/Character/NonPlayer/NP0019_01_Kyrie_Backpack/Model/NP0019_01_BNM` (Kyrie, backpack outfit)
- `/Game/Character/NonPlayer/NP0013_00_MadamMom_Standard/Model/NP0013_00_BNM` (Madam M)

Built from the game's own cooked files (FINAL FANTASY VII REBIRTH 1.005), not from another mod. Every body, collision and cone keeps the game's values except the breast chain: bodies whose parent bone is `L_Breast_b_Phy` or `R_Breast_b_Phy` and the cones that link them. The packages are rebuilt in the game's unversioned layout, so values the game leaves at zero can be set.

| Folder | Tier | Bounce | Damping | Mass | Gravity | Cone Y / Z |
|---|---|---|---|---|---|---|
| natural | normal | 0.28 | 0.75 | 1.5 | 1.35 | 13 / 5 |
| full | big | 0.25 | 0.8 | 2.1 | 1.45 | 12.5 / 4.2 |
| heavy | huge | 0.55 | 0.25 | 2.6 | 1.4 | 24 / 9 |

`full` matches the earlier local Heavy Bust Kyrie override. Installed and removed by `py/npcphysics.py`.
