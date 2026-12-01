# Specializing the model on your documents

The model only has to do one narrow thing well: turn your PO / SO / quote layouts into the fixed JSON form.
That makes a small LoRA fine-tune very effective — tens to a few hundred corrected examples go a long way.

## 1. Collect examples while you work

In the app, after a document is read, fix anything wrong in step 2 and click
**Save corrections as training example**. Each save stores the exact text the model saw plus your corrected JSON in
`data/training-data/<po|so|quote>.jsonl`. Saving the same file again replaces the earlier pair.

Keep the training data on your own machine; it contains real document text.

## 2. Export

```bash
po-crosscheck export-training --out training-export
# -> training-export/train.jsonl, training-export/valid.jsonl  (chat "messages" format)
```

## 3a. Train on a Mac (Apple Silicon) with mlx-lm

```bash
pip install mlx-lm
mlx_lm.lora --model Qwen/Qwen3.5-4B --train --data training-export \
  --iters 600 --batch-size 1 --num-layers 16 --learning-rate 1e-4
mlx_lm.fuse --model Qwen/Qwen3.5-4B --adapter-path adapters --save-path po-model-fused
```

Requires an mlx-lm version that supports the Qwen3.5 architecture. A 4B LoRA fits comfortably in 32–48 GB of unified memory.

## 3b. Train on an NVIDIA GPU with Unsloth or PEFT

Use the same `train.jsonl` with any chat-format SFT script (Unsloth, TRL `SFTTrainer`). LoRA rank 8–16 is enough for
this task. Pascal-era cards (GTX 10-series) lack fast bf16/tensor cores; prefer a newer GPU or the Mac.

## 4. Convert to GGUF and use it

```bash
python llama.cpp/convert_hf_to_gguf.py po-model-fused --outfile po-model-f16.gguf
llama.cpp/build/bin/llama-quantize po-model-f16.gguf po-model-Q4_K_M.gguf Q4_K_M
```

Copy `po-model-Q4_K_M.gguf` into `data/models` (remove the old file or it may be picked first), then
**Start local model**. Run `po-crosscheck doctor` to confirm.

## Measure, don't guess

Hold back a few corrected documents, run `po-crosscheck extract` on them before and after tuning, and compare
against your saved JSON. Field-level accuracy on part numbers, prices and dates is what matters.
