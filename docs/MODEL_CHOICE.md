# Which approach the app uses, and why (Phase 3, steps 0 and 1)

Every number here is on **all 154 test photos**, scored by `scripts/phase3_leaderboard.py` with the same function
Kaggle used (`scripts/score_submission.py`, macro-F1). The table is in `results/phase3_leaderboard.csv`.
Our scorer reproduces Kaggle's Public and Private score of every submission.

## 1. Results of the class competition
24 runs from 11 classmates and teams, plus our four baselines.

| rank | participant | run | approach | macro-F1 (all 154) | Public | Private | accuracy | recall `not_accepted` |
|---|---|---|---|---|---|---|---|---|
| 1 | Elijah Zinsli | run2EliSolo5 | not received yet | 0.617 | 0.581 | 0.632 | 0.779 | 0.759 |
| 2 | Jerad Dunne Group 1 DMAIC | run2 | not received yet | 0.612 | 0.668 | 0.573 | 0.792 | 0.722 |
| 3 | Elijah Zinsli | run3EliSolo5 | not received yet | 0.592 | 0.571 | 0.591 | 0.760 | 0.759 |
| 4 | Valen Bustamante | submission | not received yet | 0.583 | 0.519 | 0.624 | 0.786 | 0.722 |
| 5 | DavidVargasM | bluecart_submission | not received yet | 0.582 | 0.541 | 0.605 | 0.766 | 0.704 |
| 6 | Elliot Pak | run1_mlp | not received yet | 0.567 | 0.537 | 0.588 | 0.779 | 0.704 |
| 7 | Valen Bustamante | submission_lr_embeddings | not received yet | 0.546 | 0.523 | 0.557 | 0.747 | 0.741 |
| 8 | Baseline (Group 2) | lr_resnet50 | logistic regression on frozen ResNet-50 embeddings | 0.538 | 0.455 | 0.595 | 0.760 | 0.722 |
| 9 | Valen Bustamante | submission_lr_resnet50 | not received yet | 0.537 | 0.496 | 0.565 | 0.734 | 0.704 |
| 10 | Elijah Zinsli | run1EliSolo5 | not received yet | 0.534 | 0.454 | 0.590 | 0.727 | 0.685 |
| 11 | Suleman Saddet Group 6 | run1_resnet50_logreg | not received yet | 0.530 | 0.452 | 0.580 | 0.766 | 0.704 |
| 12 | Suleman Saddet Group 6 | run2_convnext_tiny | not received yet | 0.530 | 0.597 | 0.457 | 0.786 | 0.778 |
| 13 | Turrell Taylor | BCC_Run2_Vision_Submission (1) | not received yet | 0.527 | 0.585 | 0.473 | 0.825 | 0.852 |
| 14 | Baseline (Group 2) | llm_claude | Claude Fable 5.1 zero-shot (LLM, prompt only) | 0.525 | 0.480 | 0.578 | 0.831 | 0.907 |
| 15 | Hina Kramer | bluecart_run1(2) | not received yet | 0.517 | 0.530 | 0.507 | 0.721 | 0.611 |
| 16 | Elias Abueita | run1_submission | not received yet | 0.515 | 0.530 | 0.495 | 0.688 | 0.556 |
| 17 | Turrell Taylor | BCC_Run3_Validated_Submission (1) | not received yet | 0.505 | 0.534 | 0.451 | 0.838 | 0.907 |
| 18 | Turrell Taylor | BCC_Run4_Minority_Ensemble_Submission (1) | not received yet | 0.501 | 0.526 | 0.476 | 0.805 | 0.833 |
| 19 | Elias Abueita | run3_submission | not received yet | 0.486 | 0.485 | 0.487 | 0.688 | 0.685 |
| 20 | Suleman Saddet Group 6 | run3_vit_b_16 | not received yet | 0.485 | 0.520 | 0.447 | 0.760 | 0.741 |
| 21 | ShaunWS | submission | not received yet | 0.480 | 0.478 | 0.463 | 0.766 | 0.759 |
| 22 | ShaunWS | submission | not received yet | 0.463 | 0.440 | 0.485 | 0.734 | 0.741 |
| 23 | OctavioC | test_predictions | not received yet | 0.431 | 0.453 | 0.412 | 0.747 | 0.722 |
| 24 | ShaunWS | submission | not received yet | 0.428 | 0.422 | 0.424 | 0.753 | 0.741 |
| 25 | ShaunWS | submission | not received yet | 0.414 | 0.419 | 0.405 | 0.727 | 0.685 |
| 26 | Turrell Taylor | submission_bluecart_offline | not received yet | 0.402 | 0.405 | 0.399 | 0.584 | 0.407 |
| 27 | Baseline (Group 2) | random_by_share | random guess by class share (dummy) | 0.232 | 0.230 | 0.234 | 0.409 | 0.296 |
| 28 | Baseline (Group 2) | majority | always 'accepted' (dummy, the sample submission) | 0.174 | 0.171 | 0.176 | 0.532 | 0.000 |

The approach of each classmate run comes from the Phase 2b form responses, which we had not received when this was
written (2026-12-07). The run names are the ones the participants gave on Kaggle. **Thank you to everyone who
competed on our task:** Elijah Zinsli, Jerad Dunne (Group 1), Valen Bustamante, David Vargas, Elliot Pak,
Suleman Saddet (Group 6), Turrell Taylor, Hina Kramer, Elias Abueita, ShaunWS and OctavioC.

