"""
Text-to-MP3 converter with selectable open-source TTS engines.

Engines:
  - Kokoro-82M  (Apache 2.0, best neutral narration quality, CPU-friendly)
  - Piper       (fastest on CPU, good for very long documents)

Setup (see README steps in chat):
  pip install gradio kokoro soundfile numpy piper-tts
  sudo apt-get install espeak-ng ffmpeg        # Linux / WSL
  python -m piper.download_voices en_US-lessac-medium
Run:
  python app.py
Then open http://127.0.0.1:7860 in your browser.
"""

import json
import os
import re
import subprocess
import tempfile
import time
import wave

import numpy as np
import soundfile as sf
import gradio as gr

# ----------------------------------------------------------------------
# Config
# ----------------------------------------------------------------------
KOKORO_SAMPLE_RATE = 24000
KOKORO_VOICES = ["af_heart", "af_bella", "af_nicole", "am_adam", "am_michael", "bf_emma", "bm_george"]
# Human-readable dropdown labels: the speaker name encoded in the id, plus accent/gender.
KOKORO_VOICE_LABELS = {
    "af_heart": "Heart (US female)",
    "af_bella": "Bella (US female)",
    "af_nicole": "Nicole (US female)",
    "am_adam": "Adam (US male)",
    "am_michael": "Michael (US male)",
    "bf_emma": "Emma (UK female)",
    "bm_george": "George (UK male)",
}
KOKORO_LABEL_TO_ID = {label: voice_id for voice_id, label in KOKORO_VOICE_LABELS.items()}
KOKORO_VOICE_CHOICES = [KOKORO_VOICE_LABELS[v] for v in KOKORO_VOICES]
KOKORO_DEFAULT_LABEL = KOKORO_VOICE_LABELS["af_heart"]
PIPER_DEFAULT_MODEL = "en_US-lessac-medium.onnx"  # path to the downloaded .onnx voice
MAX_CHUNK_CHARS = 1500  # sentence-safe chunk size fed to the engine
CHATTERBOX_MAX_CHUNK_CHARS = 300  # Chatterbox caps each generate() (~40s); keep chunks small
MP3_BITRATE = "64k"     # plenty for speech; raise to 128k if you prefer
DEFAULT_OUTPUT_DIR = "output"  # where converted MP3s are kept (overridable in the UI)
BROWSE_ROOT = "/mnt/c/Users/suberu"  # Windows user profile as seen from WSL
WSL_MOUNT_ROOT = "/mnt"  # every mounted Windows drive: /mnt/c, /mnt/d, …
QUICK_JUMP_NAMES = ("Desktop", "Documents", "Downloads", "Music")


def _resolve_browse_root() -> tuple[str, str]:
    """Pick the folder browser's root once at startup, widest first: all mounted
    drives, else the Windows user profile, else the home directory off WSL.
    Returns (root, accordion label) so the label never claims the wrong scope."""
    if os.path.isdir(WSL_MOUNT_ROOT):
        return WSL_MOUNT_ROOT, "Browse for a folder (all drives)"
    if os.path.isdir(BROWSE_ROOT):
        return BROWSE_ROOT, "Browse for a folder (Windows: C:\\Users\\suberu)"
    return os.path.expanduser("~"), "Browse for a folder"


EFFECTIVE_BROWSE_ROOT, BROWSE_LABEL = _resolve_browse_root()
# Shortcut buttons for the usual Windows destinations — only the ones that exist.
QUICK_JUMP_FOLDERS = [
    (name, os.path.join(BROWSE_ROOT, name))
    for name in QUICK_JUMP_NAMES
    if os.path.isdir(os.path.join(BROWSE_ROOT, name))
]
VOICES_DIR = "voices"   # reference-audio clips for Chatterbox voice cloning
VOICE_MANIFEST = os.path.join(VOICES_DIR, "voices.json")  # stem -> {country, gender} labels


def preview_text(label: str) -> str:
    """Spoken preview line that names the voice. Sanitizes the label for speech:
    drops any file extension and turns underscores/hyphens into spaces
    (so 'ca_female_3.wav' is spoken as 'ca female 3')."""
    spoken = os.path.splitext(label)[0].replace("_", " ").replace("-", " ")
    return f"You are listening to {spoken}. This is a voice preview for Textcast."


