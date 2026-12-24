# Why Leviathan is built this way

## From inference experiments to a workstation

Leviathan began with a lower-level question: what does it take to run a language model locally and show that the output came from the intended computation? Early work explored assembly implementations and bare-metal inference in virtualized QEMU/KVM experiments. Native inference comparisons and quantization experiments followed. Those experiments are part of the project’s history. Installing the current platform uses Ubuntu and upstream llama.cpp.

The engineering goal changed from demonstrating inference to operating a workstation. A local browser session needs an account, saved conversations and a predictable way to select weights. The project adopted Open WebUI and an authenticated router. Keeping one generator active allows multiple profiles to share limited VRAM. A separate small embedding process keeps local document search available without switching the generator.

Adding tools introduced a different problem: a plausible answer can describe work that never happened. Disposable checkouts protect original files. Sandboxed commands produce actual exit status and output. Verification is tied to the revision that was inspected; authenticated delivery receipts identify the bytes a user can retrieve. Research has a restricted public retrieval service so ordinary development jobs can stay offline. These are design choices about what evidence to trust. [Architecture and everyday use](../README.md) · [Service boundaries](operations.md)

## What the engineering screening measured

A historical screening used three assignments with the same requirements, independent grading and delivery rules. The corrected tool-contract campaign used 32,768 context tokens, at most 8,192 new tokens per response and 120 minutes per assignment. Scores below are official delivered-artifact scores for that 45-point subset. They are neither percentages nor full-suite grades.

| Model and precision | Bug repair /20 | Feature /15 | Test engineering /10 | Total /45 |
|---|---:|---:|---:|---:|
| Qwen3-Coder-30B-A3B-Instruct Q4_K_M | 0 | 0 | 10 | 10 |
| Nanbeige4.3-33B Q6_K | 0 | 0 | 0 | 0 |
| Qwen3.8-27B Q6_K | 0 | 0 | 0 | 0 |

Delivery and engineering correctness answered different questions. Independent checking of Qwen3.8’s retained bug-repair checkout earned **16/16 automated diagnostic points**. It failed to finish its testing and delivery workflow within the conditions, so its official score for that assignment remained zero. An earlier tool-contract version gave the control **18/45**; changes to editing and expected-exit-status handling prevent pooling those scores.

The coding control stayed installed because it already worked with the router and tools, performed well on the bounded test-writing assignment, and neither challenger demonstrated more reliable end-to-end delivery. A small suite, time limits, CPU/GPU placement, quantization and the agent’s tool behavior all constrain that conclusion. The screening establishes what these configurations delivered under those conditions. It does not rank the model families for every task or qualify the control as an autonomous engineer.

## What carried forward

The migration and release work preserved existing evidence and turned machine-specific paths, identities and placements into installation choices. The portable CPU install, reboot and recovery checks are measured results. Physical CUDA portability, broader binary-format coverage and possible future adapter training remain separate questions. The release uses a synthetic verified example for retrieval. Retrieving a lesson supplies context at inference time; teaching the neural network would require separately trained and evaluated parameters. [Portable validation](validation.md) · [Upstream model descriptions and local selection](model-selection.md)
