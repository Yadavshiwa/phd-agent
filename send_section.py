"""
send_section.py - drop-in replacement for the body of "3. Write and send".

In app.py:
    from send_section import render_send_section
    ...
    st.header("3. Write and send")
    render_send_section(
        professor_name=selected_prof_name,
        institution=selected_prof_institution,
        paper_title=selected_paper_title,
        user_email=email_from_sidebar,       # the "Your email" box in the sidebar
        draft_fn=my_draft,                   # see below
    )

draft_fn(your_name: str, attached: list[str]) -> (subject: str, body: str)
  `attached` holds labels like ["resume", "cover letter", "statement of purpose"]
  so the draft only claims attachments that really exist.
"""
import hashlib

import streamlit as st

from email_lookup import find_professor_emails
from email_sender import MailError, guess_smtp, is_valid_address, send_email

MAX_UPLOAD_MB = 5
DOC_SLOTS = [
    ("Resume / CV", "resume", "resume"),
    ("Cover letter", "cover", "cover letter"),
    ("Statement of purpose (SOP)", "sop", "statement of purpose"),
]


def render_send_section(*, professor_name, institution, paper_title, user_email,
                        draft_fn, institution_domain=None):
    pid = hashlib.md5(f"{professor_name}|{institution}".encode()).hexdigest()[:8]
    k = lambda s: f"{pid}_{s}"          # per-professor widget keys

    st.caption(f"Writing to **{professor_name}** ({institution}) about: *{paper_title}*")

    # ---- 1. sender (asked once, reused for every professor) -------------------
    st.markdown("**Your sending details**")
    c1, c2 = st.columns(2)
    your_name = c1.text_input("Your name", key="sender_name")
    c2.text_input("Your email (from the sidebar)", value=user_email or "", disabled=True)
    app_password = st.text_input(
        "Email App Password", type="password", key="sender_app_password",
        help="Not your normal password. Gmail: Google Account > Security > 2-Step "
             "Verification > App passwords. It stays in this browser session only.")
    host, port = (guess_smtp(user_email) if user_email else (None, None))
    with st.expander("Not Gmail? Change mail server"):
        host = st.text_input("SMTP host", value=host or "", key="smtp_host") or host
        port = int(st.number_input("SMTP port", value=port or 465, step=1, key="smtp_port"))

    # ---- 2. professor's email: auto-find + manual ---------------------------------
    st.markdown("**Professor's email**")
    if st.button("Find email on public pages", key=k("find")):
        with st.spinner("Searching the professor's public pages..."):
            try:
                results = find_professor_emails(professor_name, institution, institution_domain)
            except RuntimeError as e:
                results = []
                st.error(str(e))
            st.session_state[k("cands")] = results
            st.session_state[k("searched")] = True
            if results:
                st.session_state[k("to")] = results[0]["email"]

    cands = st.session_state.get(k("cands"), [])
    if cands:
        def _pick():
            st.session_state[k("to")] = st.session_state[k("pick")]
        st.radio("Addresses found", [c["email"] for c in cands], key=k("pick"), on_change=_pick)
        st.caption("Sources: " + " | ".join(f"[{i + 1}]({c['source']})" for i, c in enumerate(cands)))
    elif st.session_state.get(k("searched")):
        st.info("No publicly listed address found. Open the department's faculty page and "
                "paste the address below.")
    to_email = st.text_input("Professor's email (verify it on the official page)", key=k("to"))

    # ---- 3. optional documents -------------------------------------------------------
    st.markdown("**Attachments (optional)**")
    attachments, attached_labels = [], []
    cols = st.columns(3)
    for col, (label, key, short) in zip(cols, DOC_SLOTS):
        up = col.file_uploader(label, type=["pdf", "docx", "doc"], key=f"doc_{key}")
        if up is None:
            continue
        if up.size > MAX_UPLOAD_MB * 1024 * 1024:
            col.error(f"Over {MAX_UPLOAD_MB} MB. Please compress it.")
            continue
        attachments.append((up.name, up.getvalue()))
        attached_labels.append(short)

    # ---- 4. draft ---------------------------------------------------------------------
    if st.button("Write a first draft with AI", key=k("draft")):
        if not your_name.strip():
            st.warning("Enter your name first.")
        else:
            with st.spinner("Drafting..."):
                try:
                    subject_new, body_new = draft_fn(your_name.strip(), attached_labels)
                    st.session_state[k("subject")] = subject_new
                    st.session_state[k("body")] = body_new
                except Exception as e:
                    st.error(f"Draft failed: {e}")

    subject = st.text_input("Subject", key=k("subject"))
    body = st.text_area("Email body (edit freely, or write your own)", key=k("body"), height=320)

    mentions_attach = "attach" in body.lower()
    if mentions_attach and not attachments:
        st.warning("Your email says something is attached, but no file is uploaded.")
    elif attachments and not mentions_attach:
        st.info("You've attached files; consider mentioning them in the email.")

    # ---- 5. review + send -------------------------------------------------------------
    st.markdown("**Review and send**")
    bcc_self = st.checkbox("Send me a copy", value=True, key="bcc_self")
    confirm = st.checkbox(
        "I read the email and checked the professor's address on their official page",
        key=k("confirm"))

    problems = []
    if not your_name.strip():
        problems.append("your name")
    if not is_valid_address(user_email or ""):
        problems.append("your email in the sidebar")
    if not app_password:
        problems.append("App Password")
    if not is_valid_address(to_email or ""):
        problems.append("professor's email")
    if not subject.strip() or not body.strip():
        problems.append("subject and body")

    already = st.session_state.get(k("sent"))
    if already:
        st.success(f"Sent to {already}.")
    if problems and not already:
        st.caption("Still needed: " + ", ".join(problems))

    if st.button("Send email", type="primary", key=k("send"),
                 disabled=bool(problems) or not confirm or bool(already)):
        with st.spinner("Sending..."):
            try:
                send_email(your_name.strip(), user_email, app_password, to_email,
                           subject, body, attachments, bcc_self, host or None, port)
            except MailError as e:
                st.error(str(e))
            else:
                st.session_state[k("sent")] = to_email.strip()
                st.rerun()
