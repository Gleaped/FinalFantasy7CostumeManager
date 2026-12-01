# Wardrobe VII

A costume manager for **FINAL FANTASY VII REBIRTH** and **FINAL FANTASY VII REMAKE INTERGRADE** on PC.

- Install costume mods straight from the downloaded .zip, .rar or .7z, into either game.
- See every installed costume, find two mods that replace the same outfit, and turn mods off and on without deleting them.
- Update Rebirth costumes made before patch 1.005 (they crash or show broken textures otherwise).
- Convert Remake costume mods into Rebirth DressCode costumes, and port Rebirth costumes back to Remake.
- Add body physics (chest, hips, thighs and belly, all or any of them) and BodySliders presets to installed Rebirth costumes.
- Manage global physics sources, import isolated models, and assign bundled Heavy Bust variants or other models per character/costume; unused generated copies are removed automatically.
- Keep hair and cloth physics working when a Rebirth costume is ported to Remake.
- Check that DressCode, the Reunion Mod Loader, Mesh Patcher and BodySliders are installed and current.

The games' own files are never changed. Everything the tool patches is backed up first and can be undone from the Installed page.

## Download

Get the ready-to-run package from the [Releases](../../releases) page, extract it anywhere, and double-click `WardrobeVII.exe`. Python is built in. The first run downloads the helper tools it needs (texconv, 7-Zip and a private .NET runtime), each checked against a fixed SHA-256.

See [HELP.md](HELP.md) for the full guide and [PHYSICS_MODELS.md](PHYSICS_MODELS.md) for the physics-model library, compatibility rules, assignments and validation requirements.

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


## Validate selected costumes

On the Rebirth Costumes page, select one or more rows and choose **Validate selected** to check their detected game format. Rebirth 1.004 meshes are flagged as a likely crash risk; unreadable packages are reported as unverified. **Repair & validate selected** converts only selected, enabled 1.004 costumes to 1.005, backs up originals, checks the staged files, and scans the results again. This is an offline structural check, not a guarantee of game-launch compatibility. Body physics remains a separate action.

## Body-physics tuning (1.6.7)

The body-physics profile uses smoother, region-aware skin-weight falloffs, limits chest and buttock motion, broadens the buttock blend, and caps the combined influence of added chains. When a mesh includes a skin/body section, it anchors chain placement there while apparel remains a smooth weight target; head, arm and hair-bone influence fades out, and hair/head material sections are excluded. The Costumes page's **Existing physics** dropdown can preserve existing chains by default or explicitly replace Wardrobe VII chains, all supported chains, or body chains while preserving chest. Replacement updates mesh bone transforms and weights, not cooked Bonamik damping or collision bodies. See [PHYSICS_TUNING_1.6.7.md](PHYSICS_TUNING_1.6.7.md) for tuning details and collision/clipping limitations.

## Automated Windows releases

Merging a pull request into `main` (or pushing directly to `main`) runs `.github/workflows/release.yml`. Pull requests build and test the Windows x64 package but do not publish a release. Successful commits to `main` publish a versioned GitHub Release containing `WardrobeVII.exe`, the self-contained `WardrobeReader` runtime, the complete `physics` payload, documentation and a SHA-256 checksum. The build uses Python 3.12 and .NET 10 on `windows-2022`.

## Layout

| Folder | What it holds |
| --- | --- |
| `py\` | the tool: `wardrobe.py` (command line), `wardrobe_gui.py` (window) and `launcher.py` (the exe's entry point), plus the modules they use |
| `reader\` | WardrobeReader, which reads and writes Unreal Engine packages through CUE4Parse |
| `physics\` | shared body-physics container and bundled physics-model library |

## Legal

Wardrobe VII is a fan-made tool and is not affiliated with or endorsed by Square Enix. It ships only the physics assets described in THIRD_PARTY.txt, and no encryption keys. Only use it with games you own.

Licensed under the MIT License (see LICENSE). Third-party components keep their own licenses (see THIRD_PARTY.txt).


### Repair & validate selected (Rebirth)

With the game closed, this action updates only selected, enabled Rebirth 1.004 meshes to the current 1.005 layout. Disabled, unreadable and already-current costumes are not modified. Each conversion is built in a temporary directory, checked for the expected 1.005 format and package integrity, and backed up before commit. A final on-disk scan validates the selected costumes and reports remaining outdated or unreadable mods. This is structural validation, not a guarantee of runtime stability: a clean launch still needs to be tested in the game with other mods isolated.


## Costume character filtering (1.6.8)

The character control in the Costumes filter row is a multi-select menu. Select any combination of characters, use Select all or Clear selection, and the table refreshes after every change. Selections persist across rescans; newly discovered characters are included by default. Validation and repair operate only on rows selected in the costume table.
