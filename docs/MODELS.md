# Choosing and running the model

The app talks to any **OpenAI-compatible** server (`/v1/chat/completions`). It asks for JSON constrained
to a schema when the server supports it (llama.cpp, Ollama, LM Studio, vLLM all do) and falls back gracefully if not.

## Recommended

| Model | File size | RAM needed | Use |
|---|---|---|---|
| **Qwen3.5-4B Q4_K_M** (default) | ~2.8 GB | 8 GB | Good extraction on any laptop, CPU is fine |
| Qwen3.5-4B Q8_0 | ~4.6 GB | 12–16 GB | Slightly more accurate reading of dense tables |
| Qwen3.5-9B Q4_K_M | ~5.5 GB | 16 GB | Better judgment on payment/delivery wording |
| NuExtract3 (4B, extraction-specialized) | 2.8–4.6 GB | 8–16 GB | Use with llama-server and prompt style `nuextract` |

Change the model in **Settings** (repository + quantization → Download model), or point the app at a server you run yourself.

## Ways to run it

**Built in (release zips):** the zip contains a CPU build of llama.cpp. Settings → *Download model* → *Start local model*.
Any `.gguf` you put in `data/models` is used.

**Ollama** (Windows/macOS/Linux installer):
```bash
ollama pull hf.co/bartowski/Qwen_Qwen3.5-4B-GGUF:Q4_K_M
```
The app detects Ollama on port 11434 and picks the Qwen model automatically.

**llama.cpp** (`brew install llama.cpp`, `winget install llama.cpp`, or a release zip):
```bash
llama-server -hf bartowski/Qwen_Qwen3.5-4B-GGUF:Q4_K_M -c 32768 --jinja --port 8080
```

**NuExtract3** (needs llama-server, which passes the extraction template through `chat_template_kwargs`):
```bash
llama-server -hf numind/NuExtract3-GGUF:Q4_K_M -c 32768 --jinja --port 8080
po-crosscheck doctor --profile nuextract
```
If `doctor` fails with NuExtract, switch Settings → Prompt style to `generic`.

**Air-gapped computers:** copy the `.gguf` file in on a USB drive into `data/models`. Nothing else needs the internet.

## Speed expectations (CPU only)

A 2-page PO is roughly 1–2k tokens in and a few hundred out: typically under a minute on a modern laptop CPU
with the 4B Q4 model, seconds with a GPU or Apple Silicon. Long proposals are trimmed to the commercial pages
(Settings → characters sent to the model).

## Check your setup

```bash
po-crosscheck doctor
```
Runs a known test extraction and prints PASS, or what went wrong.
