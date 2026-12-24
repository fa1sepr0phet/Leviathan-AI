# Operations

## Service ownership and layout

All application units run under the installing user's systemd manager. The default prefix is `~/leviathan-ai`. Code, application runtime, profiles and model registration live in `bin/`, `runtime/`, `profiles/` and `models/`. `conversations/` holds the WebUI SQLite database and uploads. `phase10/` is the platform service directory retained from the production architecture. It contains the workspace root, private checkout and consent state, exports, local tool packages, PostgreSQL state and private socket directories. Treat the entire installation as sensitive.

Each service verifies its managed files before startup. The backend verifies runtime libraries, referenced weights, profile identity, available RAM and applicable VRAM limits. The single-slot router drains and replaces the backend when switching profiles. A failed load can restore the prior healthy profile. A user-editable application database is outside the immutable software manifest.

```sh
~/leviathan-ai/bin/leviathan status
~/leviathan-ai/bin/leviathan models
~/leviathan-ai/bin/leviathan switch daily
systemctl --user status leviathan-web leviathan-api leviathan-router
journalctl --user -u leviathan-web -n 40 --no-pager
```

Use a profile listed as available. Hardware-specific placement templates are materialized at configuration time. A switch changes the active backend. Boot uses the saved selected default. With encrypted storage, unlock it before expecting services to become ready. The user manager can run independently of GNOME with linger enabled. When using a private beta VM, keep the browser local to the guest. The installer configures no SSH or port forwarding.

## Developer evidence and deliveries

A workspace assignment is authorized by the authenticated owner in the opening chat turn. Related roots are explicit. Jobs stage vetted files, reject escaping paths and run without general network access. A retained tar checkout preserves changes between calls. Tests, syntax checks, imports, failures, source revisions and verified deliveries are tracked separately. A zero-test discovery cannot establish completion. Downloads require the authenticated chat owner; a file in a checkout has not been delivered until its receipt exists.

For a direct, synthetic sandbox smoke after copying the fee example:

```sh
cp -R examples/fee "$HOME/leviathan-ai/phase10/workspace/fee"
"$HOME/leviathan-ai/phase10/bin/leviathan-work" run fee 'python3 -m unittest discover -v'
"$HOME/leviathan-ai/phase10/bin/owner-task" status
```

Use an unused project name for the copy. For an authorized executable under the project root, the operator CLI syntax is `leviathan-work inspect PROJECT artifact RELATIVE_FILE` or `leviathan-work inspect PROJECT function RELATIVE_FILE SYMBOL`. Ghidra output is evidence for an interpretation. It does not prove every input or branch was exercised. Model tools follow the saved chat's scope and do not expose unrestricted host execution.

Cancel an assignment with `phase10/bin/owner-task cancel CHAT_UUID` under the prefix. Use `revoke` when the operator intends to withdraw permission. Inspect retained failures and checkpoints before resuming. Existing workspace projects are preserved. Ordinary refinements belong in disposable checkouts or verified patches, with application to original repositories left to the operator.

## Update, uninstall and backup

Use a separately obtained, reviewed Git commit. From that checkout run `./update --dry-run` and then `./update`. A compatible update may replace existing Python service programs and adapters; the updater verifies both releases, checks for active tasks and preserves previous files in `updates/`. Changes involving database migrations, dependency or installer format changes require a release-specific procedure. Keep the earlier Git checkout. A current-release update is a no-op. Uninstall unregisters only the installation's own units. `./install` from the matching release can re-register them with their retained owner data.

For a consistent local backup, finish or cancel assignments and close the WebUI first. Substitute the installed prefix if customized. The following commands obtain the exact configured unit list without printing secrets:

```bash
prefix="$HOME/leviathan-ai"
mapfile -t units < <(python3 -c 'import json,sys; print(*json.load(open(sys.argv[1]))["units"], sep="\n")' "$prefix/installed.json")
systemctl --user stop "${units[@]}"
```

Wait for inactive units and the PostgreSQL process to exit. Back up the entire private prefix and the XDG `leviathan-ai` configuration directory together, using independent encrypted storage with keys held separately. Include any registered model outside the prefix, the matching release source and the build provenance. The stopped SQLite and PostgreSQL trees can be captured consistently as cold backups. Preserve modes and symlinks. Reopen the services promptly with `systemctl --user start "${units[@]}"` and run `./verify`. Verify a restore into an isolated location before relying on the backup.

Recover an exact cold copy using a compatible OS, CPU runtime, PostgreSQL major version, UID/GID and recorded absolute prefix. Restore before running the installer for that account. Use `./install` from the matching release to re-register units, then `./verify`. A different host or path, changed dynamic loader, or incompatible database major version requires explicit reconciliation. Retain the old installation and backup. Never replace host library hashes solely to suppress an integrity error. Full cross-version data restoration of the beta is outside the clean-install validation.

## Troubleshooting

| Symptom | Check |
|---|---|
| Dependency check fails | Read the named missing package or private runtime, check the signed Ubuntu repositories and rerun install-dependencies. The locked WebUI wheels require the provided Python 3.12 interpreter. |
| Installer refuses the destination or a unit | Use a fresh dedicated account or an unused supported prefix. Preserve existing units and data. One installation per Unix account is supported. |
| UI unavailable | Check the web, API and router journals, account login or linger, disk unlock, and conflicts on ports 3000 and 8080. |
| Model unavailable | Run verify, check readable GGUF size and SHA, available RAM, GPU reserve, and the selected backend. Never replace expected digests with unverified ones. |
| CUDA build or stock-state query fails | Validate the operator-supplied driver/toolkit and NVML first. Unsupported queries or unsafe stock-state checks fail closed. Use a separately configured CPU installation if appropriate. |
| Sandbox refuses a job | Check the saved owner assignment, exact relative project path, user namespaces, cgroup limits and unit journal. Never disable Ubuntu security policy to make a test pass. |
| Optional research or Library fails | Inspect searx, search-egress, vector, embedding and documents services. Confirm the signed image digest and socket directory ownership. External search availability varies with the upstream engines. |
| Interrupted installation | Keep the prefix and configuration. Rerun the same release's install. Downloaded GGUFs become eligible only after identity verification. Preserve a failing installation for diagnosis if it reports an integrity or foreign-data conflict. |
