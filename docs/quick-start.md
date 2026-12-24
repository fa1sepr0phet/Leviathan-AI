# Your first Leviathan conversation

Start with the small model on a CPU. You need an ordinary non-root account on Ubuntu 26.04 amd64, a working systemd user manager and internet access for first installation. The basic CPU setup was exercised with 6 vCPUs and 12 GiB RAM. Plan at least 12 GiB of free disk space for the small setup, plus space for your data. Install into a fresh account or unused supported prefix. [Prerequisites, hardware and optional components](installation.md)

Use the [glossary](glossary.md) to look up terms such as *profile*, *token* and *embedding* as you go.

## Clone, install and sign in

```sh
git clone https://github.com/fa1sepr0phet/Leviathan-AI.git
cd Leviathan-AI
git switch --detach refs/tags/v0.1.2-alpha && git rev-parse HEAD
```

Compare the printed commit with the release identity supplied by the maintainer. Before the tag is published, use the reviewed v0.1.2-alpha bundle or choose a published tag explicitly, for example `git switch --detach refs/tags/v0.1.1-alpha`, and follow that version’s guide. Continue only after the intended checkout succeeds:

```sh
python3 -IB lib/payload.py --check
./install-dependencies --components core,workspace
./configure --components core,workspace --models small
./install
./verify
```

The dependency installer reports missing packages and uses sudo for the system packages it needs. Configuration prompts for the local owner email. The installer builds or reuses the pinned CPU runtime, verifies the selected model and creates the owner account. Open **http://127.0.0.1:3000** in a browser on this machine. Use the configured email and the generated password stored privately in `~/leviathan-ai/config/owner-initial-password`. Read it privately and change it in WebUI after sign-in.

Choose **Leviathan AI**, open a new chat and ask “What is a unit test? Give one short example.” A visible reply confirms the browser-to-model path. A plausible example still needs testing before use. If the page or model is unavailable, run `./verify` and consult [service troubleshooting](operations.md).

## Four things to try next

Choose optional components **before configuring a fresh installation**. For all four walkthroughs on one CPU machine, substitute the following two commands for the dependency and configuration commands above, then use the same `./install` and `./verify`. The full optional stack was exercised with 8 vCPUs and 16 GiB RAM; allow about 20 GiB free disk. All walkthroughs can use `small`. Larger generators are optional, and tool-call quality varies.

```sh
parts=core,workspace,research,library,analysis
./install-dependencies --components "$parts"
./configure --components "$parts" --models small
```

**Research.** Requires `research`, which includes Workspace and uses rootless Podman. In a fresh Leviathan Research chat, put the public destination on the first line. Ask the assistant to cite the page and compare its answer with the cited passage. Ordinary HTML retrieval needs no renderer. Explicitly add `render` at installation for supported JavaScript rendering.

```text
Public URL: https://docs.python.org/3.12/library/sqlite3.html
According to this page, how should I pass values to a SQL query? Cite the documentation.
```

**Library.** Requires `library`, which installs MiniLM embeddings and local PostgreSQL/pgvector. Write a short text file containing this fictional exhibit label: “In the imaginary Cloudberry Museum, the clockwork whale wears a violet scarf.” Upload the file through WebUI to a private knowledge collection. Attach that collection to a Leviathan Library chat and ask “What color scarf does the museum’s clockwork whale wear? Quote the exhibit label.” The generator writes the answer; the local encoder helps retrieve the passage. Confirm the cited file and its words.

**Developer.** The default `workspace` component is sufficient. From the source clone use an unused project directory:

```sh
( set -e; dest="$HOME/leviathan-ai/phase10/workspace/fee-demo"; mkdir -m 700 "$dest"; cp examples/fee/fee.py examples/fee/test_fee.py "$dest/" )
```

In a fresh Leviathan Developer chat:

```text
Project: fee-demo
Deliver: fee.py
Read the implementation, run python3 -m unittest discover -v, and deliver the verified source. Report the actual test count and any blocker.
```

The supplied suite has two tests. Inspect their exit status and look for an authenticated file receipt in the workspace record. A source listing in the chat alone does not establish delivery. Workspace tools operate on retained disposable checkouts.

**REA.** Select `analysis` for REA, Ghidra and Android inspection dependencies. Follow the [shipping-fee lab](reverse-engineering.md) to compile a synthetic executable, give Leviathan Workspace only the binary and compare a decompiled boundary with actual outputs. The operator CLI example also works without asking a model to select a tool.

When you are done, consult [operations](operations.md) for starting and stopping services and [backup and recovery](recovery.md) before moving user data.
