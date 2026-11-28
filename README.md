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
pip install pyinstaller numpy
python -m PyInstaller WardrobeVII.spec
```

`dist\WardrobeVII.exe` then goes next to `HELP.md`, `physics\` and `reader\`.

The reader is a small .NET 10 program built on CUE4Parse:

```
cd reader
dotnet build -c Release -p:DebugType=None
```

The output goes to `reader\bin\Release\net10.0`, where the Python code expects it.

## Layout

| Folder | What it holds |
| --- | --- |
| `py\` | the tool: `wardrobe.py` (command line), `wardrobe_gui.py` (window) and `launcher.py` (the exe's entry point), plus the modules they use |
| `reader\` | WardrobeReader, which reads and writes Unreal Engine packages through CUE4Parse |
| `physics\` | the shared physics container installed alongside patched costumes |

## Legal

Wardrobe VII is a fan-made tool and is not affiliated with or endorsed by Square Enix. It ships no game files apart from the small physics container described in THIRD_PARTY.txt, and no encryption keys. Only use it with games you own.

Licensed under the MIT License (see LICENSE). Third-party components keep their own licenses (see THIRD_PARTY.txt).
