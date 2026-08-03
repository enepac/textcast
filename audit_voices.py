"""Pairwise speaker-similarity audit for the shipped reference voices.

Embeds every wav directly in voices/ with Resemblyzer and reports cosine
similarity between every pair, flagging likely-duplicate speakers. Also runs a
quick Kokoro sanity check on two built-in voices when Kokoro is available.

Run in an env with: pip install resemblyzer
    python audit_voices.py
"""
import os
import sys
import tempfile

import numpy as np
from resemblyzer import VoiceEncoder, preprocess_wav

VOICES_DIR = sys.argv[1] if len(sys.argv) > 1 else "voices"
SAME_SPEAKER = 0.85   # >= this: almost certainly the same speaker
VERY_SIMILAR = 0.75   # [VERY_SIMILAR, SAME_SPEAKER): worth a listen
KOKORO_SENTENCE = "The quick brown fox jumps over the lazy dog near the riverbank."
KOKORO_SAMPLE_RATE = 24000


def flag(sim: float) -> str:
    """Human-readable verdict for a cosine similarity."""
    if sim >= SAME_SPEAKER:
        return "LIKELY SAME SPEAKER"
    if sim >= VERY_SIMILAR:
        return "very similar"
    return ""


def embed_wavs(encoder: VoiceEncoder, paths: list[str]) -> dict[str, np.ndarray]:
    """Return {label: L2-normalized embedding} for each wav path."""
    embeddings = {}
    for path in paths:
        label = os.path.splitext(os.path.basename(path))[0]
        wav = preprocess_wav(path)
        embeddings[label] = encoder.embed_utterance(wav)
    return embeddings


def audit_reference_voices(encoder: VoiceEncoder) -> None:
    wavs = sorted(
        os.path.join(VOICES_DIR, f)
        for f in os.listdir(VOICES_DIR)
        if f.lower().endswith(".wav") and os.path.isfile(os.path.join(VOICES_DIR, f))
    )
    if len(wavs) < 2:
        print(f"Need at least 2 wavs directly in '{VOICES_DIR}/'; found {len(wavs)}.")
        return

    print(f"Embedding {len(wavs)} reference voice(s) from '{VOICES_DIR}/'...\n")
    emb = embed_wavs(encoder, wavs)
    labels = list(emb.keys())

    # Embeddings are L2-normalized, so cosine similarity == dot product.
    pairs = []
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            sim = float(np.dot(emb[labels[i]], emb[labels[j]]))
            pairs.append((sim, labels[i], labels[j]))
    pairs.sort(reverse=True)  # most-similar (flagged) pairs first

    print("=" * 72)
    print("PAIRWISE SIMILARITY (most similar first)")
    print("=" * 72)
    any_flagged = False
    for sim, a, b in pairs:
        note = flag(sim)
        if note:
            any_flagged = True
            print(f"  {sim:5.3f}  {a:<16} <-> {b:<16}  <-- {note}")
        else:
            print(f"  {sim:5.3f}  {a:<16} <-> {b:<16}")
    if not any_flagged:
        print("\nNo pairs at or above the 'very similar' threshold "
              f"({VERY_SIMILAR:.2f}). Voices look distinct.")

    # Compact full matrix, using column indices to stay narrow.
    print("\n" + "=" * 72)
    print("FULL MATRIX (index legend below)")
    print("=" * 72)
    for idx, label in enumerate(labels):
        print(f"  {idx:2d} = {label}")
    print()
    header = "      " + " ".join(f"{i:>5d}" for i in range(len(labels)))
    print(header)
    for i, a in enumerate(labels):
        row = [f"{float(np.dot(emb[a], emb[b])):5.2f}" for b in labels]
        print(f"  {i:2d}  " + " ".join(row))


def kokoro_check(encoder: VoiceEncoder) -> None:
    try:
        from kokoro import KPipeline

        pipeline = KPipeline(lang_code="a")  # 'a' = American English

        def synth(voice: str, out_path: str) -> None:
            parts = []
            for _, _, audio in pipeline(KOKORO_SENTENCE, voice=voice):
                parts.append(np.asarray(audio, dtype=np.float32))
            if not parts:
                raise RuntimeError(f"no audio produced for voice '{voice}'")
            import soundfile as sf
            sf.write(out_path, np.concatenate(parts), KOKORO_SAMPLE_RATE)

        print("\n" + "=" * 72)
        print("KOKORO CHECK (af_heart vs af_bella)")
        print("=" * 72)
        with tempfile.TemporaryDirectory() as tmp:
            heart_path = os.path.join(tmp, "af_heart.wav")
            bella_path = os.path.join(tmp, "af_bella.wav")
            synth("af_heart", heart_path)
            synth("af_bella", bella_path)
            heart = encoder.embed_utterance(preprocess_wav(heart_path))
            bella = encoder.embed_utterance(preprocess_wav(bella_path))
        sim = float(np.dot(heart, bella))
        note = flag(sim)
        suffix = f"  <-- {note}" if note else ""
        print(f"  {sim:5.3f}  af_heart <-> af_bella{suffix}")
    except Exception as err:
        print(f"Kokoro check skipped: {err}")


def main() -> None:
    encoder = VoiceEncoder()
    audit_reference_voices(encoder)
    kokoro_check(encoder)


if __name__ == "__main__":
    main()
