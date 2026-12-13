"""PhD supervisor finder with user accounts (works on your PC or on Streamlit Community Cloud)."""
import json
import os

import pandas as pd
import streamlit as st

from config import REGIONS, ABROAD_COUNTRIES, EXAMS_INDIA, EXAMS_ABROAD, DEFAULT_KEYWORDS
from llm import PRESETS, ollama_available
from profile_builder import build_profile
from discover import country_codes, search_works, build_professor_table
from match import rank
from draft_email import draft
from email_lookup import find_professor_emails
from resume_reader import extract_text, summarize_documents
import auth
import store
import email_sender as es

st.set_page_config(page_title="PhD Supervisor Finder", layout="wide")

QUICK = {"None": 0, "Top 5": 5, "Top 10": 10, "Top 20": 20, "Top 50": 50, "Top 100": 100, "All": 10**6}
CACHE_FILE = os.path.join("data", "email_cache.json")
ss = st.session_state

FREE_AI_PER_DAY = 5  # AI actions per account per day on your shared key
QUOTA_MSG = ("You've used today's free AI actions. Add your own free Groq key in the sidebar "
             "to keep going, or come back tomorrow.")


def _top_shared(author, univ):
    """Best email added by users for this professor, or ''."""
    found = store.shared_emails(author, univ)
    return found[0]["email"] if found else ""


def _shared_groq_key():
    try:
        return st.secrets["GROQ_API_KEY"]
    except Exception:
        return ""


def ai_allowed() -> bool:
    return ss["settings"].get("mode") != "blocked"


def note_ai_use():
    if ss["settings"].get("mode") == "shared":
        store.log_ai_use(ss["user"])


def pkey(author, univ):
    return f"{author}|{univ}".strip().lower()


def load_cache():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_cache():
    try:
        os.makedirs("data", exist_ok=True)
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(ss["emails"], f, ensure_ascii=False, indent=1)
    except OSError:
        pass


ss.setdefault("settings", {})
ss.setdefault("emails", load_cache())  # professor -> {"email", "source"}; shared, public data
ss.setdefault("picked", set())
ss.setdefault("editor_v", 0)
ss.setdefault("docs", {})              # uploaded resume/SOP: this browser session only


def _start_session(u):
    ss["user"] = u["email"].strip().lower()
    ss["user_name"] = u.get("name", "")
    ss["bg"] = u.get("background", "")
    st.rerun()


def login_gate():
    """Shows login / one-time signup. Stops the page until the person is logged in."""
    if ss.get("user"):
        return
    st.title("PhD supervisor finder")
    st.caption("Create your profile once. Your sent-email history is saved to your own account.")
    tab_in, tab_up = st.tabs(["Log in", "Create profile (one time)"])
    with tab_in:
        with st.form("login_form"):
            e = st.text_input("Email (this is your username)")
            p = st.text_input("Password", type="password")
            go = st.form_submit_button("Log in")
        if go:
            u = store.get_user(e)
            if u and auth.check_password(p, u.get("salt", ""), u.get("pw_hash", "")):
                _start_session(u)
            else:
                st.error("Email or password is wrong.")
    with tab_up:
        with st.form("signup_form"):
            n = st.text_input("Your name")
            e2 = st.text_input("Email (this is your username)")
            p2 = st.text_input("Password (at least 8 characters)", type="password")
            p3 = st.text_input("Repeat password", type="password")
            make = st.form_submit_button("Create profile")
        if make:
            problems = []
            if not n.strip():
                problems.append("your name")
            if not auth.valid_email(e2):
                problems.append("a valid email")
            if len(p2) < 8:
                problems.append("a password of at least 8 characters")
            if p2 != p3:
                problems.append("matching passwords")
            if problems:
                st.error("Please fix: " + ", ".join(problems) + ".")
            elif store.get_user(e2):
                st.error("An account with this email already exists. Log in instead.")
            else:
                salt, digest = auth.hash_password(p2)
                store.create_user(e2, n, salt, digest)
                _start_session(store.get_user(e2))
    st.stop()