def kokoro_id_from_label(label: str) -> str:
    """Map a dropdown label ('Heart (US female)') to the engine voice id ('af_heart').
    Accepts a raw id too, so older saved selections keep working."""
    if label in KOKORO_LABEL_TO_ID:
        return KOKORO_LABEL_TO_ID[label]
    if label in KOKORO_VOICE_LABELS:
        return label
    raise gr.Error(f"Unknown Kokoro voice '{label}'.")


def strip_voice_qualifier(label: str) -> str:
    """Drop a trailing '(...)' qualifier from a voice label, recovering the bare
    speaker name ('Heart (US female)' -> 'Heart', 'Clara (CA female)' -> 'Clara').
    Labels without a qualifier come back unchanged."""
    return re.sub(r"\s*\([^()]*\)\s*$", "", label).strip()


def kokoro_display_name(label: str) -> str:
    """Just the speaker name from a Kokoro label, so the spoken preview doesn't
    read the accent/gender parenthetical aloud."""
    return strip_voice_qualifier(label)

# Lazy-loaded singletons so models load once, not per request
_kokoro_pipeline = None
_piper_voice = None
_piper_voice_path = None
_chatterbox_model = None
_chatterbox_variant = None


REFERENCE_VOICE_EXTS = (".wav", ".mp3", ".flac")


def load_voice_manifest() -> dict:
    """Read VOICE_MANIFEST ({stem: {"country": ..., "gender": ...}}), keyed by
    lower-cased stem. A missing or unreadable/invalid file is not an error — the
    voices just fall back to plain-stem labels — but bad JSON prints a warning so
    a typo in the manifest doesn't fail silently."""
    if not os.path.exists(VOICE_MANIFEST):
        return {}
    try:
        with open(VOICE_MANIFEST, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError, UnicodeDecodeError) as e:
        print(f"[Textcast] Ignoring '{VOICE_MANIFEST}': {e}")
        return {}
    if not isinstance(data, dict):
        print(f"[Textcast] Ignoring '{VOICE_MANIFEST}': expected a JSON object of "
              "stem -> {country, gender}.")
        return {}
    return {str(k).lower(): v for k, v in data.items() if isinstance(v, dict)}


def reference_voice_label(stem: str, manifest: dict) -> str:
    """Kokoro-style display label for a cloned voice: 'Clara (CA female)' when the
    stem has a manifest entry, otherwise the plain Title-cased stem."""
    entry = manifest.get(stem.lower(), {})
    qualifier = " ".join(
        str(entry[key]).strip()
        for key in ("country", "gender")
        if str(entry.get(key, "")).strip()
    )
    name = stem.title()
    return f"{name} ({qualifier})" if qualifier else name


def list_reference_voices() -> list[str]:
    """Sorted display labels for the clips in VOICES_DIR, e.g. 'Clara (CA female)'.
    Re-reads both the folder and the manifest on every call, so Rescan picks up new
    files and manifest edits alike. Empty if the dir is absent."""
    if not os.path.isdir(VOICES_DIR):
        return []
    manifest = load_voice_manifest()
    stems = {
        os.path.splitext(f)[0]
        for f in os.listdir(VOICES_DIR)
        if f.lower().endswith(REFERENCE_VOICE_EXTS)
    }
    return sorted({reference_voice_label(s, manifest) for s in stems})


def resolve_reference_voice(label: str) -> str:
    """Map a display label ('Clara (CA female)' or a bare 'Clara') back to a real
    file path under VOICES_DIR, matching the filename stem case-insensitively
    across the supported extensions."""
    stem = strip_voice_qualifier(label)
    if not os.path.isdir(VOICES_DIR):
        raise gr.Error(f"The '{VOICES_DIR}/' folder does not exist yet.")
    wanted = stem.strip().lower()
    matches = sorted(
        f for f in os.listdir(VOICES_DIR)
        if f.lower().endswith(REFERENCE_VOICE_EXTS)
        and os.path.splitext(f)[0].lower() == wanted
    )
    if not matches:
        raise gr.Error(
            f"No audio file for voice '{stem}' in '{VOICES_DIR}/'. Add a "
            f"{stem.lower()}.wav/.mp3/.flac clip, then click 'Rescan voices'."
        )
    if len(matches) > 1:
        print(f"[Textcast] Multiple files named '{stem}' in {VOICES_DIR}/: "
              f"{', '.join(matches)} — using {matches[0]}.")
    return os.path.join(VOICES_DIR, matches[0])


