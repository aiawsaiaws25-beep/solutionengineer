"""Workable public widget API (the feed behind apply.workable.com/<account>)."""
import time

from .base import Posting, get_json, html_to_text

URL = "https://apply.workable.com/api/v1/widget/accounts/{slug}"


def fetch(company: dict) -> list[Posting]:
    time.sleep(1.5)  # Workable rate-limits this endpoint aggressively
    data = get_json(URL.format(slug=company["slug"]), params={"details": "true"}, retries=4)
    if not data:
        return []
    out = []
    for j in data.get("jobs", []):
        locs = []
        for l in j.get("locations") or []:
            locs.append(", ".join(x for x in [l.get("city"), l.get("region"), l.get("country")] if x))
        if not locs:
            locs.append(", ".join(x for x in [j.get("city"), j.get("state"), j.get("country")] if x))
        remote = bool(j.get("telecommuting"))
        if remote:
            locs.append("Remote")
        out.append(
            Posting(
                source="workable",
                source_id=str(j.get("shortcode") or j.get("id") or j.get("url")),
                company=company["name"],
                title=(j.get("title") or "").strip(),
                locations=[l for l in locs if l],
                url=j.get("url") or j.get("shortlink") or "",
                description=html_to_text(j.get("description")),
                department=j.get("department", "") or "",
                employment_type=j.get("employment_type", "") or "",
                posted_at=j.get("published_on") or j.get("created_at") or "",
                is_remote=remote,
            )
        )
    return out
