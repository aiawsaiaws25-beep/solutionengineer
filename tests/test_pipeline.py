"""Pipeline smoke test with stubbed boards (no network, no Claude)."""
from unittest import mock

from jobagent import collect, db, extract, matching, trends
from jobagent.collectors.base import Posting


def _postings(company):
    d = "Run demos and POCs for enterprise customers. Python, AWS, RAG, LangGraph. 5+ years pre-sales."
    return [
        Posting("greenhouse", f"{company['slug']}-1", company["name"], "Solutions Engineer", ["Dubai, UAE"], "u", d),
        Posting("greenhouse", f"{company['slug']}-2", company["name"], "Account Executive", ["Dubai"], "u", d),
        Posting("greenhouse", f"{company['slug']}-3", company["name"], "Forward Deployed Engineer", ["Remote - US"], "u", d),
    ]


def test_pipeline(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    comps = [{"name": "A", "ats": "greenhouse", "slug": "a"}, {"name": "B", "ats": "greenhouse", "slug": "b"}]
    with mock.patch("jobagent.config.companies", return_value=comps), \
         mock.patch("jobagent.collect.fetch_company", side_effect=_postings):
        s = collect.run()
    assert s["kept"] == 2 and s["new"] == 2
    assert extract.run(use_claude=False)["extracted"] == 2
    cid = matching.save_cv("cv.txt", "Solutions engineer with Python, AWS and demos. " * 10, use_claude=False)
    r = matching.run(cv_id=cid, use_claude=False)
    assert r["scored"] == 2
    with db.connect() as con:
        assert trends.summary(con)["active_jobs"] == 2
    # second run where B's job closed
    with mock.patch("jobagent.config.companies", return_value=comps), \
         mock.patch("jobagent.collect.fetch_company", side_effect=lambda c: _postings(c) if c["name"] == "A" else []):
        s = collect.run()
    assert s["closed"] == 1
