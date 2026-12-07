"""Phase 3: the list of item names the app can recognise, with the Flint rule for each.

The four-label model says *whether* an item goes in the blue cart. It cannot say *what* the item is, so it cannot
give a reason ("this is a cup, and cups are never accepted"). For that the app uses a second, ready-made model with
no training of ours: a small CLIP model (MobileCLIP2-S0, Apple, via open_clip; its image half has 11 million
weights, about 45 MB, so it runs next to the ResNet-50 on a 1 GB server). CLIP compares the photo with short texts such as
"a photo of a disposable paper cup" and picks the closest one (zero-shot classification).

This script turns the texts below into vectors once and saves them, so the app only needs CLIP's image half:

    app/model/item_names.npz     one text vector per item (512 numbers each)
    app/model/item_names.json    for each item: name, kind, the rule in one sentence, and the label the rule expects
    app/model/clip_visual.safetensors   CLIP's image half only, stored as 16-bit floats (about 23 MB)

"expects" is what the City of Flint rules say about that kind of item (annotation/guidelines.md, section 3 and 4).
The app does NOT overwrite the model's label with it: on our own labeled photos CLIP's "cup" guess was right too
rarely for that (see docs/PHASE3_APP_NOTES.md). The rule is shown as the explanation, and as a warning when the
model's label and the rule disagree.

    python models/export_item_names.py
"""
import json
from pathlib import Path

import numpy as np
import open_clip
import torch

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "app" / "model"
CLIP = ("MobileCLIP2-S0", "dfndr2b")
# kind "item" = something a person may want to recycle; kind "other" = not a photo of one item (the app refuses these)
ITEMS = [
    # prompt (after "a photo of "), name shown, kind, expects, rule
    ("a disposable paper cup", "a disposable cup", "item", "not_accepted", "Disposable cups, paper or plastic, are never accepted in Flint: the city lists cups as not accepted, and paper cups have a plastic lining."),
    ("a plastic cup", "a disposable cup", "item", "not_accepted", "Disposable cups, paper or plastic, are never accepted in Flint: the city lists cups as not accepted, and paper cups have a plastic lining."),
    ("a coffee cup with a lid", "a disposable cup", "item", "not_accepted", "Disposable cups, paper or plastic, are never accepted in Flint: the city lists cups as not accepted, and paper cups have a plastic lining."),
    ("a plastic bottle", "a plastic bottle", "item", "accepted", "Plastic bottles are accepted when they are empty and dry. Put the cap back on."),
    ("a plastic jug", "a plastic jug", "item", "accepted", "Plastic jugs are accepted when they are empty and dry. Put the cap back on."),
    ("a glass bottle", "a glass bottle", "item", "accepted", "Glass bottles are accepted when they are empty and dry."),
    ("a glass jar", "a glass jar", "item", "accepted", "Glass jars are accepted when they are empty and dry."),
    ("an aluminum can", "an aluminum can", "item", "accepted", "Aluminum cans are accepted when they are empty and dry."),
    ("a tin can", "a steel (tin) can", "item", "accepted", "Steel cans are accepted when they are empty and dry."),
    ("a cardboard box", "a cardboard box", "item", "accepted", "Cardboard is accepted. Flatten the box first."),
    ("a pizza box", "a pizza box", "item", None, "A clean pizza box is cardboard and is accepted. One soaked with grease or with food left in it is not."),
    ("a milk or juice carton", "a carton", "item", "accepted", "Cartons are accepted when they are empty and clean."),
    ("a sheet of paper", "paper", "item", "accepted", "Clean, dry paper is accepted."),
    ("a newspaper or magazine", "a newspaper or magazine", "item", "accepted", "Newspapers, magazines and junk mail are accepted."),
    ("a plastic bag", "a plastic bag", "item", "not_accepted", "Plastic bags are never accepted: they jam the sorting machines. Recyclables must also go in loose, not bagged."),
    ("plastic wrap or film", "plastic wrap or film", "item", "not_accepted", "Plastic wrap, film and bubble wrap are never accepted: they jam the sorting machines."),
    ("a snack wrapper or chip bag", "a snack wrapper", "item", "not_accepted", "Wrappers and chip bags are not on Flint's accepted list."),
    ("a styrofoam container", "a foam container", "item", "not_accepted", "Styrofoam is on Flint's not-accepted list."),
    ("a plastic food tub or container", "a plastic tub or container", "item", "accepted", "Plastic tubs and storage containers are accepted when they are empty and dry."),
    ("a plastic takeout container", "a plastic takeout container", "item", "accepted", "A rigid plastic takeout container is accepted when it is empty and clean. A foam one is not."),
    ("an aluminum foil tray", "a foil tray", "item", "accepted", "Foil trays are accepted when they are empty and dry."),
    ("plastic cutlery", "plastic cutlery", "item", "not_accepted", "Plastic forks, knives and spoons are on Flint's not-accepted list."),
    ("a drinking straw", "a straw", "item", "not_accepted", "Straws are not accepted."),
    ("a paper towel or napkin", "a paper towel or napkin", "item", "not_accepted", "Used paper towels, napkins and tissues are not on Flint's accepted list."),
    ("food waste", "food", "item", "not_accepted", "Food and liquid are never accepted. Empty every container first."),
    ("a battery", "a battery", "item", "not_accepted", "Batteries are never accepted in the cart. Take them to a drop-off site."),
    ("a cable or cord", "a cable or cord", "item", "not_accepted", "Cords, cables and hoses are never accepted: they wrap around the sorting machines."),
    ("an electronic device", "an electronic device", "item", "not_accepted", "Electronics are never accepted in the cart. Take them to a drop-off site."),
    ("clothing or fabric", "clothing or fabric", "item", "not_accepted", "Clothes and fabric are never accepted: they wrap around the sorting machines."),
    ("a ceramic mug or plate", "a ceramic mug or plate", "item", "not_accepted", "Ceramic and Pyrex are on Flint's not-accepted list."),
    ("a coffee mug with a handle", "a ceramic mug or plate", "item", "not_accepted", "Ceramic and Pyrex are on Flint's not-accepted list."),
    ("a drinking glass", "a drinking glass", "item", "not_accepted", "Drinking glasses are not bottles or jars: this kind of glass is not accepted."),
    ("a spice jar or shaker", "a spice jar", "item", None, "An empty, clean spice jar is a container and is accepted. One with spice left in it needs to be emptied first."),
    # kind "outside": things the four-label model never saw in training and that are plainly not on Flint's list.
    # For these alone the item name decides the answer (not accepted), because the model can only guess.
    ("a potted plant or flowers", "a plant", "outside", "not_accepted", "Plants are yard waste, not recycling. This is not packaging, paper or a container, and the model was not trained on it. Flint's blue cart takes only paper, cardboard, cartons, plastic bottles and containers, glass bottles and jars, and metal cans."),
    ("leaves, grass or tree branches", "yard waste", "outside", "not_accepted", "Yard waste never goes in the blue cart. This is not packaging, paper or a container, and the model was not trained on it. Flint's blue cart takes only paper, cardboard, cartons, plastic bottles and containers, glass bottles and jars, and metal cans."),
    ("a tree, bush or garden", "plants outdoors", "outside", "not_accepted", "Plants are yard waste, not recycling. This is not packaging, paper or a container, and the model was not trained on it. Flint's blue cart takes only paper, cardboard, cartons, plastic bottles and containers, glass bottles and jars, and metal cans."),
    ("a person", "a person", "other", None, ""),
    ("a selfie of a person's face", "a person", "other", None, ""),
    ("a room or office with no single item", "a room, not one item", "other", None, ""),
    ("a pet or animal", "an animal", "other", None, ""),
    ("a screenshot or document on a screen", "a screen", "other", None, ""),
]


