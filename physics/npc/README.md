# NPC body physics

One IoStore container per strength. Each replaces three NPC physics assets at the game's own paths:

- `/Game/Character/NonPlayer/NP0019_00_Kyrie_Standard/Model/NP0019_00_BNM` (Kyrie)
- `/Game/Character/NonPlayer/NP0019_01_Kyrie_Backpack/Model/NP0019_01_BNM` (Kyrie, backpack outfit)
- `/Game/Character/NonPlayer/NP0013_00_MadamMom_Standard/Model/NP0013_00_BNM` (Madam M)

Built from the game's own cooked files (FINAL FANTASY VII REBIRTH 1.005), not from another mod.

**Motion only.** The chest keeps the size, shape and resting position the game gives it. Only the two free breast bodies (parent bone `L_Breast_b_Phy` / `R_Breast_b_Phy`) change, and only settings that act while they move. Mass, gravity, park rate, radius, every cone (limits, strengths, offsets) and every other body keep the game's values; the build compares each rebuilt package with the game's own and refuses any other difference.

| Folder | Bounce | Damping | Velocity damping | Inertia (actor / chain root) | Centrifugal |
|---|---|---|---|---|---|
| natural | 0.3 | 0.5 | 0.15 | game's | game's x 0.6 |
| full | 0.5 | 0.35 | 0.1 | game's x 1.15 / x 1.1 | game's x 0.5 |
| heavy | 0.7 | 0.2 | 0.05 | game's x 1.3 / x 1.2 | game's x 0.5 |

The game ships these bodies with bounce 0. Installed and removed by `py/npcphysics.py`.
