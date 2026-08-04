# Textcast continuity guide

How to start a new Claude chat on this project without losing context.

## What loads automatically in a project chat
Every new chat inside the Textcast project starts with: the project instructions (conventions, environment facts, edit workflow) and the GitHub-connector knowledge — the synced snapshot of the selected repo files (app.py, README, the scripts, textcast-state.md, and docs/). Claude reads these before answering; no re-explaining needed.

## Startup protocol for a new chat
1. Open the Textcast project and start a fresh chat there (not a global chat).
2. If work happened since the last Sync, click Sync on the enepac/textcast card in the Context panel first — the connector does not auto-sync on push, and a stale snapshot means Claude reasons from old code.
3. Open with the task, e.g. "Pick up backlog item 1 from docs/build-tracker.md" or "The Piper path broke; here's the traceback." Claude has the state; a bare pointer suffices.
4. If the chat needs details of decisions or incidents, point at docs/flight-recorder.md rather than re-narrating.

## Which document answers which question
- What is the app right now? -> textcast-state.md
- What is done / what is next / what gates a change? -> docs/build-tracker.md
- How was it built (replayable)? -> docs/build-guide.md
- What happened during the founding session, and why? -> docs/flight-recorder.md
- The full uncurated record -> the founding conversation, kept in this project.

## End-of-session ritual (keeps continuity true)
1. Update docs/build-tracker.md (status board, backlog, decision log) via a Claude Code handoff.
2. If app behavior or benchmarks changed, update textcast-state.md the same way.
3. Commit, push, click Sync on the repo card.
4. Next chat starts clean at step 1 of the startup protocol.

## Invariants any new chat must respect
- Torch stays a cu12x build on the dev machine (driver 560.94 = CUDA <= 12.6).
- Regression-check after heavy pip installs (Kokoro preview + one Piper conversion).
- Voices ship only through the audit gate (client_id-unique, all pairs < 0.75).
- Benchmarks from warm runs, reported as RTF with hardware named.
- Repo edits via Claude Code handoffs with exact anchors; abort on mismatch.
- Governing docs stay current without being asked: when a change makes textcast-state.md, build-tracker.md, build-guide.md, flight-recorder.md, or continuity.md stale, its update ships in the same turn as the change (documentation-currency gate, docs/build-tracker.md). Code committed without its doc update is incomplete.
