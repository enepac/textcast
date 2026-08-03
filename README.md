# Textcast

Turn a plain-text file into a downloadable MP3 using open-source, CPU-friendly
text-to-speech. Upload a `.txt`, pick an engine and voice, get an MP3 back
through a small [Gradio](https://www.gradio.app/) web UI.

Two engines are bundled:

- **Kokoro-82M** (Apache 2.0) — best neutral narration quality, still CPU-friendly.
- **Piper** (MIT) — fastest on CPU, good for very long documents.

## Setup

### 1. System packages

`espeak-ng` provides phonemization for the TTS engines and `ffmpeg` encodes the
final MP3.

```bash
sudo apt-get update
sudo apt-get install -y espeak-ng ffmpeg
```

### 2. Python dependencies

Use a virtual environment (Python 3.10+ recommended):

```bash
python -m venv tts-env
source tts-env/bin/activate
pip install -r requirements.txt
```

### 3. Download a Piper voice

Kokoro downloads its own weights on first use. Piper needs a voice model
downloaded into the project directory:

```bash
python -m piper.download_voices en_US-lessac-medium
```

This writes `en_US-lessac-medium.onnx` (and its `.json` config), which matches
the default Piper model path in `app.py`. Browse other voices at the
[Piper voices repo](https://huggingface.co/rhasspy/piper-voices).

## GPU acceleration (optional)

Kokoro runs on an NVIDIA GPU automatically when CUDA-enabled PyTorch is
available. If the default install's `torch` doesn't match your driver, check
with:

```bash
python -c "import torch; print(torch.cuda.is_available())"
```

If that prints `False`, reinstall `torch` for your CUDA version — e.g. for
CUDA 12.6:

```bash
pip install --force-reinstall torch --index-url https://download.pytorch.org/whl/cu126
```

Piper always runs on CPU and needs nothing extra.

## Run

```bash
python app.py
```

Then open http://127.0.0.1:7860 in your browser, upload a `.txt` file, choose an
engine and voice, and click **Convert to MP3**.

## Performance

Measured on an RTX 3050 / typical CPU, Piper runs at roughly **11x real-time**.
Kokoro is slower but higher quality. The app reports the exact speed
(elapsed time, real-time factor, words/min) after each conversion.

## Notes

- Long inputs are split into sentence-safe chunks so progress can be reported
  and no single call gets an unbounded input.
- MP3 bitrate, chunk size, and available voices are configurable at the top of
  `app.py`.
