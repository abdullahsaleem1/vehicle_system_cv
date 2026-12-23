"""Train and measure the small heads that read colour, make, model, body type and signature from a vehicle's picture.

    python services/vision/tools/train_vehicle_heads.py --karachi <folder with train/ and test/> \\
        --vehicle-rear <folder with videos/Camera1/Set01.mp4 ... and xmls/Camera1/Set01/vehicles.xml ...>

It writes models/vehicle_heads.npz, trained on everything, and docs/report/results/vehicle_details.json, measured only
on vehicles left out of the training. It runs in minutes on a CPU, because the image model itself is not changed.

Data (neither set is in the repository):
* Vehicle images dataset for make and model recognition, Mohsin Ali, 2022, CC BY 4.0, doi 10.17632/hj3vvx5946.1:
  3,847 pictures from behind, taken in Karachi, 48 vehicle shapes.
* Vehicle-Rear, https://github.com/icarofua/vehicle-rear: two cameras on one street in Brazil, with colour, make, model
  and plate of each vehicle. It names no licence, so ask its authors before selling anything trained on it.

Extra packages, needed only here: scikit-learn.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

REPO = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(REPO / "services" / "vision"), str(Path(__file__).resolve().parent)]

from eval_vehicle_rear import load_vehicles  # noqa: E402
from ivvsp_vision.vehicle_reader import HEADS, MODEL_CONF, VehicleHeads, VehicleReader  # noqa: E402

COLORS = ["black", "white", "silver", "grey", "red", "maroon", "orange", "yellow", "green", "blue", "beige", "brown"]
BODIES = ["hatchback", "sedan", "suv", "van", "pickup"]
KINDS = {"rickshaw": "auto rickshaw", "car": "car", "truck": "truck", "van": "van", "pickup": "pickup truck", "bus": "bus"}
# folder name in the Karachi set: make, model as people here write it, body type
SHAPES = {
    "daiatsu_core": ("Daihatsu", "Cuore", "hatchback"), "daiatsu_hijet": ("Daihatsu", "Hijet", "van"),
    "daiatsu_mira": ("Daihatsu", "Mira", "hatchback"), "faw_v2": ("FAW", "V2", "hatchback"),
    "faw_xpv": ("FAW", "X-PV", "van"), "honda_brv": ("Honda", "BR-V", "suv"),
    "honda_city_1994": ("Honda", "City", "sedan"), "honda_city_2000": ("Honda", "City", "sedan"),
    "honda_city_aspire": ("Honda", "City", "sedan"), "honda_civic_1994": ("Honda", "Civic", "sedan"),
    "honda_civic_2005": ("Honda", "Civic", "sedan"), "honda_civic_2007": ("Honda", "Civic", "sedan"),
    "honda_civic_2015": ("Honda", "Civic", "sedan"), "honda_civic_2018": ("Honda", "Civic", "sedan"),
    "honda_grace": ("Honda", "Grace", "sedan"), "honda_vezell": ("Honda", "Vezel", "suv"),
    "kia_sportage": ("Kia", "Sportage", "suv"), "suzuki_alto_2007": ("Suzuki", "Alto", "hatchback"),
    "suzuki_alto_2019": ("Suzuki", "Alto", "hatchback"), "suzuki_alto_japan_2010": ("Suzuki", "Alto", "hatchback"),
    "suzuki_carry": ("Suzuki", "Carry", "pickup"), "suzuki_cultus_2018": ("Suzuki", "Cultus", "hatchback"),
    "suzuki_cultus_2019": ("Suzuki", "Cultus", "hatchback"), "suzuki_every": ("Suzuki", "Every", "van"),
    "suzuki_highroof": ("Suzuki", "Bolan", "van"), "suzuki_kyber": ("Suzuki", "Khyber", "hatchback"),
    "suzuki_liana": ("Suzuki", "Liana", "sedan"), "suzuki_margala": ("Suzuki", "Margalla", "sedan"),
    "suzuki_mehran": ("Suzuki", "Mehran", "hatchback"), "suzuki_swift": ("Suzuki", "Swift", "hatchback"),
    "suzuki_wagonr_2015": ("Suzuki", "Wagon R", "hatchback"), "toyota_aqua": ("Toyota", "Aqua", "hatchback"),
    "toyota_axio": ("Toyota", "Axio", "sedan"), "toyota_corolla_2000": ("Toyota", "Corolla", "sedan"),
    "toyota_corolla_2007": ("Toyota", "Corolla", "sedan"), "toyota_corolla_2011": ("Toyota", "Corolla", "sedan"),
    "toyota_corolla_2016": ("Toyota", "Corolla", "sedan"), "toyota_fortuner": ("Toyota", "Fortuner", "suv"),
    "toyota_hiace_2000": ("Toyota", "Hiace", "van"), "toyota_hiace_2012": ("Toyota", "Hiace", "van"),
    "toyota_landcruser": ("Toyota", "Land Cruiser", "suv"), "toyota_passo": ("Toyota", "Passo", "hatchback"),
    "toyota_pirus": ("Toyota", "Prius", "hatchback"), "toyota_prado": ("Toyota", "Prado", "suv"),
    "toyota_premio": ("Toyota", "Premio", "sedan"), "toyota_vigo": ("Toyota", "Hilux", "pickup"),
    "toyota_vitz": ("Toyota", "Vitz", "hatchback"), "toyota_vitz_2010": ("Toyota", "Vitz", "hatchback")}
# first word of the model in Vehicle-Rear -> body type. Models sold in several bodies are left out.
REAR_BODIES = {word: body for body, words in {
    "hatchback": "palio gol sandero celta uno clio hb20 polo onix c3 fox fit agile up! up ka march punto i30 stilo 206 207 208 147",
    "sedan": "logan classic siena cobalt civic voyage fluence corolla prisma sentra fusion jetta 320i 328i mondeo vectra symbol tempra azera versa",
    "suv": "duster ecosport tucson cr-v captiva sportage ix35 q7 x1 rav4 sorento pajero forester",
    "van": "doblo fiorino kombi kangoo ducato", "pickup": "strada saveiro montana ranger s10 hoggar l200 frontier amarok hilux courier",
}.items() for word in words.split()}


def rear_pictures(video: Path, labels: Path, camera: int) -> list[dict]:
    """One picture per labelled vehicle: the detector's box around the labelled plate."""
    from ultralytics import YOLO

    from ivvsp_vision.pipeline import VEHICLE_WEIGHTS

    model, cap, todo, out = YOLO(str(VEHICLE_WEIGHTS)), cv2.VideoCapture(str(video)), defaultdict(list), []
    for v in load_vehicles(labels):
        todo[v["frame"]].append(v)
    for n in range(max(todo) + 1):
        if not cap.grab():
            break
        if n not in todo:
            continue
        frame = cap.retrieve()[1]
        found = model.predict(frame, classes=[2, 3, 5, 7], conf=0.25, verbose=False)[0].boxes
        for v in todo[n]:
            x, y, w, h = v["box"]
            cx, cy = x + w / 2, y + h / 2
            around = [(b, int(c)) for b, c in zip(found.xyxy.int().tolist(), found.cls.tolist())
                      if b[0] <= cx <= b[2] and b[1] <= cy <= b[3]]
            if around:
                (x1, y1, x2, y2), cls = min(around, key=lambda z: (z[0][2] - z[0][0]) * (z[0][3] - z[0][1]))
                out.append({**v, "camera": camera, "cls": cls, "crop": frame[y1:y2, x1:x2].copy()})
    return out


