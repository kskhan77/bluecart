# Blue Cart Check

**Does this item go in Flint's blue recycling cart?** Take one photo of one item and get an answer in a few seconds.

ARI 410/510 Machine Learning, UM-Flint, Fall 2026, Group 2: Daud Jan, Hina Kramer, Khurram Shafique, Ian Slackta.
Instructor: Prof. Steven Wilson.

## Everything in one place

| | Link |
|---|---|
| **The app (try it)** | https://bluecart.khurramshafique.com |
| User guide | this page |
| Code | https://github.com/kskhan77/bluecart (`app/` is the app) |
| Dataset | [`data/`](data/) and the [dataset card (PDF)](docs/DATASET_CARD.pdf) |
| Model | [`app/model/`](app/model/) and the [model card (PDF)](docs/MODEL_CARD.pdf) |
| Competition results and why we chose this model | [model choice and mistakes analysis (PDF)](docs/MODEL_CHOICE.pdf), table in [`results/phase3_leaderboard.csv`](results/phase3_leaderboard.csv) |
| Baselines | [`docs/BASELINES.md`](docs/BASELINES.md) |
| Annotation guidelines (the Flint rules we used) | [`annotation/guidelines.md`](annotation/guidelines.md) |
| Licenses | [`LICENSE.md`](LICENSE.md): dataset CC BY-NC-SA 4.0, code MIT |

---

## 1. Introduction

Flint residents put recycling in a blue cart that Priority Waste collects. The rules are simple to read and hard to
apply at the cart: a clean plastic tub is accepted, the same tub with food in it is not, a plastic bag never is.
One wrong item can spoil a load.

Blue Cart Check is a small web app for that moment. You photograph the item with your phone and the app answers
with one of four labels and a confidence:

| answer | meaning |
|---|---|
| **Accepted** | put it in the blue cart as it is |
| **Accepted after prep** | accepted material, but rinse, empty, flatten or un-bag it first |
| **Not accepted** | never the blue cart: trash, or a drop-off site |
| **Cannot determine** | the photo does not show enough; take a closer one |

It is for residents and students who want a quick second opinion, and for classmates who want to see what a small
model trained on 463 photos can and cannot do. It is a class project, **not an official City of Flint service**.
The model is right on about three test photos in four; Section 5 says where it fails.

## 2. Usage

### On the website
1. Open https://bluecart.khurramshafique.com on a phone or a computer.
2. **Phone:** tap **Take a photo** and photograph one item. **Computer:** drop a photo on the box, or click one of
   the four example photos.
3. Read the answer card: the label, the confidence, what the item looks like, the Flint rule for it and what to do.
4. Optional: tap **Yes, it is right** or **It is wrong** (then pick the right answer). This helps us find mistakes.

**From a poster or the on-screen QR code:** scan the code with a phone camera, tap the screen once, take the photo.
The answer appears by itself. The header has a **Print as a poster** link that makes a one-page sign with the code.

A photo with **several items** is marked up: each item found gets a name tag, blue with a cart for blue-cart
items, red for not accepted, grey for "not sure". Tap a tag to see that item's answer.

### On your own computer
Python 3.12, no GPU needed. From the repository root:

```bash
pip install -r app/requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu
```

```bash
python app/app.py
```

Then open http://localhost:7860. The first start downloads two public weight files (about 175 MB); the model we
trained is already in `app/model/`. With Docker: `docker build -f app/Dockerfile -t blue-cart-check .` and
`docker run -p 7860:7860 blue-cart-check`.

### From code (API)
```bash
pip install gradio_client
```

```python
from gradio_client import Client, handle_file

client = Client("https://bluecart.khurramshafique.com/")
card_html, scores, result = client.predict(handle_file("my_item.jpg"), api_name="/predict")
print(result["label"], result["confidence"])        # for example: accepted 0.9738
```

`result` for one item:

```json
{"label": "accepted", "label_name": "Accepted", "confidence": 0.9738, "sure": true,
 "advice": "Goes in the blue cart as it is: clean, empty and loose.",
 "probabilities": {"accepted": 0.9738, "accepted_after_prep": 0.0008, "cannot_determine": 0.018, "not_accepted": 0.0073},
 "decided_by": "model", "uncertain_because": null,
 "looks_like": "a glass bottle", "rule": "Glass bottles are accepted when they are empty and dry.",
 "second_choice": {"label": "cannot_determine", "confidence": 0.018},
 "seconds": 0.215, "model": "blue-cart-check-resnet50-lr 1.0"}
```

