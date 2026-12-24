# Leviathan glossary

If you are choosing something in the WebUI menu, start with **assistant preset**. If you are deciding what fits on your computer, start with **weights**, **quantization** and **VRAM**.

## Models and installation

| Term | Meaning |
|---|---|
| Large language model (LLM) | A model trained on sequences of tokens. A chat model uses the conversation so far to generate a reply one token at a time. |
| Parameters and weights | The learned numbers that shape a model’s behavior. A model file stores these numbers along with information the runtime needs to interpret them. |
| Dense model | A model that uses the same set of network layers for every token. |
| Mixture of experts (MoE) | A model with alternative subnetworks called experts. In an expert layer, an internal router selects a few of them for each token. All experts still need storage, even when only a few are active at once. |
| Quantization | Storing weights with fewer bits to reduce memory use. This can affect answers. Two files labeled Q4 can encode numbers differently. |
| GGUF | A file format used by llama.cpp to load weights and metadata, including how to interpret tokens. Leviathan checks the identity of the specific GGUF file selected during installation. |
| CPU, GPU and VRAM | The CPU uses system RAM. A discrete GPU has its own memory, called VRAM. Hybrid placement puts parts of a model on each processor when the whole workload would be too large for the GPU. |

See [model selection](model-selection.md) for the actual files and memory budgets.

## Running a conversation

| Term | Meaning |
|---|---|
| Inference | Using existing weights to produce an answer or an embedding. Sending a message does not train the model. |
| Runtime | The software that loads a model and performs its calculations. Leviathan uses llama.cpp for local generation. |
| Token and tokenizer | The tokenizer converts text into units the model can process. One word can take several tokens, and punctuation can take a token too. |
| Context window | The token space available for instructions, messages, tool results and the reply. A long document can leave little room for an answer. |
| Prompt processing (prefill) and generation | First the runtime reads the input. It then produces output tokens in sequence. These stages can run at different speeds. |
| Key/value (KV) cache | Working memory for attention calculations from earlier tokens. Keeping these results saves recomputation when generating the next token. |
| Inference profile | A named recipe for running weights, including placement, context size and sampling. The platform’s authenticated router switches between installed profiles. |
| Assistant preset | The WebUI choice that combines a profile with instructions and selected tools. Two assistants can use the same weights but have different jobs. |
| Tool call | A structured request from the model to a program. The request might ask to run a test; the returned exit status and output tell you what happened. |

See [profiles and assistants](profiles-and-assistants.md) for examples of both types of menu choice.

## Finding information

| Term | Meaning |
|---|---|
| Embedding | A list of numbers representing text. The Library compares a question’s embedding with embeddings of stored passages to find related material. |
| Vector index | A structure that helps search a collection of embeddings for close matches. A close match still needs to be checked against the question. |
| Retrieval-augmented generation (RAG) | Finding useful passages and supplying them to the generator alongside the question. Uploading a document can change what an assistant can look up without changing its weights. |
| Knowledge collection | A named group of documents available for retrieval. Attaching a collection gives a chat a particular set of sources to consult. |
| Citation | A reference that lets you check a claim against its source. Open the page or passage to see whether it supports the answer. |

Try the fictional exhibit label in the [Library walkthrough](quick-start.md).

## Inspecting software and evidence

| Term | Meaning |
|---|---|
| Artifact and SHA-256 | An artifact is a particular file, such as an executable or delivered report. Its SHA-256 digest lets you compare its bytes with those of a reference copy. It does not tell you what the program does. |
| REA and Ghidra | Reverse Engineer Anything (REA) is the tool integration. It can ask Ghidra, a software analysis suite, to identify functions and produce disassembly or pseudocode. |
| Model Context Protocol (MCP) and stdio | MCP defines how a client asks a tool server to perform an operation. Leviathan’s REA adapter communicates with a child process through standard input and output inside a sandbox. |
| Static analysis | Inspecting a file without running it, for example to identify its format or list its functions. |
| Disassembly and decompilation | Disassembly expresses machine instructions as assembly language. Decompilation uses those instructions to infer higher-level pseudocode. The inferred text can differ from the original source. |
| Dynamic verification or probe | Running a specific input and recording what happens. Testing the last allowed quantity and the next one can settle a disputed boundary. |
| Sandbox and disposable checkout | A sandbox limits what a process can access. A disposable checkout gives a job a working copy so edits can be tested while the owner’s original files stay intact. |
| Receipt | A record produced by the platform for an operation. A delivery receipt identifies the exported bytes and how the owner can retrieve them. A model’s claim that it delivered a file is insufficient evidence. |

Follow the [shipping-fee lab](reverse-engineering.md) to compare a decompiler’s output with an observed result.
