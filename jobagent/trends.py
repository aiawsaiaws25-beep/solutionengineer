"""Aggregations for the dashboard and CLI."""
import json
from collections import Counter, defaultdict

import pandas as pd

from . import db


def jobs_frame(con, active_only=True) -> pd.DataFrame:
    q = """SELECT j.id, j.company, j.title, j.location, j.role_family, j.region, j.url, j.source, j.salary_raw,
                  j.posted_at, j.first_seen, j.last_seen, j.is_active, e.data AS facts, e.method
           FROM jobs j LEFT JOIN extractions e ON e.job_id=j.id WHERE j.duplicate_of IS NULL"""
    if active_only:
        q += " AND j.is_active=1"
    df = pd.DataFrame(db.rows(con, q))
    if df.empty:
        return df
    df["facts"] = df["facts"].apply(lambda s: json.loads(s) if s else {})
    df["posted"] = pd.to_datetime(df["posted_at"].where(df["posted_at"] != "", df["first_seen"]), utc=True, errors="coerce", format="mixed")
    df["month"] = df["posted"].dt.strftime("%Y-%m")
    for k in ["seniority", "workplace", "visa_sponsorship", "relocation_support", "salary_min", "salary_max",
              "salary_currency", "salary_period", "years_experience_min", "city"]:
        df[k] = df["facts"].apply(lambda f, k=k: f.get(k))
    df["skills"] = df["facts"].apply(lambda f: f.get("required_skills", []) + f.get("nice_to_have_skills", []))
    return df


def skill_share(df: pd.DataFrame, by: str | None = None, top: int = 20) -> pd.DataFrame:
    """% of postings mentioning each skill (optionally per month / role family)."""
    if df.empty:
        return pd.DataFrame(columns=["skill", "share", "postings"])
    groups = df.groupby(by) if by else [("all", df)]
    out = []
    for g, part in groups:
        n = len(part)
        c = Counter(s for skills in part["skills"] for s in set(skills))
        for skill, k in c.most_common(top):
            out.append({by or "group": g, "skill": skill, "share": round(100 * k / n, 1), "postings": k, "n": n})
    return pd.DataFrame(out)


def trend_lines(df: pd.DataFrame, family: str | None = None, top: int = 8) -> list[str]:
    """Human sentences like 'LangGraph is in 38% of FDE roles this month, up from 21%'."""
    d = df[df["role_family"] == family] if family else df
    months = sorted(m for m in d["month"].dropna().unique())
    if len(months) < 2:
        return []
    cur, prev = months[-1], months[-2]
    a, b = d[d["month"] == cur], d[d["month"] == prev]
    if len(a) < 5 or len(b) < 5:
        return []
    share = lambda part, s: 100 * sum(s in set(x) for x in part["skills"]) / len(part)  # noqa: E731
    skills = Counter(s for x in a["skills"] for s in set(x)).most_common(30)
    lines = []
    for s, _ in skills:
        now_, then = share(a, s), share(b, s)
        if abs(now_ - then) >= 5:
            lines.append((abs(now_ - then), f"{s} is in {now_:.0f}% of postings in {cur}, "
                          f"{'up' if now_ > then else 'down'} from {then:.0f}% in {prev} (n={len(a)} vs {len(b)})"))
    return [l for _, l in sorted(lines, reverse=True)[:top]]


def summary(con) -> dict:
    df = jobs_frame(con)
    if df.empty:
        return {"active_jobs": 0}
    by = defaultdict(int)
    for r in df["region"]:
        by[r] += 1
    return {
        "active_jobs": len(df),
        "by_region": dict(by),
        "by_family": df["role_family"].value_counts().to_dict(),
        "top_companies": df["company"].value_counts().head(10).to_dict(),
        "extracted": int(df["method"].notna().sum()),
        "with_salary": int(df["salary_min"].notna().sum()),
    }
