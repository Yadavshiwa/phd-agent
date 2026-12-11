"""PhD supervisor finder (works on your PC or on Streamlit Community Cloud)."""
import streamlit as st
import pandas as pd
from config import (REGIONS, ABROAD_COUNTRIES, EXAMS_INDIA, EXAMS_ABROAD, DEFAULT_KEYWORDS)
from llm import PRESETS, ollama_available
from profile_builder import build_profile
from discover import country_codes, search_works, build_professor_table
from match import rank
from draft_email import draft
import email_sender as es

st.set_page_config(page_title="PhD Supervisor Finder", layout="wide")
st.title("PhD supervisor finder")
st.caption("Free tool. It suggests researchers from the public OpenAlex database. "
           "Always verify openings and eligibility on the official university page.")

local_ok = ollama_available()
st.session_state.setdefault("settings", {})

with st.sidebar:
    st.header("AI engine")
    options = (["Local (Ollama on this PC)"] if local_ok else []) + ["Online (free API key)"]
    engine_choice = st.radio("Use", options)
    settings = {"engine": "local" if engine_choice.startswith("Local") else "online"}
    if settings["engine"] == "online":
        provider = st.selectbox("Provider", list(PRESETS))
        base, default_model = PRESETS[provider]
        settings["base_url"] = base
        settings["model"] = st.text_input("Model name", default_model,
                                          help="Free model names change. Check your provider's current free model.")
        settings["api_key"] = st.text_input("Your free API key", type="password",
                                            help="Used only in this session. Never stored by this app.")
        st.caption("Get a free key from your provider's website (Groq, Google AI Studio or OpenRouter).")
    st.session_state["settings"] = settings
    rank_mode = "local" if settings["engine"] == "local" else "tfidf"
    email = st.text_input("Your email (OpenAlex asks for a contact)", "")

    st.header("Filters")
    regions = st.multiselect("Where do you want to apply?", REGIONS, default=REGIONS)
    abroad_names = []
    if "Abroad" in regions:
        abroad_names = st.multiselect("Countries abroad", list(ABROAD_COUNTRIES),
                                      default=["United States", "Canada", "United Kingdom"])
    st.subheader("Exams / qualifications you have or plan to take")
    exam_options = (EXAMS_INDIA if "India" in regions else []) + (EXAMS_ABROAD if "Abroad" in regions else [])
    my_exams = st.multiselect("Pick all that apply", exam_options)
    other_exams = st.text_input("Other exams (comma separated)", "")
    all_exams = my_exams + [e.strip() for e in other_exams.split(",") if e.strip()]
    from_year = st.slider("Papers published since", 2019, 2026, 2023)
    pages = st.slider("Search depth (pages per country)", 1, 5, 1)
    top_n = st.slider("Show top N professors", 10, 200, 50)

st.header("1. Your background")
background = st.text_area("Paste your background (degrees, experience, research interests)", height=180, key="bg",
                          placeholder="e.g. MA Public Administration, UGC-NET qualified, BSc Chemistry, "
                                      "Hindi content writing, interested in cognitive language science...")
if st.button("Build my profile"):
    if not background.strip():
        st.warning("Please paste your background first.")
    else:
        try:
            with st.spinner("Reading your background..."):
                st.session_state["profile"] = build_profile(background, settings)
        except Exception as e:
            st.error(str(e))

prof = st.session_state.get("profile")
if prof:
    st.success(prof.get("summary", ""))
    kw = st.text_area("Search keywords (edit freely, one per line)",
                      "\n".join(prof.get("core_keywords", []) + prof.get("bridge_keywords", []))
                      or "\n".join(DEFAULT_KEYWORDS), height=150)
    statements = st.text_area("Your research interest statements (one per line, used for ranking)",
                              "\n".join(prof.get("two_profiles", [])), height=100)

    st.header("2. Find and rank professors")
    if st.button("Search professors"):
        codes = country_codes(regions, abroad_names)
        keywords = [k.strip() for k in kw.splitlines() if k.strip()][:6]
        stmts = [s.strip() for s in statements.splitlines() if s.strip()]
        if not codes:
            st.warning("Choose at least one region/country.")
        elif not stmts:
            st.warning("Add at least one interest statement.")
        else:
            frames = []
            bar = st.progress(0.0, text="Searching OpenAlex...")
            for i, q in enumerate(keywords):
                frames.append(search_works(q, codes, from_year, pages, email))
                bar.progress((i + 1) / len(keywords), text=f"Searched: {q}")
            raw = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
            table = build_professor_table(raw)
            if table.empty:
                st.error("No results. Try more keywords or an earlier start year.")
            else:
                with st.spinner(f"Ranking {len(table)} researchers..."):
                    st.session_state["ranked"] = rank(table.head(400), stmts, rank_mode)
                st.session_state["exams"] = all_exams
                st.session_state["mode"] = rank_mode

