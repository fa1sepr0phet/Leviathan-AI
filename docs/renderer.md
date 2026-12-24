# Optional offline renderer

Selecting `render` installs Playwright 1.60.0 and its patched Firefox 150.0.2 (revision 1522) for Linux amd64. Browser execution receives a bounded page and supplied resources inside the offline namespace. Neither video capture nor FFmpeg is required by this worker. Core, Workspace, Library and ordinary HTTP research can operate without this browser.

The Playwright release identifies the browser revision. An independent Nixpkgs commit selects the same Ubuntu 24.04 amd64 archive and publishes a recursive SHA-256 for the unpacked Firefox directory. The reviewed 109,398,696-byte archive matched that independent tree digest. The installer now checks the archive's SHA-256 and size before extraction, restores only ordinary Firefox files and directories, and verifies an existing tree on retry. [Playwright 1.60.0 registry](https://github.com/microsoft/playwright/blob/v1.60.0/packages/playwright-core/browsers.json) · [Nixpkgs download mapping](https://github.com/NixOS/nixpkgs/blob/33f539df43ae63a09cb69baec738fb43f073e5b4/pkgs/development/web/playwright/browser-downloads.nix) · [Nixpkgs recursive digest](https://github.com/NixOS/nixpkgs/blob/33f539df43ae63a09cb69baec738fb43f073e5b4/pkgs/development/web/playwright/firefox.nix)

For an independent maintainer check, use a scratch directory with curl, unzip and Nix available. Nix is only needed for this check.

```sh
set -eu
curl --fail --location --proto '=https' --proto-redir '=https' -o firefox.zip \
  https://cdn.playwright.dev/dbazure/download/playwright/builds/firefox/1522/firefox-ubuntu-24.04.zip
echo 'b2ccc5cfe3131cab3efeda4b8164cc2c37f7d8458ea60d49eaf5d99aae038b12  firefox.zip' | sha256sum --check
unzip -q firefox.zip -d extracted
test "$(nix --extra-experimental-features nix-command hash path --algo sha256 extracted/firefox)" = \
  'sha256-DXUCNHLzN8rdq/I7JRAHbSPtgK8pJy3sKNEx4xsbd0E='
```

A later Firefox or Playwright release requires a new provenance check and offline render smoke test. The pin is specific to this Linux archive. [Machine-readable release pin](../manifests/renderer.json)

The renderer mounts its installed browser tree read-only. If you automate a separate browser for UI testing, give that client its own copy and set `PLAYWRIGHT_BROWSERS_PATH` to the copy. A client with write access can add a dependency-check marker, which changes the installed inventory and causes integrity verification to fail.
