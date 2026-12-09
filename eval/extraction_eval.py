"""Measure extraction accuracy against posts you labelled by hand.

1) Export a sample to label:   python eval/extraction_eval.py sample --n 50
   -> eval/labels.csv  (fill in the label_* columns in Excel; leave blank = not stated)
2) Score it:                    python eval/extraction_eval.py score
"""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobagent import db  # noqa: E402

LABELS = Path(__file__).parent / "labels.csv"
FIELDS = ["seniority", "city", "workplace", "salary_min", "salary_max", "salary_currency",
          "visa_sponsorship", "years_experience_min", "required_skills"]


def sample(n):
    with db.connect() as con:
        jobs = db.rows(con, """SELECT j.id, j.company, j.title, j.location, j.url FROM jobs j
                               JOIN extractions e ON e.job_id=j.id WHERE j.duplicate_of IS NULL
                               ORDER BY RANDOM() LIMIT ?""", (n,))
    with open(LABELS, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["job_id", "company", "title", "location", "url"] + [f"label_{k}" for k in FIELDS])
        for j in jobs:
            w.writerow([j["id"], j["company"], j["title"], j["location"], j["url"]] + [""] * len(FIELDS))
    print(f"Wrote {len(jobs)} rows to {LABELS}. Open each URL and fill the label_ columns "
          "(required_skills separated by ';'; unknown/not stated = leave blank).")


def _norm(v):
    return "" if v in (None, "", "unknown", [], "null") else str(v).strip().lower()


def score():
    rows = list(csv.DictReader(open(LABELS, encoding="utf-8")))
    with db.connect() as con:
        facts = {r["job_id"]: json.loads(r["data"]) for r in db.rows(con, "SELECT job_id, data FROM extractions")}
    totals = {k: [0, 0] for k in FIELDS}
    skill_p = skill_r = skill_n = 0
    for r in rows:
        f = facts.get(int(r["job_id"]))
        if not f:
            continue
        for k in FIELDS:
            label = r.get(f"label_{k}", "")
            if k == "required_skills":
                gold = {s.strip().lower() for s in label.split(";") if s.strip()}
                pred = {s.lower() for s in f.get(k, [])}
                if gold:
                    hit = len(gold & pred)
                    skill_p += hit / len(pred) if pred else 0
                    skill_r += hit / len(gold)
                    skill_n += 1
                continue
            pred = f.get(k)
            if k.startswith("salary_m") or k == "years_experience_min":
                ok = (_norm(label) == "" and pred is None) or (pred is not None and label and abs(float(label) - float(pred)) < 1)
            else:
                ok = _norm(label) == _norm(pred)
            totals[k][0] += ok
            totals[k][1] += 1
    print(f"{'field':24} accuracy   n")
    for k, (ok, n) in totals.items():
        if n:
            print(f"{k:24} {100 * ok / n:6.1f}%  {n}")
    if skill_n:
        print(f"{'required_skills':24} precision {100 * skill_p / skill_n:.1f}%  recall {100 * skill_r / skill_n:.1f}%  n={skill_n}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    s = ap.add_subparsers(dest="cmd", required=True)
    s.add_parser("sample").add_argument("--n", type=int, default=50)
    s.add_parser("score")
    a = ap.parse_args()
    sample(a.n) if a.cmd == "sample" else score()