# ----------------------------------------------------------------------
# Text handling
# ----------------------------------------------------------------------
def read_text_file(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def chunk_text(text: str, max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split long text into sentence-safe chunks so the engine never
    receives an unbounded input and progress can be reported."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks, current = [], ""
    for para in paragraphs:
        sentences = re.split(r"(?<=[.!?])\s+", para)
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            if len(current) + len(sentence) + 1 <= max_chars:
                current = f"{current} {sentence}".strip()
            else:
                if current:
                    chunks.append(current)
                current = sentence  # a single overlong sentence becomes its own chunk
    if current:
        chunks.append(current)
    return chunks


# ----------------------------------------------------------------------
# Engine: Kokoro
# ----------------------------------------------------------------------
def get_kokoro():
    global _kokoro_pipeline
    if _kokoro_pipeline is None:
        import torch
        from kokoro import KPipeline  # imported lazily so Piper-only users don't need it
        device = "cuda" if torch.cuda.is_available() else "cpu"
        _kokoro_pipeline = KPipeline(lang_code="a", device=device)  # 'a' = American English
        print(f"[Textcast] Kokoro running on: {device}")
    return _kokoro_pipeline


def synth_kokoro(chunks: list[str], voice: str, progress) -> tuple[np.ndarray, int]:
    pipeline = get_kokoro()
    parts = []
    total = len(chunks)
    for i, chunk in enumerate(chunks):
        for _, _, audio in pipeline(chunk, voice=voice):
            parts.append(np.asarray(audio, dtype=np.float32))
        progress((i + 1) / total, desc=f"Kokoro: chunk {i + 1}/{total}")
    if not parts:
        raise gr.Error("No audio was generated. Is the text file empty?")
    return np.concatenate(parts), KOKORO_SAMPLE_RATE


def preview_voice(engine, kokoro_voice_label, ref_voice_label, piper_model_path) -> tuple[int, np.ndarray]:
    """Synthesize a short sample with the selected engine/voice for playback.
    Dispatches on the same engine-name prefixes convert() uses. Returns
    (sample_rate, audio) so gr.Audio can play it without an MP3 step."""
    def _noop(*_a, **_k):  # previews are short; no progress reporting needed
        return None

    if engine.startswith("Kokoro"):
        voice_id = kokoro_id_from_label(kokoro_voice_label)
        text = preview_text(kokoro_display_name(kokoro_voice_label))
        pipeline = get_kokoro()
        parts = []
        for _, _, audio in pipeline(text, voice=voice_id):
            parts.append(np.asarray(audio, dtype=np.float32))
        if not parts:
            raise gr.Error(f"Could not generate a preview for voice '{kokoro_voice_label}'.")
        return KOKORO_SAMPLE_RATE, np.concatenate(parts)

    if engine.startswith("Chatterbox"):
        if not ref_voice_label:
            raise gr.Error(
                "Select a cloned voice for Chatterbox. Drop a .wav/.mp3/.flac clip "
                f"into the '{VOICES_DIR}/' folder, then click 'Rescan voices'."
            )
        ref_path = resolve_reference_voice(ref_voice_label)
        variant = "turbo" if engine.startswith("Chatterbox Turbo") else "standard"
        model = get_chatterbox(variant)
        text = preview_text(strip_voice_qualifier(ref_voice_label))
        wav = model.generate(text, audio_prompt_path=ref_path)
        audio = np.atleast_1d(wav.detach().to("cpu").squeeze().numpy().astype(np.float32))
        return model.sr, audio

    # Piper: reuse the standard synthesis path on a single preview chunk.
    text = preview_text(os.path.basename(piper_model_path))
    audio, sr = synth_piper([text], piper_model_path, _noop)
    return sr, audio


# ----------------------------------------------------------------------
# Engine: Piper
# ----------------------------------------------------------------------
def get_piper(model_path: str):
    global _piper_voice, _piper_voice_path
    if _piper_voice is None or _piper_voice_path != model_path:
        from piper import PiperVoice
        if not os.path.exists(model_path):
            raise gr.Error(
                f"Piper model not found at '{model_path}'. Download one with:\n"
                "python -m piper.download_voices en_US-lessac-medium"
            )
        _piper_voice = PiperVoice.load(model_path)
        _piper_voice_path = model_path
    return _piper_voice


def _piper_chunk_to_wav(voice, chunk: str, wav_path: str):
    """Handle both Piper API generations (synthesize_wav vs synthesize)."""
    with wave.open(wav_path, "wb") as wav_file:
        if hasattr(voice, "synthesize_wav"):
            voice.synthesize_wav(chunk, wav_file)
        else:
            voice.synthesize(chunk, wav_file)


def synth_piper(chunks: list[str], model_path: str, progress) -> tuple[np.ndarray, int]:
    voice = get_piper(model_path)
    parts, sample_rate = [], None
    total = len(chunks)
    with tempfile.TemporaryDirectory() as tmpdir:
        for i, chunk in enumerate(chunks):
            wav_path = os.path.join(tmpdir, f"part_{i}.wav")
            _piper_chunk_to_wav(voice, chunk, wav_path)
            audio, sr = sf.read(wav_path, dtype="float32")
            sample_rate = sample_rate or sr
            parts.append(audio)
            progress((i + 1) / total, desc=f"Piper: chunk {i + 1}/{total}")
    if not parts:
        raise gr.Error("No audio was generated. Is the text file empty?")
    return np.concatenate(parts), sample_rate


# ----------------------------------------------------------------------
# Engine: Chatterbox (voice cloning)
# ----------------------------------------------------------------------
def get_chatterbox(variant: str = "standard"):
    global _chatterbox_model, _chatterbox_variant
    import torch  # needed both for load and for freeing the other variant
    if _chatterbox_model is not None and _chatterbox_variant != variant:
        # Drop the other variant first so both never sit in VRAM together (6 GB cards).
        _chatterbox_model = None
        _chatterbox_variant = None
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    if _chatterbox_model is None:
        if variant == "turbo":
            from chatterbox.tts_turbo import ChatterboxTurboTTS as _Chatterbox  # lazy; heavy
        else:
            from chatterbox.tts import ChatterboxTTS as _Chatterbox  # lazy; heavy
        device = "cuda" if torch.cuda.is_available() else "cpu"
        _chatterbox_model = _Chatterbox.from_pretrained(device=device)
        _chatterbox_variant = variant
        print(f"[Textcast] Chatterbox ({variant}) running on: {device}")
    return _chatterbox_model


def synth_chatterbox(chunks: list[str], ref_voice_label: str, progress,
                     variant: str = "standard") -> tuple[np.ndarray, int]:
    if not ref_voice_label:
        raise gr.Error(
            "Select a cloned voice for Chatterbox. Drop a .wav/.mp3/.flac clip "
            f"into the '{VOICES_DIR}/' folder, then click 'Rescan voices'."
        )
    ref_path = resolve_reference_voice(ref_voice_label)

    model = get_chatterbox(variant)
    parts = []
    total = len(chunks)
    for i, chunk in enumerate(chunks):
        wav = model.generate(chunk, audio_prompt_path=ref_path)
        audio = np.atleast_1d(wav.detach().to("cpu").squeeze().numpy().astype(np.float32))
        parts.append(audio)
        progress((i + 1) / total, desc=f"Chatterbox: chunk {i + 1}/{total}")
    if not parts:
        raise gr.Error("No audio was generated. Is the text file empty?")
    return np.concatenate(parts), model.sr


# ----------------------------------------------------------------------
# MP3 export
# ----------------------------------------------------------------------
_WINDOWS_DRIVE_RE = re.compile(r"^([A-Za-z]):([\\/].*)?$")


def windows_to_wsl_path(path: str) -> str:
    """Translate a Windows path to its WSL mount: 'C:\\Users\\me\\Music' or
    'C:/Users/me/Music' -> '/mnt/c/Users/me/Music'. POSIX paths pass through
    untouched, so pasting a path out of Explorer works as well as typing one."""
    match = _WINDOWS_DRIVE_RE.match(path)
    if not match:
        return path
    drive, rest = match.groups()
    tail = (rest or "").replace("\\", "/").lstrip("/")
    return f"/mnt/{drive.lower()}/{tail}".rstrip("/")


# Every folder we have actually written MP3s into. Gradio refuses to serve a file
# from outside its sandbox, so these are the directories the UI needs access to.
_served_dirs = {os.path.abspath(DEFAULT_OUTPUT_DIR)}


def allowed_serve_paths() -> list[str]:
    """Roots Gradio may serve converted files from. `allowed_paths` is read once,
    at launch, so every folder the user could later pick has to be listed up
    front — the whole browsable tree plus the default output dir. Existing
    directories only, de-duplicated, since Gradio resolves them at startup."""
    paths, seen = [], set()
    for candidate in [*sorted(_served_dirs), EFFECTIVE_BROWSE_ROOT, BROWSE_ROOT]:
        resolved = os.path.abspath(os.path.expanduser(candidate))
        if resolved not in seen and os.path.isdir(resolved):
            seen.add(resolved)
            paths.append(resolved)
    return paths


def prepare_output_dir(path: str) -> str:
    """Resolve (and create) the folder converted MP3s are saved into.

    Blank input falls back to DEFAULT_OUTPUT_DIR, a Windows drive path is mapped
    onto its /mnt mount, '~' is expanded, and the result is absolute. Raises a
    readable gr.Error naming the path when the folder can't be created or isn't a
    writable directory — call this before synthesizing so a bad path fails
    immediately rather than after minutes of generation."""
    raw = (path or "").strip() or DEFAULT_OUTPUT_DIR
    raw = windows_to_wsl_path(raw)
    resolved = os.path.abspath(os.path.expanduser(raw))
    if os.path.exists(resolved) and not os.path.isdir(resolved):
        raise gr.Error(f"Output folder '{resolved}' already exists and is not a folder.")
    try:
        os.makedirs(resolved, exist_ok=True)
    except OSError as e:
        raise gr.Error(f"Could not create the output folder '{resolved}': {e}")
    if not os.access(resolved, os.W_OK):
        raise gr.Error(f"The output folder '{resolved}' is not writable.")
    _served_dirs.add(resolved)
    return resolved


def unique_output_path(out_dir: str, basename: str, ext: str = ".mp3") -> str:
    """A path in out_dir that no file occupies yet: 'chapter.mp3', then
    'chapter (1).mp3', 'chapter (2).mp3', … so a re-run never overwrites."""
    candidate = os.path.join(out_dir, f"{basename}{ext}")
    counter = 1
    while os.path.exists(candidate):
        candidate = os.path.join(out_dir, f"{basename} ({counter}){ext}")
        counter += 1
    return candidate


def set_output_dir(selected: str | None):
    """Fill the output-folder textbox from a FileExplorer pick. Selecting a file
    yields its parent folder, so a stray click on a file still gives a usable
    destination; an empty selection leaves whatever is typed there alone. The
    textbox stays authoritative — this only types into it for you."""
    if not selected:
        return gr.update()
    path = os.path.abspath(os.path.expanduser(selected))
    if os.path.isfile(path):
        path = os.path.dirname(path)
    return gr.update(value=path)


def create_output_folder(path: str) -> str:
    """Create (or confirm) the output folder now, on demand. Conversion already
    creates it, so this only makes that explicit: the folder shows up in the
    browser immediately, and a bad path is reported before a long run instead of
    after it. Returns a status line rather than raising, so the message lands in
    the UI next to the textbox that caused it."""
    try:
        resolved = prepare_output_dir(path)
    except gr.Error as e:
        return f"⚠️ {e.message}"
    return f"✅ Ready: `{resolved}`"


def wav_to_mp3(audio: np.ndarray, sample_rate: int, out_basename: str,
               out_dir: str | None = None) -> str:
    """Encode audio to MP3. With out_dir, the MP3 lands there under a
    non-colliding name; without it, it stays in a temp dir (the old behavior).
    The intermediate wav is always temporary and deleted either way."""
    tmp_dir = tempfile.mkdtemp(prefix="tts_out_")
    wav_path = os.path.join(tmp_dir, f"{out_basename}.wav")
    mp3_path = (unique_output_path(out_dir, out_basename) if out_dir
                else os.path.join(tmp_dir, f"{out_basename}.mp3"))
    sf.write(wav_path, audio, sample_rate)
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", wav_path,
             "-b:a", MP3_BITRATE, mp3_path],
            check=True,
        )
    except FileNotFoundError:
        raise gr.Error("ffmpeg not found. Install it (e.g. 'sudo apt-get install ffmpeg') and retry.")
    except subprocess.CalledProcessError as e:
        raise gr.Error(f"ffmpeg failed to encode MP3: {e}")
    os.remove(wav_path)  # keep only the MP3
    if out_dir:
        os.rmdir(tmp_dir)  # the wav was its only occupant
    return mp3_path


