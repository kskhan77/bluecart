"""The model behind the Blue Cart Check app: one photo in, one of four labels out.

    photo -> ResNet-50 (ImageNet weights, frozen) -> 2048 numbers -> standardise -> logistic regression -> 4 probabilities

The logistic-regression part is read from two small files (blue_cart_head.npz, model_info.json). They ship in
app/model/. When the environment variable BLUECART_MODEL_REPO names a Hugging Face model repository, the same two
files are downloaded from there instead, so the app does not depend on files on one computer.

    from predictor import Predictor
    result = Predictor().predict("photo.jpg")      # {"label": "accepted", "confidence": 0.91, ...}
"""
import json
import os
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps, UnidentifiedImageError

HERE = Path(__file__).resolve().parent
MIN_SIDE = 64                      # smaller than this is an icon, not a photo of an item
MAX_PIXELS = 50_000_000            # 50 megapixels; larger files are refused instead of filling the memory
MAX_BYTES = 20 * 1024 * 1024       # 20 MB
UNSURE_BELOW = 0.60                # under this confidence the app says the model is not sure and shows its second choice
ITEM_NAME_FROM = 0.35              # the item guess is shown from this probability up
OUTSIDE_FROM = 0.50                # things the model never saw (plants, yard waste) are answered by rule from here up
NOT_AN_ITEM_FROM = 0.50            # photos that look like a person, a room, an animal or a screen are refused from here up
BOX_SCORE_FROM = 0.15              # the object detector's boxes are used from this score up
MAX_ITEMS = 6                      # at most this many items are marked in one photo
Image.MAX_IMAGE_PIXELS = MAX_PIXELS

# What each label means for the person holding the item (City of Flint curbside rules, see annotation/guidelines.md).
LABEL_TEXT = {
    "accepted": ("Accepted", "Goes in the blue cart as it is: clean, empty and loose."),
    "accepted_after_prep": ("Accepted after prep", "The material is accepted, but prepare it first: empty it, rinse it, flatten it or take it out of the bag."),
    "not_accepted": ("Not accepted", "Do not put it in the blue cart. Use the trash, or a drop-off site for items such as bags, foam or electronics."),
    "cannot_determine": ("Cannot determine", "The photo does not show enough to decide. Take a closer, sharper photo of the single item."),
}


class BadInput(ValueError):
    """The input cannot be scored. The message is written for the person using the app."""


class NotAnItem(BadInput):
    """The photo does not show one item (a person, a room, an animal, a screen). Such photos are never kept."""


