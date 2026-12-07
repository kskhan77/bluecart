"""Phase 3: export the model the app serves, as two small files with no pickle inside.

The model is the Phase 2a trained baseline, unchanged: frozen ResNet-50 (torchvision IMAGENET1K_V2) embeddings,
StandardScaler, logistic regression (class_weight="balanced", C chosen on the validation split, refit on train + val).
This script refits it from the cached embeddings, checks that its test predictions are identical to the submission
that was scored (deploy/kaggle/submissions/lr_resnet50.csv), and writes:

    app/model/blue_cart_head.npz      scaler mean and scale, logistic-regression weights and intercepts
    app/model/model_info.json         labels, backbone, preprocessing, training details, test scores

The ResNet-50 weights themselves are not stored: the app downloads them from torchvision on first start.

    python models/export_app_model.py
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
from baseline_lr import CS, features  # noqa: E402
from common import KAGGLE, REPO, evaluate, load_split, score_submission  # noqa: E402

OUT = REPO / "app" / "model"


def main():
    train, val, test = load_split(KAGGLE)
    ids = list(train.id) + list(val.id) + list(test.id)
    X = features(ids, KAGGLE / "public" / "images")
    Xtr, Xva, Xte = X[:len(train)], X[len(train):len(train) + len(val)], X[len(train) + len(val):]

    def fit(C, X, y):
        sc = StandardScaler().fit(X)
        return sc, LogisticRegression(C=C, class_weight="balanced", max_iter=5000).fit(sc.transform(X), y)

    val_f1 = {}
    for C in CS:
        sc, lr = fit(C, Xtr, train.label)
        val_f1[C] = evaluate(val.label, lr.predict(sc.transform(Xva)))["macro_f1"]
    C = max(val_f1, key=val_f1.get)
    sc, lr = fit(C, np.concatenate([Xtr, Xva]), pd.concat([train.label, val.label]))
    pred = lr.predict(sc.transform(Xte))

    scored = pd.read_csv(KAGGLE / "submissions" / "lr_resnet50.csv", dtype=str)
    assert list(scored.id) == list(test.id) and list(scored.label) == list(pred), "export differs from the scored baseline"
    s = score_submission(KAGGLE / "submissions" / "lr_resnet50.csv")

    OUT.mkdir(parents=True, exist_ok=True)
    np.savez(OUT / "blue_cart_head.npz", mean=sc.mean_.astype(np.float32), scale=sc.scale_.astype(np.float32),
             coef=lr.coef_.astype(np.float32), intercept=lr.intercept_.astype(np.float32))
    info = {
        "name": "blue-cart-check-resnet50-lr", "version": "1.0",
        "labels": [str(c) for c in lr.classes_],
        "backbone": "torchvision resnet50, weights IMAGENET1K_V2, final layer removed (2048 features), frozen",
        "preprocessing": "ResNet50_Weights.IMAGENET1K_V2.transforms(): resize 232, centre crop 224, ImageNet mean/std",
        "head": f"StandardScaler + multinomial logistic regression, class_weight=balanced, C={C}",
        "trained_on": {"train": len(train), "val": len(val), "note": "C chosen on val by macro-F1, then refit on train + val"},
        "test": {"photos": int(s["rows"]), "macro_f1": round(float(s["All"]), 4), "accuracy": round(float(s["accuracy"]), 4),
                 "recall_not_accepted": round(float(s["recall_not_accepted"]), 4),
                 "f1_per_class": {l: round(float(s["per_class"].loc[l, "f1"]), 4) for l in s["per_class"].index}},
    }
    (OUT / "model_info.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(f"C={C} (val macro-F1 {val_f1[C]:.3f}); test predictions identical to the scored baseline; test macro-F1 {s['All']:.4f}")
    print(f"wrote {OUT.relative_to(REPO)}/blue_cart_head.npz ({(OUT / 'blue_cart_head.npz').stat().st_size // 1024} kB) and model_info.json")


if __name__ == "__main__":
    main()