def main():
    model, _, _ = open_clip.create_model_and_transforms(CLIP[0], pretrained=CLIP[1])
    model.eval()
    tokens = open_clip.get_tokenizer(CLIP[0])([f"a photo of {prompt}" for prompt, *_ in ITEMS])
    with torch.no_grad():
        T = model.encode_text(tokens)
        T = (T / T.norm(dim=-1, keepdim=True)).numpy().astype(np.float32)
    OUT.mkdir(parents=True, exist_ok=True)
    from safetensors.torch import save_file
    save_file({k: v.half() if v.is_floating_point() else v for k, v in model.visual.state_dict().items()}, OUT / "clip_visual.safetensors")
    np.savez(OUT / "item_names.npz", text=T)
    pc = model.visual.preprocess_cfg
    info = {"clip_model": CLIP[0], "clip_pretrained": CLIP[1], "template": "a photo of {prompt}", "temperature": round(float(model.logit_scale.exp()), 2),
            "image_size": pc["size"][-1] if isinstance(pc["size"], (tuple, list)) else pc["size"], "mean": list(pc["mean"]), "std": list(pc["std"]),
            "interpolation": pc.get("interpolation", "bicubic"), "resize_mode": pc.get("resize_mode", "shortest"),
            # texts with the same name (the three cup texts) are one family: their probabilities are added up
            "items": [{"prompt": p, "name": n, "family": n, "kind": k, "expects": e, "rule": r}
                      for p, n, k, e, r in ITEMS]}
    (OUT / "item_names.json").write_text(json.dumps(info, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {len(ITEMS)} item names -> {OUT.relative_to(REPO)}/item_names.npz, item_names.json")


if __name__ == "__main__":
    main()
