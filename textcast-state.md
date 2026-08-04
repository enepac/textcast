# Textcast — current state (as of 2026-08-03)

## What it is
Gradio web app converting one or more .txt files to MP3. Batch uploads, per-file and batch speed metrics (elapsed, RTF, words/min), engine-aware voice preview that announces the selected voice by name, ffmpeg MP3 export (64k). Converted MP3s are saved to a user-specified output folder (default `output/`, absolute paths allowed) that is validated and created before any synthesis starts, fillable by a Browse panel rooted at `/mnt` on WSL so every mounted Windows drive is reachable (falling back to the Windows profile, then the home directory) with Desktop/Documents/Downloads/Music quick-jump buttons, plus a "Create this folder" button that creates and confirms the path on the spot while a typed path can still name a new one — typed Windows paths (`C:\Users\suberu\Music`, forward or back slashes) are translated to their /mnt mount. MP3s can live anywhere under the browsable roots because `demo.launch(allowed_paths=...)` declares them at startup (Gradio otherwise refuses to serve a file from outside its sandbox — `InvalidPathError`); a destination outside those roots has to be added there and the app restarted. filenames are collision-safe ("chapter (1).mp3"), so a re-run never overwrites earlier audio. Runs at http://127.0.0.1:7860 via `python app.py` (WSL, venv tts-env).

## Engines and benchmarks (chapter-00.txt, 488 words; RTX 3050 laptop / typical CPU)
- Piper (CPU, en_US-lessac-medium.onnx): 14.6x real-time. Bulk workhorse.
- Chatterbox Turbo (GPU, warm): 1.4x. Default cloning engine.
- Kokoro (GPU): 2.2x cold (includes download/warm-up); warm RTF unmeasured.
- Chatterbox standard (GPU): 0.4x. Highest cloning quality, slow.
Chatterbox engines use 300-char chunks (CHATTERBOX_MAX_CHUNK_CHARS) — larger chunks hit the 1000-step sampling cap and truncate audio. Other engines: 1500-char chunks.

## Voices
- Kokoro built-ins with human labels: Heart, Bella, Nicole (US female), Adam, Michael (US male), Emma (UK female), George (UK male). Known: Heart<->Bella embedding similarity 0.851 (near-twins to the ear; trim one from the label map if it bothers).
- Cloned reference voices in voices/ (CC0, Mozilla Common Voice, Canadian accent), labels from voices/voices.json manifest: Clara, Sophie, Hannah, Grace, Zoe, Maya (CA female); Liam, Noah, Owen, Lucas, Ethan, Carter (CA male). One clip per client_id; audited pairwise-distinct, max similarity 0.72. Drop any wav/mp3/flac into voices/ + one manifest line + Rescan to add a voice.

## Repo contents
app.py (whole app), requirements.txt, README.md (setup, GPU notes, engine table, voice table), get_ca_voices.py (Common Voice miner: accent filter, client_id dedup, gender-balanced buckets; runs in a scratch venv with datasets==2.21.0 against fsicoli/common_voice_17_0 + trust_remote_code — modern datasets cannot load CV), audit_voices.py (Resemblyzer pairwise similarity, optional target-dir arg, Kokoro af_heart/af_bella check), voices/ (12 wavs + voices.json + .gitkeep), .gitignore (envs, candidates/, *.onnx; ca wavs and voices.json force-tracked).

## Environment gotchas (history)
- Torch: driver 560.94 = CUDA <= 12.6. Default pip torch (cu13) fails; chatterbox-tts installed torch 2.6.0+cu124 (works). Any reinstall must stay cu12x.
- Heavy pip installs churned gradio/transformers/numpy twice; regression-check after installs.
- espeak-ng (Kokoro phonemizer) and ffmpeg are apt dependencies. Piper voice via `python -m piper.download_voices en_US-lessac-medium`.
- Chatterbox outputs are watermarked (PerthNet). Harmless warnings at startup: LoRACompatibleLinear deprecation, sdp_kernel deprecation, "Reference mel length" per chunk, onnxruntime GPU-discovery (Piper, benign in WSL).

## Parked optional threads
1. Warm-up pass before timing so first-run metrics are honest; measure Kokoro's warm RTF to complete the README table.
2. Kokoro dropdown curation (drop Heart or Bella).
3. Parallel Piper workers for faster bulk conversion.
4. Layout regroup: engine controls are interleaved (preview button sits under the Kokoro dropdown; labels imply per-engine ownership).

## Maintenance
This file is canonical in the repo. The Textcast Claude project reads it via the GitHub connector (enepac/textcast, main); after any change, commit, push, and click Sync on the repo card in the project's Context panel — the connector does not auto-sync on push.
