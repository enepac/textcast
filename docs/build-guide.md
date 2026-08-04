# Textcast build guide

How this application was built, phase by phase, written to be replayable on a fresh machine. Companion docs: flight-recorder.md (what actually happened, incidents included), build-tracker.md (current status and backlog), continuity.md (resuming work in a new chat).

## 0. Design decisions that shaped everything
- Local-first: no APIs, no accounts; the only costs are compute and disk.
- License floor: every shipped component commercial-safe (Apache/MIT/CC0). Model weights are licensed separately from code — check both.
- Long-input strategy: no TTS engine takes a book in one call. Split text into sentence-safe chunks, synthesize per chunk with progress reporting, concatenate in memory, encode MP3 once at the end.
- Gradio over hand-rolled frontend: upload + dropdowns + audio player in ~40 lines.
- Engine-appropriate chunk sizes: 1500 chars generally; 300 for Chatterbox engines (a ~1000-step sampling cap truncates longer chunks — discovered the hard way, see flight recorder incident 4).

## 1. Environment (WSL Ubuntu, Python 3.10 venv)
```bash
sudo apt-get update && sudo apt-get install -y espeak-ng ffmpeg
python3 -m venv tts-env && source tts-env/bin/activate
pip install -r requirements.txt
python -m piper.download_voices en_US-lessac-medium
```
GPU: check `python -c "import torch; print(torch.cuda.is_available())"` from inside WSL (not Git Bash — Windows shells see a Linux venv's activate script but fall back to Windows Python). If False with a "driver too old" warning, the torch build outpaces the driver: this machine (driver 560.94, CUDA <= 12.6) needs a cu12x wheel, e.g. `pip install --force-reinstall torch --index-url https://download.pytorch.org/whl/cu126`.

## 2. Core app (app.py, single file)
Layered bottom-up:
1. Text handling: read_text_file, chunk_text (paragraph split, then sentence split, greedy pack to max_chars).
2. Engines, one synth_* function each returning (audio_float32, sample_rate), all lazy-loaded singletons so models load once: Kokoro (KPipeline, device auto-detect), Piper (PiperVoice.load; synthesize_wav/synthesize compat shim), Chatterbox standard/turbo (shared loader keyed by variant, cache-evicting so 6 GB VRAM never holds both).
3. MP3 export: soundfile wav then ffmpeg -b:a 64k, wav deleted. The MP3 is written to the user's output folder (prepare_output_dir resolves ~, makes it absolute, creates it, and rejects unwritable/non-directory paths with a named gr.Error — called once before the loop so a bad path fails before synthesis), under a collision-safe name from unique_output_path ("chapter.mp3", then "chapter (1).mp3"); the wav intermediate stays in a temp dir and is deleted.
4. convert(): per-file loop over uploads; per-file progress callback mapped onto whole-batch progress ((idx + frac) / total); per-file and batch metrics.
5. Metrics: elapsed via time.perf_counter, RTF = audio_seconds / elapsed, words/min. First runs include model downloads — warm runs only for comparisons.
6. UI: gr.Blocks; multi-file gr.File in, engine dropdown, per-engine voice controls, engine-aware preview button (synthesizes a sentence announcing the voice name), gr.Files out.

## 3. Voice cloning pipeline
- Reference clips live in voices/ as wav/mp3/flac; the picker scans the folder at runtime (Rescan button re-scans), so adding a voice is a file drop, no code.
- Labels come from voices/voices.json (stem -> {country, gender}), displayed "Clara (CA female)"; unlisted files show bare Title-cased stems.
- Sourcing Canadian CC0 clips (get_ca_voices.py): modern `datasets` cannot load Common Voice (script-based). Use a scratch venv: `python3 -m venv cv-env && source cv-env/bin/activate && pip install "datasets==2.21.0" soundfile librosa`, then stream fsicoli/common_voice_17_0 with trust_remote_code=True and a logged-in HF token (accept the repo's terms first). The miner filters accent contains "canad", dedupes by client_id (one clip per contributor — skipping this shipped 6 speakers as 12 files once), requires >= 5 s duration, balances gender buckets.
- Audit gate before shipping any voice (audit_voices.py, needs pip install resemblyzer): pairwise Resemblyzer cosine similarity over a directory; >= 0.85 same speaker, 0.75-0.85 worth a listen; ship only sets with all pairs < 0.75. Run it on candidates BEFORE selection, and on the final set as proof.

## 4. Publication
- `gh repo create textcast --public --source=. --push`; branch rename: `git branch -m master main && git push -u origin main && gh repo edit --default-branch main && git push origin --delete master`.
- Claude project workspace: instructions block (conventions + environment facts), GitHub connector supplying repo files as knowledge (text files only; wav folder excluded for capacity), manual Sync after each push.

## 5. Known benchmarks (chapter-00.txt, 488 words, RTX 3050 laptop)
Piper 14.6x (CPU) | Chatterbox Turbo 1.4x warm (GPU) | Kokoro 2.2x cold, warm unmeasured | Chatterbox standard 0.4x. The app prints exact numbers per conversion.