def text_weights(names: list[str], prompts: list[str]) -> np.ndarray:
    """What the image model itself thinks each name looks like."""
    import open_clip
    import torch

    model = open_clip.create_model("ViT-B-16", pretrained=None).eval()
    model.load_state_dict(torch.load(TEXT_MODEL, map_location="cpu", weights_only=True))
    tok, rows = open_clip.get_tokenizer("ViT-B-16"), []
    with torch.inference_mode():
        for name in names:
            e = model.encode_text(tok([p.format(name) for p in prompts]))
            rows.append((e / e.norm(dim=-1, keepdim=True)).mean(0).numpy())
    w = np.stack(rows)
    return w / np.linalg.norm(w, axis=1, keepdims=True)


def fit(x: np.ndarray, y: np.ndarray, names: list[str], c: float, balanced: bool) -> tuple[np.ndarray, np.ndarray]:
    from sklearn.linear_model import LogisticRegression

    m = LogisticRegression(C=c, max_iter=3000, class_weight="balanced" if balanced else None).fit(x, y)
    w, b = np.zeros((len(names), x.shape[1]), np.float32), np.full(len(names), -50.0, np.float32)
    for row, name in enumerate(m.classes_):
        w[names.index(name)], b[names.index(name)] = m.coef_[row], m.intercept_[row]
    return w, b


