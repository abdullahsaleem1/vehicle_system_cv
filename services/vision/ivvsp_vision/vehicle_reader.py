"""Vehicle details from one picture (FR-17, FR-18): colour, make, model, body type and an appearance signature.

One image model (OpenCLIP ViT-B/16, trained by its authors on LAION-400M) turns the vehicle's picture into 512 numbers.
Small linear heads, trained in tools/train_vehicle_heads.py, read the details from those numbers:

* colour, trained on the Vehicle-Rear video and mixed with the image model's own text knowledge, because that video has
  few yellow, maroon and brown vehicles;
* make and model, trained on 48 vehicle shapes from Karachi. Below ``MODEL_CONF`` the model stays unknown;
* body type (hatchback, sedan, SUV, van, pickup, truck, rickshaw);
* the signature: the same numbers turned so that pictures of one vehicle from two cameras come close together.

The image model is not in the repository (tools/get_models.py downloads it). The heads are.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

MODELS = Path(__file__).resolve().parents[1] / "models"
VIEW_WEIGHTS = MODELS / "vehicle_view.pt"
HEADS = MODELS / "vehicle_heads.npz"
SIGNATURE_VERSION = "clip-b16-1"       # signatures of different versions must not be compared
VEHICLE_CLASSES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}      # COCO ids used by the detector
SIZE = 224
MEAN = np.array([0.48145466, 0.4578275, 0.40821073], np.float32)
STD = np.array([0.26862954, 0.26130258, 0.27577711], np.float32)
MODEL_CONF = 0.8
TEXT_SHARE = 0.5
RICKSHAW_CONF = 0.9


def softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max(axis=-1, keepdims=True))
    return e / e.sum(axis=-1, keepdims=True)


@dataclass
class VehicleDetails:
    color: str | None = None
    color_confidence: float | None = None
    make: str | None = None
    model: str | None = None
    model_confidence: float | None = None
    body_type: str | None = None
    body_type_confidence: float | None = None
    signature: list[float] = field(default_factory=list)


class VehicleHeads:
    """The linear heads. Input: unit-length image features."""

    def __init__(self, path: Path = HEADS) -> None:
        z = np.load(path)
        self.w = {k: z[k].astype(np.float32) for k in z.files if k != "names"}
        self.names = json.loads(str(z["names"]))

    def _linear(self, head: str, f: np.ndarray) -> np.ndarray:
        return softmax(f @ self.w[f"{head}_w"].T + self.w[f"{head}_b"])

    def _text(self, head: str, f: np.ndarray, scale: float) -> np.ndarray:
        return softmax(scale * f @ self.w[f"{head}_text"].T)

    def color(self, f: np.ndarray) -> np.ndarray:
        return (1 - TEXT_SHARE) * self._linear("color", f) + TEXT_SHARE * self._text("color", f, 60)

    def model(self, f: np.ndarray) -> np.ndarray:
        return self._linear("model", f)

    def body(self, f: np.ndarray) -> np.ndarray:
        return self._linear("body", f)

    def kind(self, f: np.ndarray) -> np.ndarray:
        return self._text("kind", f, 60)

    def signature(self, f: np.ndarray) -> np.ndarray:
        v = (f - self.w["sig_mean"]) @ self.w["sig_turn"]
        return v / np.linalg.norm(v, axis=-1, keepdims=True)

    def describe(self, f: np.ndarray, cls: int | None) -> VehicleDetails:
        out = VehicleDetails(signature=self.signature(f).round(5).tolist())
        vtype = VEHICLE_CLASSES.get(cls)
        if vtype == "motorcycle":          # its picture is mostly the rider: 10 of 45 colours were right
            out.body_type, out.body_type_confidence = "motorcycle", 1.0
            return out
        p = self.color(f)
        out.color, out.color_confidence = self.names["color"][int(p.argmax())], round(float(p.max()), 3)
        if vtype == "bus":
            out.body_type, out.body_type_confidence = "bus", 1.0
            return out
        if vtype == "truck":               # the detector also calls rickshaws, pickups and vans trucks
            p = self.kind(f)
            kind, conf = self.names["kind"][int(p.argmax())], float(p.max())
            if kind == "truck" or (kind == "rickshaw" and conf >= RICKSHAW_CONF):
                out.body_type, out.body_type_confidence = kind, round(conf, 3)
                return out
        p = self.body(f)
        out.body_type, out.body_type_confidence = self.names["body"][int(p.argmax())], round(float(p.max()), 3)
        p = self.model(f)
        if p.max() >= MODEL_CONF:
            out.make, out.model = self.names["model"][int(p.argmax())]
            out.model_confidence = round(float(p.max()), 3)
        return out


class VehicleReader:
    def __init__(self, device: str | int = "cpu", weights: Path = VIEW_WEIGHTS) -> None:
        import open_clip
        import torch

        if not weights.is_file():
            raise FileNotFoundError(f"{weights} is missing. Run: python services/vision/tools/get_models.py")
        self.torch = torch
        self.device = f"cuda:{device}" if isinstance(device, int) else device
        self.half = self.device.startswith("cuda")
        net = open_clip.create_model("ViT-B-16", pretrained=None).visual
        net.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True))
        self.net = (net.half() if self.half else net.float()).eval().to(self.device)
        self.heads = VehicleHeads() if HEADS.is_file() else None       # missing only while the heads are being trained

    def features(self, crops: list[np.ndarray]) -> np.ndarray:
        """Unit-length image features, one row per picture. Pictures are squeezed to a square, so nothing is cut off."""
        x = np.stack([(cv2.resize(c, (SIZE, SIZE), interpolation=cv2.INTER_AREA)[:, :, ::-1] / 255.0 - MEAN) / STD
                      for c in crops]).astype(np.float32).transpose(0, 3, 1, 2)
        with self.torch.inference_mode():
            t = self.torch.from_numpy(x).to(self.device)
            f = self.net(t.half() if self.half else t).float().cpu().numpy()
        return f / np.linalg.norm(f, axis=1, keepdims=True)

    def read(self, crop: np.ndarray | None, cls: int | None) -> VehicleDetails:
        if crop is None or crop.size == 0:
            return VehicleDetails()
        return self.heads.describe(self.features([crop])[0], cls)