def _quick_select():
    ranked = ss.get("ranked")
    if ranked is None:
        return
    shown = ranked.head(ss["top_n"])
    n = QUICK[ss["quick"]]
    ss["picked"] = {pkey(r["author"], r["university"]) for _, r in shown.head(n).iterrows()}
    ss["editor_v"] += 1


def _fill_background():
    texts = {}
    try:
        if "resume" in ss["docs"]:
            name, data = ss["docs"]["resume"]
            texts["RESUME"] = extract_text(name, data)
        if "sop" in ss["docs"]:
            name, data = ss["docs"]["sop"]
            texts["STATEMENT OF PURPOSE"] = extract_text(name, data)
        if not texts:
            ss["doc_msg"] = ("error", "Upload a resume or statement of purpose first.")
            return
        if not ai_allowed():
            ss["doc_msg"] = ("error", QUOTA_MSG)
            return
        ss["bg"] = summarize_documents(texts, ss["settings"])
        note_ai_use()
        if ss.get("user"):
            store.save_background(ss["user"], ss["bg"])  # keeps the summary on the profile
        ss["doc_msg"] = ("ok", "Background filled from your documents and saved to your profile.")
    except Exception as e:
        ss["doc_msg"] = ("error", f"Could not read your documents: {e}")


# ---------------- Login ----------------
login_gate()
user = ss["user"]

# ---------------- Sidebar ----------------
local_ok = ollama_available()
with st.sidebar:
    st.header("Your account")
    st.write(f"Logged in as **{ss.get('user_name') or user}**")
    st.caption(user)
    if st.button("Log out"):
        for k in ("user", "user_name", "bg", "profile", "ranked", "docs"):
            ss.pop(k, None)
        st.rerun()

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
        own_key = st.text_input("Your own free API key (optional, no daily limit)", type="password",
                                help="Used only in this session. Never stored by this app.")
        shared_key = _shared_groq_key() if provider == "Groq" else ""
        left = max(0, FREE_AI_PER_DAY - store.ai_used_today(user))
        if own_key.strip():
            settings["api_key"], settings["mode"] = own_key.strip(), "own"
        elif shared_key and left > 0:
            settings["api_key"], settings["mode"] = shared_key, "shared"
        else:
            settings["api_key"], settings["mode"] = "", "blocked"
        if settings["mode"] == "shared":
            st.caption(f"Free AI actions left today: {left} of {FREE_AI_PER_DAY}")
        elif settings["mode"] == "own":
            st.caption("Using your own key. No daily limit here.")
        st.caption("Get a free key from your provider's website (Groq, Google AI Studio or OpenRouter).")
    else:
        settings["mode"] = "local"
    ss["settings"] = settings
    rank_mode = "local" if settings["engine"] == "local" else "tfidf"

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
    top_n = st.slider("Show top N professors", 10, 200, 50, key="top_n")

# ---------------- 1. Background ----------------
st.header("1. Your background")
st.caption("Upload your resume and/or statement of purpose and the background is filled in for you. "
           "Both uploads are optional. Files are used only in this session and are not stored.")
u1, u2 = st.columns(2)
resume_up = u1.file_uploader("Resume / CV (PDF or DOCX)", type=["pdf", "docx"], key="up_resume")
sop_up = u2.file_uploader("Statement of purpose (PDF or DOCX)", type=["pdf", "docx"], key="up_sop")
for slot, up in (("resume", resume_up), ("sop", sop_up)):
    if up is not None:
        ss["docs"][slot] = (up.name, up.getvalue())
    else:
        ss["docs"].pop(slot, None)

st.button("Fill background from my documents", on_click=_fill_background, disabled=not ss["docs"])
if ss.get("doc_msg"):
    kind, msg_text = ss["doc_msg"]
    (st.success if kind == "ok" else st.error)(msg_text)

