# Wardrobe VII

A costume manager for **FINAL FANTASY VII REBIRTH** and **FINAL FANTASY VII REMAKE INTERGRADE** on PC.

- Install costume mods straight from the downloaded .zip, .rar or .7z, into either game.
- See every installed costume, find two mods that replace the same outfit, and turn mods off and on without deleting them.
- Update Rebirth costumes made before patch 1.005 (they crash or show broken textures otherwise).
- Convert Remake costume mods into Rebirth DressCode costumes, and port Rebirth costumes back to Remake.
- Add body physics (chest, hips, thighs and belly, all or any of them) and BodySliders presets to installed Rebirth costumes.
- Keep hair and cloth physics working when a Rebirth costume is ported to Remake.
- Check that DressCode, the Reunion Mod Loader, Mesh Patcher and BodySliders are installed and current.

The games' own files are never changed. Everything the tool patches is backed up first and can be undone from the Installed page.

## Download

Get the ready-to-run package from the [Releases](../../releases) page, extract it anywhere, and double-click `WardrobeVII.exe`. Python is built in. The first run downloads the helper tools it needs (texconv, 7-Zip and a private .NET runtime), each checked against a fixed SHA-256.

See [HELP.md](HELP.md) for the full guide.

## Requirements

- Windows 10 or 11
- To run from source: Python 3.10 or newer with tkinter, and numpy (`WardrobeVII.bat` offers to install Python 3.12 with winget)
- Rebirth mods from Nexus Mods: Reunion Mod Loader, DressCode, FFVII Rebirth Mesh Patcher, and the Intergrade DressCode templates for the characters you convert. Links are in HELP.md.

## Building from source

The Python side runs as is: double-click `WardrobeVII.bat`, or run `python py\wardrobe.py gui`. To build the exe:

```
python -m pip install -r requirements-build.txt
python -m PyInstaller --clean --noconfirm WardrobeVII.spec
```

`dist\WardrobeVII.exe` then goes next to `HELP.md`, `physics\` and `reader\`.

The reader is a small .NET 10 program built on CUE4Parse:

```
dotnet publish reader/WardrobeReader.csproj -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true -p:DebugType=None -o reader/bin/Release/net10.0
```

The output goes to `reader\bin\Release\net10.0`, where the Python code expects it.


## Bulk repair by character

On the Costumes page, the **Bulk repair characters** checkboxes scope **Repair & validate all** to the selected characters. Use **All** or **None** to change the selection quickly. Both the pre-1.005 format update and physics retrofit are restricted to checked characters; mods with unknown character identity are excluded rather than guessed. The report lists only the selected character scope. This is an offline structural check, not a guarantee of game-launch compatibility.

## Body-physics tuning (1.6.7)

The body-physics profile uses smoother, region-aware skin-weight falloffs, limits chest and buttock motion, broadens the buttock blend, and caps the combined influence of added chains. When a mesh includes a skin/body section, it anchors chain placement there while apparel remains a smooth weight target; head, arm and hair-bone influence fades out, and hair/head material sections are excluded. The Costumes page's **Existing physics** dropdown can preserve existing chains by default or explicitly replace Wardrobe VII chains, all supported chains, or body chains while preserving chest. Replacement updates mesh bone transforms and weights, not cooked Bonamik damping or collision bodies. See [PHYSICS_TUNING_1.6.7.md](PHYSICS_TUNING_1.6.7.md) for tuning details and collision/clipping limitations.

## Automated Windows releases

Merging a pull request into `main` (or pushing directly to `main`) runs `.github/workflows/release.yml`. Pull requests build and test the Windows x64 package but do not publish a release. Successful commits to `main` publish a versioned GitHub Release containing `WardrobeVII.exe`, the self-contained `WardrobeReader` runtime, the complete `physics` payload, documentation and a SHA-256 checksum. The build uses Python 3.12 and .NET 10 on `windows-2022`.

## Layout

| Folder | What it holds |
| --- | --- |
| `py\` | the tool: `wardrobe.py` (command line), `wardrobe_gui.py` (window) and `launcher.py` (the exe's entry point), plus the modules they use |
| `reader\` | WardrobeReader, which reads and writes Unreal Engine packages through CUE4Parse |
| `physics\` | the shared physics container installed alongside patched costumes |

## Legal

Wardrobe VII is a fan-made tool and is not affiliated with or endorsed by Square Enix. It ships no game files apart from the small physics container described in THIRD_PARTY.txt, and no encryption keys. Only use it with games you own.

Licensed under the MIT License (see LICENSE). Third-party components keep their own licenses (see THIRD_PARTY.txt).


### Repair & validate all (Rebirth)

The Costumes page includes **Repair & validate all**. With the game closed, it updates every enabled pre-1.005 skeletal-mesh mod to the repository's current 1.005 layout, then adds body physics only to supported costumes whose rigs pass the eligibility scan. Disabled mods, unsupported rigs, streamed-LOD meshes, unreadable packages and meshes that already have physics are not force-patched.

Each conversion is built in a temporary directory, checked for the expected 1.005 format and package verification, and backed up before commit. Physics output is checked before commit, and the shared physics container is installed or updated before the costume files are allowed to reference it. Multi-file replacements are staged and rolled back if a replacement fails. A final on-disk scan reports remaining outdated or unreadable mods. This is structural validation, not a guarantee of runtime stability: a clean launch still needs to be tested in the game with other mods isolated.


## Costume character filtering (1.6.8)

The character control in the Costumes filter row is a multi-select menu. Select any combination of characters, use Select all or Clear selection, and the table refreshes after every change. Selections persist across rescans; newly discovered characters are included by default. The separate bulk-repair character checkbox panel has been removed. Bulk repair continues to cover all supported characters.