## 2. The choice
We compared three candidates on the metric and on what it takes to run them for the public.

| | **A. Our logistic regression on ResNet-50 features** | B. Best classmate run (Elijah Zinsli, run 2) | C. Claude zero-shot (LLM) |
|---|---|---|---|
| macro-F1, all test photos | 0.539 | **0.617** | 0.525 |
| 95% interval (bootstrap, 2,000 resamples of the 154 photos) | 0.44 to 0.65 | 0.53 to 0.71 | 0.44 to 0.60 |
| accuracy | 0.760 | 0.779 | **0.831** |
| recall on `not_accepted` (safety gate) | 0.722 | 0.759 | **0.907** |
| can we run it ourselves? | yes: code and weights are in this repository | no: we have its predictions for the test photos, not the model | only through a paid API |
| hardware | one CPU core, about 900 MB of memory | unknown | none of ours; the photo is sent to a company |
| size | 52 KB of our own weights + the public ResNet-50 file (98 MB) | unknown | not applicable |
| time per photo | 0.2 s (laptop CPU); 0.13 s was measured on the 1-core server | unknown | several seconds, one network call |
| cost per photo | none | unknown | paid per call |
| reproducible by a reader | yes, one script (`models/baseline_lr.py`), about two minutes on a laptop | not from what we hold | no fixed weights; the provider can change the model |

**We deploy A.** Reasons:

1. **It is the only candidate we can run and explain.** A visitor's photo is answered on our own small server, with
   no outside service, no key and no cost. The handout's practical criteria (latency, size, cost, CPU-only) all
   point to A.
2. **The gap to the top run is inside the noise of a 154-photo test set.** B is 0.079 ahead. Resampling the test
   photos 2,000 times, the interval of the difference B minus A is -0.007 to +0.164: B is probably better (it wins
   in 97% of the resamples) but the size of the gain is uncertain. On Kaggle's own two halves the order of the
   top runs changes: B leads the Private half, Jerad Dunne's run leads the Public half.
3. **C is safer on the gate but fails the small classes.** Claude catches 91% of `not_accepted`, yet it never
   answered `cannot_determine` correctly (0 of 5) and called 10 of the 13 `accepted_after_prep` photos `accepted`.
   It also sends each visitor's photo to a third party.

What we give up: about 8 points of macro-F1 against B and 19 points of `not_accepted` recall against C. To make up
for the weaker gate, the app does not present a low-confidence answer as an answer: under 60% it says "not sure" and
shows the two most likely answers (Section 4).

If B's author shares the code, the fair next step is to retrain it with our split and compare it with A by
cross-validation on train + val, not on the test photos.

## 3. Mistakes analysis: which photos did the models get wrong?
For each test photo we counted how many of the 21 distinct classmate runs were wrong
(`deploy/kaggle/participants/item_errors.csv`, kept out of the repository because it holds the test labels).

| | photos | average share of runs that were wrong |
|---|---|---|
| all test photos | 154 | 25% |
| true label `accepted` | 82 | 14% |
| true label `not_accepted` | 54 | 28% |
| true label `accepted_after_prep` | 13 | 52% |
| true label `cannot_determine` | 5 | 89% |
| annotators were unanimous | 63 | 11% |
| annotators had a majority, not unanimous | 75 | 34% |
| annotators tied (team tiebreak) | 16 | 37% |

- **49 photos were right in every run; 6 were wrong in every run; 33 were wrong in at least half of the runs.**
- **Models fail where people disagreed.** A photo the annotators agreed on is wrong in 11% of runs; a photo they
  split on is wrong three times as often. A large part of the remaining error is label noise, not model weakness:
  with alpha 0.46 between annotators, no model can score near 1.0 on these labels.
- **The state of the item is the hard part.** Of the 33 hard photos, 11 are `not_accepted` items that most runs
  called `accepted` or `accepted_after_prep` (a dirty or wrong-material container looks like a clean one), and 4
  are `accepted_after_prep` items called `accepted`.
- **`cannot_determine` is almost unlearnable here:** 17 training photos, 5 test photos, and it describes the photo,
  not the item.
- **Our model (A):** 37 of 154 wrong. Its largest confusions are `not_accepted` predicted as `accepted` (10 photos,
  the dangerous direction) and `accepted_after_prep` predicted as `accepted` (7 of 13).
- **A and C fail together on 18 photos,** so combining them would fix at most 19 of A's 37 mistakes.

## 4. What the app adds around the model
These parts do not change the four-label model or its test score. No threshold was tuned on the test photos.

- **"Not sure" below 60% confidence**, with the two most likely answers shown.
- **Item name and Flint rule.** A ready-made zero-shot model (MobileCLIP2-S0) names the item ("looks like a glass
  bottle") so the page can show the city's rule for it. The name never overrides the model's answer: on the 39
  labeled photos (of 617) where the rule and the model disagreed, the model was right 35 times and the rule 4 times.
  When they disagree, the app marks the answer as uncertain.
- **Plants and yard waste** are answered `not_accepted` by the item name, because the model never saw them in
  training and can only guess (on 463 labeled photos the rule fired 7 times and was right 7 times).
- **Photos of a person, a room, an animal or a screen are refused** and not stored.
- **Several items in one photo:** a ready-made detector (torchvision Faster R-CNN MobileNetV3) proposes boxes and
  each cut-out is judged like a single photo. It misses small or unusual items; the page says so.
