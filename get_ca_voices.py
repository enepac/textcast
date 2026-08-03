# Run in a scratch venv with: pip install 'datasets==2.21.0' soundfile (see README)
"""Stream Common Voice (en), save Canadian-accented candidate clips."""
import os
import soundfile as sf
from datasets import load_dataset

os.makedirs("voices/candidates", exist_ok=True)
ds = load_dataset("fsicoli/common_voice_17_0", "en",
                  split="train", streaming=True, token=True,
                  trust_remote_code=True)
found, scanned = 0, 0
for row in ds:
    scanned += 1
    if scanned % 2000 == 0:
        print(f"...scanned {scanned} rows, found {found}")
    accent = ((row.get("accents") or row.get("accent")) or "").lower()
    if "canad" not in accent:
        continue
    audio = row["audio"]
    duration = len(audio["array"]) / audio["sampling_rate"]
    if duration < 5:  # Chatterbox wants a reasonably long reference
        continue
    gender = (row.get("gender") or "unknown").replace("_", "-")
    fname = f"voices/candidates/{found:02d}_{gender}_{duration:.0f}s.wav"
    sf.write(fname, audio["array"], audio["sampling_rate"])
    print(f"saved {fname} | \"{(row.get('sentence') or '')[:60]}\"")
    found += 1
    if found >= 12:
        break
print(f"Done: {found} candidates from {scanned} rows scanned.")