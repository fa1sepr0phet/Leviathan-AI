"""Seed one public example in a new installation's private engineering collection."""

import hashlib
import json
from pathlib import Path
import requests
from manage import ROOT, save


def seed(p, c, account):
    record = p / "config/engineering-collection.json"
    s = requests.Session()
    s.trust_env = False
    s.headers["Authorization"] = "Bearer " + account["token"]

    def post(path, **kw):
        r = s.post(
            "http://127.0.0.1:3000/api/v1" + path,
            timeout=120,
            allow_redirects=False,
            **kw
        )
        if not r.ok:
            raise RuntimeError(
                "Knowledge setup failed at "
                + path
                + " (HTTP "
                + str(r.status_code)
                + ")"
            )
        return r.json()

    if record.exists():
        state = json.loads(record.read_bytes())
    else:
        col = post(
            "/knowledge/create",
            json=dict(
                name="Leviathan engineering references",
                description="Private collection seeded with the published fee example.",
                access_grants=[],
            ),
        )
        if col["user_id"] != account["id"]:
            raise ValueError("Collection owner mismatch")
        state = {"collection": col["id"], "name": col["name"]}
        save(record, state)
    data = (ROOT / "examples/engineering.md").read_bytes()
    if "file" not in state:
        file = post(
            "/files/?process_in_background=false",
            files={"file": ("engineering.md", data, "text/markdown")},
        )
        state["file"] = file["id"]
        save(record, state)
    check = s.get(
        "http://127.0.0.1:3000/api/v1/knowledge/" + state["collection"], timeout=30
    ).json()
    if not any(f["id"] == state["file"] for f in (check.get("files") or [])):
        post(
            "/knowledge/" + state["collection"] + "/file/add",
            json={"file_id": state["file"]},
        )
    hits = post(
        "/retrieval/query/collection",
        json=dict(
            collection_names=[state["collection"]],
            query="integer handling fee boundary test",
            k=1,
            hybrid=False,
        ),
    )
    pin = hashlib.sha256(data).hexdigest()
    if not any(
        m.get("file_hash") == pin and m.get("file_id") == state["file"]
        for m in hits["metadatas"][0]
    ):
        raise ValueError("Seed retrieval verification failed")
    model = s.get(
        "http://127.0.0.1:3000/api/v1/models/model?id=leviathan-developer", timeout=30
    ).json()
    spec = {
        k: model[k]
        for k in (
            "id",
            "base_model_id",
            "name",
            "meta",
            "params",
            "is_active",
            "access_grants",
        )
    }
    spec["meta"]["knowledge"] = [
        {"type": "collection", "id": state["collection"], "name": state["name"]}
    ]
    post("/models/model/update", json=spec)
    return {
        "LEVIATHAN_KNOWLEDGE_FILES": json.dumps(
            {state["file"]: ["engineering.md", pin]}
        ),
        "LEVIATHAN_KNOWLEDGE_ID": state["collection"],
    }


if __name__ == "__main__":
    import sys

    print(json.dumps(seed(Path(sys.argv[1]), {}, json.load(sys.stdin))))