background = st.text_area("Your background (filled from your documents, or type it here)", height=160,
                          key="bg",
                          placeholder="e.g. MA Public Administration, UGC-NET qualified, BSc Chemistry, "
                                      "Hindi content writing, interested in cognitive language science...")
if st.button("Build my profile"):
    if not background.strip():
        st.warning("Please add your background first, or upload your documents.")
    elif not ai_allowed():
        st.error(QUOTA_MSG)
    else:
        try:
            with st.spinner("Reading your background..."):
                ss["profile"] = build_profile(background, settings)
            note_ai_use()
        except Exception as e:
            st.error(str(e))

prof = ss.get("profile")
if prof:
    st.success(prof.get("summary", ""))
    kw = st.text_area("Search keywords (edit freely, one per line)",
                      "\n".join(prof.get("core_keywords", []) + prof.get("bridge_keywords", []))
                      or "\n".join(DEFAULT_KEYWORDS), height=150)
    statements = st.text_area("Your research interest statements (one per line, used for ranking)",
                              "\n".join(prof.get("two_profiles", [])), height=100)

    # ---------------- 2. Find and rank ----------------
    st.header("2. Find and rank professors")
    if st.button("Search professors"):
        codes = country_codes(regions, abroad_names)
        keywords = [k.strip() for k in kw.splitlines() if k.strip()][:6]
        stmts = [s.strip() for s in statements.splitlines() if s.strip()]
        if not codes:
            st.warning("Choose at least one region/country.")
        elif not keywords:
            st.warning("Add at least one keyword.")
        elif not stmts:
            st.warning("Add at least one interest statement.")
        else:
            frames = []
            bar = st.progress(0.0, text="Searching OpenAlex...")
            for i, q in enumerate(keywords):
                frames.append(search_works(q, codes, from_year, pages, user))
                bar.progress((i + 1) / len(keywords), text=f"Searched: {q}")
            raw = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
            table = build_professor_table(raw)
            if table.empty:
                st.error("No results. Try more keywords or an earlier start year.")
            else:
                with st.spinner(f"Ranking {len(table)} researchers..."):
                    ss["ranked"] = rank(table.head(400), stmts, rank_mode)
                ss["mode"] = rank_mode
                ss["exams"] = all_exams
                ss["picked"] = set()
                ss["editor_v"] += 1

