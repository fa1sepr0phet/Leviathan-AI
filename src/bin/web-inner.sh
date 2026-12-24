#!/bin/sh
set -eu
P=@ROOT@
/usr/bin/socat TCP4-LISTEN:8080,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:$P/runtime/ipc/api/s.sock &
IPC=@ROOT@/phase10/ipc
/usr/bin/socat TCP4-LISTEN:8831,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:$IPC/ui/research.sock &
/usr/bin/socat TCP4-LISTEN:8832,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:$IPC/embedding/s.sock &
/usr/bin/socat TCP4-LISTEN:8833,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:$IPC/documents/extract.sock &
/usr/bin/socat TCP4-LISTEN:8834,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:$IPC/workspace/tools.sock &
exec "$P/runtime/webui-0.14.0/bin/python" -m uvicorn leviathan_webui_receipts:app --uds "$P/runtime/ipc/web/s.sock" --no-access-log --log-level warning