ranked = st.session_state.get("ranked")
if ranked is not None:
    if st.session_state.get("mode") == "tfidf":
        st.info("Online mode ranks by keyword overlap, so scores are relative (the best match is about 10). "
                "Run the app on your own PC with Ollama for deeper semantic matching.")
    show = ranked.head(top_n).copy()
    show.insert(0, "select", False)
    show["recent paper"] = show["best_paper"]
    cols = ["select", "author", "university", "country", "match_score", "recent paper",
            "n_papers", "last_year", "orcid"]
    st.caption("Tick the professors you want. Check openings, eligibility and email on the official faculty page.")
    edited = st.data_editor(show[cols], hide_index=True, use_container_width=True,
                            disabled=[c for c in cols if c != "select"])
    st.write(f"Selected: {int(edited['select'].sum())}")
    st.write("Exams you listed:", ", ".join(st.session_state.get("exams", [])) or "none")
    st.download_button("Download shortlist (CSV)",
                       ranked.head(top_n).drop(columns=["abstracts"]).to_csv(index=False), "shortlist.csv")


# ---------------- Step 3: write and send ----------------
if ranked is not None:
    st.header("3. Write and send")
    opts = [f"{r.author} ({r.university})" for r in ranked.head(top_n).itertuples()]
    i = st.selectbox("Professor", range(len(opts)), format_func=lambda k: opts[k])
    row = ranked.iloc[i]
    paper = st.selectbox("Paper to mention (real paper from OpenAlex)", row["papers"])
    st.caption("Find the professor's email on their official university page. "
               "Only use addresses that are publicly listed there.")
    to_addr = st.text_input("Professor's email", key="to_addr")
    my_name = st.text_input("Your name", key="my_name")

    def make_draft():
        try:
            d = draft(st.session_state.my_name, st.session_state.get("bg", ""),
                      row["author"], row["university"], paper, st.session_state["settings"])
            st.session_state["subject"], st.session_state["body"] = d["subject"], d["body"]
            st.session_state["draft_err"] = ""
        except Exception as e:
            st.session_state["draft_err"] = str(e)

    st.button("Write a first draft with AI", on_click=make_draft)
    if st.session_state.get("draft_err"):
        st.error(st.session_state["draft_err"])
    st.text_input("Subject", key="subject")
    st.text_area("Email body (edit freely, or write your own from scratch)", height=260, key="body")
    st.warning("Read the email carefully. Check that it states nothing untrue about you or the professor's work.")

    subject, body = st.session_state.get("subject", ""), st.session_state.get("body", "")
    ready = es.valid_email(to_addr) and subject.strip() and body.strip()

    st.subheader("Send")
    if ready:
        st.link_button("Open in my Gmail (safest: you attach the resume and press Send)",
                       es.gmail_compose_link(to_addr, subject, body))
    if local_ok:
        with st.expander("Send directly from this app (runs on your own PC only)"):
            st.caption("Needs Gmail 2-Step Verification and an App Password "
                       "(myaccount.google.com/apppasswords). Your normal Gmail password will not work.")
            sender = st.text_input("Your Gmail address", key="sender")
            app_pw = st.text_input("Gmail App Password", type="password", key="app_pw")
            resume = st.file_uploader("Attach resume (PDF)", type=["pdf"])
            used = es.sent_today()
            st.write(f"Sent today: {used} of {es.DAILY_LIMIT}")
            if ready and es.already_sent(to_addr):
                st.warning("You already emailed this address. Avoid sending twice.")
            ok = st.checkbox(f"I have read this email and want to send it to {to_addr or '...'}")
            can_send = bool(ready and ok and sender and app_pw and used < es.DAILY_LIMIT)
            if st.button("Send now", disabled=not can_send):
                try:
                    att = (resume.name, resume.getvalue()) if resume else None
                    es.send_via_gmail(sender, app_pw, to_addr, subject, body, att)
                    es.log_send(to_addr, subject, row["author"], row["university"])
                    st.success("Sent and logged in data/sent_log.csv")
                except Exception as e:
                    st.error(f"Could not send: {e}")
    else:
        st.caption("Direct sending is turned off in the online version so nobody types a Gmail password "
                   "into a website. Use the Gmail button above, or run the app on your own PC.")
