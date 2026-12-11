"""Pull every configured board, keep target roles, upsert into SQLite, mark closed jobs."""
import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import config, db
from .collectors import fetch_company
from .dedup import fingerprint
from .filters import region, role_family

log = logging.getLogger(__name__)


def _fetch_all(companies, workers=8):
    # Workable is fetched one at a time (rate limit); the rest in parallel.
    slow = [c for c in companies if c["ats"] == "workable"]
    fast = [c for c in companies if c["ats"] != "workable"]
    results, errors = {}, {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(fetch_company, c): c for c in fast}
        for c in slow:
            try:
                results[c["name"]] = fetch_company(c)
            except Exception as e:  # noqa: BLE001
                errors[c["name"]] = str(e)
        for f in as_completed(futs):
            c = futs[f]
            try:
                results[c["name"]] = f.result()
            except Exception as e:  # noqa: BLE001
                errors[c["name"]] = str(e)
    return results, errors


def run(only: list[str] | None = None) -> dict:
    companies = config.companies()
    if only:
        wanted = {o.lower() for o in only}
        companies = [c for c in companies if c["name"].lower() in wanted or c["slug"].lower() in wanted]
    results, errors = _fetch_all(companies)
    stats = {"companies": len(companies), "fetched": 0, "kept": 0, "new": 0, "duplicates": 0,
             "closed": 0, "errors": errors, "empty_boards": []}
    ts = db.now()
    with db.connect() as con:
        run_id = con.execute("INSERT INTO runs(started_at) VALUES (?)", (ts,)).lastrowid
        for c in companies:
            postings = results.get(c["name"])
            if postings is None:
                continue
            if not postings:
                stats["empty_boards"].append(c["name"])
            stats["fetched"] += len(postings)
            seen_ids = []
            for p in postings:
                fam = role_family(p.title)
                reg = region(p.locations, p.is_remote, p.title, p.description) if fam else None
                if not (fam and reg):
                    continue
                stats["kept"] += 1
                seen_ids.append(p.source_id)
                fp = fingerprint(p.company, p.title, p.location, p.description)
                existing = con.execute("SELECT id FROM jobs WHERE source=? AND source_id=?",
                                       (p.source, p.source_id)).fetchone()
                if existing:
                    con.execute(
                        """UPDATE jobs SET title=?, location=?, role_family=?, region=?, url=?, description=?,
                           department=?, employment_type=?, workplace_type=?, salary_raw=?, posted_at=?,
                           last_seen=?, is_active=1, fingerprint=? WHERE id=?""",
                        (p.title, p.location, fam, reg, p.url, p.description, p.department, p.employment_type,
                         p.workplace_type, p.salary_raw, p.posted_at, ts, fp, existing["id"]))
                    continue
                dup = con.execute("SELECT id FROM jobs WHERE fingerprint=? AND duplicate_of IS NULL ORDER BY id LIMIT 1",
                                  (fp,)).fetchone()
                con.execute(
                    """INSERT INTO jobs(source, source_id, company, title, location, role_family, region, url,
                       description, department, employment_type, workplace_type, salary_raw, posted_at,
                       first_seen, last_seen, is_active, fingerprint, duplicate_of)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)""",
                    (p.source, p.source_id, p.company, p.title, p.location, fam, reg, p.url, p.description,
                     p.department, p.employment_type, p.workplace_type, p.salary_raw, p.posted_at, ts, ts, fp,
                     dup["id"] if dup else None))
                stats["new"] += 1
                stats["duplicates"] += 1 if dup else 0
            # Board fetched fine: anything of this company we didn't see today has closed.
            q = "UPDATE jobs SET is_active=0 WHERE company=? AND source=? AND is_active=1"
            params = [c["name"], c["ats"]]
            if seen_ids:
                q += f" AND source_id NOT IN ({','.join('?' * len(seen_ids))})"
                params += seen_ids
            stats["closed"] += con.execute(q, params).rowcount
        con.execute("UPDATE runs SET finished_at=?, stats=? WHERE id=?", (db.now(), json.dumps(stats), run_id))
    return stats


def verify(ats: str, slug: str) -> str:
    postings = fetch_company({"name": slug, "ats": ats, "slug": slug})
    kept = [p for p in postings if role_family(p.title) and region(p.locations, p.is_remote, p.title, p.description)]
    if not postings:
        return f"{ats}/{slug}: no board found (or no open jobs)"
    return f"{ats}/{slug}: {len(postings)} open jobs, {len(kept)} match your roles and locations"
