"""Score how well a CV fits each job and explain the skill gaps.

Stage 1 (all jobs, free):   TF-IDF similarity between CV and posting + coverage of the job's required skills.
Stage 2 (top N, Claude):    a recruiter-style judgement with matched skills, missing skills and how to close them.
"""
import json
import logging
from typing import Literal

from pydantic import BaseModel, Field

from . import config, db
from .extract import _client, _parse
from .skills import canonical, find_skills

log = logging.getLogger(__name__)


class CVProfile(BaseModel):
    name: str | None
    headline: str = Field(description="One-line professional headline")
    years_experience: float | None
    skills: list[str] = Field(description="Technical and customer-facing skills shown in the CV, short names")
    roles: list[str] = Field(description="Job titles held, most recent first")
    languages: list[str]
    location: str | None


class Gap(BaseModel):
    skill: str
    importance: Literal["must_have", "nice_to_have"]
    how_to_close: str = Field(description="Concrete 1-2 week action, e.g. a small project or certification")


class FitAnalysis(BaseModel):
    score: int = Field(description="0-100 fit, where 70+ means worth applying now")
    verdict: Literal["strong_fit", "good_fit", "stretch", "poor_fit"]
    matched_skills: list[str]
    missing_skills: list[Gap]
    seniority_fit: str = Field(description="Does the candidate's level match? One sentence")
    dealbreakers: list[str] = Field(description="Hard blockers such as required language, clearance, location; empty if none")
    why: str = Field(description="2-3 sentences explaining the score")
    cv_tips: list[str] = Field(description="Up to 3 edits to the CV that would help for this job")


PROFILE_SYSTEM = "Extract a candidate profile from a CV. Only use what the CV states. Skills use short canonical names."
FIT_SYSTEM = """You are a hiring manager for solutions engineering, pre-sales and forward deployed engineering roles.
Judge the candidate's fit for the job honestly, using only the CV and the posting. Do not invent experience.
A missing must-have skill that the CV shows no evidence of lowers the score a lot; a missing nice-to-have lowers it a little.
Customer-facing experience (demos, discovery, POCs, workshops) counts heavily for these roles."""
LETTER_SYSTEM = """Write a concise, specific cover letter (max 250 words) for this candidate and job.
Use only facts from the CV. Lead with the most relevant achievement. Mention the company's product where the posting does.
No clichés like 'I am writing to express my interest'. Plain text, no placeholders."""


def build_profile(cv_text: str, use_claude: bool | None = None) -> CVProfile:
    use_claude = config.has_claude() if use_claude is None else use_claude
    if use_claude:
        try:
            p = _parse(_client(), config.MODEL, PROFILE_SYSTEM, cv_text, CVProfile)
            p.skills = list(dict.fromkeys([canonical(s) for s in p.skills] + find_skills(cv_text)))
            return p
        except Exception as e:  # noqa: BLE001
            log.warning("CV profile via Claude failed, using keywords: %s", e)
    return CVProfile(name=None, headline="", years_experience=None, skills=find_skills(cv_text),
                     roles=[], languages=[l for l in ("Arabic", "English", "Hindi", "French") if l.lower() in cv_text.lower()],
                     location=None)


def save_cv(name: str, text: str, use_claude: bool | None = None) -> int:
    profile = build_profile(text, use_claude)
    with db.connect() as con:
        return con.execute("INSERT INTO cvs(name, text, profile, created_at) VALUES (?,?,?,?)",
                           (name, text, profile.model_dump_json(), db.now())).lastrowid


def latest_cv(con) -> dict | None:
    r = db.rows(con, "SELECT * FROM cvs ORDER BY id DESC LIMIT 1")
    return r[0] if r else None


