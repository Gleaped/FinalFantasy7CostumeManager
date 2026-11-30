# GitHub Actions release setup

The repository is configured to build a complete Windows x64 release automatically.

## What triggers it

- Pull request targeting `main`: compile Python, run unit tests, validate the bundled physics payload, publish the .NET reader, build the EXE, and upload a workflow artifact. It does **not** publish a GitHub Release.
- Push to `main` (including a merged pull request): run the same checks and publish a versioned GitHub Release.
- `workflow_dispatch`: manually run the same workflow from the selected branch.

## Required repository settings

No third-party API key or personal access token is required. GitHub's built-in `GITHUB_TOKEN` is sufficient.

In **Settings → Actions → General → Workflow permissions**, allow the workflow to read and write repository contents. The workflow also declares `permissions: contents: write`.

If branch protection is enabled, require the `Windows x64 build, tests and release` job to pass before merging.

## Release contents

The workflow creates `WardrobeVII-<version>-windows-x64.zip`, containing:

- `WardrobeVII.exe` (PyInstaller windowed executable)
- `reader/bin/Release/net10.0/WardrobeReader.exe` and its self-contained .NET runtime files
- `physics/` including the target manifest and `.pak`, `.ucas`, `.utoc` payloads
- `HELP.md`, `README.md`, `LICENSE`, `THIRD_PARTY.txt`, and `WardrobeVII.bat`

The `reader` and `physics` folders must remain beside `WardrobeVII.exe`. The workflow publishes a SHA-256 checksum file alongside the ZIP.

Each main-branch build receives a unique tag in the form `v<version>-main.<run number>` so repeated merges do not collide with an earlier release tag.

## Validation boundary

The workflow performs source compilation, unit tests, payload-presence checks, .NET publishing, PyInstaller packaging, and release-layout checks. It does not install FFVII Rebirth, DressCode, the Mesh Patcher mod, or third-party costume packages on the runner; therefore it cannot claim a live-game launch test or validate arbitrary user-installed mods.
