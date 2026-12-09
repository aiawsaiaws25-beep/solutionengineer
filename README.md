# UAE Solutions Engineer job agent

An AI job market agent for Solutions Engineer, Sales Engineer, Pre-Sales, Solutions Architect and Forward Deployed Engineer roles in the **UAE and remote**.
It runs on **live postings from public job board APIs** (Greenhouse, Lever, Ashby, Workable). No scraping, no LinkedIn, no sample data.

What it does today (MVP):

- **Collects** open jobs every day from 131 company boards (Careem, Tamara, Ziina, Foodics, OpenAI, Anthropic, Cohere, Databricks, Datadog, MongoDB, Palantir, Stripe and more), keeps the target roles in the UAE, GCC and remote-friendly locations, and marks closed jobs.
- **Deduplicates** the same job posted on several boards or under several ids.
- **Extracts** with Claude: required and nice-to-have skills, seniority, years of experience, city, remote policy, salary (only when published), visa sponsorship, relocation, required languages (e.g. Arabic), travel.
- **Shows trends**: top skills overall and per role family, companies hiring, postings per month, published salary ranges, and month-over-month lines like "LangGraph is in 38% of postings in 2026-12, up from 21%".
- **Matches your CV** to every job (text similarity + skill coverage), then Claude reviews the top 15: a 0-100 score, matched skills, missing skills with how to close each gap, dealbreakers and CV tips. Drafts a tailored cover letter on demand.
- **Measures extraction accuracy** against posts you label by hand (`eval/`).

Without Claude credentials everything still runs in keyword mode (lower accuracy, no fit analysis or cover letters).

## Setup (Windows, macOS, Linux)

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # macOS/Linux: cp .env.example .env
```

Claude access: run `ant auth login` once (browser sign-in to a Claude Console account), or paste an API key into `.env` as `ANTHROPIC_API_KEY`.
The default model is `claude-opus-5-5`; change `JOBAGENT_MODEL` in `.env` to use another one.

## Use it

```bash
python -m jobagent collect          # pull today's live postings
python -m jobagent extract          # structure them with Claude
python -m jobagent cv my_cv.pdf     # store your CV (pdf, docx, txt)
python -m jobagent match            # score every job, Claude explains the top 15
python -m jobagent top              # print your best matches
streamlit run app.py                # dashboard at http://localhost:8501
```

`python -m jobagent daily` does collect + extract + match in one go. On Windows, point Task Scheduler at `run_daily.bat` to run it every morning.

## Add companies

```bash
python -m jobagent verify --ats ashby --slug somecompany
```

If it finds a board, add a line to `config/companies.yaml`. The slug is the company name in its careers URL:
`boards.greenhouse.io/<slug>`, `jobs.lever.co/<slug>`, `jobs.ashbyhq.com/<slug>`, `apply.workable.com/<slug>`.
Role titles and locations that count are in `config/roles.yaml`.

## Check extraction accuracy

```bash
python eval/extraction_eval.py sample --n 50   # writes eval/labels.csv
# open each URL, fill the label_ columns by hand
python eval/extraction_eval.py score           # accuracy per field, skill precision/recall
```

## How it works

```
config/companies.yaml ─► collectors (greenhouse, lever, ashby, workable)
                          └► filters.py (role family + UAE/GCC/remote) ─► dedup.py ─► SQLite data/jobs.db
                                                                                   ├► extract.py (Claude structured output → JobFacts)
your CV ─► cv.py ─► matching.py (TF-IDF + skill coverage → Claude FitAnalysis, cover letter)
                                                                                   └► trends.py ─► app.py (Streamlit)
```

## Roadmap

1. Telegram / WhatsApp daily alerts with the top matches, and questions like "Which companies in Dubai are hiring FDEs this week?"
2. Postgres + pgvector embeddings for job and CV similarity.
3. AWS deploy: EventBridge + Lambda for the daily collector, ECS for the dashboard, Terraform, Langfuse for LLM monitoring.
4. More boards (aim: 200+ companies) and UAE companies on other ATSs.
