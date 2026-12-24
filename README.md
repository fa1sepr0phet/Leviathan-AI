# Leviathan AI

Leviathan turns an Ubuntu computer into a local AI workstation. You can start with a conversation, then give an assistant a specific job: look up a manual, find a passage in your own documents, or test a change in a disposable copy of a project. You interact through Open WebUI in your browser.

A basic model server generates text. Leviathan also connects the model to tools and keeps their results: which file was inspected, what the test runner printed and which artifact you can download. One generator runs at a time. You choose which tools to install and which projects or public queries an assignment may use.

**New here?** Follow [your first conversation](docs/quick-start.md), then explore [model selection](docs/model-selection.md), [profiles and assistants](docs/profiles-and-assistants.md), [the reverse-engineering lab](docs/reverse-engineering.md) or [the design history](docs/design-history.md). The [glossary](docs/glossary.md) explains the terms used throughout these guides.

**Start with CPU Core and Workspace on Ubuntu 26.04 amd64.** Add Library for local document retrieval. In disposable Ubuntu guests, the CPU installation passed owner sign-in, authenticated inference, sandbox tests and private knowledge retrieval. The full optional configuration ran all 12 services, including the offline JavaScript renderer. CUDA placement, APK analysis end to end and autonomous engineering quality have separate validation limits. [Acceptance evidence](docs/validation.md) · [Hardware and model selection](docs/installation.md)

## Install

