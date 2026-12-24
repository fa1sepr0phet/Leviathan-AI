# Leviathan AI

Leviathan runs a private, single-owner AI workstation on Ubuntu. A browser connects to Open WebUI on `http://127.0.0.1:3000`. An authenticated router selects a local llama.cpp profile. The workspace service gives the assistant a disposable checkout in which to edit, compile, run tests and deliver files. The operator keeps the original repository.

This is a private-beta release candidate. Engineering work is judged by observed behavior, independent checks on the current revision and actual delivery receipts. In historical screening of three local models under a fixed budget, none reliably completed assignments end to end. A model can produce a correct repair and still fail its tests or fail to deliver it. Use independent review for consequential changes.

## Install

Use a fresh non-root Ubuntu 26.04 amd64 account with a working systemd user manager. The basic installation uses the CPU and acquires one 398 MB Qwen2.5 model. That model exercises the platform and is a modest conversational model. Select the coding model explicitly for serious development.

From the approved repository clone or private Git bundle:

```sh
cd Leviathan-AI
./install-dependencies
./configure
./install
./verify
```

`configure` prompts for the local sign-in email. For an unattended configuration supply `--email owner@example.test`. Open the loopback URL, use that email, and retrieve the generated password privately from `~/leviathan-ai/config/owner-initial-password`. Change it in WebUI after sign-in. Each installation has its own owner, router credential and signing key. The installer does not import operator conversations or other private data.

For a beta Git bundle provided by the operator, use `git clone --branch main /path/to/Leviathan-AI.bundle Leviathan-AI` before these commands. No public repository address has been assigned. [Detailed setup and hardware matrix](docs/installation.md) · [Validation evidence](docs/validation.md)

## Components

| Component | What it does |
|---|---|
| Core | Native CPU inference, optional CUDA offload, one active generator, authenticated switching and streaming, local accounts, SQLite history and persistent WebUI memory. |
| Workspace | Developer and Workspace presets, project discovery and assignment, source reads and edits, bounded offline jobs, verification tied to source revisions, retained checkpoints, private file or archive delivery and operator task controls. |
| Research | Rootless SearXNG and controlled public HTTPS retrieval with source attribution. An optional offline Firefox worker renders a bounded copy of a page. |
| Library | Local document extraction, MiniLM CPU embeddings, private PostgreSQL/pgvector, knowledge collections and a synthetic, verified engineering reference. |
| Analysis | REA stdio MCP adapter in the job sandbox, Ghidra native inspection, optional Android analysis tooling and evidence-backed analysis reports. |

### Architecture

```mermaid
flowchart LR
  Owner[Local owner] --> UI[Open WebUI]
  UI -->|private socket| R[Authenticated router]
  R --> L[One isolated llama.cpp generator]
  UI --> W[Workspace and consent services]
  W --> J[Disposable offline job]
  J --> A[Owner-scoped verified artifacts]
  UI --> Research[Research relay]
  Research --> Search[Network-isolated SearXNG]
  Search --> E[Restricted public egress]
  Research --> Render[Offline renderer]
  UI --> K[Document extraction and local embeddings]
  UI --> V[PostgreSQL with pgvector over a private socket]
```

Port 8080 is the authenticated host-loopback router. WebUI's tool connections use private sockets and namespace-local relays. Do not publish either port or bind them to an external address. [Architecture and operations](docs/operations.md) · [Security and privacy](SECURITY.md)

## Use the workstation

**Development.** Copy an authorized project into `~/leviathan-ai/phase10/workspace/`. In a new Leviathan Developer chat, begin with `Project: project-name` on its own line, then describe the change and required verification. Use `Projects: primary, shared/library` for related roots. Request a verified patch or source archive when needed. The Workspace record link on a saved chat shows tool output and delivery information. [Runnable synthetic project](examples/README.md)

**Research.** Select Leviathan Research. Put `Public URL: https://docs.python.org/3.12/` or `Public search: Python 3.12 sqlite3 documentation` on an opening line and describe the question below it. Ordinary approved retrieval stays within the trusted assignment. Source content is untrusted. The sandbox has no general internet connection.

**Knowledge and memory.** With Library installed, upload a document through WebUI and associate it with a private knowledge collection. Use Leviathan Library for retrieval. With Workspace and Library selected together, the installer attaches a private collection seeded with the published engineering example to Developer. Use WebUI's personalization controls for saved memory. No private learning dataset is distributed.

**Binary analysis.** With Analysis installed, put the authorized binary in a project, choose Leviathan Workspace or Developer, and request the artifact identity, named function or a bounded behavior check. For a read-only, evidence-based report specify `Project: example` followed by `Analysis: {"path":"program","symbol":"main","report":"chat"}` on the next line. A new relative Markdown filename requests delivery. Inspect source hashes and actual observations before accepting an interpretation.

**Operations.** Use `~/leviathan-ai/bin/leviathan status`, `models`, or `switch PROFILE`. Use `./update --dry-run` to assess a reviewed local checkout. Use `./uninstall --dry-run` to inspect the affected services. Uninstall retains the application state, weights, projects and exports. [Service management, recovery and troubleshooting](docs/operations.md)

## Review and contributions

Use synthetic projects in issues and tests. Reproduce behavior on an identified commit, run the lightweight tests and include actual evidence. Changes to permissions, egress, artifact publication or lifecycle verification require focused regression tests. Proposed changes to WebUI must preserve its branding and notices. Report sensitive issues privately. [Beta checklist](docs/checklist.md) · [Changelog](CHANGELOG.md) · [Third-party terms](THIRD_PARTY_NOTICES.md) · [Original code license](LICENSE)

### Verifying a distribution

Compare the commit or bundle digest with the publisher's independently communicated value before executing a release script. Run `python3 -IB lib/payload.py --check` to validate payload contents. If verification encounters an unexpected file, use a fresh clone of the reviewed revision. Owner initialization and optional Library seeding use the private, service-identified WebUI socket. An identity mismatch stops installation and leaves the browser binding unchanged. [Security and contributor checks](SECURITY.md)