def _quick_scores(cv: dict, jobs: list[dict], facts: dict[int, dict]) -> dict[int, tuple[float, list, list]]:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    profile = json.loads(cv["profile"])
    cv_skills = {s.lower() for s in profile["skills"]}
    docs = [cv["text"]] + [f"{j['title']} {j['title']} {j['description']}" for j in jobs]
    tfidf = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), min_df=1, max_features=40000, sublinear_tf=True)
    m = tfidf.fit_transform(docs)
    sims = cosine_similarity(m[0], m[1:]).ravel()
    top = max(sims.max(), 1e-6) if len(sims) else 1
    out = {}
    for j, sim in zip(jobs, sims):
        f = facts.get(j["id"]) or {}
        req = f.get("required_skills") or find_skills(j["description"])
        have = [s for s in req if s.lower() in cv_skills]
        miss = [s for s in req if s.lower() not in cv_skills]
        coverage = len(have) / len(req) if req else 0.5
        score = 100 * (0.45 * (sim / top) + 0.55 * coverage)
        out[j["id"]] = (round(score, 1), have, miss)
    return out


def run(cv_id: int | None = None, deep_top: int = 15, use_claude: bool | None = None) -> dict:
    use_claude = config.has_claude() if use_claude is None else use_claude
    with db.connect() as con:
        cv = db.rows(con, "SELECT * FROM cvs WHERE id=?", (cv_id,))[0] if cv_id else latest_cv(con)
        if not cv:
            raise SystemExit("No CV stored yet. Run: python -m jobagent cv path/to/cv.pdf")
        jobs = db.rows(con, "SELECT * FROM jobs WHERE is_active=1 AND duplicate_of IS NULL")
        facts = {r["job_id"]: json.loads(r["data"]) for r in db.rows(con, "SELECT job_id, data FROM extractions")}
    if not jobs:
        return {"scored": 0}
    quick = _quick_scores(cv, jobs, facts)
    with db.connect() as con:
        for jid, (score, have, miss) in quick.items():
            con.execute(
                """INSERT INTO matches(cv_id, job_id, quick_score, analysis, updated_at) VALUES (?,?,?,?,?)
                   ON CONFLICT(cv_id, job_id) DO UPDATE SET quick_score=excluded.quick_score, updated_at=excluded.updated_at,
                   analysis=COALESCE(matches.analysis, excluded.analysis)""",
                (cv["id"], jid, score, json.dumps({"matched_skills": have, "missing_skills": [{"skill": s} for s in miss],
                                                    "source": "quick"}), db.now()))
    deep = 0
    if use_claude and deep_top:
        ranked = sorted(quick.items(), key=lambda kv: kv[1][0], reverse=True)[:deep_top]
        with db.connect() as con:
            already = {r["job_id"] for r in db.rows(con, "SELECT job_id FROM matches WHERE cv_id=? AND ai_score IS NOT NULL", (cv["id"],))}
        by_id = {j["id"]: j for j in jobs}
        client = _client()
        for jid, _ in ranked:
            if jid in already:
                continue
            try:
                a = analyse_fit(cv, by_id[jid], client)
            except Exception as e:  # noqa: BLE001
                log.warning("fit analysis failed for job %s: %s", jid, e)
                continue
            with db.connect() as con:
                con.execute("UPDATE matches SET ai_score=?, analysis=?, updated_at=? WHERE cv_id=? AND job_id=?",
                            (a.score, a.model_dump_json(), db.now(), cv["id"], jid))
            deep += 1
    return {"cv_id": cv["id"], "scored": len(quick), "claude_analysed": deep}


def analyse_fit(cv: dict, job: dict, client=None) -> FitAnalysis:
    client = client or _client()
    user = (f"CANDIDATE CV:\n{cv['text']}\n\n---\nJOB: {job['title']} at {job['company']} ({job['location']})\n\n"
            f"{job['description']}")
    return _parse(client, config.MODEL, FIT_SYSTEM, user, FitAnalysis)


def cover_letter(cv: dict, job: dict) -> str:
    client = _client()
    resp = client.messages.create(
        model=config.MODEL, max_tokens=4000, system=LETTER_SYSTEM,
        messages=[{"role": "user", "content": f"CV:\n{cv['text']}\n\n---\nJOB: {job['title']} at {job['company']}\n\n{job['description']}"}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined to write this letter")
    text = "".join(b.text for b in resp.content if b.type == "text").strip()
    with db.connect() as con:
        con.execute("UPDATE matches SET cover_letter=? WHERE cv_id=? AND job_id=?", (text, cv["id"], job["id"]))
    return text
