"""Speech-to-text accuracy (NFR-14): word accuracy = 1 - WER over a set of recordings.

A test set is a folder with audio files and a manifest.csv:  file,language,reference
    complaint01.m4a,ur,"گاڑی نے سگنل توڑا"
    complaint02.wav,en,"A white car jumped the red light at Kalma Chowk"

    # build a synthetic English baseline with the Windows voices (no recording needed)
    yolo_env\\Scripts\\python.exe services\\api\\scripts\\eval_voice.py --make-tts demo\\voice_eval\\tts_en
    # score any set (TTS baseline, or real recordings made by the team)
    yolo_env\\Scripts\\python.exe services\\api\\scripts\\eval_voice.py demo\\voice_eval\\tts_en --tag tts_en

Results go to docs/report/results/voice_<tag>.json. Category suggestion accuracy is
reported too when the manifest has a ``category`` column.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "services" / "api"))

# Complaint-style sentences with Pakistani place names and plates, and the category a
# reviewer would expect. Used for the synthetic baseline.
TTS_SET = [
    ("A white car jumped the red light at Kalma Chowk and almost hit a motorcycle.", "signal_violation"),
    ("A truck is parked on the main road outside Services Hospital and is blocking an ambulance.", "illegal_parking"),
    ("Two boys on a motorcycle are doing one wheeling on Canal Road near Thokar.", "reckless_driving"),
    ("There is a big pothole on Ferozepur Road near the metro station.", "road_hazard"),
    ("A rickshaw driver ignored the traffic signal at Liberty Chowk.", "signal_violation"),
    ("Cars are double parked in front of the school gate in Model Town every morning.", "illegal_parking"),
    ("A bus was driving very fast and overtaking from the wrong side on Mall Road.", "reckless_driving"),
    ("Oil has spilled on the road at Gulberg Main Boulevard and bikes are slipping.", "road_hazard"),
    ("The traffic light at Shadman Chowk is broken and nobody is controlling the traffic.", "road_hazard"),
    ("A black Corolla with number plate L E A eighteen fifty six was racing on the Ring Road.", "reckless_driving"),
    ("A van is parked on the footpath near Anarkali Bazaar so people are walking on the road.", "illegal_parking"),
    ("A car crossed the red signal at Jail Road while pedestrians were crossing.", "signal_violation"),
    ("There was an accident near Expo Centre and the road is blocked.", "road_hazard"),
    ("A loader rickshaw is overloaded with iron rods and is dangerous for other vehicles.", "reckless_driving"),
    ("Someone has parked a car in the disabled parking area at Packages Mall.", "illegal_parking"),
]


def words(text: str) -> list[str]:
    # Marks above and below letters are optional in Urdu, and keyboards type two forms of ye and kaf
    text = "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))
    text = text.translate(str.maketrans("\u064a\u0649\u0643\u06c0", "\u06cc\u06cc\u06a9\u06c1"))
    text = re.sub(r"[^\w\s]", " ", text)          # \w keeps Urdu letters as well
    return text.split()


def wer(ref: list[str], hyp: list[str]) -> tuple[int, int]:
    """Word-level Levenshtein distance; returns (edits, reference length)."""
    d = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(hyp, 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
            prev, d[j] = d[j], cur
    return d[len(hyp)], len(ref)


def make_tts(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    for voice in ("Microsoft David Desktop", "Microsoft Zira Desktop"):
        for i, (sentence, cat) in enumerate(TTS_SET, 1):
            name = f"{voice.split()[1].lower()}_{i:02d}.wav"
            ps = ("Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                  f"$s.SelectVoice('{voice}'); $s.Rate=0; $s.SetOutputToWaveFile('{folder / name}'); "
                  f"$s.Speak(\"{sentence}\"); $s.Dispose()")
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
            rows.append({"file": name, "language": "en", "reference": sentence, "category": cat})
    with open(folder / "manifest.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["file", "language", "reference", "category"])
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} clips to {folder}")


def evaluate(folder: Path, tag: str) -> None:
    from ivvsp import voice

    rows = list(csv.DictReader(open(folder / "manifest.csv", encoding="utf-8")))
    per_lang: dict[str, list[int]] = {}
    items, cat_ok, cat_n, times = [], 0, 0, []
    voice.transcribe(folder / rows[0]["file"])                     # load the model once
    for r in rows:
        t0 = time.perf_counter()
        out = voice.transcribe(folder / r["file"])
        times.append(time.perf_counter() - t0)
        e, n = wer(words(r["reference"]), words(out["text"]))
        per_lang.setdefault(r["language"], [0, 0])
        per_lang[r["language"]][0] += e
        per_lang[r["language"]][1] += n
        suggested = out["suggested_category"].value if out["suggested_category"] else None
        if r.get("category"):
            cat_n += 1
            cat_ok += suggested == r["category"]
        items.append({"file": r["file"], "reference": r["reference"], "transcript": out["text"],
                      "detected_language": out["language"], "word_errors": e, "words": n,
                      "suggested_category": suggested, "expected_category": r.get("category")})
        print(f"{r['file']}: {e}/{n} errors  ->  {out['text']}")
    edits = sum(v[0] for v in per_lang.values())
    total = sum(v[1] for v in per_lang.values())
    res = {
        "set": str(folder.relative_to(REPO)) if folder.is_relative_to(REPO) else str(folder),
        "model": voice.MODEL_SIZE, "device": "cpu int8", "clips": len(rows),
        "word_accuracy_pct": round(100 * (1 - edits / total), 1), "wer_pct": round(100 * edits / total, 1),
        "per_language": {k: {"word_accuracy_pct": round(100 * (1 - e / n), 1), "words": n}
                         for k, (e, n) in per_lang.items()},
        "category_suggestion_accuracy_pct": round(100 * cat_ok / cat_n, 1) if cat_n else None,
        "mean_seconds_per_clip": round(sum(times) / len(times), 2),
        "items": items,
    }
    dst = REPO / "docs" / "report" / "results" / f"voice_{tag}.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "items"}, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", nargs="?")
    ap.add_argument("--make-tts")
    ap.add_argument("--tag", default="set")
    a = ap.parse_args()
    if a.make_tts:
        make_tts(Path(a.make_tts).resolve())
    if a.folder:
        evaluate(Path(a.folder).resolve(), a.tag)


if __name__ == "__main__":
    main()
