PO Crosscheck - quick start
===========================

Everything runs on this computer. Documents never leave it.

WINDOWS
  1. Unzip the whole folder somewhere you can write to (e.g. Documents\po-crosscheck).
     Do not run it from inside the zip.
  2. Double-click po-crosscheck.exe. A console window opens, then your browser shows
     http://127.0.0.1:8765
     If SmartScreen says "Windows protected your PC": More info -> Run anyway.
     (The app is not code-signed. If your company blocks unsigned programs, use
     "Run from source" in the README on GitHub, or ask IT to allow it.)
  3. First time only: Settings -> Download model (about 2.8 GB) -> Start local model.
     Next time the model starts by itself.
  4. Close the console window to quit.

MACOS (Apple Silicon)
  1. Unzip. Open Terminal in the unzipped folder and run once:
         xattr -dr com.apple.quarantine .
     (macOS blocks unsigned downloaded programs; this clears the flag for this folder only.)
  2. Double-click "Start PO Crosscheck.command" (or run ./po-crosscheck in Terminal).
  3-4. Same as Windows.

LINUX
  ./start.sh

NO INTERNET TO huggingface.co (common on company networks)?
  Download the .gguf file on another computer, e.g.
  https://huggingface.co/bartowski/Qwen_Qwen3.5-4B-GGUF  (the Q4_K_M file),
  and copy it into the  data/models  folder here. Then click "Start local model".

ALREADY USE OLLAMA?
  ollama pull hf.co/bartowski/Qwen_Qwen3.5-4B-GGUF:Q4_K_M
  The app finds Ollama automatically.

NO MODEL AT ALL?
  The app still works: untick "Use the local model", type or paste the key fields,
  and every math, date, line-matching and reference check still runs.
  Try "Try the built-in example" first to see what it does.

Where things are stored: the  data  folder next to the app (models, settings,
training data you save). Delete the folder to remove everything.
