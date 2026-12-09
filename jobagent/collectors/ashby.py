"""Ashby public job posting API: https://developers.ashbyhq.com/docs/public-job-posting-api"""
from .base import Posting, get_json, html_to_text

URL = "https://api.ashbyhq.com/posting-api/job-board/{slug}"


def fetch(company: dict) -> list[Posting]:
    data = get_json(URL.format(slug=company["slug"]), params={"includeCompensation": "true"})
    if not data:
        return []
    out = []
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        locs = [j.get("location", "")]
        for s in j.get("secondaryLocations") or []:
            locs.append(s.get("location", "") if isinstance(s, dict) else str(s))
        addr = ((j.get("address") or {}).get("postalAddress") or {})
        if addr.get("addressCountry"):
            locs.append(", ".join(x for x in [addr.get("addressLocality"), addr.get("addressCountry")] if x))
        comp = j.get("compensation") or {}
        salary = comp.get("scrapeableCompensationSalarySummary") or comp.get("compensationTierSummary") or ""
        out.append(
            Posting(
                source="ashby",
                source_id=j["id"],
                company=company["name"],
                title=(j.get("title") or "").strip(),
                locations=[l for l in locs if l],
                url=j.get("jobUrl") or j.get("applyUrl", ""),
                description=j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml")),
                department=j.get("department", "") or "",
                employment_type=j.get("employmentType", "") or "",
                workplace_type=j.get("workplaceType", "") or "",
                salary_raw=salary,
                posted_at=j.get("publishedAt", "") or "",
                is_remote=bool(j.get("isRemote")),
            )
        )
    return out
