"""Lever Postings API: https://github.com/lever/postings-api"""
from datetime import datetime, timezone

from .base import Posting, get_json, html_to_text

URLS = {"global": "https://api.lever.co/v0/postings/{slug}", "eu": "https://api.eu.lever.co/v0/postings/{slug}"}


def fetch(company: dict) -> list[Posting]:
    url = URLS[company.get("region", "global")].format(slug=company["slug"])
    data = get_json(url, params={"mode": "json"})
    if not data:
        return []
    out = []
    for j in data:
        cats = j.get("categories") or {}
        locs = [cats.get("location", "")] + list(cats.get("allLocations") or [])
        parts = [j.get("descriptionPlain", "")]
        for lst in j.get("lists") or []:
            items = lst.get("content", "")
            parts.append(f"{lst.get('text', '')}\n{html_to_text(items)}")
        parts.append(j.get("additionalPlain", ""))
        sr = j.get("salaryRange") or {}
        salary = ""
        if sr.get("min") or sr.get("max"):
            salary = f"{sr.get('currency', '')} {sr.get('min', '')}-{sr.get('max', '')} {sr.get('interval', '')}".strip()
        created = j.get("createdAt")
        posted = datetime.fromtimestamp(created / 1000, timezone.utc).isoformat() if created else ""
        out.append(
            Posting(
                source="lever",
                source_id=j["id"],
                company=company["name"],
                title=(j.get("text") or "").strip(),
                locations=[l for l in locs if l],
                url=j.get("hostedUrl", ""),
                description="\n\n".join(p for p in parts if p).strip(),
                department=cats.get("team", "") or cats.get("department", ""),
                employment_type=cats.get("commitment", ""),
                workplace_type=j.get("workplaceType", ""),
                salary_raw=salary,
                posted_at=posted,
                is_remote=(j.get("workplaceType") == "remote"),
            )
        )
    return out
