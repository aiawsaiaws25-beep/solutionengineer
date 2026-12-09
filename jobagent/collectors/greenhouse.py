"""Greenhouse Job Board API: https://developers.greenhouse.io/job-board.html"""
from .base import Posting, get_json, html_to_text

URL = "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"


def fetch(company: dict) -> list[Posting]:
    data = get_json(URL.format(slug=company["slug"]), params={"content": "true"})
    if not data:
        return []
    out = []
    for j in data.get("jobs", []):
        locs = [(j.get("location") or {}).get("name", "")]
        locs += [o.get("location") or o.get("name", "") for o in j.get("offices", []) if o]
        meta = {m.get("name", ""): m.get("value") for m in (j.get("metadata") or []) if m}
        salary = next((str(v) for k, v in meta.items() if v and "salary" in k.lower()), "")
        out.append(
            Posting(
                source="greenhouse",
                source_id=str(j["id"]),
                company=company["name"],
                title=j.get("title", "").strip(),
                locations=[l for l in locs if l],
                url=j.get("absolute_url", ""),
                description=html_to_text(j.get("content")),
                department=", ".join(d.get("name", "") for d in j.get("departments", []) if d),
                salary_raw=salary,
                posted_at=j.get("first_published") or j.get("updated_at") or "",
            )
        )
    return out
