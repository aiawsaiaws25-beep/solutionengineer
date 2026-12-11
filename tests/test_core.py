from unittest import mock

from jobagent import filters
from jobagent.collectors import ashby, greenhouse, lever
from jobagent.collectors.base import html_to_text
from jobagent.dedup import fingerprint
from jobagent.extract import keyword_extract


def test_role_family():
    assert filters.role_family("Senior Solutions Engineer") == "solutions_engineering"
    assert filters.role_family("Pre-Sales Consultant, MENA") == "solutions_engineering"
    assert filters.role_family("Forward Deployed Engineer") == "forward_deployed"
    assert filters.role_family("Forward Deployed Solutions Engineer") == "forward_deployed"
    assert filters.role_family("Applied AI Engineer") == "forward_deployed"
    assert filters.role_family("Machine Learning Engineer") == "ai_engineering"
    assert filters.role_family("Account Executive") is None
    assert filters.role_family("Solutions Engineer Intern") is None


def test_region():
    assert filters.region(["Dubai, United Arab Emirates"]) == "uae"
    assert filters.region(["London", "Abu Dhabi"]) == "uae"
    assert filters.region(["Riyadh, Saudi Arabia"]) == "gcc"
    assert filters.region(["Remote - EMEA"]) == "remote"
    assert filters.region(["Remote - US"]) is None
    assert filters.region(["San Francisco, CA"]) is None
    assert filters.region([], is_remote=True) == "remote"
    assert filters.region(["Remote"]) == "remote"
    assert filters.region(["Remote"], title="Forward Deployed Engineer (Onsite - Lexington Park, MD)") is None
    assert filters.region(["Remote - California"]) is None
    assert filters.region(["Distributed", "Canada"]) is None
    assert filters.region(["Belgrade", "London"], is_remote=True) is None
    assert filters.region(["Remote (Worldwide)"]) == "remote"
    assert filters.region(["Remote"], description="Must hold an active security clearance.") is None
    assert filters.region(["Remote"], description="You must be authorized to work in the United States.") is None
    assert filters.region(["Distributed", "Remote - EMEA"]) == "remote"


def test_html_to_text_greenhouse_escaped():
    s = "&lt;p&gt;Build &amp;amp; demo&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Python&lt;/li&gt;&lt;/ul&gt;"
    out = html_to_text(s)
    assert "Build & demo" in out and "- Python" in out and "<" not in out


def test_fingerprint_same_job_two_boards():
    d = "We are hiring a solutions engineer to run demos and POCs for enterprise customers in the Gulf."
    assert fingerprint("Acme Inc", "Solutions Engineer", "Dubai, UAE", d) == fingerprint("Acme", "Solutions Engineer", "Dubai", d)
    assert fingerprint("Acme", "Senior Solutions Engineer", "Dubai", d) != fingerprint("Acme", "Solutions Engineer", "Dubai", d)


def test_keyword_extract():
    job = {"title": "Senior Solutions Engineer", "location": "Dubai", "region": "uae", "salary_raw": "",
           "description": "5+ years in pre-sales. Python, AWS, LangGraph and RAG. Run demos and POCs. "
                          "Arabic is a plus. Salary AED 30,000 - 40,000 per month. Visa sponsorship provided."}
    f = keyword_extract(job)
    assert f.seniority == "senior" and f.years_experience_min == 5
    assert {"Python", "AWS", "LangGraph", "RAG", "Product demos", "Proofs of concept"} <= set(f.required_skills)
    assert f.salary_currency == "AED" and f.salary_min == 30000 and f.salary_max == 40000
    assert f.visa_sponsorship == "yes" and f.city == "Dubai" and "Arabic" in f.languages_required


def _fake(json_body):
    r = mock.Mock(status_code=200, headers={})
    r.json.return_value = json_body
    r.raise_for_status = lambda: None
    return r


def test_parsers_shapes():
    co = {"name": "X", "slug": "x"}
    gh = {"jobs": [{"id": 1, "title": "Solutions Engineer", "location": {"name": "Dubai"}, "absolute_url": "u",
                    "content": "&lt;p&gt;Hi&lt;/p&gt;", "first_published": "2026-12-01T00:00:00Z", "departments": [], "offices": []}]}
    lv = [{"id": "a", "text": "Sales Engineer", "hostedUrl": "u", "categories": {"location": "Remote", "allLocations": ["Remote"]},
           "descriptionPlain": "Hi", "lists": [{"text": "You have", "content": "<li>Python</li>"}], "createdAt": 1764547200000,
           "workplaceType": "remote", "salaryRange": {"min": 1, "max": 2, "currency": "USD", "interval": "per-year-salary"}}]
    ab = {"jobs": [{"id": "b", "title": "FDE", "location": "Dubai", "secondaryLocations": [{"location": "Remote"}],
                    "jobUrl": "u", "descriptionPlain": "Hi", "publishedAt": "2026-12-01", "isListed": True, "isRemote": False,
                    "compensation": {"scrapeableCompensationSalarySummary": "AED 30K - 40K"}}]}
    with mock.patch("jobagent.collectors.base.requests.get", return_value=_fake(gh)):
        p = greenhouse.fetch(co)[0]
        assert p.title == "Solutions Engineer" and p.description == "Hi" and p.locations == ["Dubai"]
    with mock.patch("jobagent.collectors.base.requests.get", return_value=_fake(lv)):
        p = lever.fetch(co)[0]
        assert p.is_remote and "Python" in p.description and p.salary_raw.startswith("USD 1-2")
    with mock.patch("jobagent.collectors.base.requests.get", return_value=_fake(ab)):
        p = ashby.fetch(co)[0]
        assert p.locations == ["Dubai", "Remote"] and p.salary_raw == "AED 30K - 40K"
