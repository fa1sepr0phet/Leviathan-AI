# Back up and restore the owner installation

Use a cold backup when you need to preserve the relationships between the WebUI account, chats, uploaded files, PostgreSQL vectors, workspaces and delivery receipts. These instructions use Bash and Restic 0.18 or compatible. Install Restic from the signed Ubuntu repositories if needed (`sudo apt-get install --no-install-recommends restic`). The archive contains private conversations **and live installation credentials**. Keep it on independently mounted storage and keep a recovery copy of its password elsewhere. Do not include it in a release.

## Before the backup

Use a shell in the matching release checkout. Set the prefix and the actual mount point of the independent disk. Check `findmnt` before creating a repository. Run `restic init` once for a **new** repository. For an existing repository use `restic snapshots`. Restic prompts for the password privately. Preserve a copy of the reviewed release source or bundle separately.

```bash
set -euo pipefail
umask 077
prefix="$HOME/leviathan-ai"
cfg="${XDG_CONFIG_HOME:-$HOME/.config}/leviathan-ai"
backup_mount=/path/to/mounted-backup-disk
mountpoint -q "$backup_mount"
findmnt --target "$backup_mount"
export RESTIC_REPOSITORY="$backup_mount/leviathan-archive"
restic init                     # new repository only
```

Confirm that the installation is healthy and the operator has finished all jobs and exports. Close WebUI and stop other writers to manually managed project and model files. Back up separately any owner projects or custom toolchains kept outside the prefix. Retain the installed Ubuntu, CPU, driver and library compatibility information. For an offline recovery also retain dependency caches and the pinned rootless container image. With Research installed, the image can instead be reacquired by its recorded digest.

## Take and verify the snapshot

Run in the same shell. The JSON queries print only unit names and external model paths. The prefix includes WebUI's SQLite database and uploads, the Library's PostgreSQL cluster, and retained workspace checkouts. The XDG directory preserves the installation identity. Files registered outside the prefix are added explicitly. Stop all configured units together and resume them even if backup fails.

```bash
mapfile -t units < <(python3 -c 'import json,sys; print(*json.load(open(sys.argv[1]))["units"], sep="\n")' "$prefix/installed.json")
(( ${#units[@]} > 0 ))
paths=$(mktemp)
python3 - "$prefix" "$cfg" > "$paths" <<'PY'
import json, os, sys
from pathlib import Path
prefix, cfg = map(Path, sys.argv[1:])
assert prefix.is_absolute() and cfg.is_absolute()
models = json.loads((prefix/"config/models.json").read_bytes())
external = [Path(m["path"]) for m in models if not Path(m["path"]).is_relative_to(prefix)]
for path in dict.fromkeys([prefix, cfg, *external]):
    if not path.exists() or path.resolve() != path:
        raise SystemExit("Check the recorded installation and model paths")
    sys.stdout.buffer.write(os.fsencode(path) + b'\0')
PY
(
  trap 'systemctl --user start "${units[@]}"' EXIT
  systemctl --user stop "${units[@]}"
  for u in "${units[@]}"; do
    [[ $(systemctl --user show "$u" -p ActiveState --value) == inactive ]]
  done
  restic backup --tag leviathan-alpha --files-from-raw "$paths"
)
rm -- "$paths"
./verify
restic snapshots --tag leviathan-alpha
restic check --read-data
```

Record the exact successful snapshot ID. A failed or incomplete backup needs investigation. Interrupting a snapshot never establishes a verified recovery point.

## Restore to a fresh, compatible destination

Use the original Unix account name, UID/GID, home, absolute prefix, XDG location and external model paths. Match the OS, CPU instruction support, system libraries and PostgreSQL major version. Keep the old installation available until acceptance. For a different machine or layout, rehearse separately and reconcile compatibility before deployment.

1. Obtain the matching release, verify its identity and run `./install-dependencies` with the original component list. This recreates the signed system dependencies and the per-account build cache required by installation checks.
2. Mount and unlock the backup. Set `RESTIC_REPOSITORY`, `prefix` and `cfg` as above. Set the actual snapshot ID. Restore into a new private staging directory with space for the complete data. The subsequent copy can temporarily need another installation's worth of disk space.
3. Inspect the snapshot paths. Copy only the expected trees and registered model files. Do this under the normal owner account. The example refuses an existing destination; use an empty target rather than merging it with existing user data.

```bash
set -euo pipefail
umask 077
snapshot=REPLACE_WITH_VERIFIED_SNAPSHOT_ID
restic ls "$snapshot" | less
stage=$(mktemp -d "$HOME/.leviathan-restore.XXXXXXXX")
restic restore "$snapshot" --target "$stage" --verify
paths=$(mktemp)
python3 - "$stage" "$prefix" "$cfg" > "$paths" <<'PY'
import hashlib, json, os, sys
from pathlib import Path
stage, prefix, cfg = map(Path, sys.argv[1:])
def restored(path):
    if not path.is_absolute() or path.resolve() != path:
        raise SystemExit("Unexpected destination path")
    src = stage / path.relative_to("/")
    if src.resolve() != src or not src.exists():
        raise SystemExit("Missing or indirect snapshot path")
    return src
identity = json.loads((restored(cfg)/"installation.json").read_bytes())
if (identity["uid"],identity["gid"],identity["prefix"]) != (os.getuid(),os.getgid(),str(prefix)):
    raise SystemExit("Installation identity mismatch")
targets = [prefix, cfg]
for m in json.loads((restored(prefix)/"config/models.json").read_bytes()):
    path = Path(m["path"])
    with restored(path).open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest() != m["sha256"]:
            raise SystemExit("Model digest mismatch")
    if not path.is_relative_to(prefix):
        targets.append(path)
for path in dict.fromkeys(targets):
    if os.path.lexists(path):
        raise SystemExit("Destination exists; preserve it and choose a fresh target")
    sys.stdout.buffer.write(os.fsencode(path) + b'\0')
PY
while IFS= read -r -d '' dest; do
  mkdir -p -- "$(dirname -- "$dest")"
  cp -aT -- "$stage/${dest#/}" "$dest"
done < "$paths"
rm -- "$paths"
```

4. If Research was selected, verify rootless Podman works and load or pull its original image before starting services:

```bash
podman pull docker.io/searxng/searxng@sha256:3ef88db494711025b27edfc1139f172ac0963b9672d4bd207420d929594146a8
```

5. From the matching release checkout run `./install` and `./verify`. The restored configuration supplies the existing owner identity. For boot before desktop login, enable user lingering as described in the [installation guide](installation.md), unlock encrypted storage, reboot and verify again.
6. Sign in with the existing WebUI password. Open a saved chat and its attachments, query a known document, inspect a retained workspace and compare a downloaded artifact hash. Retain staged files, backups and the original disk until these checks pass. If verification reports an incompatible loader, runtime or database, preserve the failure evidence and return to the known-good installation. Never regenerate hashes to silence the error.
