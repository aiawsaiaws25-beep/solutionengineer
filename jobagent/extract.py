"""Turn a raw posting into structured facts with Claude (or keywords when no API access)."""
import json
import logging
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field

from . import config, db
from .skills import canonical, find_skills

log = logging.getLogger(__name__)

Seniority = Literal["intern", "junior", "mid", "senior", "staff", "principal", "lead", "manager", "director", "unknown"]
YesNo = Literal["yes", "no", "unknown"]


class JobFacts(BaseModel):
    required_skills: list[str] = Field(description="Skills/tools the post says are required, short names, max 15")
    nice_to_have_skills: list[str] = Field(description="Skills listed as preferred/bonus, max 10")
    seniority: Seniority
    years_experience_min: Optional[int] = Field(description="Minimum years of experience asked, or null")
    city: Optional[str] = Field(description="Main city of the role, or null if fully remote")
    country: Optional[str]
    workplace: Literal["onsite", "hybrid", "remote", "unknown"]
    remote_regions: list[str] = Field(description="Regions/time zones a remote hire must live in, e.g. ['EMEA']")
    salary_min: Optional[float]
    salary_max: Optional[float]
    salary_currency: Optional[str] = Field(description="ISO code like AED, USD, EUR")
    salary_period: Optional[Literal["year", "month", "hour"]]
    visa_sponsorship: YesNo
    relocation_support: YesNo
    languages_required: list[str] = Field(description="Spoken languages required, e.g. Arabic")
    customer_facing: bool
    travel_required: Optional[str] = Field(description="e.g. 'up to 30%' or null")
    summary: str = Field(description="One sentence: what this person actually does day to day")


SYSTEM = """You extract facts from job postings for a job-search tool used by solutions engineers in the UAE.
Rules:
- Only state what the posting says. If something is not stated, use null, "unknown" or an empty list.
- Salary: fill it only when the posting gives numbers. Never estimate.
- visa_sponsorship / relocation_support: "yes" only if the post offers it, "no" only if it says it is not offered.
- Skills: short canonical names ("Python", "AWS", "LangGraph", "Product demos", "Proofs of concept", "RFP responses").
- seniority: infer from the title first, then from required years (0-2 junior, 3-5 mid, 6-9 senior, 10+ staff/principal)."""


def _client():
    import anthropic

    return anthropic.Anthropic()


