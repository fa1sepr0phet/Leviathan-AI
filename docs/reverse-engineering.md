# Read a compiled program with Leviathan

Suppose you have the executable for a shipping desk and need to know whether it accepts the last parcel in a bracket. You can inspect its machine code, form a hypothesis, and run that exact input. Leviathan keeps evidence for each step. Use this workflow on software you own or have permission to analyze.

The [glossary](glossary.md) explains the analysis and evidence terms used in the lab.

## Who does what?

**Reverse Engineer Anything (REA)** is a software analysis toolkit. The language model can request tools and explain observations; REA provides structured access to analysis engines. Leviathan integrates it to get evidence such as an artifact identity, a function listing or an excerpt of pseudocode. **Static analysis** examines the file without executing it. **Disassembly** translates instruction bytes to assembly mnemonics. **Decompilation** reconstructs a higher-level approximation. Names, types and even the shape of a conditional can differ from the source. **Dynamic verification** executes specific inputs and records what actually happened. [REA 7.1.0](https://github.com/morluto/rea/tree/rea-agents-7.1.0) · [Ghidra](https://github.com/NationalSecurityAgency/ghidra)

```mermaid
flowchart TD
    O[Owner assigns a project and evidence to collect] --> UI[Developer or Workspace in Open WebUI]
    UI --> W[Workspace service checks owner and project scope]
    W --> J[Bounded offline job with staged project files]
    J -->|JSON-RPC over standard input and output| R[REA tool process]
    R --> G[Ghidra or applicable analysis provider]
    G --> E[Artifact hash and static evidence]
    J -->|Authorized original program and exact arguments| P[Exit status and output]
    E --> V[Check receipts and subject identity]
    P --> V
    V --> D[In-chat evidence or authenticated report download]
```

The inside-job adapter launches REA’s MCP server as a child process and exchanges JSON-RPC messages through pipes. MCP stands for Model Context Protocol. Here it supplies a small set of named tools to one job, with no public MCP listening port. The authenticated owner starts a saved chat with a project declaration. The workspace service checks that scope, prepares a disposable checkout and runs bounded jobs without general network access. Neither a file in the project nor a model-generated instruction can grant access to another project. [Adapter](../src/phase10/bin/inside-job.py) · [MCP stdio transport](https://modelcontextprotocol.io/specification/2025-03-26/basic/transports)

| Input and mode | What this integration can request | Evidence level |
|---|---|---|
| Native executable, e.g. Linux ELF | `artifact` for identity; `procedures` for a listing; `function` or `assembly` for a named routine through Ghidra | Linux x86-64 ELF identification and named-function decompilation exercised in a portable CPU guest. |
| Windows PE and macOS Mach-O | Native static inspection where the installed provider recognizes the file and architecture | Upstream target families. These builds and variants have no portable end-to-end acceptance here. Linux probes require a locally executable subject. |
| Android APK | `android` package inspection. The Analysis installation provisions JADX, its MCP helper and Apktool alongside Ghidra. | Tools provisioned; portable APK analysis and Android execution are unverified. |
| Managed assemblies and JavaScript applications | `managed` and `javascript` inspection requests | Adapter modes exist. Actual coverage depends on the artifact and provider; no portable acceptance claim for these targets. |

Ghidra supplies native disassembly and C-like pseudocode. On Android, JADX helps read compiled Dalvik bytecode as Java-like text, while Apktool helps inspect manifests and packaged resources. Package contents can include both managed code and native libraries. Pick the provider for the part you need to understand. [JADX](https://github.com/skylot/jadx) · [Apktool](https://apktool.org/)

For stripped code, a source-level function name may be unavailable. Start with the artifact and procedure listing. A failed lookup or unsupported format is a limitation to report. [Upstream target matrix](https://github.com/morluto/rea/blob/rea-agents-7.1.0/docs/reference/supported-targets.md) · [Pinned analysis tools](../manifests/analysis.json)

## Shipping-fee lab

This is an original public teaching fixture. It contains no private challenge binary, transcript or source. It needs a C compiler and Python 3 for the independent test. For the Leviathan walkthrough, choose `core,workspace,analysis` during installation. The small generator suffices for checking the platform; getting a model to choose tools reliably is a separate capability. [Installation choices](quick-start.md) · [C source](../examples/shipping-fee/shipping.c) · [Independent black-box tests](../examples/shipping-fee/test_shipping.py)

From the release clone after installation, use a **new** project name. The following Bash block stops if the project already exists. Only the resulting executable goes into the assigned project so you can ask the assistant to work from the binary.

```bash
(
  set -eu
  project="$HOME/leviathan-ai/phase10/workspace/shipping-lab"
  mkdir -m 700 "$project"
  cc -std=c17 -Wall -Wextra -Werror -O0 examples/shipping-fee/shipping.c -o "$project/shipping"
  python3 -B examples/shipping-fee/test_shipping.py "$project/shipping"
  sha256sum "$project/shipping"
)
```

The independent test checks exit code, stdout and stderr for each case. Expected quotes are in cents. Inputs 1, 8, 9, 23 and 24 print 255, 360, 370, 510 and 520 respectively, each with a newline and status 0. Counts 0 and 25 return 2 with empty output; the tests also cover malformed and missing arguments. Compiler and linker differences can change the binary’s SHA-256. Compare receipts with **your** compiled file.

For an exploratory inspection, start a saved **Leviathan Workspace** chat:

```text
Project: shipping-lab
Identify shipping, list its functions, and inspect shipping_fee. State which quantity you think is the last valid one and what evidence would distinguish it from its neighbor.
```

For a reproducible boundary check, start a **fresh** saved chat with the following opening message. Keep the entire Analysis object on one line. Here the owner authorizes the exact probes. The server compares the same artifact SHA-256 across static evidence and execution, checks exit status and stdout, and requires empty stderr and untruncated probe output. A verified hash identifies bytes; it cannot verify an interpretation of the code.

```text
Project: shipping-lab
Analysis: {"path":"shipping","symbol":"shipping_fee","probes":[{"argv":["0"],"exit":2,"stdout":""},{"argv":["24"],"exit":0,"stdout":"520\n"},{"argv":["25"],"exit":2,"stdout":""}],"report":"shipping-report.md"}
Collect the declared analysis report and deliver it. Explain the inclusive upper bound and the limits of the evidence.
```

Use `"report":"chat"` for in-chat evidence. A new relative Markdown filename requests a downloadable report. Inspect the saved workspace record for the authenticated receipt and file digest. Mismatching probes should remain visible. Analysis can finish without rewriting or re-exporting the subject. [Report checks](../src/phase10/bin/analysis_contract.py) · [Workspace and delivery](operations.md)

**What the exercise teaches.** In the guest build Ghidra showed a condition equivalent to `param_1 - 1 < 0x18` on an unsigned parameter. Hexadecimal `0x18` means 24. At 24 the subtraction produces 23 and the test succeeds; at 25 it produces 24 and fails. At zero unsigned subtraction wraps to a large value, which also fails. Reading the constant alone can give the wrong inclusive endpoint. The direct observations for 24 and 25 settle the question for this executable. They say nothing about an unrelated build.

For an operator-side static check from the installed system:

```sh
"$HOME/leviathan-ai/phase10/bin/leviathan-work" inspect shipping-lab artifact shipping
"$HOME/leviathan-ai/phase10/bin/leviathan-work" inspect shipping-lab procedures shipping
"$HOME/leviathan-ai/phase10/bin/leviathan-work" inspect shipping-lab function shipping shipping_fee
```

These local commands exercise the analysis adapter. Chat authorization and report delivery go through the WebUI workflow above.