class ItemNamer:
    """Names the item in the photo with CLIP (zero-shot), so the app can show the rule that applies to it.

    Only the image half of a small CLIP model (MobileCLIP2-S0) is loaded, from app/model/clip_visual.safetensors; the
    text half was applied once by models/export_item_names.py and its output is read from item_names.npz. If open_clip is not installed, or BLUECART_ITEM_NAMES=0, the app runs without
    item names (ok is False).
    """

    def __init__(self, model_dir):
        self.ok = False
        if os.environ.get("BLUECART_ITEM_NAMES", "1").strip() == "0":
            return
        try:
            import open_clip
            info = json.loads((Path(model_dir) / "item_names.json").read_text(encoding="utf-8"))
            self.text = torch.from_numpy(np.load(Path(model_dir) / "item_names.npz", allow_pickle=False)["text"])
            from open_clip.model import CLIPVisionCfg, _build_vision_tower
            from safetensors.torch import load_file
            cfg = open_clip.get_model_config(info["clip_model"])
            vision = dict(cfg["vision_cfg"])
            vision["timm_model_pretrained"] = False      # the weights come from our file, not from the internet
            self.visual = _build_vision_tower(cfg["embed_dim"], CLIPVisionCfg(**vision))
            weights = load_file(Path(model_dir) / "clip_visual.safetensors")
            self.visual.load_state_dict({k: v.float() if v.is_floating_point() else v for k, v in weights.items()})
            self.prep = open_clip.image_transform(info["image_size"], is_train=False, mean=tuple(info["mean"]), std=tuple(info["std"]),
                                                  interpolation=info["interpolation"], resize_mode=info["resize_mode"])
            self.visual.eval()
        except Exception as e:                           # no library, no files, no download: the app still works
            print(f"item names are off: {type(e).__name__}: {e}")
            return
        self.items, self.temperature = info["items"], info["temperature"]
        self.families = sorted({i["family"] for i in self.items})
        self.ok = True

    def name(self, img):
        """Best guess for the item: {"name", "confidence", "rule", "expects"}, plus how much the photo looks like no item."""
        with torch.no_grad():
            v = self.visual(self.prep(img).unsqueeze(0))[0]
            p = torch.softmax(self.temperature * (v / v.norm()) @ self.text.T, dim=0).numpy()
        other = float(sum(q for q, i in zip(p, self.items) if i["kind"] == "other"))
        fam = {f: 0.0 for f in self.families}
        for q, i in zip(p, self.items):
            fam[i["family"]] += float(q)
        best_family = max((f for f in fam if any(i["family"] == f and i["kind"] == "item" for i in self.items)), key=fam.get)
        member = max((k for k, i in enumerate(self.items) if i["family"] == best_family), key=lambda k: p[k])
        it = self.items[member]
        other_name = max((k for k, i in enumerate(self.items) if i["kind"] == "other"), key=lambda k: p[k])
        out = [k for k, i in enumerate(self.items) if i["kind"] == "outside"]
        outside = None                                   # something the four-label model was never trained on (a plant, yard waste)
        if out:
            k = max(out, key=lambda k: p[k])
            outside = {"name": self.items[k]["name"], "confidence": float(sum(p[j] for j in out)), "rule": self.items[k]["rule"],
                       "expects": "not_accepted"}
        return ({"name": it["name"], "confidence": fam[best_family], "rule": it["rule"], "expects": it["expects"]},
                other, self.items[other_name]["name"], outside)


class ItemFinder:
    """Finds where the things are in a photo with several items, so each one can get its own answer.

    A ready-made object detector (torchvision Faster R-CNN, MobileNetV3 backbone, trained on COCO) is used only for
    its boxes. Its own class names are ignored (it knows 80 everyday objects, not our items): every box is cut out
    and then named and judged by the same two models as a single-item photo. Off when BLUECART_MULTI=0 or on any
    loading error (ok is False); the app then treats every photo as one item, as before.
    """

    def __init__(self):
        self.ok = False
        if os.environ.get("BLUECART_MULTI", "1").strip() == "0":
            return
        try:
            from torchvision.models.detection import FasterRCNN_MobileNet_V3_Large_320_FPN_Weights as W
            from torchvision.models.detection import fasterrcnn_mobilenet_v3_large_320_fpn
            self.net = fasterrcnn_mobilenet_v3_large_320_fpn(weights=W.DEFAULT, box_score_thresh=BOX_SCORE_FROM)   # first start downloads ~75 MB
            self.net.eval()
            self.person = W.DEFAULT.meta["categories"].index("person")
        except Exception as e:
            print(f"several-items mode is off: {type(e).__name__}: {e}")
            return
        self.ok = True

    def boxes(self, img):
        """Boxes (left, top, right, bottom in pixels) of the separate things in the photo, best first, without people."""
        from torchvision.ops import nms
        from torchvision.transforms.functional import to_tensor
        small = img.copy()
        small.thumbnail((640, 640))                          # the detector works at 320 px anyway; a 12-megapixel photo would only cost memory
        with torch.no_grad():
            out = self.net([to_tensor(small)])[0]
        keep = out["labels"] != self.person
        b, s = out["boxes"][keep] * (img.width / small.width), out["scores"][keep]
        area = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1]) / (img.width * img.height)
        ok = (area >= 0.02) & (area <= 0.80)                 # not a speck, and not the whole photo
        ok &= ((b[:, 2] - b[:, 0]) < 0.95 * img.width) & ((b[:, 3] - b[:, 1]) < 0.95 * img.height)   # edge-to-edge strips are background
        b, s, area = b[ok], s[ok], area[ok]
        order = nms(b, s, 0.35)                              # the same thing found twice counts once
        chosen = []
        for i in order.tolist():
            x0, y0, x1, y1 = b[i].tolist()
            inside = False                                   # a box that shares much of its area with a chosen one is the same thing
            for c in chosen:
                w, h = min(x1, c[2]) - max(x0, c[0]), min(y1, c[3]) - max(y0, c[1])
                if w > 0 and h > 0 and w * h >= 0.3 * min((x1 - x0) * (y1 - y0), (c[2] - c[0]) * (c[3] - c[1])):
                    inside = True
            if not inside:
                chosen.append((x0, y0, x1, y1))
        return chosen[:MAX_ITEMS + 4]


