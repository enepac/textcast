# Run in a scratch venv with: pip install 'datasets==2.21.0' soundfile (see README)
"""Stream Common Voice (en), save Canadian-accented candidate clips."""
import os
import soundfile as sf
from datasets import load_dataset

os.makedirs("voices/candidates", exist_ok=True)
ds = load_dataset("fsicoli/common_voice_17_0", "en",
                  split="train", streaming=True, token=True,
                  trust_remote_code=True)
MAX_LABELED = 8   # per labeled gender bucket (female, male)
MAX_UNKNOWN = 4   # unknown gender must not crowd out labeled clips
MAX_SCAN = 60000  # give up after this many rows

seen_speakers = set()  # one clip per Common Voice contributor (client_id)
n_female = n_male = n_unknown = 0
found, scanned = 0, 0
stop_reason = "dataset exhausted"
for row in ds:
    scanned += 1
    if scanned % 2000 == 0:
        print(f"...scanned {scanned} rows, found {found} "
              f"(F={n_female} M={n_male} U={n_unknown})")
    if scanned >= MAX_SCAN:
        stop_reason = f"scanned {MAX_SCAN:,} rows"
        break
    accent = ((row.get("accents") or row.get("accent")) or "").lower()
    if "canad" not in accent:
        continue
    speaker = row.get("client_id")
    if not speaker or speaker in seen_speakers:  # dedupe by contributor
        continue
    audio = row["audio"]
    duration = len(audio["array"]) / audio["sampling_rate"]
    if duration < 5:  # Chatterbox wants a reasonably long reference
        continue
    gender = (row.get("gender") or "unknown").replace("_", "-")
    if "female" in gender:  # check female before male ("female" contains "male")
        if n_female >= MAX_LABELED:
            continue
        bucket = "female"
    elif "male" in gender:
        if n_male >= MAX_LABELED:
            continue
        bucket = "male"
    else:
        if n_unknown >= MAX_UNKNOWN:
            continue
        bucket = "unknown"
    fname = f"voices/candidates/{found:02d}_{gender}_{duration:.0f}s.wav"
    sf.write(fname, audio["array"], audio["sampling_rate"])
    print(f"saved {fname} | \"{(row.get('sentence') or '')[:60]}\"")
    seen_speakers.add(speaker)
    if bucket == "female":
        n_female += 1
    elif bucket == "male":
        n_male += 1
    else:
        n_unknown += 1
    found += 1
    if n_female >= MAX_LABELED and n_male >= MAX_LABELED:
        stop_reason = "both labeled buckets full"
        break
print(f"Done: {found} candidates (F={n_female} M={n_male} U={n_unknown}) "
      f"from {scanned} rows scanned — stopped because {stop_reason}.")