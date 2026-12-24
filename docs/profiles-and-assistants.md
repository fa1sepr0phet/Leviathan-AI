# Which assistant should I open?

Choose an **assistant** in Open WebUI for a task. Choose a **profile** when you want control over inference, such as switching between CPU and CUDA or turning the general model’s reasoning mode off. Switching the backend does not change who owns a chat or authorize a tool.

For definitions of *weights*, *inference* and *preset*, see the [glossary](glossary.md).

| What you want | WebUI choice | What to try |
|---|---|---|
| Have a general conversation | Leviathan AI (Core) | Ask for a plain-language explanation. Prefers `unleashed`; no research or workspace tool is assigned. |
| Research current Python documentation | Leviathan Research (Research) | Put `Public URL: https://docs.python.org/3.12/library/sqlite3.html` on the first line. Ask for a cited explanation. Uses WebUI web search and prefers `unleashed`. |
| Find a passage in a long document | Leviathan Library (Library) | Attach the document or private collection and ask for the passage supporting the answer. Retrieval selects excerpts so the whole document need not fit in context. Prefers `unleashed`. |
| Develop a Python change | Leviathan Developer (Workspace) | Name a project, request a small edit, tests and a delivered file. Prefers `developer`. Adding Research gives this preset its scoped documentation tool. |
| Inspect a repository or authorized executable | Leviathan Workspace (Workspace) | Name the project and ask for an inspection. Add Analysis for REA and Ghidra. This preset also prefers `developer`. |
| Work on a CPU-only machine | Start with Leviathan AI and the default `small` installation | The available profiles are `cpu` and `daily`. Workspace presets can fall back to the same small model; reliable multi-step tool use is a separate question. |

## What the router runs

The table shows the output of the installer’s mapping logic at the default configured context of 4,096 tokens. Batch/microbatch are the maximum token batch and its processing subdivision. The two numbers in the CUDA column are the template settings before CPU caps. “Admission” is required free VRAM in MiB with the minimum 1,024 MiB reserve. It is a startup check, not a measurement of model consumption. [Profile materialization](../lib/manage.py) · [Backend arguments](../src/bin/serve.py)

| Profile | Selected weights | Context | KV type | Batch/microbatch on CPU | CUDA batch/microbatch; admission | Use |
|---|---|---:|---|---|---|---|
| cpu | small or q4 | 2,048 small; 4,096 q4 | f32 | 64/32 | CPU only | CPU conversation or control |
| daily | small or q4 | 4,096 | f16 | 64/16 | 64/16; 10,406 with q4 only | General work, larger context than small cpu |
| extended | q4 | 4,096 | f16 | 16/8 | 16/8; 10,782 | Small processing batches; select a larger context explicitly for longer input |
| turbo | q4 | 4,096 | f32 | 128/32 | 128/64; 6,161 | Alternative batching for the same 8B weights |
| precision | q8 | 4,096 | f32 | 128/32 | 128/64; 10,066 | Higher-precision 8B weights |
| unleashed | moe | 4,096 | q8_0 | 128/32 | 2,048/2,048; 11,264 | General MoE, reasoning on with a 512-token reasoning budget |
| unleashed-fast | moe | 4,096 | q8_0 | 128/32 | 2,048/2,048; 11,264 | Same weights and placement, reasoning off |
| developer | coder-moe | 4,096 | q8_0 | 128/32 | 2,048/512; 11,264 | Coding MoE with reasoning mode off and native tool use in the engineering presets |

All contexts use `--context` (1,024–65,536), except small `cpu`, capped at 2,048. A profile called `extended` does not automatically receive a larger window. With no CUDA component, all generators use CPU. The small model and the `cpu` profile always use CPU. Default worker threads are the smaller of four and the available CPU affinity count. On CUDA, default GPU layer count is 99 and the MoE CPU-placement setting is 30 layers. A higher chosen reserve raises admission accordingly. The hardware guide explains why passing the guard cannot guarantee a successful load. [Hardware guide](installation.md)

The first profile emitted for the first selected generator becomes the installation’s boot default and the fallback for every installed preset whose preferred profile is absent. For example, `--models small,coder-moe` starts with `cpu` and gives the engineering presets `developer`. Omitting a component skips its preset or removes its optional tool. A fallback never installs extra weights or grants new capabilities. Compatible installations can list available IDs with `~/leviathan-ai/bin/leviathan models` and switch with `~/leviathan-ai/bin/leviathan switch daily` if that ID is present. [Preset definitions](../manifests/presets.json) · [First-use examples](quick-start.md)
