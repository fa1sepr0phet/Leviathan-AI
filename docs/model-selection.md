# Choosing a model that fits

If this is your first installation, pick `small`. Its download is about 398 MB. It lets you find out whether sign-in, inference and switching work before committing disk or GPU memory to a larger model. For a workstation with room for one large model, choose `moe` for general reasoning or `coder-moe` for code. Adding Library downloads a separate encoder for document search.

For a short explanation of terms such as *GGUF*, *MoE* and *KV cache*, see the [glossary](glossary.md).

## The six supported artifacts

Sizes below are exact file bytes. All six manifest entries list Apache-2.0. Parameter counts describe the upstream networks. The source links pin the GGUF distributor’s revision or, for locally produced quantizations, the source checkpoint. Each row has its own expected SHA-256 in the [artifact manifest](../manifests/models-v1.json).

| Installer ID and exact model | Architecture and parameters | Weight representation and file size | Why it is here; limits |
|---|---|---|---|
| `small` · Qwen2.5-0.5B-Instruct | Dense decoder, 0.49B total | Q4_K_M · 397,808,192 · [bartowski GGUF](https://huggingface.co/bartowski/Qwen2.5-0.5B-Instruct-GGUF/tree/41ba88dbac95fed2528c92514c131d73eb5a174b) | Small CPU onboarding and integration control. Enough for a first reply; weak evidence for long reasoning or multi-step tool use. Supplies `cpu` and `daily`. |
| `q4` · Qwen3-8B | Dense decoder, 8.2B total | Q4_0 · 4,614,305,120 · [Qwen base](https://huggingface.co/Qwen/Qwen3-8B/tree/b968826d9c46dd6066d109eabc6255188de91218) | The smaller of the two dense 8B representations for general text. Supplies `cpu`, `daily`, `extended`, `turbo`. Register an exact matching local GGUF; this installer has no download URL for it. |
| `q8` · Qwen3-8B | Same dense decoder, 8.2B total | Q8_0 · 8,709,518,688 · [Qwen base](https://huggingface.co/Qwen/Qwen3-8B/tree/b968826d9c46dd6066d109eabc6255188de91218) | Preserves more numerical detail at a higher memory cost. Useful as a precision comparison; higher precision alone cannot establish a better answer. Local registration only. Supplies `precision`. |
| `moe` · Qwen3-30B-A3B | MoE decoder, 30.5B total, 3.3B active per token | Q4_K_M · 18,556,685,824 · [official Qwen GGUF](https://huggingface.co/Qwen/Qwen3-30B-A3B-GGUF/tree/e4d4bafdfb96a411a163846265362aceb0b9c63a) | General-purpose reasoning with a choice of thinking mode. Supplies `unleashed` and `unleashed-fast`. Prefers substantial host memory or GPU offload. |
| `coder-moe` · Qwen3-Coder-30B-A3B-Instruct | MoE decoder, 30.5B total, 3.3B active per token | Q4_K_M · 18,556,689,568 · [Unsloth GGUF](https://huggingface.co/unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF/tree/b17cb02dd882d5b6ab62fc777ad2995f19668350) | Specialization for code and tool calls earned it the engineering role. Supplies `developer`. Check each implementation against independent tests and require a delivery receipt. [Screening evidence](design-history.md) |
| Library dependency · all-MiniLM-L6-v2 | Dense six-layer MiniLM/BERT-family encoder, about 22.7M parameters | F16 · 45,949,216 · [leliuga GGUF](https://huggingface.co/leliuga/all-MiniLM-L6-v2-GGUF/tree/ddf2e25d5b8530422e7b14aa39f33a657ff9aec0) | Maps passages and queries to 384-number vectors for local similarity search. Small enough for a separate CPU process. It cannot generate chat or guarantee that a retrieved passage answers the question. No router profile. |

A dense network uses the same stack of layers for each token; its model card reports total parameters without a separate routed-expert count. Both MoE models route each token to eight of 128 experts. This reduces the work to generate a token, while the full set of experts still needs storage and memory. Counts and intended uses come from the upstream cards. [Qwen2.5](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct) · [Qwen3-8B](https://huggingface.co/Qwen/Qwen3-8B) · [Qwen3 MoE](https://huggingface.co/Qwen/Qwen3-30B-A3B) · [Qwen3-Coder](https://huggingface.co/Qwen/Qwen3-Coder-30B-A3B-Instruct) · [MiniLM](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)

General, Research and Library prefer the general MoE. Workspace and Developer prefer the coding MoE. The dense models can serve any installed preset through the first-profile fallback. Library uses both a generator for the answer and MiniLM for the search. Choose either `small` or `q4` per installation because their aliases overlap. [Profile and preset matrix](profiles-and-assistants.md)

## From a file to an answer

**GGUF** packages tensors with metadata such as architecture and tokenizer information for a compatible runtime. **Quantization** stores groups of weights at reduced precision. Q4 variants target roughly four bits per weight and Q8 roughly eight, with block metadata and some tensors stored differently; two Q4 formats need not be interchangeable. F16 stores half-precision floating-point values. Use the exact manifest artifact when registering weights. [GGUF specification](https://github.com/ggml-org/ggml/blob/master/docs/gguf.md)

**Context** is the token budget shared by instructions, the prompt, retrieved text, tool output and the answer. A token can be part of a word. The key/value (KV) cache holds attention data for earlier tokens; longer context needs more working memory even when the weight file stays the same size. For a long manual, retrieving relevant passages can be more useful than expanding the window. [Installation and context limits](installation.md)

**CPU, GPU and hybrid.** CPU inference reads weights from system RAM. GPU inference can keep layers in fast VRAM. Hybrid inference keeps some layers or experts on the CPU so a larger model can fit, at the cost of host-memory traffic and coordination. Prompt processing can work on many input tokens together. Generation depends on the preceding output token and often spends time moving weights. Peak GPU TFLOPS describe arithmetic under particular precision and utilization assumptions. They cannot predict tokens per second without placement, available bandwidth, batching and context length.

## What fits here?

At the default configured context, the generator refuses to start below these host **MemAvailable** readings: small **2,427 MiB**, q4 **6,448 MiB**, q8 **10,354 MiB**, either MoE **19,745 MiB**. These are admission floors, derived as whole MiB of weights plus the larger of 2,048 MiB or configured context divided by four. The OS, WebUI and other services also need memory. MiniLM runs separately on CPU with three threads, mean pooling and a 2,048-token server context; it is outside the generator admission calculation. [Installer](../lib/manage.py) · [Embedding launcher](../src/phase10/bin/isolate.py)

| Hardware | Practical starting point | Evidence |
|---|---|---|
| CPU only | Small generator; plan for 12 GiB installed RAM and 12 GiB free disk for the basic install. Allow 16 GiB RAM and about 20 GiB free disk for all optional components with small. | Small passed in Ubuntu amd64 CPU guests; MiniLM retrieval passed with Library. Independent portable runtime tests for the larger weights are pending. |
| NVIDIA with substantial VRAM | For one large MoE at short context, 24 GiB VRAM and 32 GiB host RAM are planning estimates. Add the weight file size to the basic disk allowance. | CUDA build path supplied; this configuration has no portable hardware acceptance result. |
| Hybrid CPU/GPU | Historical reference: RTX 3060 with 12 GB VRAM, 128 GB host RAM, CPU-resident experts and a 1,024 MiB VRAM reserve. Start with a short context and check free VRAM before loading. | The predecessor ran hybrid inference. The portable installer uses its own settings; model throughput and fit must be measured on the target. |

For exact CUDA admission per profile, model registration and signed driver prerequisites, see the [profiles](profiles-and-assistants.md) and [installation guide](installation.md).
