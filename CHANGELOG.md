# Changelog

## v0.1.2-alpha candidate

Add first-use, model, profile, REA and design guides with a reproducible synthetic shipping-fee lab. Installer and runtime behavior carry forward from v0.1.1-alpha.

## v0.1.1-alpha

Clarify the Apache-2.0 scope and the three Open WebUI licensing periods. Verify attribution in the packaged source before distribution.

## v0.1.0-alpha

First source distribution prepared for independent installation on Ubuntu 26.04 amd64. Based on security candidate `f585178b54a2843d3738de239a8c89a63394c067`.

- Install only the verified manifest payload. Initialize the owner through the private, service-identified WebUI socket.
- Pin the optional Firefox archive to a reviewed SHA-256 and verify its extracted tree against independent Nixpkgs provenance. Renderer installation stays opt-in.
- Document CPU acceptance, experimental GPU placements, preset-to-profile mapping, and cold backup and restore. Local inference, research, private knowledge and sandboxed workspace services remain independently selectable.
- Include full-history secret scanning in CI and regression tests for credential delivery, integrity checks and renderer installation.

Earlier internal candidates used a beta development version string. Existing checkouts and Git tags retain their original identities. For this alpha, use a fresh installation or a documented compatible update.
