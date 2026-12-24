# Private beta validation, 24 December 2026

The installation target demonstrated here is Ubuntu 26.04.1 amd64 with CPU inference. The KVM guests booted from a Canonical image verified against its signed SHA-256 list. They acquired their dependencies and generator from upstream. Each installation created a fresh local account in WebUI. Production disks, application databases and authentication files were outside the guests.

| Check | Observed result |
|---|---|
| Full optional CPU install | A clone of commit `6860f86` installed Core, Workspace, Research, Render, Library and Analysis. All 12 user units were active in an 8-vCPU, 16 GiB guest with a different Linux account and UID. A verified build cache was reused on the final installation. |
| Model and authentication | The registered SHA-256 matched the downloaded Qwen2.5-0.5B Q4_K_M. Authenticated completions succeeded on daily and cpu. The unauthenticated model registry returned HTTP 401. Firefox signed in to the local WebUI with the newly created owner. |
| Sandboxed engineering | The synthetic fee example ran two passing tests in an offline job. REA returned Ghidra 12.2 pseudocode for a locally compiled function, and the receipt identified the inspected binary by its SHA-256. |
| Knowledge and research | The private Developer collection belonged to the fresh owner. The installer retrieved its synthetic reference from local vector storage. The offline Firefox worker executed JavaScript in a supplied page. The retrieval destination guard rejected loopback. Availability of individual public search engines varies. |
| Reboot | With user lingering enabled, the CPU backend was active before the first normal guest login. The router reported the configured cpu boot profile with no queued requests. Verification checked 23,696 runtime entries and 28 Phase 10 manifest entries and completed a fresh inference. |
| Update and removal | A compatible code-only update and return to the release code both passed verification. Uninstall unregistered the managed services. Row counts in the owner, preset, file and chat tables, and the checked workspace file, model and PostgreSQL version-marker hashes matched before and after removal. |
| Interrupted installation | In a separate 6-vCPU, 12 GiB guest using a custom prefix, the installer was interrupted during a partial model download. The partial model was unavailable for inference. A retry exposed an existing shared-library symlink collision. Commit `6ad7898` fixed runtime staging and added a regression test. The same interrupted installation resumed with that commit. Verification passed, followed by a repeated installation and a second successful verification. |
| Cost of the tested full installation | Application prefix 3,318,166,088 bytes, acquisition/build cache 1,443,692,345 bytes, container image 287,458,317 bytes. Ubuntu, signed system packages, future projects and other model weights require additional capacity. |

An earlier installation found a WebUI empty-collection field that can be null. The seeding correction was included in the full guest run. The interruption fix was exercised separately on the minimal installation. The full optional installation was tested at the earlier commit.

The clean guests used CPU inference and the small generator. Independent clean-target CUDA installation, larger-model placement, APK analysis end to end, and a complete browser-driven Developer conversation through downloadable delivery remain outside these tests. The native analysis smoke used a benign synthetic program. See [hardware and installation requirements](installation.md).

## Reproduce the source checks

Run these from the release clone. The tests require no downloaded model or account.

```sh
python3 -B -m unittest discover -s tests -v
python3 -B -m unittest discover -s examples/fee -v
python3 -B lib/scan.py
sha256sum --quiet --check manifests/release.sha256
```

After installation, run `./verify`, sign in with the new local owner in a browser, and exercise the [synthetic example](../examples/README.md). For a boot check, record the boot ID before and after a real reboot and inspect the user units' activation times before any manual starts. Enable user lingering and unlock encrypted storage as described in the installation guide.