class Predictor:
    def __init__(self, model_dir=None, threads=None):
        head_path, info_path = self._files(model_dir)
        self.info = json.loads(Path(info_path).read_text(encoding="utf-8"))
        self.labels = self.info["labels"]
        z = np.load(head_path, allow_pickle=False)
        self.mean, self.scale = torch.from_numpy(z["mean"]), torch.from_numpy(z["scale"])
        self.coef, self.intercept = torch.from_numpy(z["coef"]), torch.from_numpy(z["intercept"])
        if threads:
            torch.set_num_threads(threads)
        from torchvision.models import ResNet50_Weights, resnet50
        weights = ResNet50_Weights.IMAGENET1K_V2
        self.backbone = resnet50(weights=weights)       # first start downloads ~100 MB of weights
        self.backbone.fc = torch.nn.Identity()
        self.backbone.eval()
        self.prep = weights.transforms()
        self.finder = ItemFinder()
        self.namer = ItemNamer(Path(head_path).parent if model_dir or not os.environ.get("BLUECART_MODEL_REPO", "").strip() else HERE / "model")

    @staticmethod
    def _files(model_dir):
        repo = os.environ.get("BLUECART_MODEL_REPO", "").strip()
        if repo and model_dir is None:
            from huggingface_hub import hf_hub_download
            return hf_hub_download(repo, "blue_cart_head.npz"), hf_hub_download(repo, "model_info.json")
        d = Path(model_dir) if model_dir else HERE / "model"
        return d / "blue_cart_head.npz", d / "model_info.json"

    @staticmethod
    def open_image(source):
        """A file path or a PIL image -> an upright RGB image. Raises BadInput with a helpful message."""
        if source is None or source == "":
            raise BadInput("No photo yet. Upload a photo of one item, or pick one of the examples.")
        if isinstance(source, Image.Image):
            img = source
        else:
            path = Path(source)
            if not path.is_file():
                raise BadInput("The photo could not be read. Please upload it again.")
            if path.stat().st_size == 0:
                raise BadInput("That file is empty. Please upload a photo (JPG, PNG or WebP).")
            if path.stat().st_size > MAX_BYTES:
                raise BadInput(f"That file is larger than {MAX_BYTES // (1024 * 1024)} MB. Please upload a smaller photo.")
            try:
                img = Image.open(path)
                img.load()
            except Image.DecompressionBombError:
                raise BadInput("That image is too large (more than 50 megapixels). Please upload a smaller photo.") from None
            except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
                raise BadInput("That file is not a photo this app can read. Please upload a JPG, PNG or WebP image.") from None
        if img.width * img.height > MAX_PIXELS:
            raise BadInput("That image is too large (more than 50 megapixels). Please upload a smaller photo.")
        if min(img.size) < MIN_SIDE:
            raise BadInput(f"That image is too small ({img.width} x {img.height} pixels). Use a photo at least {MIN_SIDE} pixels on each side.")
        return ImageOps.exif_transpose(img).convert("RGB")     # phone photos: apply the stored rotation

    def predict(self, source):
        """Returns label, readable name, advice, confidence, all four probabilities, the item guess with its rule, and
        the time taken in seconds. Raises NotAnItem when the photo shows a person, a room, an animal or a screen."""
        return self._score(self.open_image(source))

    def _score(self, img):
        """The answer for one upright RGB image (a whole photo, or one item cut out of it)."""
        start = time.perf_counter()
        item, outside = None, None
        if self.namer.ok:
            item, other, other_name, outside = self.namer.name(img)
            if other >= NOT_AN_ITEM_FROM:
                raise NotAnItem(f"This looks like {other_name}, not a single item. Take a photo of just the item, "
                                "close up, with nothing else in the picture. This photo was not saved.")
            if item["confidence"] < ITEM_NAME_FROM:
                item = None
        with torch.no_grad():
            feats = self.backbone(self.prep(img).unsqueeze(0))[0]
            probs = torch.softmax(((feats - self.mean) / self.scale) @ self.coef.T + self.intercept, dim=0).numpy()
        by_rule = bool(outside and outside["confidence"] >= OUTSIDE_FROM)
        if by_rule:
            # Not household packaging at all (a plant, leaves, branches): the model has four answers and none of its training
            # photos looked like this, so its answer would be a guess. The item name decides: not accepted.
            item = outside
            probs = probs * (1 - outside["confidence"])
            probs[self.labels.index("not_accepted")] += outside["confidence"]
        seconds = time.perf_counter() - start
        best = int(probs.argmax())
        label = self.labels[best]
        name, advice = LABEL_TEXT[label]
        second = int(np.argsort(-probs)[1])
        seen = item["name"] if item else None            # what the item looks like, kept even when its rule is left out
        # The item's rule is shown only when it supports the model's label. When the two disagreed on our 617 labeled
        # photos, the model was right 35 times and the rule 4 times (the item guess was the wrong one), so a rule that
        # contradicts the label is not shown: it would mislead more often than help.
        conflict = None                                  # the rule that disagrees with the label, kept so the app can say "uncertain"
        if item and item["expects"] and label != "cannot_determine" and (item["expects"] == "not_accepted") != (label == "not_accepted"):
            conflict, item = item, None
        return {"label": label, "label_name": name, "advice": advice, "confidence": float(probs[best]),
                "sure": bool(probs[best] >= UNSURE_BELOW), "item": item, "seen": seen, "by_rule": by_rule, "conflict": conflict,
                "second": {"label": self.labels[second], "label_name": LABEL_TEXT[self.labels[second]][0], "confidence": float(probs[second])},
                "probabilities": {l: float(p) for l, p in zip(self.labels, probs)}, "seconds": seconds}

    def find_items(self, source):
        """For a photo with several items: [{"box": (left, top, right, bottom) as fractions of the photo, "result": answer}].

        Each box from the object detector is cut out with a small margin and scored like a single photo. A cut-out
        is kept only when the naming model recognises one of our items in it. Fewer than two kept items means the
        photo is treated as a single-item photo (an empty list is returned).
        """
        if not (self.finder.ok and self.namer.ok):
            return []
        img = self.open_image(source)
        found, names = [], {}
        for x0, y0, x1, y1 in self.finder.boxes(img):
            mx, my = 0.06 * (x1 - x0), 0.06 * (y1 - y0)
            box = (max(0, x0 - mx), max(0, y0 - my), min(img.width, x1 + mx), min(img.height, y1 + my))
            if min(box[2] - box[0], box[3] - box[1]) < MIN_SIDE:
                continue
            try:
                r = self._score(img.crop(tuple(int(v) for v in box)))
            except NotAnItem:
                continue
            if not r["seen"]:
                continue
            found.append({"box": (box[0] / img.width, box[1] / img.height, box[2] / img.width, box[3] / img.height), "result": r})
            if len(found) == MAX_ITEMS:
                break
        return found if len(found) >= 2 else []
