"""Dashboard: streamlit run app.py"""
import json

import altair as alt
import pandas as pd
import streamlit as st

from jobagent import collect, config, db, extract, matching, trends
from jobagent.cv import read_cv

st.set_page_config(page_title="UAE SE Job Agent", layout="wide")
FAMILY = {"solutions_engineering": "Solutions / Sales Engineering", "forward_deployed": "Forward Deployed / Applied AI",
          "ai_engineering": "AI / ML Engineering"}
REGION = {"uae": "UAE", "gcc": "GCC", "remote": "Remote"}


@st.cache_data(ttl=60)
def load():
    with db.connect() as con:
        df = trends.jobs_frame(con)
        runs = db.rows(con, "SELECT * FROM runs ORDER BY id DESC LIMIT 1")
    return df, (runs[0] if runs else None)


st.title("UAE Solutions Engineer job agent")
df, last_run = load()

with st.sidebar:
    st.subheader("Data")
    if last_run:
        st.caption(f"Last collection: {last_run['started_at'][:16].replace('T', ' ')} UTC")
    st.caption("Claude: " + ("connected" if config.has_claude() else "not configured (keyword mode)"))
    if st.button("Collect live jobs now", width="stretch"):
        with st.spinner("Calling Greenhouse, Lever, Ashby and Workable..."):
            s = collect.run()
        st.success(f"{s['kept']} matching jobs, {s['new']} new, {s['closed']} closed")
        if s["errors"]:
            st.warning("Failed boards: " + ", ".join(s["errors"]))
        with st.spinner("Extracting skills, level, salary..."):
            extract.run()
        st.cache_data.clear()
        st.rerun()
    if df.empty:
        st.stop()
    regions = st.multiselect("Region", list(REGION), default=list(REGION), format_func=REGION.get)
    fams = st.multiselect("Role family", list(FAMILY), default=list(FAMILY), format_func=FAMILY.get)
    companies = st.multiselect("Company", sorted(df["company"].unique()))
    q = st.text_input("Title contains")

if df.empty:
    st.info("No jobs yet. Click **Collect live jobs now** in the sidebar, or run `python -m jobagent collect`.")
    st.stop()

f = df[df["region"].isin(regions) & df["role_family"].isin(fams)]
if companies:
    f = f[f["company"].isin(companies)]
if q:
    f = f[f["title"].str.contains(q, case=False, na=False)]

tab_over, tab_jobs, tab_match, tab_comp = st.tabs(["Trends", "Jobs", "My matches", "Companies"])

with tab_over:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Open jobs", len(f))
    c2.metric("In the UAE", int((f["region"] == "uae").sum()))
    c3.metric("Companies hiring", f["company"].nunique())
    c4.metric("With salary listed", int(f["salary_min"].notna().sum()))
    lines = trends.trend_lines(f)
    if lines:
        st.subheader("What changed this month")
        for l in lines:
            st.write("• " + l)
    else:
        st.caption("Month-over-month skill trends appear once there are at least 5 postings in each of two months.")

    left, right = st.columns(2)
    share = trends.skill_share(f, top=20)
    if not share.empty:
        left.subheader("Most requested skills")
        left.altair_chart(alt.Chart(share).mark_bar().encode(
            x=alt.X("share:Q", title="% of postings"), y=alt.Y("skill:N", sort="-x", title=None),
            tooltip=["skill", "share", "postings"]).properties(height=520), width="stretch")
    comp = f["company"].value_counts().head(20).rename_axis("company").reset_index(name="jobs")
    right.subheader("Companies hiring")
    right.altair_chart(alt.Chart(comp).mark_bar().encode(
        x=alt.X("jobs:Q"), y=alt.Y("company:N", sort="-x", title=None), tooltip=["company", "jobs"]
    ).properties(height=520), width="stretch")

    l2, r2 = st.columns(2)
    fam_share = trends.skill_share(f, by="role_family", top=10)
    if not fam_share.empty:
        fam_share["family"] = fam_share["role_family"].map(FAMILY)
        l2.subheader("Top skills by role family")
        l2.altair_chart(alt.Chart(fam_share).mark_bar().encode(
            x=alt.X("share:Q", title="% of postings"), y=alt.Y("skill:N", sort="-x", title=None),
            row=alt.Row("family:N", title=None), tooltip=["skill", "share", "n"]).resolve_scale(y="independent"),
            width="stretch")
    monthly = f.dropna(subset=["month"]).groupby(["month", "role_family"]).size().reset_index(name="jobs")
    if not monthly.empty:
        monthly["family"] = monthly["role_family"].map(FAMILY)
        r2.subheader("Postings by month opened")
        r2.altair_chart(alt.Chart(monthly).mark_line(point=True).encode(
            x="month:O", y="jobs:Q", color=alt.Color("family:N", title=None)), width="stretch")
        r2.caption("Based on currently open postings. History builds up as the daily job keeps running.")
    sal = f.dropna(subset=["salary_min"])
    if not sal.empty:
        st.subheader("Published salary ranges")
        sal = sal.assign(range=sal.apply(lambda r: f"{r['salary_currency'] or ''} {r['salary_min']:,.0f} - {(r['salary_max'] or r['salary_min']):,.0f} / {r['salary_period'] or '?'}", axis=1))
        st.dataframe(sal[["company", "title", "location", "range"]], hide_index=True, width="stretch")