# ----------------------------------------------------------------------
# Main conversion handler
# ----------------------------------------------------------------------
def convert(files, engine, kokoro_voice_label, piper_model_path, chatterbox_voice,
            output_dir, progress=gr.Progress()):
    if not files:
        raise gr.Error("Upload at least one .txt file first.")

    # Validate the destination up front: a bad path should fail now, not after
    # the whole batch has been synthesized.
    out_dir = prepare_output_dir(output_dir)

    kokoro_voice = kokoro_id_from_label(kokoro_voice_label) if engine.startswith("Kokoro") else None

    total_files = len(files)
    mp3_paths = []
    lines = []
    tot_words = 0
    tot_min = 0.0
    tot_elapsed = 0.0

    for idx, file in enumerate(files):
        name = os.path.basename(file.name)
        text = read_text_file(file.name)
        if not text.strip():
            lines.append(f"- **{name}** — skipped (empty file)")
            continue

        if engine.startswith("Chatterbox"):
            chunks = chunk_text(text, CHATTERBOX_MAX_CHUNK_CHARS)
        else:
            chunks = chunk_text(text)
        word_count = len(text.split())

        # Map this file's 0..1 chunk fraction onto the whole-batch progress bar.
        def file_progress(frac, desc="", _idx=idx, _name=name):
            progress((_idx + frac) / total_files,
                     desc=f"[{_idx + 1}/{total_files}] {_name} — {desc}")

        progress(idx / total_files,
                 desc=f"[{idx + 1}/{total_files}] {name}: "
                      f"{word_count:,} words → {len(chunks)} chunks. Generating…")
        t_start = time.perf_counter()

        if engine.startswith("Kokoro"):
            audio, sr = synth_kokoro(chunks, kokoro_voice, file_progress)
        elif engine.startswith("Chatterbox"):
            variant = "turbo" if engine.startswith("Chatterbox Turbo") else "standard"
            audio, sr = synth_chatterbox(chunks, chatterbox_voice, file_progress, variant)
        else:
            audio, sr = synth_piper(chunks, piper_model_path, file_progress)

        duration_min = len(audio) / sr / 60
        base = os.path.splitext(name)[0]
        mp3_path = wav_to_mp3(audio, sr, base, out_dir)
        elapsed = time.perf_counter() - t_start
        rtf = (duration_min * 60) / elapsed if elapsed > 0 else 0

        mp3_paths.append(mp3_path)
        tot_words += word_count
        tot_min += duration_min
        tot_elapsed += elapsed
        lines.append(
            f"- **{name}** — {word_count:,} words → {duration_min:.1f} min audio "
            f"({elapsed:.1f}s, {rtf:.1f}x real-time)"
        )

    if not mp3_paths:
        raise gr.Error("No audio was generated — every uploaded file was empty.")

    overall_rtf = (tot_min * 60) / tot_elapsed if tot_elapsed > 0 else 0
    summary = (
        f"Converted {len(mp3_paths)} of {total_files} file(s) with "
        f"{engine.split(' ')[0]}.\n\n"
        + "\n".join(lines)
        + f"\n\n**Batch total:** {tot_words:,} words → {tot_min:.1f} min audio · "
          f"{tot_elapsed:.1f}s processing · {overall_rtf:.1f}x real-time"
        + f"\n\n**Saved to:** {out_dir}"
    )
    return mp3_paths, summary


