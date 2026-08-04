# Textcast build tracker

Governing document for monitoring the build. Update this file (via Claude Code handoff) whenever a component changes status, a backlog item starts or finishes, or a new thread opens. Companion docs: textcast-state.md (detailed app state), flight-recorder.md (session history), build-guide.md (how it was built), continuity.md (resuming in a new chat).

## Component status board
| Component | Status | Notes |
| --- | --- | --- |
| Core convert pipeline (txt -> chunks -> engine -> MP3) | Shipped | Batch-capable, per-file + batch metrics |
| Kokoro engine (GPU) | Shipped | Device auto-detect; warm RTF unmeasured |
| Piper engine (CPU) | Shipped | 14.6x; model path field, compat shim |
| Chatterbox standard engine | Shipped | 0.4x; highest cloning quality |
| Chatterbox Turbo engine | Shipped | 1.4x warm; default cloning engine |
| Reference-voice system (folder scan + manifest labels + Rescan) | Shipped | 12 audited CA voices; drop-in extensible |
| Voice preview (engine-aware, self-announcing) | Shipped | All four engines |
| Output folder (validated, collision-safe MP3 saving) | Shipped | Default output/; path checked before synthesis; Browse picker (gr.FileExplorer) rooted at /mnt fills the field, plus quick jumps and a Create this folder button |
| Speaker-audit tooling (audit_voices.py) | Shipped | Gate for all new voices |
| Voice miner (get_ca_voices.py) | Shipped | client_id dedup, gender buckets, scratch-venv doc'd |
| Docs suite (state, flight recorder, guide, tracker, continuity) | Shipped | This sequence |
| GitHub repo + project workspace | Shipped | Public, main branch, connector-fed knowledge |

## Backlog (parked, priority-ordered)
1. Honest first-run metrics: warm-up pass before timing, or label cold runs; measure Kokoro's warm RTF and complete the README engine table.
2. UI layout regroup: engine controls interleaved (preview under Kokoro dropdown; Piper path between unrelated controls); group per engine.
3. Kokoro dropdown curation: Heart<->Bella similarity 0.851; consider dropping one.
4. Parallel Piper workers for bulk conversion (multiprocessing over chunks).
5. Optional: merged single-MP3 output mode for multi-file uploads (currently one MP3 per file).
6. Desktop packaging: evaluate routes for shipping Textcast as a launchable desktop app (no terminal, no Python/WSL/CUDA assumed on the target machine); cover app.py changes, model-weight and voices/ shipping, CPU fallback, installer size, and licensing.

## Change gates (must pass before merging)
- Voice gate: any new reference voice ships only with a unique Common Voice client_id (or documented consent for recorded voices) AND audit_voices.py all-pairs < 0.75 on the final set.
- Benchmark gate: performance claims come from warm runs; report RTF; name the hardware.
- Dependency gate: after any heavy pip install, regression-check (Kokoro preview + one Piper conversion) before proceeding; torch stays cu12x on the dev machine (driver 560.94).
- Edit gate: repo changes go through Claude Code handoffs (exact anchors, abort on mismatch); no manual find-and-replace instructions.
- Sync gate: after any push that touches connector-selected files, click Sync on the project's repo card (no auto-sync on push).
- Documentation-currency gate: whenever a change lands that makes a governing document stale (app behavior, engine set, voices, benchmarks, workflow, environment facts, or a new/closed workstream), the doc update ships in the same turn as the change, not on request. Claude decides which docs are affected and emits their handoffs unprompted: textcast-state.md for app state, docs/build-tracker.md for status/backlog/decisions, docs/build-guide.md for replayable procedure changes, docs/flight-recorder.md for incidents and their root causes, docs/continuity.md for workflow or startup changes. A code change committed without its doc update is incomplete work.

## Decision log (one line each; newest first)
- 2026-08-03: launch(allowed_paths=...) added so MP3s saved outside the working directory can be served back to the browser (InvalidPathError fix); quick-jump buttons moved out of the accordion.
- 2026-08-03: Folder browser rooted at /mnt (all Windows drives) with quick jumps and an explicit Create this folder button.
- 2026-08-03: Folder browser rooted at the Windows user profile (/mnt/c/Users/suberu) with a home-directory fallback; typed Windows paths (C:\...) are translated to /mnt/<drive>/.
- 2026-08-03: Output folder gains a clickable Browse picker (gr.FileExplorer); typed paths remain authoritative and can create new folders.
- 2026-08-03: MP3s now saved to a user-selected output folder (default output/), validated before processing; never overwrites existing files.
- 2026-08-03: Documentation-currency gate adopted (Claude updates governing docs unprompted, in the same turn as the change); desktop packaging added as backlog item 6.
- 2026-08-03: Docs suite added under docs/; connector selection to be widened to include it.
- 2026-08-03: Connector maintenance model adopted (manual Sync; textcast-state.md canonical in repo).
- 2026-08-03: Repo published public (github.com/enepac/textcast), master renamed to main.
- 2026-08-03: Voice roster replaced with audited pairwise-distinct set (max 0.72); human names + manifest labels.
- 2026-08-03: Chatterbox Turbo made default cloning engine (1.4x warm vs 0.4x standard).
- 2026-08-02: Textcast named; Kokoro/Piper scaffold committed.