def _parse(client, model, system, user, schema):
    """Structured output call. Uses server-side refusal fallbacks when the SDK supports them."""
    import anthropic

    kwargs = dict(model=model, max_tokens=4000, system=system,
                  messages=[{"role": "user", "content": user}], output_format=schema)
    try:
        resp = client.beta.messages.parse(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
    except (TypeError, AttributeError, anthropic.BadRequestError):
        resp = client.messages.parse(**kwargs)
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        raise RuntimeError(f"Claude returned no structured output (stop_reason={resp.stop_reason})")
    return resp.parsed_output


def claude_extract(job: dict, client=None) -> JobFacts:
    client = client or _client()
    user = (f"Company: {job['company']}\nTitle: {job['title']}\nLocation (from job board): {job['location']}\n"
            f"Salary field (from job board): {job.get('salary_raw') or 'none'}\n\nPosting:\n{job['description']}")
    facts = _parse(client, config.MODEL, SYSTEM, user, JobFacts)
    facts.required_skills = list(dict.fromkeys(canonical(s) for s in facts.required_skills))
    facts.nice_to_have_skills = list(dict.fromkeys(canonical(s) for s in facts.nice_to_have_skills))
    return facts


_MONEY = re.compile(r"(AED|USD|EUR|GBP|SAR|\$|€|£)\s?([\d,.]+)\s?(k)?\s?(?:-|–|to)\s?(?:AED|USD|EUR|GBP|SAR|\$|€|£)?\s?([\d,.]+)\s?(k)?", re.I)
_SYM = {"$": "USD", "€": "EUR", "£": "GBP"}


def keyword_extract(job: dict) -> JobFacts:
    """Best-effort extraction without an LLM. Lower accuracy; used when no Claude key is set."""
    text = f"{job['title']}\n{job['description']}"
    low = text.lower()
    title = job["title"].lower()
    seniority = "unknown"
    for word, lvl in [("principal", "principal"), ("staff", "staff"), ("director", "director"), ("head of", "director"),
                      ("manager", "manager"), ("lead", "lead"), ("senior", "senior"), ("sr", "senior"),
                      ("junior", "junior"), ("associate", "junior"), ("intern", "intern")]:
        if re.search(rf"\b{word}\b", title):
            seniority = lvl
            break
    yrs = re.search(r"(\d{1,2})\+?\s*(?:-\s*\d+\s*)?years", low)
    years = int(yrs.group(1)) if yrs and int(yrs.group(1)) < 25 else None
    if seniority == "unknown" and years is not None:
        seniority = "junior" if years <= 2 else "mid" if years <= 5 else "senior" if years <= 9 else "staff"
    smin = smax = cur = None
    m = _MONEY.search(job.get("salary_raw") or "") or _MONEY.search(text)
    if m:
        def num(v, k):
            n = float(v.replace(",", ""))
            return n * 1000 if k else n
        cur = _SYM.get(m.group(1), m.group(1).upper())
        smin, smax = num(m.group(2), m.group(3)), num(m.group(4), m.group(5) or m.group(3))
    def yn(pos, neg):
        if re.search(neg, low):
            return "no"
        return "yes" if re.search(pos, low) else "unknown"
    loc = (job.get("location") or "").lower()
    workplace = "remote" if "remote" in loc else "hybrid" if "hybrid" in low[:3000] else "onsite" if loc else "unknown"
    skills = find_skills(text)
    return JobFacts(
        required_skills=[s for s in skills if s not in ("English",)][:15], nice_to_have_skills=[],
        seniority=seniority, years_experience_min=years,
        city="Dubai" if "dubai" in loc else "Abu Dhabi" if "abu dhabi" in loc else None,
        country="United Arab Emirates" if job.get("region") == "uae" else None,
        workplace=workplace, remote_regions=[r for r in ["EMEA", "Middle East", "Europe", "Worldwide"] if r.lower() in loc],
        salary_min=smin, salary_max=smax, salary_currency=cur, salary_period="year" if smin else None,
        visa_sponsorship=yn(r"visa (sponsorship|support|provided)|sponsor (your|a) visa", r"(no|not able to|unable to|cannot|do not) (offer |provide )?(visa )?sponsor"),
        relocation_support=yn(r"relocation (support|package|assistance|provided)", r"no relocation|relocation (is )?not"),
        languages_required=[l for l in ("Arabic", "French", "German") if re.search(rf"\b{l.lower()}\b", low)],
        customer_facing=bool(re.search(r"customer|client|prospect", low)),
        travel_required=(re.search(r"(up to \d{1,2}%|\d{1,2}% travel)", low) or [None])[0],
        summary="",
    )


def run(limit: int | None = None, force: bool = False, use_claude: bool | None = None) -> dict:
    use_claude = config.has_claude() if use_claude is None else use_claude
    client = _client() if use_claude else None
    with db.connect() as con:
        q = """SELECT j.* FROM jobs j LEFT JOIN extractions e ON e.job_id = j.id
               WHERE j.is_active=1 AND j.duplicate_of IS NULL"""
        if not force:
            q += " AND (e.job_id IS NULL" + (" OR e.method='keywords')" if use_claude else ")")
        q += " ORDER BY CASE j.region WHEN 'uae' THEN 0 WHEN 'gcc' THEN 1 ELSE 2 END, j.id"
        if limit:
            q += f" LIMIT {int(limit)}"
        jobs = db.rows(con, q)
    done = failed = 0
    for job in jobs:
        try:
            if use_claude:
                facts, method, model = claude_extract(job, client), "claude", config.MODEL
            else:
                facts, method, model = keyword_extract(job), "keywords", None
        except Exception as e:  # noqa: BLE001
            log.warning("extract failed for %s %s: %s", job["company"], job["title"], e)
            facts, method, model = keyword_extract(job), "keywords", None
            failed += 1
        with db.connect() as con:
            con.execute("INSERT OR REPLACE INTO extractions(job_id, method, model, data, created_at) VALUES (?,?,?,?,?)",
                        (job["id"], method, model, facts.model_dump_json(), db.now()))
        done += 1
    return {"extracted": done, "claude_failures_fell_back_to_keywords": failed,
            "method": "claude" if use_claude else "keywords"}


def facts_for(con, job_id: int) -> dict | None:
    r = con.execute("SELECT data FROM extractions WHERE job_id=?", (job_id,)).fetchone()
    return json.loads(r["data"]) if r else None