For a photo with several items, `label` is `null`, `several_items` is `true` and `items` holds one such result per
item with its box.

## 3. Documentation

### 3.1 What happens to a photo
```
photo ──> checks (is it an image? large enough? not a person, room, animal or screen?)
      ──> several items?  a detector proposes boxes; each cut-out goes through the steps below
      ──> ResNet-50 (frozen)  ──> 2,048 numbers ──> scaler + logistic regression ──> 4 probabilities
      ──> MobileCLIP names the item ──> the Flint rule for that item is shown next to the answer
      ──> answer card (under 60% confidence: "not sure", with the two most likely answers)
```

| Part | File | What it is |
|---|---|---|
| The page and the API | `app/app.py` | Gradio 6 app: layout, answer card, QR code, recent list, feedback |
| Loading models, checking input, predicting | `app/predictor.py` | `Predictor.predict()` for one item, `find_items()` for several |
| Our trained model | `app/model/blue_cart_head.npz`, `model_info.json` | scaler + logistic regression weights (52 KB) |
| Item names and rules | `app/model/item_names.json`, `item_names.npz`, `clip_visual.safetensors` | 41 item descriptions with the Flint rule for each |
| Example photos | `app/examples/` | one per label, taken from the training photos |
| Tests | `tests/test_app.py` | `pytest -q` |

### 3.2 The model
A frozen ResNet-50 (ImageNet weights) turns the photo into 2,048 numbers; a logistic regression trained on our 463
labeled photos turns those into the four probabilities. It is the Phase 2a baseline, unchanged. Details, training
recipe, scores and the confusion matrix are in the [model card](docs/MODEL_CARD.md).

| on the 154 test photos | value |
|---|---|
| macro-F1 (the competition metric) | 0.539 |
| accuracy | 0.760 |
| recall on `not_accepted` | 0.722 |
| always answering `accepted` (for comparison) | macro-F1 0.174 |

**Why this model and not the competition winner:** see [`docs/MODEL_CHOICE.md`](docs/MODEL_CHOICE.md). In short,
the best classmate run scored 0.617, a gap that is within the noise of 154 photos; ours is the candidate we can run
on a one-core server, at no cost, without sending photos to anyone, and can rebuild from this repository.

The training recipe is `models/baseline_lr.py` (features, choice of `C` on validation, refit) and
`models/export_app_model.py` (writes `app/model/`). Both end by scoring the test photos, so they need the test
labels file, which is not in this repository yet (it was the hidden answer file of the class competition); ask the
team for it. The training itself uses only `data/images/`, `data/labels_trainval.csv` and `data/splits.csv`.