# ----------------------------------------------------------------------
# UI
# ----------------------------------------------------------------------
with gr.Blocks(title="Text → MP3 (open-source TTS)") as demo:
    gr.Markdown("## Text file → MP3\nUpload one or more .txt files, pick an engine, get an MP3 per file.")

    with gr.Row():
        file_in = gr.File(label="Upload text file(s) (.txt)", file_types=[".txt"],
                          file_count="multiple")
        with gr.Column():
            engine = gr.Dropdown(
                choices=[
                    "Kokoro (best quality, GPU-accelerated)",
                    "Piper (fastest on CPU, MIT)",
                    "Chatterbox (voice cloning, MIT)",
                    "Chatterbox Turbo (fast cloning, MIT)",
                ],
                value="Kokoro (best quality, GPU-accelerated)",
                label="TTS engine",
            )
            kokoro_voice = gr.Dropdown(
                choices=KOKORO_VOICE_CHOICES, value=KOKORO_DEFAULT_LABEL,
                label="Kokoro voice (built-in speakers)",
            )
            preview_btn = gr.Button("Preview selected voice", size="sm")
            preview_audio = gr.Audio(label="Voice preview")
            piper_model_path = gr.Textbox(
                value=PIPER_DEFAULT_MODEL,
                label="Piper model path (.onnx, ignored when using Kokoro)",
            )
            chatterbox_voice = gr.Dropdown(
                choices=list_reference_voices(),
                label="Cloned voice (Chatterbox engines)",
            )
            rescan_btn = gr.Button("Rescan voices", size="sm")

    with gr.Row():
        output_dir = gr.Textbox(
            value=DEFAULT_OUTPUT_DIR,
            label="Output folder (MP3s are saved here)",
            placeholder=DEFAULT_OUTPUT_DIR,
            info="Relative to the app folder, or an absolute path like "
                 "/home/you/audiobooks or ~/audiobooks. A Windows path such as "
                 "C:\\Users\\suberu\\Music works too. Use Browse below to fill "
                 "this in, or type a folder that does not exist yet — it is "
                 "created if missing. Existing files are never overwritten.",
            scale=4,
        )
        create_dir_btn = gr.Button("Create this folder", size="sm", scale=1)

    if QUICK_JUMP_FOLDERS:
        with gr.Row():
            for _name, _path in QUICK_JUMP_FOLDERS:
                gr.Button(_name, size="sm").click(
                    fn=lambda p=_path: p,
                    inputs=None,
                    outputs=[output_dir],
                )

    output_dir_status = gr.Markdown()

    with gr.Accordion(BROWSE_LABEL, open=False):
        output_dir_browser = gr.FileExplorer(
            glob="*", file_count="single", root_dir=EFFECTIVE_BROWSE_ROOT,
            label="Pick an existing folder", height=300,
        )

    create_dir_btn.click(
        fn=create_output_folder,
        inputs=[output_dir],
        outputs=[output_dir_status],
    )

    output_dir_browser.change(
        fn=set_output_dir,
        inputs=[output_dir_browser],
        outputs=[output_dir],
    )

    go = gr.Button("Convert to MP3", variant="primary")
    status = gr.Markdown()
    files_out = gr.Files(label="Converted MP3s")

    go.click(
        fn=convert,
        inputs=[file_in, engine, kokoro_voice, piper_model_path, chatterbox_voice, output_dir],
        outputs=[files_out, status],
    )

    preview_btn.click(
        fn=preview_voice,
        inputs=[engine, kokoro_voice, chatterbox_voice, piper_model_path],
        outputs=[preview_audio],
    )

    rescan_btn.click(
        fn=lambda: gr.update(choices=list_reference_voices()),
        inputs=None,
        outputs=[chatterbox_voice],
    )

if __name__ == "__main__":
    # Gradio only serves files from the working directory, its temp dir, or
    # allowed_paths — and converted MP3s land wherever the user pointed the
    # output folder. Without this the conversion succeeds but handing the file
    # back to gr.Files raises InvalidPathError. allowed_paths is read once here,
    # so the browsable roots have to be declared up front.
    demo.launch(allowed_paths=allowed_serve_paths())