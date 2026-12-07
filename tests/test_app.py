"""Smoke tests for the Phase 3 app model (app/predictor.py). Skipped when torch is not installed."""
import sys
from pathlib import Path

import pytest

pytest.importorskip("torch")
pytest.importorskip("torchvision")
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "app"))
from predictor import LABEL_TEXT, BadInput, NotAnItem, Predictor  # noqa: E402


@pytest.fixture(scope="module")
def predictor():
    return Predictor()


def test_examples_get_the_label_in_their_file_name(predictor):
    examples = sorted((REPO / "app" / "examples").glob("*.jpg"))
    assert len(examples) >= 3                       # the handout asks for at least three example inputs
    for path in examples:
        r = predictor.predict(path)
        assert r["label"] == path.stem.split("_", 1)[1]
        assert abs(sum(r["probabilities"].values()) - 1) < 1e-4 and 0.25 <= r["confidence"] <= 1
        assert set(r["probabilities"]) == set(LABEL_TEXT)


@pytest.mark.parametrize("make", ["none", "empty", "text", "tiny", "missing"])
def test_bad_input_gets_a_message_not_a_crash(predictor, tmp_path, make):
    from PIL import Image
    if make == "none":
        source = None
    elif make == "missing":
        source = tmp_path / "nothing.jpg"
    else:
        source = tmp_path / "x.jpg"
        if make == "empty":
            source.write_bytes(b"")
        elif make == "text":
            source.write_text("this is not a photo")
        else:
            Image.new("RGB", (20, 20)).save(source)
    with pytest.raises(BadInput) as e:
        predictor.predict(source)
    assert len(str(e.value)) > 20                   # a sentence a person can act on


def test_unusual_images_are_handled(predictor, tmp_path):
    from PIL import Image
    for name, img in {"grey.png": Image.new("L", (300, 200), 128), "alpha.png": Image.new("RGBA", (200, 300)),
                      "wide.jpg": Image.new("RGB", (4000, 80), "white")}.items():
        img.save(tmp_path / name)
        try:
            assert predictor.predict(tmp_path / name)["label"] in LABEL_TEXT
        except NotAnItem:                           # a blank picture may be refused as "not an item"; that is also fine
            pass


def test_answer_carries_item_name_and_second_choice(predictor):
    r = predictor.predict(REPO / "app" / "examples" / "3_not_accepted.jpg")
    assert r["second"]["label"] in LABEL_TEXT and r["second"]["label"] != r["label"]
    if predictor.namer.ok:                          # the cable example: named, and the rule agrees with the answer
        assert r["item"] and "cable" in r["item"]["name"] and r["item"]["expects"] == "not_accepted"


def test_single_item_examples_are_not_split(predictor_fixture=None):
    """The several-items mode must leave the single-item example photos alone."""
    from predictor import Predictor
    p = Predictor()
    for f in sorted((Path(__file__).resolve().parents[1] / "app" / "examples").glob("*.jpg")):
        assert p.find_items(str(f)) == []
