# Third-party notices

The [Apache-2.0 license](LICENSE) covers original Leviathan AI code, installation scripts, service orchestration and documentation. Third-party material retains its own licenses, copyright notices and disclaimers, including when it appears as context in a Leviathan patch. Installation retrieves dependencies directly from their publishers or the signed Ubuntu archive. This repository contains no model weights, vendor executables, private adapters trained on user data, GPU firmware or driver modifications.

| Component | Version or pin | Applicable terms and distribution |
|---|---|---|
| llama.cpp | fc35562ba46fbbf8e30cac85edbb39642c37d248 | MIT with separate vendored notices. Compile locally from the pinned source archive. |
| Open WebUI | 0.14.0 | The installer obtains the upstream wheel. The source release ships a [local patch](patches/open-webui-0.14.0.patch) containing upstream material. Its applicable [license](notices/Open-WebUI-LICENSE), [license history](notices/Open-WebUI-LICENSE_HISTORY) and [multi-license notice](notices/Open-WebUI-LICENSE_NOTICE) accompany the patch. |
| SearXNG | docker.io/searxng/searxng@sha256:3ef88db494711025b27edfc1139f172ac0963b9672d4bd207420d929594146a8 | AGPL-3.0-or-later for SearXNG. The container also includes other packages under their own licenses. Pull the digest directly. Review source-offer obligations before mirroring a container or providing a modified network service. |
| REA | rea-agents 7.1.0 | MIT for REA-authored material. Upstream npm archive includes its third-party notices, dependency shrinkwrap and licenses. Only its bounded analysis adapter is exposed. |
| Ghidra | 12.2 PUBLIC, 20261016 | Apache-2.0 for Ghidra, separately identified bundled libraries and notices. Download the upstream release. |
| Android static analysis | JADX 1.5.7, jadx-headless-mcp 0.8.0 and Apktool 3.0.3 | Apache-2.0 for each project, with additional bundled dependencies and notices. The installer fetches pinned upstream releases. |
| PostgreSQL and pgvector | PostgreSQL 18.x, pgvector 0.8.x | PostgreSQL License. Signed Ubuntu packages are extracted privately. Capture installed Debian package revisions on the target. |
| Python | CPython 3.12.12, python-build-standalone build 20251014 | PSF license and bundled third-party licenses in the interpreter archive. |
| WebUI Python dependencies | 183 exact wheels | See manifests/webui.lock for hashes and manifests/python-licenses.json for per-distribution terms and upstream license-file paths. Preserve the installed distributions' notices. |
| Offline renderer | Playwright 1.60.0, Playwright-patched Firefox 150.0.2, revision 1522 | Apache-2.0 for Playwright, MPL-2.0 and third-party notices for Firefox. Direct upstream acquisition. Wheel pins are in manifests/render.lock and the Linux browser pin and independent tree digest are in manifests/renderer.json. |
| Node.js | 24.24.0 | MIT plus third-party terms retained in the official archive. |
| Qwen models | See manifests/models-v1.json | Apache-2.0 for the selected Qwen2.5 and Qwen3 checkpoints; retain upstream notices when separately sharing weights. GGUF conversions have separate provenance. |
| MiniLM | all-MiniLM-L6-v2, F16 conversion | Apache-2.0 base model and separately pinned distributor in the model manifest. |
| NVIDIA | Operator-provided driver and optional CUDA toolkit | NVIDIA's applicable license agreements. No binaries, patches, overclocking settings or kernel modules distributed. |
| Ubuntu utilities | Ubuntu 26.04 repositories | Component-specific licenses, including Bubblewrap (LGPL-2.0-or-later), Podman (Apache-2.0), GCC (GPL with applicable runtime exceptions), OpenJDK (GPL-2.0 with Classpath exception) and Poppler (GPL). Exact package versions and copyright records are provided by dpkg on the target. |

### Open WebUI patch attribution

Open WebUI v0.14.0 attributes the earliest material to Timothy Jaeryang Baek and the current license names Open WebUI Inc. The upstream multi-license notice assigns terms by contribution history:

- **MIT** for contributions before `a76068d69cd59568b920dfab85dc573dbbb8f131`.
- **BSD-3-Clause** from that commit through `60d84a3aae9802339705826e9095e272e3c83623` inclusive.
- **Open WebUI License** for material contributed or modified after that boundary.

The installer preserves the Open WebUI name, logos, About screen and upstream notices across its component selections. Leviathan names identify its own assistants and workspace functions. Leviathan claims no endorsement from Open WebUI or its contributors. Anyone changing upstream branding should consult the conditions and exceptions in the pinned license. [Upstream license](https://github.com/open-webui/open-webui/blob/f8e9e6cef585b4bb83029d717ac4bef47ddb2a28/LICENSE) · [Upstream history](https://github.com/open-webui/open-webui/blob/f8e9e6cef585b4bb83029d717ac4bef47ddb2a28/LICENSE_HISTORY) · [Upstream multi-license notice](https://github.com/open-webui/open-webui/blob/f8e9e6cef585b4bb83029d717ac4bef47ddb2a28/LICENSE_NOTICE)

### Scope of redistribution

This source bundle excludes LLM weights, Firefox binaries, SearXNG container images, proprietary NVIDIA components, preinstalled virtual machines and offline third-party dependency caches. Distributing any of these in a future package requires a separate review of the exact artifacts, bundled dependencies, notices and applicable source-availability obligations.

Review component provenance at the pinned sources. [llama.cpp](https://github.com/ggml-org/llama.cpp/tree/fc35562ba46fbbf8e30cac85edbb39642c37d248) · [REA 7.1.0](https://github.com/morluto/rea/releases/tag/rea-agents-7.1.0) · [Ghidra](https://github.com/NationalSecurityAgency/ghidra/releases/tag/Ghidra_12.2_build) · [pgvector](https://github.com/pgvector/pgvector/blob/v0.8.1/LICENSE) · [Qwen2.5 model card](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct) · [MiniLM model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)

Before mirroring any third-party artifact, review its complete distributed license texts, including transitive libraries, fonts, notices and corresponding-source requirements. No permission to use upstream trademarks for endorsement is granted.

The clean-install inventories record [REA transitive packages](docs/rea-dependencies.json), [container Python distributions](docs/container-python.json) and [selected Ubuntu packages](docs/ubuntu-packages.tsv). The verified commander 2.0.0 package README and socksio 1.0.0 wheel LICENSE contain the MIT grant. Their metadata inventories retain their original missing or unknown identifiers. The SearXNG image uses a stripped Void Linux base. Its Python list covers only Python packages. Resolve remaining transitives before redistributing vendor binaries or images. [JADX license](https://github.com/skylot/jadx/blob/v1.5.7/LICENSE) · [JADX MCP license](https://github.com/1013503897/jadx-headless-mcp/blob/v0.8.0/LICENSE) · [Apktool license](https://github.com/iBotPeaches/Apktool/blob/v3.0.3/LICENSE.md)