Original Leviathan code is licensed under Apache-2.0.
The included Open WebUI patch contains upstream code covered by Open WebUI's applicable licenses.
Separately installed software and model weights retain their respective licenses.
[Apache-2.0](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [Open WebUI license](notices/Open-WebUI-LICENSE) · [License history](notices/Open-WebUI-LICENSE_HISTORY) · [Multi-license notice](notices/Open-WebUI-LICENSE_NOTICE)

Use a fresh non-root Ubuntu 26.04 amd64 account with a working systemd user manager. The basic installation uses the CPU and acquires one 398 MB Qwen2.5 model. That model exercises the platform and is a modest conversational model. Select the larger coding model explicitly to evaluate software engineering on suitable hardware.

Clone the public source over HTTPS. For a release installation, check out the tag your maintainer approved and compare the commit with its independently communicated value before running any scripts. The checkout below works from the reviewed v0.1.2-alpha bundle and from GitHub once that tag is published.

```sh
git clone https://github.com/fa1sepr0phet/Leviathan-AI.git
cd Leviathan-AI
git switch --detach refs/tags/v0.1.2-alpha && git rev-parse HEAD
```

Continue from that directory after the commit matches. If the tag is unavailable, stop here or explicitly select a published release such as `git switch --detach refs/tags/v0.1.1-alpha` and use its instructions.

```sh
python3 -IB lib/payload.py --check
./install-dependencies
./configure
./install
./verify
```

`configure` prompts for the local sign-in email. For an unattended configuration supply `--email owner@example.test`. Open the loopback URL, use that email, and retrieve the generated password privately from `~/leviathan-ai/config/owner-initial-password`. Change it in WebUI after sign-in. Each installation has its own owner, router credential and signing key. The installer does not import operator conversations or other private data.

For an offline source transfer, clone the reviewed bundle with `git clone /path/to/Leviathan-AI-v0.1.2-alpha.bundle Leviathan-AI`. First installation still needs the selected upstream dependencies. A registered local model avoids downloading its weights. [Install and configure](docs/installation.md) · [Start, stop and troubleshoot](docs/operations.md) · [Back up and restore](docs/recovery.md)

## Components

| Component | What it does |
|---|---|
| Core | Native CPU inference, optional CUDA offload, one active generator, authenticated switching and streaming, local accounts, SQLite history and persistent WebUI memory. |
| Workspace | Developer and Workspace presets, project discovery and assignment, source reads and edits, bounded offline jobs, verification tied to source revisions, retained checkpoints, private file or archive delivery and operator task controls. |
| Research | Rootless SearXNG and controlled public HTTPS retrieval with source attribution. An optional offline Firefox worker renders a bounded copy of a page. |
| Library | Local document extraction, MiniLM CPU embeddings, private PostgreSQL/pgvector, knowledge collections and a synthetic, verified engineering reference. |
| Analysis | Reverse Engineer Anything (REA) connects the assistant to Ghidra and Android analysis tools through a private process inside the sandbox. Inspect an owned program, compare pseudocode with observed behavior, and request a report tied to its SHA-256. [Try the shipping-fee lab](docs/reverse-engineering.md). |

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

Inference and local document processing run on the workstation. The supplied WebUI configuration disables its listed analytics, OpenTelemetry and update checks. Installation contacts dependency and model hosts; authorized research sends queries and requests to external services. Those services have their own logging policies. [WebUI settings](manifests/webui.json)

Port 8080 is the authenticated host-loopback router. WebUI's tool connections use private sockets and namespace-local relays. Do not publish either port or bind them to an external address. [Architecture and operations](docs/operations.md) · [Security and privacy](SECURITY.md)

## Choose an assistant or profile

A **model** is a set of learned weights. A **quantization** is a representation of those numbers that changes how much memory they use and can affect answers. The same model can therefore have several files. An **inference profile** tells the router how to run one file. An **assistant preset** combines a profile with instructions, tools and permissions in WebUI.

| Model | Installer choice | Why choose it |
|---|---|---|
| Qwen2.5-0.5B-Instruct | `small`, Q4_K_M | First conversation and CPU installation check |
| Qwen3-8B | `q4`, Q4_0 or `q8`, Q8_0 | General dense model at two precisions; requires matching local weights |
| Qwen3-30B-A3B | `moe`, Q4_K_M | General conversation and reasoning using a sparse model |
| Qwen3-Coder-30B-A3B-Instruct | `coder-moe`, Q4_K_M | Bounded coding and tool-assisted work |
| all-MiniLM-L6-v2 | F16, included with Library | Finds related text in local documents; produces vectors |

| WebUI preset | Preferred profile | Intended use |
|---|---|---|
| Leviathan AI | `unleashed` | General local conversation |
| Leviathan Research | `unleashed` | Scoped public search and documentation retrieval |
| Leviathan Developer | `developer` | Source changes, tests and verified deliveries |
| Leviathan Workspace | `developer` | Authorized repository work and optional binary analysis |
| Leviathan Library | `unleashed` | Local documents and private knowledge collections |

The installer creates presets for the selected components. When a preferred profile is absent, the preset uses the installation's first configured profile. On the default small installation this is `cpu`. Selecting Developer in this configuration does not install the 30B coding model. The model table lists the requirements for the other profiles. [Model and component mapping](docs/installation.md)

## Engineering and learning limits

Use local models for bounded assignments. Check the current source revision, run independent behavioral tests and inspect the delivery receipt. In earlier screening, three models failed to complete engineering assignments reliably end to end. One correct repair earned no delivery credit. No profile carries a guarantee of autonomous engineering accuracy.

The Library can retrieve a verified synthetic engineering example for Developer. Retrieval changes the context supplied at inference time. The alpha has no supervised training command, fine-tuning pipeline or shipped private training dataset. Parameter-efficient training and any accuracy gain from it remain experimental.

## Use the workstation

**Development.** Copy an authorized project into `~/leviathan-ai/phase10/workspace/`. In a new Leviathan Developer chat, begin with `Project: project-name` on its own line, then describe the change and required verification. Use `Projects: primary, shared/library` for related roots. Request a verified patch or source archive when needed. The Workspace record link on a saved chat shows tool output and delivery information. [Runnable synthetic project](examples/README.md)

**Research.** Select Leviathan Research. Put `Public URL: https://docs.python.org/3.12/` or `Public search: Python 3.12 sqlite3 documentation` on an opening line and describe the question below it. Ordinary approved retrieval stays within the trusted assignment. Source content is untrusted. The sandbox has no general internet connection.

**Knowledge and memory.** With Library installed, upload a document through WebUI and associate it with a private knowledge collection. Use Leviathan Library for retrieval. With Workspace and Library selected together, the installer attaches a private collection seeded with the published engineering example to Developer. Use WebUI's personalization controls for saved memory. No private learning dataset is distributed.

**Binary analysis.** With Analysis installed, put the authorized binary in a project, choose Leviathan Workspace or Developer, and request the artifact identity, named function or a bounded behavior check. For a read-only, evidence-based report specify `Project: example` followed by `Analysis: {"path":"program","symbol":"main","report":"chat"}` on the next line. A relative Markdown filename in the report field requests delivery. Inspect source hashes and actual observations before accepting an interpretation.

**Operations.** Use `~/leviathan-ai/bin/leviathan status`, `models`, or `switch PROFILE`. Use `./update --dry-run` to assess a reviewed local checkout. Use `./uninstall --dry-run` to inspect the affected services. Uninstall retains the application state, weights, projects and exports. [Service management, recovery and troubleshooting](docs/operations.md)

## Review and contributions

Use synthetic projects in issues and tests. Reproduce behavior on an identified commit, run the lightweight tests and include actual evidence. Changes to permissions, egress, artifact publication or lifecycle verification require focused regression tests. Proposed changes to WebUI must preserve its branding and notices. Report sensitive issues privately. [Release checklist](docs/checklist.md) · [Changelog](CHANGELOG.md) · [Third-party terms](THIRD_PARTY_NOTICES.md) · [Original code license](LICENSE)

### Verifying a distribution

Compare the commit or bundle digest with the publisher's independently communicated value before executing a release script. Run `python3 -IB lib/payload.py --check` to validate payload contents. If verification encounters an unexpected file, use a fresh clone of the reviewed revision. Owner initialization and optional Library seeding use the private, service-identified WebUI socket. An identity mismatch stops installation and leaves the browser binding unchanged. [Security and contributor checks](SECURITY.md)
