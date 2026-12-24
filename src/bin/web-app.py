"""Start upstream WebUI with a private listener and process-local configuration."""
import json
import os
from pathlib import Path
import socket

import uvicorn

prefix = Path("@ROOT@")
config = prefix / "config"
runtime = prefix / "runtime"
os.environ.update(json.loads((config / "webui.json").read_bytes()))
os.environ.update(
    DATA_DIR=str(prefix / "conversations"),
    STATIC_DIR=str(prefix / "conversations/static"),
    FRONTEND_BUILD_DIR=str(runtime / "webui-0.14.0/lib/python3.12/site-packages/open_webui/frontend"),
    OPENAI_API_KEY=(config / "api.key").read_text().strip(),
    WEBUI_SECRET_KEY=(config / "ui-signing.key").read_text().strip(),
)
bootstrap = config / "owner-initial-password"
if bootstrap.is_file():
    os.environ["WEBUI_ADMIN_PASSWORD"] = bootstrap.read_text().strip()

# Import the upstream app with its supported configuration. Keep bootstrap
# material out of the executable launch environment and later child processes.
from leviathan_webui_receipts import app
os.environ.pop("WEBUI_ADMIN_PASSWORD", None)
path = runtime / "ipc/web/s.sock"
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
    listener.bind(str(path))
    path.chmod(0o600)
    listener.listen(128)
    uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning")).run(sockets=[listener])
