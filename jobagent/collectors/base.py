import html
import re
import time
from dataclasses import dataclass, field

import requests

HEADERS = {"User-Agent": "uae-job-agent/0.1 (+open-source job market tool)", "Accept": "application/json"}
TIMEOUT = 30


@dataclass
class Posting:
    source: str
    source_id: str
    company: str
    title: str
    locations: list[str]
    url: str
    description: str = ""
    department: str = ""
    employment_type: str = ""
    workplace_type: str = ""
    salary_raw: str = ""
    posted_at: str = ""
    is_remote: bool = False
    extra: dict = field(default_factory=dict)

    @property
    def location(self) -> str:
        return " | ".join(dict.fromkeys(l for l in self.locations if l))


def get_json(url: str, params: dict | None = None, retries: int = 3):
    """GET a public JSON endpoint, backing off on 429/5xx. Returns None on 404."""
    for attempt in range(retries + 1):
        r = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
        if r.status_code == 404:
            return None
        if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
            wait = int(r.headers.get("Retry-After", 0) or 0) or 2 ** (attempt + 1)
            time.sleep(min(wait, 60))
            continue
        r.raise_for_status()
        return r.json()
    return None


_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"[ \t\r\f\v]+")


def html_to_text(s: str | None) -> str:
    if not s:
        return ""
    s = html.unescape(s)  # Greenhouse double-escapes its HTML
    s = re.sub(r"(?i)<\s*(br|/p|/li|/h\d|/div)\s*/?>", "\n", s)
    s = re.sub(r"(?i)<\s*li[^>]*>", "\n- ", s)
    s = _TAG.sub("", s)
    s = html.unescape(s)
    s = _WS.sub(" ", s)
    s = re.sub(r"\n\s*\n+", "\n\n", s)
    return s.strip()


def fetch_company(company: dict) -> list[Posting]:
    from . import ashby, greenhouse, lever, workable

    fetchers = {
        "greenhouse": greenhouse.fetch,
        "lever": lever.fetch,
        "ashby": ashby.fetch,
        "workable": workable.fetch,
    }
    ats = company["ats"]
    if ats not in fetchers:
        raise ValueError(f"Unknown ATS '{ats}' for {company['name']}")
    return fetchers[ats](company)
