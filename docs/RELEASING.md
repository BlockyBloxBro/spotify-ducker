# Releasing a new version

For the maintainer. Users don't need any of this.

## How releases are built

Releases are built automatically. Every push to `main` builds and tests the app. When `__version__` in `ducker/version.py` is a version that hasn't been released yet, the workflow also creates the `vX.Y.Z` tag and release, using `RELEASE_NOTES.md` as the description, and attaches `SpotifyDucker-win64.zip` (the app folder), `SpotifyDucker-linux-x64.tar.gz` and `SpotifyDucker-macos-arm64.dmg` (experimental), each with its SHA-256 file. It also attaches a single-file `SpotifyDucker.exe` so copies of 0.2.0, which expect that file, can still update themselves.

The workflow's token is read-only except in the final publish job, actions are pinned by commit, and a checks job runs Ruff, Bandit and pip-audit on every push.

## Steps

To release:

1. Replace the "What's new" part of `RELEASE_NOTES.md` with **only this version's** changes. That file becomes the release description (and the text the in-app update button shows), so it should never pile up older versions.
2. Add the same section to the top of `CHANGELOG.md`, which keeps the full history.
3. Raise `__version__` in `ducker/version.py` and push to `main` (through a pull request).

The workflow creates the release as a **draft**; it isn't public (and the update button can't see it) until it's signed and published.

## Signing and publishing the draft

1. Open the draft under Releases and download `SpotifyDucker-win64.zip`, `SpotifyDucker-linux-x64.tar.gz` and `SpotifyDucker-macos-arm64.dmg`.
2. Sign each one with the secret key on your own PC (never on GitHub). Each signature has to name its file and the version (here 0.5.1; use the version you're releasing), exactly like this:
   ```
   minisign -S -E -t "SpotifyDucker-win64.zip 0.5.1" -m SpotifyDucker-win64.zip
   minisign -S -E -t "SpotifyDucker-linux-x64.tar.gz 0.5.1" -m SpotifyDucker-linux-x64.tar.gz
   minisign -S -E -t "SpotifyDucker-macos-arm64.dmg 0.5.1" -m SpotifyDucker-macos-arm64.dmg
   ```
   `-E` picks the Ed25519 `minisign.key` (minisign 2.0 otherwise uses its new `minisign2.key`, which the app can't check yet). The `-t` label ties the signature to that file and version, so an old signed download can't be re-published as a newer version. Start from an empty Downloads folder, so you don't sign an older copy by mistake.
3. Upload the three `.minisig` files to the draft and press **Publish release**.

## The signing key

The matching public key is `UPDATE_PUBKEY` in `ducker/version.py` (key ID F0160DC8A10F5FDA). The app installs only updates with a valid signature from that key, so every release from now on must be signed. Keep `minisign.key` and its password backed up: if it's lost, a new key has to be shipped in a release that people install by hand. Pushes that don't change the version only build; they never publish. The repository must stay **public** so the update button can read releases without signing in.
