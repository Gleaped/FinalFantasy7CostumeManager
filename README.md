# Wardrobe VII

A costume manager for **FINAL FANTASY VII REBIRTH** and **FINAL FANTASY VII REMAKE INTERGRADE** on PC.

- Install costume mods straight from the downloaded .zip, .rar or .7z, into either game, including every version a download ships.
- See every installed costume, turn mods off and on without deleting them, and uninstall them.
- Find costumes likely to crash or fail to load: outdated 1.004 meshes, broken containers, bundled mod-loader files, conflicting mods, missing physics and more.
- Update Rebirth costumes made before patch 1.005.
- Convert Remake costumes into Rebirth DressCode costumes, and port Rebirth costumes back to Remake with hair and cloth physics.
- Add body physics (chest, hips, thighs and belly) and assign physics models that work for every character.
- Set one of six bundled BodySliders body presets per outfit.

Everything happens on one page: right-click a costume to act on it. The games' own files are never changed, everything the tool patches is backed up first, and backups can be cleared from the app.

## Download

Get the package from the [Releases](../../releases) page, extract it anywhere, and run `WardrobeVII.exe`. Python is built in. Open **Setup** and press **Set up**: it downloads only the tools the features you can use need, each checked against a fixed SHA-256.

See [HELP.md](HELP.md) for the full guide and [PHYSICS_MODELS.md](PHYSICS_MODELS.md) for the physics-model library.

## Requirements

- Windows 10 or 11.
- Managing costumes needs nothing else. Other features list what they need on the Setup page, with links: the FFVII Rebirth Mesh Patcher for updates and physics, DressCode and the Intergrade templates for Remake-to-Rebirth conversion, and BodySliders for body presets.
- To run from source: Python 3.10 or newer with tkinter, and numpy (Setup installs numpy when it is missing).

## Building from source

The Python side runs as is: run `WardrobeVII.bat`, or `python py\wardrobe.py gui`. To build the exe:

```
python -m pip install -r requirements-build.txt
python -m PyInstaller --clean --noconfirm WardrobeVII.spec
```

`dist\WardrobeVII.exe` then goes next to `HELP.md`, `physics\`, `presets\` and `reader\`.

The reader is a small .NET 10 program built on CUE4Parse. The release build is self-contained, so users need no .NET runtime:

```
dotnet publish reader/WardrobeReader.csproj -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true -p:DebugType=None -o reader/bin/Release/net10.0
```

Run the tests with `python -m pytest tests`.

## Automated Windows releases

Merging a pull request into `main` runs `.github/workflows/release.yml`. Pull requests build and test the Windows x64 package without publishing. Commits to `main` publish a versioned GitHub Release with `WardrobeVII.exe`, the self-contained reader, the `physics` and `presets` folders, the documentation and a SHA-256 checksum.

## Layout

| Folder | What it holds |
| --- | --- |
| `py\` | the tool: `wardrobe.py` (command line), `wardrobe_gui.py` (window), `launcher.py` (the exe's entry point) and the modules they use |
| `reader\` | WardrobeReader, which reads and writes Unreal Engine packages through CUE4Parse |
| `physics\` | the shared body-physics container and the bundled physics models |
| `presets\` | the six bundled BodySliders body presets |
| `tests\` | the test suite |

## Legal

Wardrobe VII is a fan-made tool and is not affiliated with or endorsed by Square Enix. It ships only the physics assets described in THIRD_PARTY.txt, and no encryption keys. Only use it with games you own.

Licensed under the MIT License (see LICENSE). Third-party components keep their own licenses (see THIRD_PARTY.txt).