ranked = ss.get("ranked")
if ranked is not None:
    if ss.get("mode") == "tfidf":
        st.info("Online mode ranks by keyword overlap, so scores are relative (the best match is about 10). "
                "Run the app on your own PC with Ollama for deeper semantic matching.")

    # This account's own sent records only.
    my_sent = store.sender_rows(user)

    shown = ranked.head(top_n).reset_index(drop=True)
    keys = [pkey(r["author"], r["university"]) for _, r in shown.iterrows()]

    st.subheader("Pick professors to email")
    q1, q2 = st.columns([1, 3])
    q1.selectbox("Quick select", list(QUICK), key="quick", on_change=_quick_select)
    q2.caption("Tick rows yourself, or use Quick select. The 'emailed' column shows when you last "
               "wrote to each person.")

    rows = []
    for k, (_, r) in zip(keys, shown.iterrows()):
        em = ss["emails"].get(k, {}).get("email", "") or _top_shared(r["author"], r["university"])
        days = store.days_since(my_sent, r["author"], r["university"], em)
        rows.append({
            "select": k in ss["picked"],
            "emailed": "" if days is None else ("✅ today" if days == 0 else f"✅ {days} days ago"),
            "author": r["author"],
            "university": r["university"],
            "country": r["country"],
            "match_score": r["match_score"],
            "email": em,
            "recent paper": r["best_paper"],
            "n_papers": r["n_papers"],
            "last_year": r["last_year"],
            "orcid": r["orcid"],
        })
    table = pd.DataFrame(rows)
    edited = st.data_editor(
        table, key=f"editor_{ss['editor_v']}", hide_index=True, use_container_width=True,
        disabled=[c for c in table.columns if c != "select"],
        column_config={"select": st.column_config.CheckboxColumn("Pick")},
    )
    ss["picked"] = (ss["picked"] - set(keys)) | {k for k, v in zip(keys, edited["select"]) if v}

    sel = [(k, r) for k, (_, r) in zip(keys, shown.iterrows()) if k in ss["picked"]]
    st.write(f"Selected: {len(sel)}")
    if st.button(f"Find emails for the {len(sel)} selected professors", disabled=not sel):
        bar = st.progress(0.0, text="Searching public pages...")
        failed = False
        for i, (k, r) in enumerate(sel):
            if k not in ss["emails"]:
                try:
                    found = find_professor_emails(r["author"], r["university"])
                except RuntimeError as e:
                    st.error(str(e))
                    failed = True
                    break
                ss["emails"][k] = found[0] if found else {"email": "", "source": ""}
            bar.progress((i + 1) / len(sel), text=f"{i + 1}/{len(sel)}: {r['author']}")
        save_cache()
        if not failed:
            st.rerun()
    st.caption("Emails come from public pages and are not always found. Check each one on the "
               "official faculty page.")

    st.write("Exams you listed:", ", ".join(ss.get("exams", [])) or "none")
    st.download_button("Download shortlist (CSV)",
                       ranked.head(top_n).drop(columns=["abstracts"]).to_csv(index=False), "shortlist.csv")

    # ---------------- 3. Write and send ----------------
    st.header("3. Write and send")
    if ss.get("flash"):
        st.success(ss.pop("flash"))

    if not sel:
        st.info("Tick at least one professor in the list above.")
    else:
        info = []
        for k, r in sel:
            em = ss["emails"].get(k, {}).get("email", "")
            info.append((k, r, store.days_since(my_sent, r["author"], r["university"], em)))
        fresh = [x for x in info if x[2] is None]
        ordered = fresh + [x for x in info if x[2] is not None]
        st.write(f"Selected: {len(info)} · not yet emailed: {len(fresh)} · "
                 f"already emailed: {len(info) - len(fresh)}")

        labels = [f"{'✅ ' if d is not None else ''}{r['author']} ({r['university']})" for _, r, d in ordered]
        choice = st.selectbox("Professor", labels, key="pick_prof")
        k, row, days = ordered[labels.index(choice)]

        current = ss["emails"].get(k, {})
        default_email = current.get("email", "")
        shared = store.shared_emails(row["author"], row["university"])
        st.markdown("**Emails added by users**")
        st.caption("Shared with other users of this app. Check each one on the official page before sending.")
        if shared:
            labels = [f"{s['email']}  ·  {'✅ verified' if s['verified'] else 'not yet verified'} "
                      f"({s['confirms']} confirmed)" for s in shared]
            pick = st.radio("Choose one, or type your own below", labels, key=f"shared_{k}")
            chosen = shared[labels.index(pick)]
            default_email = chosen["email"]
            st.caption(f"Source: {chosen['source'] or 'not given'}")
            c1, c2 = st.columns(2)
            if c1.button("I checked this email, it's correct", key=f"conf_{k}"):
                store.cast_vote(row["author"], row["university"], chosen["email"], user, "confirm")
                st.rerun()
            if c2.button("This email is wrong", key=f"flag_{k}"):
                store.cast_vote(row["author"], row["university"], chosen["email"], user, "flag")
                st.rerun()
        else:
            st.caption("No one has added an email for this professor yet.")
        with st.expander("Found an email somewhere? Add it for other users"):
            new_em = st.text_input("Email", key=f"new_em_{k}")
            new_src = st.text_input("Link to the page where you found it", key=f"new_src_{k}")
            if st.button("Save to shared list", key=f"save_{k}"):
                if not auth.valid_email(new_em):
                    st.error("Enter a valid email address.")
                elif not new_src.strip().startswith("http"):
                    st.error("Paste the page link, so others can check the email.")
                else:
                    result = store.add_shared_email(row["author"], row["university"], new_em,
                                                    new_src.strip(), user)
                    ss["flash"] = ("Saved. Thank you!" if result == "added"
                                   else "Thanks, this email was already on the list. We counted your confirmation.")
                    st.rerun()
        if current.get("source") and not default_email:
            st.caption(f"Email found on: {current['source']}.")
        to_addr = st.text_input("Professor's email", value=default_email,
                                key=f"to_{k}_{default_email}")

        papers = list(row["papers"]) or ["(no paper title found)"]
        paper = st.selectbox("Paper to mention (real paper from OpenAlex)", papers, key=f"paper_{k}")

        st.markdown("**Documents to attach (optional)**")
        a1, a2 = st.columns(2)
        use_resume = a1.checkbox("Attach my resume", value=True,
                                 disabled="resume" not in ss["docs"], key="att_resume")
        use_sop = a2.checkbox("Attach my statement of purpose", value=False,
                              disabled="sop" not in ss["docs"], key="att_sop")
        attachments, att_labels = [], []
        if use_resume and "resume" in ss["docs"]:
            attachments.append(ss["docs"]["resume"])
            att_labels.append("resume")
        if use_sop and "sop" in ss["docs"]:
            attachments.append(ss["docs"]["sop"])
            att_labels.append("statement of purpose")

        my_name = st.text_input("Your name", value=ss.get("user_name", ""), key="my_name")
        if st.button("Write a first draft with AI", key=f"draft_{k}"):
            if not my_name.strip():
                st.warning("Enter your name first.")
            elif not ai_allowed():
                st.error(QUOTA_MSG)
            else:
                try:
                    with st.spinner("Drafting..."):
                        d = draft(my_name.strip(), ss.get("bg", ""), row["author"], row["university"],
                                  paper, ss["settings"], att_labels)
                    ss[f"subj_{k}"] = d["subject"]
                    ss[f"body_{k}"] = d["body"]
                    note_ai_use()
                except Exception as e:
                    st.error(f"Draft failed: {e}")

        subj = st.text_input("Subject", key=f"subj_{k}")
        body = st.text_area("Email body (edit freely, or write your own)", height=300, key=f"body_{k}")
        if "attach" in body.lower() and not attachments:
            st.warning("The email says something is attached, but no document is selected.")

        st.warning("Read the email carefully. It must state nothing untrue about you or the professor's work.")
        app_pw = st.text_input("Your Gmail App Password", type="password", key="app_pw",
                               help="Not your normal password. Create one at myaccount.google.com/apppasswords "
                                    "(needs 2-Step Verification). It is kept only in this browser session.")
        used = store.sent_today(my_sent)
        st.caption(f"Sent today from your account: {used} of {es.DAILY_LIMIT}")

        again = True
        if days is not None:
            st.warning(f"You already emailed {row['author']} {days} day(s) ago.")
            again = st.checkbox("I still want to send this one again", key=f"again_{k}")
        confirm = st.checkbox(f"I have read this email and want to send it to {to_addr or '...'}", key=f"ok_{k}")

        ready = all([auth.valid_email(user), app_pw, auth.valid_email(to_addr), subj.strip(),
                     body.strip(), confirm, again, used < es.DAILY_LIMIT])
        sent_ok = False
        if st.button("Send email", type="primary", disabled=not ready, key=f"send_{k}"):
            try:
                with st.spinner("Sending..."):
                    es.send_via_gmail(user, app_pw, to_addr, subj, body, attachments)
                    store.log_send(user, to_addr, subj, row["author"], row["university"])
                sent_ok = True
            except Exception as e:
                st.error(f"Could not send: {e}")
        if sent_ok:
            ss["flash"] = f"Sent to {to_addr}. It is saved to your account, so this professor is marked as emailed."
            st.rerun()
