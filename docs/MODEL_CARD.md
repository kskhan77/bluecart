# Model card: blue-cart-check-resnet50-lr 1.0

*ARI 410/510 Machine Learning, UM-Flint, Fall 2026, Group 2. Written 2026-12-07.*

## Summary
| | |
|---|---|
| What it does | sorts one photo of one everyday item into `accepted`, `accepted_after_prep`, `not_accepted` or `cannot_determine` for Flint's blue recycling cart |
| Type | frozen ResNet-50 image features (2,048 numbers per photo) + StandardScaler + multinomial logistic regression |
| Files | `app/model/blue_cart_head.npz` (scaler and regression weights, 52 KB, plain NumPy, no pickle), `app/model/model_info.json`; the ResNet-50 weights (`IMAGENET1K_V2`, 98 MB) are downloaded by torchvision on first start |
| Training code | `models/baseline_lr.py`; export for the app: `models/export_app_model.py` |
| Try it | https://bluecart.khurramshafique.com |
| License | our weights and code: MIT. ResNet-50 weights: torchvision (BSD-3-Clause), trained on ImageNet. Training photos: CC BY-NC-SA 4.0, so do not use the model commercially |
| Contact | the team, through the GitHub repository's issues |

## Intended use
Helping a Flint resident, or a student on campus, decide about one item while standing at the cart. It is a class
project and a demonstration. It is **not** an official statement of the City of Flint or Priority Waste; when the
app and the city's guide disagree, the city's guide is right.

Out of scope: other cities' rules, hazardous waste decisions, photos of many mixed items, and anything where a
wrong answer has a cost beyond one item in the wrong bin.

## Training
- **Data:** 463 labeled photos (train 405 + validation 58) of the Blue Cart Check dataset (`docs/DATASET_CARD.md`):
  260 `accepted`, 146 `not_accepted`, 40 `accepted_after_prep`, 17 `cannot_determine`.
- **Preprocessing:** torchvision's `ResNet50_Weights.IMAGENET1K_V2.transforms()`: resize to 232, centre crop 224,
  ImageNet mean and standard deviation. The backbone is not trained.
- **Classifier:** logistic regression with `class_weight="balanced"`. The strength `C` was chosen on the validation
  split by macro-F1 among 0.01 to 3 (0.1 won, validation macro-F1 0.657), then the model was refit on train +
  validation. The test split was not used for any choice.
- **Compute:** a laptop CPU, about two minutes for the features, seconds for the regression.

## Evaluation (154 test photos, never used in training)
| metric | value |
|---|---|
| macro-F1 (primary) | **0.539** (95% bootstrap interval 0.44 to 0.65) |
| accuracy | 0.760 |
| recall on `not_accepted` (safety gate) | 0.722 |
| F1 `accepted` / `not_accepted` / `accepted_after_prep` / `cannot_determine` | 0.84 / 0.76 / 0.36 / 0.18 |

Confusion matrix (rows = true label, columns = prediction):

| | accepted | after_prep | cannot_determine | not_accepted |
|---|---|---|---|---|
| **accepted** (82) | 73 | 2 | 2 | 5 |
| **accepted_after_prep** (13) | 7 | 4 | 0 | 2 |
| **cannot_determine** (5) | 1 | 1 | 1 | 2 |
| **not_accepted** (54) | 10 | 2 | 3 | 39 |

For comparison on the same photos: always answering `accepted` gives macro-F1 0.174, the best classmate run 0.617,
a zero-shot LLM 0.525 (`docs/MODEL_CHOICE.md`).

**Speed:** about 0.2 seconds per photo on a laptop CPU and 0.13 seconds on the one-core server for this model
alone. A full check in the app (item name, search for several items) takes 1 to 3 seconds on the server.

## Limitations and risks
- **It is wrong on about one photo in four**, and on 10 of 54 `not_accepted` test items it said `accepted`. That is
  the harmful direction: a wrong item in the cart can spoil a load.
- **It is weak on the two small classes.** It finds 4 of 13 `accepted_after_prep` items and 1 of 5
  `cannot_determine` photos. It cannot see whether a container was rinsed.
- **It reacts to the background.** Most training photos show an item on a plain floor or table. The same bottle
  held in a hand, or on a cluttered counter, can get another answer.
- **It only knows four answers.** Shown an object it never saw (a plant, a shoe, a pet), it still picks one of the
  four, sometimes with high confidence. The app guards against a few such cases by naming the item first; the
  model itself has no "I do not know this object" answer.
- **Confidence is not calibrated.** The percentage is the regression's probability; it was not checked against
  how often the model is right at that level. The app treats anything under 60% as "not sure".
- **The labels are noisy** (annotator agreement alpha 0.46), so part of the measured error is disagreement between
  people about the right answer.
- **Small test set:** 154 photos, so scores move by several points with a few photos.
- **Rules date:** Flint curbside rules as of October 2026.

## Other ready-made models in the app
They are not part of this model and were not trained by us.
- **MobileCLIP2-S0** (Apple, through `open_clip`; image half in `app/model/clip_visual.safetensors`, 23 MB): names
  the item, zero-shot, from a fixed list of 41 descriptions (`models/export_item_names.py`), under Apple's model
  license. Turn off with `BLUECART_ITEM_NAMES=0`.
- **Faster R-CNN MobileNetV3-Large 320 FPN** (torchvision, COCO weights, 75 MB): proposes boxes when a photo
  shows several items. Turn off with `BLUECART_MULTI=0`.
