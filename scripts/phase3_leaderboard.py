"""Phase 3, step 0: score every run submitted to the Blue Cart Check Kaggle competition on the FULL test set.

Kaggle shows a Public and a Private score, each on half of the 154 test photos. The Phase 3 handout asks for one
table over all test photos: participant, run, approach, score, next to our own baselines.

Input (downloaded by a competition host from Kaggle > Settings > Teams & Submissions, not in git):
    deploy/kaggle/participants/files/<rank team name>/<submission id>_Pub_..._Priv_..._<file name>.csv
    deploy/kaggle/participants/scores/*.csv          Kaggle's own score list, used to cross-check our scorer
    deploy/kaggle/submissions/*.csv                  our baselines
    deploy/kaggle/private/solution.csv               the test labels

Output:
    results/phase3_leaderboard.csv                   one row per run, sorted by macro-F1 on all test photos
    deploy/kaggle/participants/item_errors.csv       one row per test photo: how many runs got it wrong (holds
                                                     test labels, so it stays out of git with the rest of deploy/)

    python scripts/phase3_leaderboard.py
"""
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from score_submission import LABELS, score  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
KAGGLE = REPO / "deploy" / "kaggle"
PART = KAGGLE / "participants"
SOLUTION = KAGGLE / "private" / "solution.csv"
OUT = REPO / "results" / "phase3_leaderboard.csv"
BASELINES = {  # file stem -> (name on the table, approach)
    "lr_resnet50": ("Baseline (Group 2)", "logistic regression on frozen ResNet-50 embeddings"),
    "llm_claude": ("Baseline (Group 2)", "Claude Fable 5.1 zero-shot (LLM, prompt only)"),
    "random_by_share": ("Baseline (Group 2)", "random guess by class share (dummy)"),
    "majority": ("Baseline (Group 2)", "always 'accepted' (dummy, the sample submission)"),
}


def clean(path):
    """A participant file as (id, label) with stray spaces removed; None with a reason when it cannot be scored."""
    df = pd.read_csv(path, dtype=str).fillna("")
    df.columns = [c.strip().lower() for c in df.columns]
    if not {"id", "label"} <= set(df.columns):
        return None, f"columns {list(df.columns)}"
    df = df[["id", "label"]].apply(lambda s: s.str.strip())
    return df, ""


def main():
    kaggle_scores = {}
    for f in sorted((PART / "scores").glob("*.csv")):
        for r in pd.read_csv(f, dtype=str, encoding="utf-8-sig").itertuples():
            kaggle_scores[r.SubmissionId] = (float(r.PublicScore), float(r.PrivateScore), r.DateSubmitted, r.IsSelected == "True")
    sol = pd.read_csv(SOLUTION, dtype=str)
    rows, preds = [], {}
    tmp = PART / "_clean"; tmp.mkdir(exist_ok=True)

    def add(who, run, approach, path, sub_id=""):
        df, why = clean(path)
        if df is None:
            print(f"  SKIPPED {path.name}: {why}"); return
        p = tmp / f"{sub_id or run}.csv"; df.to_csv(p, index=False)
        try:
            s = score(SOLUTION, p)
        except SystemExit as e:
            print(f"  SKIPPED {path.name}: {e}"); return
        key = f"{who} | {run}"
        preds[key] = df.set_index("id").label
        row = {"participant": who, "run": run, "approach": approach, "macro_f1_all": s["All"], "macro_f1_public": s["Public"],
               "macro_f1_private": s["Private"], "accuracy": s["accuracy"], "recall_not_accepted": s["recall_not_accepted"],
               **{f"f1_{l}": s["per_class"].loc[l, "f1"] for l in LABELS}, "kaggle_submission_id": sub_id, "submitted": "", "file": path.name}
        if sub_id in kaggle_scores:
            pub, priv, when, _ = kaggle_scores[sub_id]
            row["submitted"] = when
            if abs(pub - s["Public"]) > 1e-4 or abs(priv - s["Private"]) > 1e-4:
                print(f"  WARNING {path.name}: Kaggle {pub:.4f}/{priv:.4f}, ours {s['Public']:.4f}/{s['Private']:.4f}")
        rows.append(row)

    for folder in sorted((PART / "files").iterdir()):
        who = re.sub(r"^\d+\s+", "", folder.name)
        for f in sorted(folder.glob("*.csv")):
            m = re.match(r"(\d+)_Pub_\d+_\d+_Priv_\d+_\d+_(.*)\.csv$", f.name)
            add(who, m.group(2) if m else f.stem, "", f, m.group(1) if m else "")
    for stem, (who, approach) in BASELINES.items():
        add(who, stem, approach, KAGGLE / "submissions" / f"{stem}.csv")

    table = pd.DataFrame(rows).sort_values("macro_f1_all", ascending=False).reset_index(drop=True)
    table.insert(0, "rank", table.index + 1)
    num = table.select_dtypes("float").columns
    table[num] = table[num].round(4)
    table.to_csv(OUT, index=False)
    print(f"{len(table)} runs scored on {len(sol)} test photos -> {OUT.relative_to(REPO)}")
    print(table[["rank", "participant", "run", "macro_f1_all", "macro_f1_public", "macro_f1_private", "accuracy", "recall_not_accepted"]].to_string(index=False))

    # per photo: how many of the participants' runs (not our baselines) got it wrong
    P = pd.DataFrame(preds).reindex(sol.id)
    student = [c for c in P.columns if not c.startswith("Baseline")]
    truth = sol.set_index("id").label
    wrong = P[student].ne(truth, axis=0)
    items = pd.DataFrame({"true_label": truth, "usage": sol.set_index("id").Usage, "runs_wrong": wrong.sum(1), "runs": len(student),
                          "share_wrong": (wrong.mean(1)).round(3),
                          "most_common_prediction": P[student].mode(axis=1)[0],
                          "lr_resnet50": P["Baseline (Group 2) | lr_resnet50"], "llm_claude": P["Baseline (Group 2) | llm_claude"]})
    items.sort_values("share_wrong", ascending=False).to_csv(PART / "item_errors.csv")
    print(f"per-photo errors -> {(PART / 'item_errors.csv').relative_to(REPO)}")


if __name__ == "__main__":
    main()
