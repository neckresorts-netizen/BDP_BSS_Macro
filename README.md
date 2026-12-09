# BDP BSS Macro

The current release source lives on the **`main`** branch of this repository. The historical **`legacy`** branch is retained only as an archive; it is not used by the current Windows build or release workflow.

The release package is a single-file Windows executable installed through Inno Setup. The old starter `config.json` and legacy branch files are not bundled in the installer. User settings are stored separately in `%APPDATA%` and are preserved when the application is upgraded.

## Build locally on Windows

PyInstaller cannot cross-compile a Windows executable from Linux or macOS. Build on Windows:

1. Install Python 3.10+ from python.org and enable **Add Python to PATH**.
2. Install Inno Setup 6.
3. Extract or clone this repository's `main` branch.
4. Run `build_installer.bat`.
5. Find the setup program in `installer_output`.

The build embeds `icon.ico` in the executable, bundles it for the application window, and includes the update-feed URL from `update_config.json`.

To build only the EXE, run `build_windows.bat`. The EXE will be in `dist`.

## Settings and migration

Settings are saved at:

- Windows: `%APPDATA%\BDP_BSS_Macro\config.json`
- Linux/macOS development: `~/.config/BDP_BSS_Macro/config.json` (or `$XDG_CONFIG_HOME` when set)

When a user runs the newer application for the first time, it checks the normal per-user location first. If no per-user settings exist, it can read a pre-existing local `config.json` as a one-time migration source. **No starter `config.json` is included in the new source release or installer.**

## Automatic Windows releases and updates

The updater is already configured to read this repository's public feed:

`https://raw.githubusercontent.com/neckresorts-netizen/BDP_BSS_Macro/main/updates.json`

At startup, the app checks the selected channel in the background. When a newer version is listed, it notifies the user and offers the Version Manager. The user can choose Stable or Beta and select any version retained in the feed. Before starting an installer, the updater verifies its SHA-256 checksum. It never silently installs an update. The installer uses the same Inno Setup AppId and preserves the per-user settings folder when upgrading or changing versions.

### Publishing a release

The GitHub Actions workflow at `.github/workflows/publish-release.yml` builds and publishes the Windows installer automatically whenever a version tag is pushed to `main`:

1. Commit the release-ready source to `main`.
2. Create and push a tag such as `v1.5.0` for a Stable release, or `v1.5.0-Beta.1` for a Beta release. The word `Beta` is detected case-insensitively in the SemVer prerelease suffix.
3. GitHub Actions sets the version, builds the EXE and Inno Setup installer on Windows, calculates its SHA-256 checksum, and publishes the installer as a GitHub Release asset. Beta releases are marked as GitHub prereleases and their title includes a Beta warning.
4. The workflow adds the release and checksum to `updates.json` on `main`. Existing versions stay in the manifest so users can roll back, provided their release assets are kept available.

Examples:

```bash
git switch main
git pull
git tag v1.5.0
git push origin v1.5.0

# Beta example (use a fresh version number):
git tag v1.5.0-Beta.1
git push origin v1.5.0-Beta.1
```

A tag with a `Beta` prerelease suffix (for example `v1.5.0-Beta.1` or `v1.5.0-beta.1`) is automatically marked as Beta and published as a prerelease. All users are notified when a newer Beta is published, even if they remain on the Stable channel. The notification and install confirmation warn that Beta may contain bugs. The Version Manager labels each Beta entry `[BETA]`. A tag without a Beta suffix is Stable. Use a new, unused SemVer tag for each release; do not move or reuse an existing tag.

Older releases from before the installer updater are retained in the Version Manager as historical entries, but are intentionally not installable there. New releases built by the workflow are checksum-verified installers and can be installed or selected for rollback.

The feed is intentionally empty until the first tagged installer has been built and published. This prevents the app from offering a non-existent or unverifiable installer. The workflow updates the feed automatically after the GitHub Release asset has been uploaded.

### GitHub repository settings

For Actions to publish the release and update the feed, ensure **Settings → Actions → General → Workflow permissions** permits read and write access to repository contents. The workflow requests `contents: write` explicitly. If the repository's `main` branch is protected against direct pushes, allow the workflow's `GITHUB_TOKEN` to update `updates.json` or adjust the workflow to create a pull request instead.

Make `main` the repository's default branch in **Settings → General → Default branch**. Keep `legacy` only as a historical archive; do not build or tag releases from it.

## Version numbers

`version_info.py` is the source version for local builds. The release workflow derives the version from the pushed tag and updates the build metadata before compiling the installer. The installer filename format is:

`BDP-BSS-Macro-Setup-X.Y.Z.exe`

## Troubleshooting

- The updater requires an internet connection and the public HTTPS manifest/release assets.
- A release with a missing or invalid checksum is ignored or blocked from installation.
- The updater only accepts release installer URLs hosted at GitHub Releases and checks the final download redirect stays on GitHub's HTTPS download hosts.
- Windows SmartScreen may show an unfamiliar-app warning until the executable is code-signed and gains reputation.
- Global keyboard hooks can be affected by Windows permissions or security software.
