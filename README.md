# PO Crosscheck

Offline review of a **purchase order** against the **sales order** and the **quote/proposal**.
A small local language model reads the documents; plain code does every comparison, sum and date check.
Runs on Windows, macOS and Linux, on CPU, with no cloud service and no admin rights.

![workflow](docs/workflow.svg)

## What it catches

| Check | Example finding |
|---|---|
| Quote revision | PO references quote rev 01, quote loaded is rev 02 (and the PO pre-dates rev 02) |
| Line mapping | PO line 1 = SO lines 1 + 2 (bundles found by exact amounts, not by wording) |
| Prices, quantities, unmatched lines | Line on SO not on PO; price differs from quote |
| Tax | PO 3.5% on equipment vs SO 8.25% on everything — explains the whole total gap |
| Dates | SO ships 14 days after the PO due date; beyond the quoted lead time |
| Scope | Quoted installation ($6,000) is on neither PO nor SO, but payment terms depend on it |
| Part numbers | Optional item ordered with a different part number than quoted |
| Payment & delivery terms | Split percentages and triggers; Incoterms; carrier/freight account |
| Terms & conditions | Each side claims its own T&Cs ("battle of the forms") |
| Export classification | Quote EAR99 vs SO 2B999; "TBD" on a line |
| Identifiers | SO doesn't cite the PO; transposed number in a file name; quote number typos |
| Extraction sanity | Any number the model "read" that isn't actually in the PDF text is flagged |

Every finding shows the evidence and the page it came from. Accept or dismiss findings, add notes, export to Excel/Markdown/JSON.

## Download and run (no Python needed)

1. Go to **[Releases](../../releases/latest)** and download the zip for your system
   (`windows-x64`, `macos-apple-silicon`, `linux-x64`).
2. Unzip and start it:
   - **Windows:** double-click `po-crosscheck.exe` (SmartScreen: *More info → Run anyway*).
   - **macOS:** in Terminal, inside the folder, run `xattr -dr com.apple.quarantine .` once, then double-click `Start PO Crosscheck.command`.
   - **Linux:** `./start.sh`
3. Your browser opens at `http://127.0.0.1:8765`. Click **Try the built-in example** to see it work.
4. First time only: **Settings → Download model** (about 2.8 GB) → **Start local model**.

No access to huggingface.co at work? Download the `Q4_K_M` file from
[bartowski/Qwen_Qwen3.5-4B-GGUF](https://huggingface.co/bartowski/Qwen_Qwen3.5-4B-GGUF) elsewhere and copy it into the `data/models` folder next to the app.

## Run from source (any OS with Python 3.10+)

```bash
git clone https://github.com/allenxhsu/po-crosscheck.git
cd po-crosscheck
./start.sh          # macOS / Linux   (Windows: start.bat)
```

Or `pip install .` and run `po-crosscheck`.

With Docker (bundles Ollama and pulls the model): `docker compose up`, then open http://localhost:8765.

## The model

Default: **Qwen3.5-4B, Q4_K_M GGUF** (≈2.8 GB file; runs on an 8 GB laptop on CPU, faster with a GPU).
The app finds any of these automatically, in this order: llama-server on `:8080`, Ollama on `:11434`,
LM Studio on `:1234`, or the llama.cpp runtime bundled in the release zip. Any OpenAI-compatible URL also works.

The model is kept small by giving it two narrow jobs only:

1. **Fill a fixed JSON form** from each document (header, lines, terms), with output constrained to the schema.
2. **Judge whether two clauses mean the same thing** (payment and delivery wording).

Everything else — matching, arithmetic, tax rates, dates, references — is deterministic Python in
[`rules.py`](src/po_crosscheck/rules.py) and [`matching.py`](src/po_crosscheck/matching.py), so a small model can't get the math wrong.
Without any model the app still runs every rule; you just type the fields yourself.

See [docs/MODELS.md](docs/MODELS.md) for alternatives (larger quants, Qwen3.5-9B, NuExtract3) and
[docs/FINE_TUNING.md](docs/FINE_TUNING.md) to specialize the model on your own documents.

## Making it yours: fine-tuning

In step 2 of the app, correct anything the model misread and click **Save corrections as training example**.
Each save becomes a training pair. After ~100 documents:

```bash
po-crosscheck export-training --out training-export   # train.jsonl / valid.jsonl (chat format)
```

Then LoRA-tune with mlx-lm (Mac) or Unsloth (NVIDIA) — see [docs/FINE_TUNING.md](docs/FINE_TUNING.md).

## Command line

```bash
po-crosscheck                                   # open the web app (same as double-click)
po-crosscheck review --po PO.pdf --so SO.pdf --quote Q.pdf --out review.xlsx
po-crosscheck extract SO.pdf --type so          # one document → JSON
po-crosscheck doctor                            # check model setup with a test extraction
po-crosscheck download-model [--repo R --quant Q4_K_M]
po-crosscheck demo | selftest                   # fictional example / installation check
```

`review --fail-on-high` exits non-zero when anything high-severity is found (useful in scripts).

## Privacy

- The web app listens on `127.0.0.1` only and rejects requests from other websites.
- Documents are processed in memory; nothing is uploaded. The only network access is the optional model download.
- Training examples you choose to save stay in the local `data/training-data` folder.
- **Do not commit real customer documents to this repository.** `.gitignore` blocks `*.pdf` outside `tests/`.
  The built-in example and all test data are fictional.

## Limits

- Scanned PDFs need OCR first (`ocrmypdf in.pdf out.pdf`, or Docling). Text PDFs from ERP systems work directly.
- Long proposals are trimmed to the pages with prices and terms (configurable in Settings).
- Findings are a reviewer's checklist, not a legal or tax opinion. Tax and export findings need confirmation by the owners of those topics.

## Development

```bash
pip install -e ".[dev]"
pytest
```

Layout: `pdftext.py` (PDF → page text) · `extract.py` + `llm.py` (model) · `matching.py` + `rules.py` (checks) ·
`server.py` + `web/` (UI, standard library only) · `runtime.py` (find/start/download the model) · `cli.py`.

MIT licensed.
