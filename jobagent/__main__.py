"""Command line: python -m jobagent <command>"""
import argparse
import json
import logging
import sys
from pathlib import Path

from . import collect, config, db, extract, matching, trends
from .cv import read_cv


def main(argv=None):
    ap = argparse.ArgumentParser(prog="jobagent", description="UAE Solutions Engineer / FDE job agent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="pull today's postings from every board")
    c.add_argument("--only", nargs="*", help="company names or slugs")
    e = sub.add_parser("extract", help="structure new postings (Claude if configured)")
    e.add_argument("--limit", type=int)
    e.add_argument("--force", action="store_true")
    e.add_argument("--keywords", action="store_true", help="skip Claude, use keyword extraction")
    cv = sub.add_parser("cv", help="store your CV (pdf, docx, txt)")
    cv.add_argument("path")
    m = sub.add_parser("match", help="score your CV against every active job")
    m.add_argument("--deep", type=int, default=15, help="how many top jobs Claude analyses (0 = none)")
    d = sub.add_parser("daily", help="collect + extract + match (for Task Scheduler / cron)")
    d.add_argument("--deep", type=int, default=15)
    sub.add_parser("stats", help="print a summary of the database")
    t = sub.add_parser("top", help="print your best matches")
    t.add_argument("-n", type=int, default=15)
    v = sub.add_parser("verify", help="check a board before adding it to config/companies.yaml")
    v.add_argument("--ats", required=True, choices=["greenhouse", "lever", "ashby", "workable"])
    v.add_argument("--slug", required=True)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if args.cmd == "collect":
        print(json.dumps(collect.run(args.only), indent=2))
    elif args.cmd == "extract":
        print(json.dumps(extract.run(args.limit, args.force, False if args.keywords else None), indent=2))
    elif args.cmd == "cv":
        p = Path(args.path)
        text = read_cv(p.read_bytes(), p.name)
        if len(text) < 200:
            sys.exit("Could not read much text from that file. Try a .docx or .txt version.")
        print(f"Stored CV #{matching.save_cv(p.name, text)} ({len(text)} chars)")
    elif args.cmd == "match":
        print(json.dumps(matching.run(deep_top=args.deep), indent=2))
    elif args.cmd == "daily":
        out = {"collect": collect.run(), "extract": extract.run()}
        with db.connect() as con:
            has_cv = matching.latest_cv(con) is not None
        out["match"] = matching.run(deep_top=args.deep) if has_cv else "no CV stored yet"
        print(json.dumps(out, indent=2))
    elif args.cmd == "stats":
        with db.connect() as con:
            print(json.dumps(trends.summary(con), indent=2))
    elif args.cmd == "top":
        with db.connect() as con:
            cvr = matching.latest_cv(con)
            if not cvr:
                sys.exit("No CV stored yet.")
            for r in db.rows(con, """SELECT j.company, j.title, j.location, j.url, m.quick_score, m.ai_score
                                     FROM matches m JOIN jobs j ON j.id=m.job_id
                                     WHERE m.cv_id=? AND j.is_active=1
                                     ORDER BY COALESCE(m.ai_score, m.quick_score) DESC LIMIT ?""", (cvr["id"], args.n)):
                s = r["ai_score"] if r["ai_score"] is not None else r["quick_score"]
                print(f"{s:5.0f}  {r['company']}: {r['title']} ({r['location']})\n       {r['url']}")
    elif args.cmd == "verify":
        print(collect.verify(args.ats, args.slug))
    if args.cmd in ("extract", "match", "daily") and not config.has_claude():
        print("\nNote: no Claude credentials found, so keyword extraction was used. "
              "Run `ant auth login` or set ANTHROPIC_API_KEY in .env for Claude extraction and fit analysis.")


if __name__ == "__main__":
    main()
