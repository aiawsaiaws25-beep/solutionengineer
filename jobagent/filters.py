"""Decide whether a posting is a target role in a target location."""
import re
from functools import lru_cache

from .config import roles


@lru_cache(maxsize=1)
def _compiled():
    cfg = roles()
    fam = {k: [re.compile(p, re.I) for p in v] for k, v in cfg["role_families"].items()}
    excl = [re.compile(p, re.I) for p in cfg.get("exclude_titles", [])]
    loc = {k: [re.compile(p, re.I) for p in v] for k, v in cfg["locations"].items()}
    return fam, excl, loc, cfg.get("include_gcc", True)


def role_family(title: str) -> str | None:
    fam, excl, _, _ = _compiled()
    if any(p.search(title) for p in excl):
        return None
    # forward_deployed first: "Forward Deployed Solutions Engineer" is an FDE role
    for name in ["forward_deployed", "solutions_engineering", "ai_engineering"] + list(fam):
        if name in fam and any(p.search(title) for p in fam[name]):
            return name
    return None


def region(locations: list[str], is_remote: bool = False, title: str = "", description: str = "") -> str | None:
    """Return 'uae', 'gcc' or 'remote' for a kept posting, else None."""
    _, _, loc, include_gcc = _compiled()
    any_match = lambda pats, text: any(p.search(text) for p in pats)  # noqa: E731
    for l in locations:
        if any_match(loc["uae"], l):
            return "uae"
    if include_gcc and any(any_match(loc["gcc"], l) for l in locations):
        return "gcc"
    allowed = loc["remote_allowed_scopes"]
    is_remote = is_remote or any(any_match(loc["remote"], l) for l in locations) or any_match(loc["remote"], title)
    # Note: "EMEA" in a title alone (e.g. a London office role covering EMEA) does not make it remote.
    if not is_remote:
        return None
    # "(Onsite - Lexington Park, MD)" in a title overrides a "Remote" location field.
    if re.search(r"\bon-?site\b", title, re.I) and not any_match(loc["remote"], title):
        return None
    scopes = [_scope(l, loc["remote"]) for l in locations]
    # 1) an explicit region we accept, e.g. "Remote - EMEA", "Worldwide"
    title_remote = any_match(loc["remote"], title)
    if any(s and any_match(allowed, s) for s in scopes) or (title_remote and any_match(allowed, title)):
        return "remote"
    # 2) plain "Remote" with no city/country attached anywhere, unless the text ties it to the US
    if all(not s for s in scopes) and not _US_ONLY.search(f"{title}\n{description}"):
        return "remote"
    return None


_US_ONLY = re.compile(
    r"security clearance|\bclearance\b|u\.?s\.? citizen|united states citizen|"
    r"(authori[sz]ed|eligible|able) to work in the (u\.?s\.?|united states)|"
    r"(located|based|reside|residing|live) in the (u\.?s\.?|united states|us)\b|"
    r"\b(us|u\.s\.)[- ]based\b|\b(us|u\.s\.) only\b|\bfederal\b|\bitar\b",
    re.I,
)


def _scope(location: str, remote_pats) -> str:
    """What is left of a location string once remote words and punctuation are removed."""
    s = location
    for p in remote_pats:
        s = p.sub(" ", s)
    s = re.sub(r"(?i)\b(hybrid|first|based|friendly|office|or|and|in|from|only)\b", " ", s)
    return re.sub(r"[^A-Za-z]+", " ", s).strip()
