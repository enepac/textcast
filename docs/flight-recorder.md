# Textcast flight recorder: founding build session (2026-08-02 to 2026-08-03)

Chronological record of the session that took Textcast from idea to published repo. Incidents are numbered; commit hashes are given where they were reported in-session.

## Phase 0: research and inception
- Surveyed free open-source TTS. Key split: commercial-safe weights (Kokoro Apache 2.0, Chatterbox MIT, Piper MIT core) vs non-commercial weights (XTTS v2 CPML, F5-TTS CC-BY-NC). Code license is not model license.
- Concept fixed: local .txt to MP3, Gradio UI, selectable engines, sentence-safe chunking, ffmpeg export. Named Textcast over Longread Audio, Narrata, ClarityVoice.

## Phase 1: scaffold and first run
- app.py written with Kokoro + Piper; repo scaffolded (app.py, requirements.txt, README, .gitignore), commit f73c8c9.
- Install notes: pip's silent "Installing collected packages" phase mistaken for a stall (it was CUDA wheels unpacking); Piper voice en_US-lessac-medium downloaded; onnxruntime GPU-discovery warning in WSL identified as benign.

## Phase 2: GPU enablement (incident 1: CUDA build mismatch)
- Symptom chain: nvidia-smi run in Git Bash proved only Windows-side GPU; venv sourced in Git Bash gave ModuleNotFoundError (Linux venv, Windows Python); in WSL, torch reported False with "driver too old".
- Root cause: default pip torch was a CUDA 13 build; driver 560.94 supports CUDA <= 12.6.
- Fix: pip install --force-reinstall torch --index-url .../whl/cu126 (torch 2.13.0+cu126), then True / RTX 3050. App change: device auto-detect in get_kokoro() with startup print, commit 251dc09.

## Phase 3: metrics and batch
- Speed instrumentation (elapsed, RTF, words/min) added to convert(), commit 505571e. Benchmark discipline established: never trust a first-run number.
- Batch conversion (multi-file upload, per-file + batch metrics, gr.Files output), commit 08983fb. Docs pass (batch intro copy, GPU install notes), commit 9c5f1d1.
- Numbers: Kokoro 2.2x cold (download polluted); Piper 11.6x, later 14.6x.

## Phase 4: voice cloning (incidents 2 to 4)
- Requirement: Canadian voices, 2F + 1M, later widened to 12. Finding: no engine ships a Canadian English voice (Piper has en_GB/en_US only; Kokoro a/b prefixes only). Route chosen: clone from CC0 Mozilla Common Voice clips.
- Incident 2, dependency churn: chatterbox-tts install replaced torch with 2.6.0+cu124 (still driver-compatible, survived) and downgraded gradio 6.22 to 6.8 and transformers 5.14 to 5.2. Regression check (Kokoro preview + Piper conversion) passed. Lesson: regression-check after every heavy install.
- Incident 3, dataset access wall: modern datasets (3.x/5.x) cannot load any Common Voice repo (script-based datasets unsupported; official mozilla-foundation repo is an empty husk; fsicoli mirrors carry the script). Fix: scratch venv cv-env with datasets==2.21.0 + fsicoli/common_voice_17_0 + trust_remote_code=True, streaming. Mined 12 candidates (get_ca_voices.py).
- Chatterbox wired as engine 3 (voices/ folder scan, reference-voice picker, Rescan button); commit hash unreported in chat.
- Incident 4, output truncation: first Chatterbox run produced 1.3 min from 488 words (should be ~2.7). Cause: 1500-char chunks exceed Chatterbox's ~1000-step sampling cap; both chunks hit 1000/1000 and cut mid-audio. Fix: CHATTERBOX_MAX_CHUNK_CHARS = 300; hash unreported. Correct output 2.5 min at 0.4x.
- Chatterbox Turbo added as engine 4 after wheel inspection confirmed ChatterboxTurboTTS in installed 0.1.7 (same interface); VRAM-safe variant swap with cache eviction; commit ccdd6a3. Cold run 0.4x (timer swallowed a 4 GB download); warm run 1.4x. Wrap-up commit 8a89c66; README four-engine intro + cv-env ignore, a0f5be8.