def fit_signature(f: np.ndarray, plates: np.ndarray, cameras: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Shrink the directions in which two pictures of one vehicle differ between the cameras (within-class whitening)."""
    diff = [f[i] - f[j] for i in np.where(cameras == 1)[0] for j in np.where((cameras == 2) & (plates == plates[i]))[0]]
    within = np.cov(np.array(diff).T, bias=True) / 2 + 0.3 * np.eye(f.shape[1]) * np.trace(np.cov(f.T)) / f.shape[1]
    values, vectors = np.linalg.eigh(within)
    turn = vectors @ np.diag(values ** -0.5) @ vectors.T
    return f.mean(0), turn / np.abs(turn).max()


def folds(groups: np.ndarray, k: int = 5) -> list[np.ndarray]:
    """Test masks. All pictures of one plate stay together."""
    names = np.random.RandomState(0).permutation(sorted(set(groups)))
    return [np.isin(groups, names[i::k]) for i in range(k)]


def matching(sig: np.ndarray, plates: np.ndarray, cameras: np.ndarray) -> dict:
    """Search camera 2 with each vehicle of camera 1 that is there too."""
    ga = np.where(cameras == 2)[0]
    q = np.array([i for i in np.where(cameras == 1)[0] if plates[i] in set(plates[ga])])
    s = sig[q] @ sig[ga].T
    same = plates[q][:, None] == plates[ga][None]
    ranked = np.take_along_axis(same, np.argsort(-s, axis=1), 1)
    out = {"searches": len(q), "vehicles_searched": len(ga), "right_first": int(ranked[:, 0].sum()),
           "right_in_first_5": int(ranked[:, :5].any(1).sum()), "at_similarity": {}}
    for t in (0.4, 0.45, 0.5, 0.55, 0.6):
        out["at_similarity"][str(t)] = {"same_vehicle_kept_pct": round(100 * float((s[same] >= t).mean()), 1),
                                        "other_vehicles_kept_pct": round(100 * float((s[~same] >= t).mean()), 2)}
    return out


def main() -> int:
    global TEXT_MODEL
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--karachi", type=Path, required=True)
    ap.add_argument("--vehicle-rear", type=Path, required=True)
    ap.add_argument("--text-model", type=Path, required=True, help="the whole OpenCLIP model, saved as a plain state dict")
    ap.add_argument("--cache", type=Path, help="keep the image features here, to train again quickly")
    ap.add_argument("--out", type=Path, default=REPO / "docs" / "report" / "results" / "vehicle_details.json")
    args = ap.parse_args()
    TEXT_MODEL = args.text_model
    if args.cache and args.cache.is_file():
        z = np.load(args.cache, allow_pickle=False)
        kf, kfolder, ktest, rf, rows = z["kf"], z["kfolder"], z["ktest"], z["rf"], json.loads(str(z["rows"]))
    else:
        reader = VehicleReader("cpu")
        batches = lambda pics: np.vstack([reader.features(pics[i:i + 32]) for i in range(0, len(pics), 32)])  # noqa: E731
        files = sorted(p for p in args.karachi.glob("*/*/*") if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
        kf = np.vstack([batches([cv2.imread(str(p)) for p in files[i:i + 320]]) for i in range(0, len(files), 320)])
        kfolder = np.array([p.parent.name.lower().replace(" ", "_") for p in files])
        ktest = np.array([p.parent.parent.name == "test" for p in files])
        rows = []
        for cam in (1, 2):
            rows += rear_pictures(args.vehicle_rear / "videos" / f"Camera{cam}" / "Set01.mp4",
                                  args.vehicle_rear / "xmls" / f"Camera{cam}" / "Set01" / "vehicles.xml", cam)
        rf = batches([r.pop("crop") for r in rows])
        if args.cache:
            np.savez(args.cache, kf=kf, kfolder=kfolder, ktest=ktest, rf=rf, rows=json.dumps(rows))

    shapes = sorted(set(kfolder))
    plates, cameras = np.array([r["plate"] for r in rows]), np.array([r["camera"] for r in rows])
    cars = np.array([not r["motorcycle"] for r in rows])
    color = np.array([{"golden": "beige"}.get(r["color"].lower(), r["color"].lower()) for r in rows])
    rbody = np.array([REAR_BODIES.get((r["model"].split() or [""])[0], "") for r in rows])
    kbody = np.array([SHAPES[k][2] for k in kfolder])
    has_color, has_body = cars & np.isin(color, COLORS), cars & (rbody != "")
    text = {"color_text": text_weights(COLORS, ["a photo of a {} car", "a {} vehicle seen from behind", "a {} car on a road",
                                                "a cctv photo of a {} vehicle"]),
            "kind_text": text_weights(list(KINDS.values()), ["a photo of a {} on a road"])}
    names = json.dumps({"color": COLORS, "body": BODIES, "kind": list(KINDS), "model": [SHAPES[k][:2] for k in shapes]})

    def heads(k: np.ndarray, r: np.ndarray) -> dict:
        """Train on the chosen Karachi (k) and Vehicle-Rear (r) pictures."""
        out = dict(text)
        out["color_w"], out["color_b"] = fit(rf[r & has_color], color[r & has_color], COLORS, 30, False)
        out["model_w"], out["model_b"] = fit(kf[k], kfolder[k], shapes, 100, True)
        out["body_w"], out["body_b"] = fit(np.vstack([kf[k], rf[r & has_body]]), np.r_[kbody[k], rbody[r & has_body]], BODIES, 10, True)
        out["sig_mean"], out["sig_turn"] = fit_signature(rf[r], plates[r], cameras[r])
        return {n: v.astype(np.float16) if v.ndim == 2 else v.astype(np.float32) for n, v in out.items()}

    def save(path: Path, w: dict) -> VehicleHeads:
        np.savez_compressed(path, names=names, **w)
        return VehicleHeads(path)

    trial = args.out.with_suffix(".trial.npz")
    pc, pb = np.zeros((len(rows), len(COLORS))), np.zeros((len(rows), len(BODIES)))
    for test in folds(plates):
        h = save(trial, heads(~ktest, ~test))
        pc[test], pb[test] = h.color(rf[test]), h.body(rf[test])
    half = folds(plates, 2)[0]
    h = save(trial, heads(~ktest, half))
    trial.unlink()
    pm, truth = h.model(kf[ktest]), kfolder[ktest]
    guess, sure = np.array(shapes)[pm.argmax(1)], pm.max(1) >= MODEL_CONF
    label = lambda a: np.array([" ".join(SHAPES[k][:2]) for k in a])  # noqa: E731
    make = lambda a: np.array([SHAPES[k][0] for k in a])  # noqa: E731
    listed = np.array([any(w in r["model"] for w in ("civic", "corolla", "city", "sportage", "hilux")) for r in rows])
    foreign = h.model(rf[cars & ~listed]).max(1) >= MODEL_CONF
    named_color, named_body = np.array(COLORS)[pc.argmax(1)], np.array(BODIES)[pb.argmax(1)]
    good, csure = (named_color == color)[has_color], pc.max(1)[has_color] >= 0.7
    result = {
        "color": {"vehicles": int(has_color.sum()), "right": int(good.sum()), "sure": int(csure.sum()), "sure_and_right": int(good[csure].sum()),
                  "note": "labels come from the registration papers; some are visibly wrong, such as orange taxis labelled black"},
        "model_karachi_test": {"pictures": int(ktest.sum()), "shape_right": int((guess == truth).sum()), "model_right": int((label(guess) == label(truth)).sum()),
                               "make_right": int((make(guess) == make(truth)).sum()), "sure": int(sure.sum()),
                               "sure_and_model_right": int((label(guess) == label(truth))[sure].sum())},
        "unlisted_models": {"vehicles": len(foreign), "wrongly_named": int(foreign.sum())},
        "body_vehicle_rear": {"vehicles": int(has_body.sum()), "right": int((named_body == rbody)[has_body].sum())},
        "body_karachi_test": {"pictures": int(ktest.sum()), "right": int((np.array(BODIES)[h.body(kf[ktest]).argmax(1)] == kbody[ktest]).sum())},
        "matching": matching(h.signature(rf[~half]), plates[~half], cameras[~half]),
    }
    print(json.dumps(result, indent=1))
    args.out.write_text(json.dumps(result, indent=1) + "\n")
    save(HEADS, heads(np.ones(len(kf), bool), np.ones(len(rf), bool)))
    print("saved", HEADS, HEADS.stat().st_size // 1024, "KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
