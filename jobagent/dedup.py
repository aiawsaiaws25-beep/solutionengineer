"""Fingerprints that spot the same job posted on more than one board or under several ids."""
import hashlib
import re

_NOISE = re.compile(r"\b(sr|senior|jr|junior|i{1,3}|iv|mid|level|l\d)\b\.?", re.I)


def norm(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def company_key(name: str) -> str:
    return re.sub(r"\b(inc|ltd|llc|ai|labs|technologies|group|hq)\b", "", norm(name)).replace(" ", "")


def fingerprint(company: str, title: str, location: str, description: str = "") -> str:
    # Seniority words stay in (a Senior SE and an SE are different jobs);
    # description start guards against two different roles with identical titles.
    body = norm(description)[:400]
    raw = "|".join([company_key(company), norm(title), norm(location).split(" ")[0] if location else "", body])
    return hashlib.sha1(raw.encode()).hexdigest()