## Phase 5: voice identity (incident 5: duplicate speakers)
- User report: ca_female_1 to 4 sounded alike; af_heart vs af_bella suspected identical.
- Instrumentation first: engine-aware preview (ec4260d) and self-announcing previews (0e3de01) removed selection ambiguity; audit_voices.py (c365b35) added Resemblyzer pairwise similarity.
- Audit verdict: ca_female_1-4 one likely speaker (0.88 to 0.95), ca_female_5-6 another (0.87), ca_male_4-6 very similar; roughly 6 distinct speakers in 12 files. Kokoro af_heart vs af_bella: 0.851, reproduced twice (near-twins; separate voice packs).
- Root cause: miner never deduplicated Common Voice client_id; contributors' clips arrive adjacently in the stream.
- Fix: miner dedup by client_id + gender-balanced buckets (8F/8M/4U caps), f643a56. Re-mine: 17 candidates, all distinct contributors. Audit gate run on candidates BEFORE shipping (audit dir argument, 36c3a87): zero pairs >= 0.85. Selection dropped cluster hubs (13, 16, 00, 08) for max pairwise 0.72 in the final 12. Replacement commit 1fe1212 (11 files changed; ca_female_1 was already the same recording).
- Process rule born here: new voices must pass the audit gate (one clip per client_id, all pairs < 0.75) before shipping.

## Phase 6: naming and UX
- Voices renamed to human names via git mv (Clara, Sophie, Hannah, Grace, Zoe, Maya; Liam, Noah, Owen, Lucas, Ethan, Carter); hash unreported.
- Both pickers humanized: Kokoro id-to-label map with real speaker names (Heart, Bella, Nicole, Adam, Michael, Emma, George) + accent/gender qualifiers, extension-free Title-cased stems for cloned voices, label-to-file resolution; 3fc8819.
- voices/voices.json manifest drives "Clara (CA female)" style labels; unlisted files fall back to bare names; c72938c.

## Phase 7: publication and workspace
- textcast-state.md created as canonical state doc, 1cae971.
- Published: gh repo create textcast --public --source=. --push (github.com/enepac/textcast); branch renamed master to main (local rename, push, default-branch flip, remote delete).
- Claude project workspace created; conversation moved in; instructions seeded; repo connected via GitHub connector (6 text files selected, voices/ excluded at 108% capacity).
- Verified fact: the connector does NOT auto-sync on push; Sync is a manual click. Maintenance wording updated accordingly, b51de43, and the edit-push-sync loop verified end to end by reading the synced doc from a project chat.

## Session-derived standing rules
1. Torch must stay a cu12x build on this machine (driver 560.94).
2. Regression-check the app after any heavy pip install.
3. Warm runs only for benchmark comparisons; report RTF.
4. Voice audit gate before shipping any reference voice.
5. Repo edits go through Claude Code handoffs with exact anchors and abort-on-mismatch.
6. After any push, click Sync on the project's repo card.

## Post-session: output-folder workstream
- Permanent output: MP3s previously existed only in a temp dir. Added a user-selected output folder (default output/), validated by prepare_output_dir BEFORE the per-file loop — a bad path now fails immediately instead of after synthesis — with collision-safe naming (unique_output_path: "chapter.mp3", "chapter (1).mp3", …) so a re-run never overwrites. Commit d5465cc.
- Folder browser: typing WSL paths for Windows destinations proved confusing, so a gr.FileExplorer picker was added (b2ea675) and then rooted at /mnt to expose every mounted drive, with Desktop/Documents/Downloads/Music quick jumps and an explicit "Create this folder" button (4d1195d, a319d43). Typed Windows paths are translated: windows_to_wsl_path maps C:\Users\me\Music or C:/Users/me/Music to /mnt/c/Users/me/Music; POSIX paths pass through.
- Finding, gradio 6.8.0 FileExplorer has no supported refresh: the compiled component wraps its tree in a keyed block over [root_dir, glob, ignore_glob] and calls ls() only on mount, so gr.update(value=...) or a bare gr.update() does NOT re-list. A folder created while the app runs appears in the browser only after a page reload; the Create button's status line names the absolute path so the folder is confirmed even while invisible in the tree. Forcing a re-list by mutating those props from a handler was rejected — ls() resolves against the server-side root_dir, which a client-side update does not change.
- Incident 6, InvalidPathError on served output: conversion succeeded and the MP3 was written, but returning its path to gr.Files raised gradio.exceptions.InvalidPathError whenever the output folder sat outside the working directory or temp dir (e.g. /mnt/c/Users/suberu/Downloads). Cause: Gradio serves files only from the working dir, its temp dir, or launch(allowed_paths=...). Fix: allowed_serve_paths() declares the browsable roots plus the default output dir at launch — allowed_paths is read once at startup, so a set mutated later cannot help the running server; a _served_dirs set still records every folder written to.
