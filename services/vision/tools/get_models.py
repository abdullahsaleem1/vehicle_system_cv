"""Download the image model that reads vehicle details (about 600 MB, once) and keep the part we need (about 170 MB).

    python services/vision/tools/get_models.py [--file already_downloaded.pt]

Source: the OpenCLIP project's own release page (https://github.com/mlfoundations/open_clip, MIT licence).
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import tempfile
from pathlib import Path

import requests
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ivvsp_vision.vehicle_reader import VIEW_WEIGHTS  # noqa: E402

URL = "https://github.com/mlfoundations/open_clip/releases/download/v0.2-weights/vit_b_16-laion400m_e32-55e67d44.pt"
SHA256 = "55e67d44b44d9e39aaf299a5c616aaf10a655879d6bd5854027b4a254aa2e7d5"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", type=Path, help="use this file instead of downloading")
    args = ap.parse_args()
    if VIEW_WEIGHTS.is_file() and not args.file:
        print(f"{VIEW_WEIGHTS} is already there")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        path = args.file or Path(tmp) / "model.pt"
        if not args.file:
            print("downloading", URL)
            with requests.get(URL, stream=True, timeout=60) as r, path.open("wb") as f:
                r.raise_for_status()
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
        if sha256(path) != SHA256:
            print("The file is damaged or is not the published one. Delete it and try again.", file=sys.stderr)
            return 1
        # The old file format needs weights_only=False, which can run code from the file: safe only after the check above
        state = torch.load(path, map_location="cpu", weights_only=False)
    state = {k.removeprefix("module."): v for k, v in state.get("state_dict", state).items()}
    part = {k.removeprefix("visual."): v.half().clone() for k, v in state.items() if k.startswith("visual.")}
    VIEW_WEIGHTS.parent.mkdir(parents=True, exist_ok=True)
    torch.save(part, VIEW_WEIGHTS)
    print(f"saved {VIEW_WEIGHTS} ({VIEW_WEIGHTS.stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