with tab_jobs:
    view = f.assign(
        family=f["role_family"].map(FAMILY), region_=f["region"].map(REGION),
        skills_=f["skills"].apply(lambda s: ", ".join(s[:8])),
        visa=f["visa_sponsorship"], posted_=f["posted"].dt.strftime("%Y-%m-%d"),
    ).sort_values("posted", ascending=False)
    st.dataframe(view[["posted_", "company", "title", "location", "region_", "seniority", "family", "skills_", "visa", "url"]],
                 column_config={"url": st.column_config.LinkColumn("Apply", display_text="open"),
                                "posted_": "Posted", "region_": "Region", "skills_": "Skills", "family": "Family"},
                 hide_index=True, width="stretch", height=650)
    st.caption(f"{len(view)} jobs. Duplicates posted on more than one board are merged.")

with tab_match:
    with db.connect() as con:
        cv = matching.latest_cv(con)
    up = st.file_uploader("Upload your CV (PDF, DOCX or TXT)", type=["pdf", "docx", "txt", "md"])
    if up is not None and st.button("Save CV and score all jobs"):
        text = read_cv(up.getvalue(), up.name)
        if len(text) < 200:
            st.error("Could not read enough text from that file. Try DOCX or TXT.")
        else:
            with st.spinner("Reading your CV and scoring jobs (Claude analyses the top 15)..."):
                cid = matching.save_cv(up.name, text)
                matching.run(cv_id=cid)
            st.rerun()
    if not cv:
        st.info("Upload your CV to see fit scores and skill gaps.")
    else:
        prof = json.loads(cv["profile"])
        st.caption(f"Using CV: {cv['name']} · {len(prof['skills'])} skills found: {', '.join(prof['skills'][:20])}")
        if st.button("Re-score against today's jobs"):
            with st.spinner("Scoring..."):
                matching.run(cv_id=cv["id"])
            st.rerun()
        with db.connect() as con:
            m = pd.DataFrame(db.rows(con, """SELECT m.*, j.company, j.title, j.location, j.url, j.region, j.role_family, j.description
                                             FROM matches m JOIN jobs j ON j.id=m.job_id
                                             WHERE m.cv_id=? AND j.is_active=1""", (cv["id"],)))
        if m.empty:
            st.info("No scores yet. Click Re-score.")
        else:
            m = m[m["job_id"].isin(f["id"])]
            m["score"] = m["ai_score"].fillna(m["quick_score"])
            m = m.sort_values(["ai_score", "quick_score"], ascending=False, na_position="last")
            gaps = {}
            for a in m["analysis"].dropna():
                for g in json.loads(a).get("missing_skills", []):
                    gaps[g["skill"]] = gaps.get(g["skill"], 0) + 1
            if gaps:
                st.subheader("Your most common skill gaps across matching jobs")
                gdf = pd.DataFrame(sorted(gaps.items(), key=lambda kv: -kv[1])[:15], columns=["skill", "jobs"])
                st.altair_chart(alt.Chart(gdf).mark_bar().encode(x="jobs:Q", y=alt.Y("skill:N", sort="-x", title=None)),
                                width="stretch")
            st.subheader("Best matches")
            for _, r in m.head(40).iterrows():
                a = json.loads(r["analysis"]) if r["analysis"] else {}
                tag = "Claude" if pd.notna(r["ai_score"]) else "quick"
                with st.expander(f"{r['score']:.0f} ({tag}) · {r['company']} · {r['title']} · {r['location']}"):
                    st.markdown(f"[Open posting]({r['url']})")
                    if a.get("why"):
                        st.write(a["why"])
                    c1, c2 = st.columns(2)
                    c1.markdown("**You have:** " + (", ".join(a.get("matched_skills", [])) or "–"))
                    miss = a.get("missing_skills", [])
                    c2.markdown("**Missing:**")
                    for g in miss:
                        line = f"- {g['skill']}"
                        if g.get("importance"):
                            line += f" ({g['importance'].replace('_', ' ')})"
                        if g.get("how_to_close"):
                            line += f": {g['how_to_close']}"
                        c2.markdown(line)
                    for d in a.get("dealbreakers", []):
                        st.warning(d)
                    for t in a.get("cv_tips", []):
                        st.caption("CV tip: " + t)
                    if config.has_claude():
                        key = f"cl_{r['job_id']}"
                        if r.get("cover_letter"):
                            st.text_area("Cover letter", r["cover_letter"], height=260, key=key)
                        elif st.button("Draft cover letter", key=key + "_b"):
                            with st.spinner("Writing..."):
                                txt = matching.cover_letter(cv, {"id": r["job_id"], "title": r["title"],
                                                                 "company": r["company"], "description": r["description"]})
                            st.text_area("Cover letter", txt, height=260, key=key)

with tab_comp:
    tbl = f.groupby("company").agg(jobs=("id", "count"), uae=("region", lambda s: int((s == "uae").sum())),
                                   remote=("region", lambda s: int((s == "remote").sum()))).sort_values("jobs", ascending=False)
    st.dataframe(tbl, width="stretch")
    st.caption(f"Tracking {len(config.companies())} company boards. Add more in config/companies.yaml.")