### 3.3 The data
648 photos of single items, 617 of them labeled by 15 annotators with two questions per photo; the label is the
majority vote. Train 405, validation 58, test 154. Collection, sources, licenses, agreement between annotators
(Krippendorff's alpha 0.46) and known biases are in the [dataset card](docs/DATASET_CARD.md).

### 3.4 Speed and size
| | |
|---|---|
| Model time per photo | 0.2 s on a laptop CPU; 0.13 s on the server for the four-label model alone |
| Whole check on the public server (1 CPU core, 0.9 GB memory) | 1 to 3 seconds, including item name and the search for several items |
| First check after a restart | slow (the app runs one warm-up check at start so visitors do not wait) |
| Weights | ours 52 KB; ResNet-50 98 MB; MobileCLIP image half 23 MB; detector 75 MB |
| GPU | not needed |

### 3.5 Bad input
The app does not crash on, and explains: a file that is not an image, an image smaller than 64 pixels on a side, an empty
upload, a very large photo (it is shrunk first), and a photo of a person, a room, an animal or a screen (refused,
never stored).

### 3.6 Settings (environment variables, all optional)
| Variable | Meaning |
|---|---|
| `PORT` | port to listen on (default 7860) |
| `BLUECART_PUBLIC_URL` | public address, used for the QR code |
| `BLUECART_MODEL_REPO` | load the model files from a Hugging Face model repository instead of `app/model/` |
| `BLUECART_ITEM_NAMES=0` | run without item names |
| `BLUECART_MULTI=0` | run without the several-items search |
| `BLUECART_THREADS` | CPU threads for one prediction |
| `BLUECART_RECENT_DIR`, `BLUECART_FEEDBACK_FILE` | where the recent photos and the feedback are kept |

No keys or passwords are needed, and none are in the code.

### 3.7 What the public site stores
- **Recently checked:** a 480-pixel copy of a checked photo, without metadata, is shown to other visitors in the
  "Recently checked" row; only the newest 15 are kept. Untick the box under the photo to opt out.
- **Feedback:** a thumbs up or down is saved with the answer; the photo is kept with it only while the
  "keep my photo" box is ticked. Feedback photos are seen by the team only and are not in this repository.
- Refused photos (people, rooms, animals, screens) are never stored.

### 3.8 Where it runs
One small Azure virtual machine (Azure for Students), behind a Cloudflare tunnel, started by systemd. The same
folder runs anywhere Python or Docker runs (`app/Dockerfile` is ready for Google Cloud Run).

### 3.9 Repository map
```
app/            the app (page, predictor, model files, examples, Dockerfile, pinned requirements)
data/           photos, manifest, attribution, train/val labels, splits
annotation/     guidelines and the Potato annotation tool configuration
models/         baselines, the training script and the two export scripts for the app
scripts/        data pipeline, agreement, Kaggle files, scoring, the Phase 3 leaderboard
results/        results.csv (baselines), phase3_leaderboard.csv (every competition run on the full test set)
docs/           cards, model choice, baselines
tests/          pytest
```

## 4. Contributions

| Who | What |
|---|---|
| **Khurram Shafique** (project lead) | project plan and repository; hosting of the annotation tool and of the app; Kaggle competition host; tiebreak of the 63 tied photos; the app, the Phase 3 leaderboard and this documentation |
| **Daud Jan** (data lead) | responsible for the containers photo set; annotation |
| **Hina Kramer** (annotation lead) | annotation guidelines; 31 paper and cardboard photos; annotation; a run in our own competition |
| **Ian Slackta** (modeling and deployment lead) | 77 photos of not-accepted and hard cases; annotation |

**Classmates.** Fifteen people labeled the photos, eleven of them classmates from other groups. Eleven classmates
and teams competed on our task with 24 runs: Elijah Zinsli, Jerad Dunne (Group 1), Valen Bustamante, David Vargas,
Elliot Pak, Suleman Saddet (Group 6), Turrell Taylor, Hina Kramer, Elias Abueita, ShaunWS and OctavioC. Their runs
are the comparison in `docs/MODEL_CHOICE.md`, and the fact that the best of them beat our baseline is part of that
analysis.

**Sources.** RealWaste (Sam Single et al., CC BY-NC-SA 4.0), Drinking Waste Classification (Arkadiy Serezhkin,
CC0), Wikimedia Commons (each file's author in `data/attribution.csv`). Models: torchvision ResNet-50 and
Faster R-CNN, Apple MobileCLIP2-S0 through `open_clip`. Tools: Potato (annotation), Gradio (app), scikit-learn.
Rules: City of Flint curbside recycling program and Priority Waste.

## 5. Limitations

- **It makes mistakes: about one test photo in four.** On 10 of 54 not-accepted test items it answered "accepted".
  Do not treat the answer as the city's word. When unsure, leave it out of the cart.
- **Background matters.** The training photos mostly show an item on a plain floor or table. The same water
  bottle was accepted on the floor and not accepted when held in a hand. Photograph the item alone, on a plain
  surface, filling most of the picture.
- **It cannot see clean or dirty well.** "Accepted after prep" is found for 4 of 13 test items. Residue inside a
  container is often invisible in a photo.
- **Only four answers.** An object the model never saw still gets one of the four labels. The app refuses people,
  rooms, animals and screens, and answers plants and yard waste by rule, but other unknown objects are guessed.
- **Several items:** small or unusual items are missed (a pepper shaker next to a mug was not found), and each
  cut-out is judged without the rest of the photo.
- **Item names are guesses too.** When the name's rule and the model disagree, the answer is shown as uncertain;
  the name never overrides the model, because on labeled photos the model was right far more often (35 to 4).
- **Confidence is not calibrated.** Under 60% the app says "not sure"; above that, the number is still only the
  model's own estimate.
- **Small, noisy data.** 463 training photos, 154 test photos, annotators agreed moderately (alpha 0.46). Scores
  move by several points with a handful of photos.
- **Flint only, October 2026 rules.** Other cities and later rule changes are not covered.
- **Small server.** One CPU core: a check takes 1 to 3 seconds and several visitors at once wait in a queue.
- **The example photos come from the training set,** so the app is very confident on them. Use your own photo to
  see real behaviour.
- **English only.**
