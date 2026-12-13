"""Storage for user accounts and per-user sent-email records.

- If Google Sheets secrets are set (gcp_service_account + SHEET_ID), data goes to your Google Sheet.
  This is permanent.
- Otherwise it goes to local CSV files in ./data. On Streamlit Community Cloud these are lost
  when the app restarts, so use the Sheets option for real use.
"""
import csv
import datetime
import os
import re

import streamlit as st

USERS = "users"
SENT = "sent_log"
USER_COLS = ["email", "name", "salt", "pw_hash", "background", "created"]
SENT_COLS = ["sender", "date", "to", "subject", "professor", "university"]
AI = "ai_usage"
AI_COLS = ["user", "date"]
PROF = "prof_emails"
PROF_COLS = ["key", "author", "university", "email", "source", "added_by", "added_on"]
VOTE = "prof_votes"
VOTE_COLS = ["key", "email", "user", "vote", "date"]
DATA_DIR = "data"


def _sheets_on() -> bool:
    try:
        return "gcp_service_account" in st.secrets and "SHEET_ID" in st.secrets
    except Exception:
        return False


def _ws(name, cols):
    import gspread
    gc = gspread.service_account_from_dict(dict(st.secrets["gcp_service_account"]))
    sh = gc.open_by_key(st.secrets["SHEET_ID"])
    try:
        return sh.worksheet(name)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(title=name, rows=1000, cols=len(cols))
        ws.append_row(cols)
        return ws


def _path(name):
    return os.path.join(DATA_DIR, name + ".csv")


@st.cache_data(ttl=60, show_spinner=False)
def _read(name, cols):
    if _sheets_on():
        return _ws(name, cols).get_all_records()
    if not os.path.exists(_path(name)):
        return []
    with open(_path(name), newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _append(name, cols, row):
    if _sheets_on():
        _ws(name, cols).append_row([str(row.get(c, "")) for c in cols])
    else:
        os.makedirs(DATA_DIR, exist_ok=True)
        new = not os.path.exists(_path(name))
        with open(_path(name), "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            if new:
                w.writeheader()
            w.writerow({c: row.get(c, "") for c in cols})
    st.cache_data.clear()


def _rewrite(name, cols, rows):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(_path(name), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


# ---------- accounts ----------
def get_user(email):
    e = (email or "").strip().lower()
    if not e:
        return None
    for r in _read(USERS, USER_COLS):
        if str(r.get("email", "")).strip().lower() == e:
            return r
    return None


def create_user(email, name, salt, pw_hash):
    _append(USERS, USER_COLS, {
        "email": email.strip().lower(), "name": name.strip(), "salt": salt,
        "pw_hash": pw_hash, "background": "",
        "created": datetime.date.today().isoformat(),
    })


def save_background(email, text):
    """Keeps the text summary of the person's background on their profile (not their CV file)."""
    e = email.strip().lower()
    if _sheets_on():
        ws = _ws(USERS, USER_COLS)
        cell = ws.find("^" + re.escape(e) + "$", in_column=1)
        ws.update_cell(cell.row, USER_COLS.index("background") + 1, text)
    else:
        rows = _read(USERS, USER_COLS)
        for r in rows:
            if str(r.get("email", "")).strip().lower() == e:
                r["background"] = text
        _rewrite(USERS, USER_COLS, rows)
    st.cache_data.clear()


# ---------- shared professor emails (added and checked by users) ----------
def _pkey(author, univ):
    return f"{author}|{univ}".strip().lower()


def cast_vote(author, univ, email, user, vote):
    """vote: 'confirm' or 'flag'. Each account counts once per email."""
    k, e, u = _pkey(author, univ), email.strip().lower(), user.strip().lower()
    for v in _read(VOTE, VOTE_COLS):
        if v.get("key") == k and str(v.get("email", "")).lower() == e and str(v.get("user", "")).lower() == u:
            return
    _append(VOTE, VOTE_COLS, {"key": k, "email": e, "user": u, "vote": vote,
                              "date": datetime.date.today().isoformat()})


def add_shared_email(author, univ, email, source, user):
    """Adds an email for this professor. If it already exists, counts as a confirmation."""
    k, e = _pkey(author, univ), email.strip().lower()
    exists = any(r.get("key") == k and str(r.get("email", "")).lower() == e for r in _read(PROF, PROF_COLS))
    if exists:
        cast_vote(author, univ, e, user, "confirm")
        return "confirmed"
    _append(PROF, PROF_COLS, {
        "key": k, "author": author, "university": univ, "email": e, "source": source,
        "added_by": user.strip().lower(), "added_on": datetime.date.today().isoformat(),
    })
    return "added"


def shared_emails(author, univ):
    """Emails for this professor added by users. Each has a confirmation count.
    Hidden when two or more people flag it and more people flag than confirm it."""
    k = _pkey(author, univ)
    found = {}
    for r in _read(PROF, PROF_COLS):
        if r.get("key") == k:
            e = str(r.get("email", "")).strip().lower()
            found.setdefault(e, {"source": r.get("source", ""), "adder": str(r.get("added_by", "")).lower(),
                                 "confirms": set(), "flags": set()})
    for v in _read(VOTE, VOTE_COLS):
        e = str(v.get("email", "")).strip().lower()
        if v.get("key") == k and e in found:
            bucket = found[e]["confirms"] if v.get("vote") == "confirm" else found[e]["flags"]
            bucket.add(str(v.get("user", "")).lower())
    result = []
    for e, d in found.items():
        confirms = d["confirms"] | {d["adder"]}
        flags = d["flags"]
        if len(flags) >= 2 and len(flags) > len(confirms):
            continue
        result.append({"email": e, "source": d["source"], "confirms": len(confirms),
                       "verified": len(confirms) >= 2, "flags": len(flags)})
    return sorted(result, key=lambda x: (-x["verified"], -x["confirms"]))


# ---------- AI usage (per user, per day, on the shared key) ----------
def log_ai_use(user):
    _append(AI, AI_COLS, {"user": user.strip().lower(), "date": datetime.date.today().isoformat()})


def ai_used_today(user) -> int:
    u = (user or "").strip().lower()
    today = datetime.date.today().isoformat()
    return sum(1 for r in _read(AI, AI_COLS)
               if str(r.get("user", "")).strip().lower() == u and str(r.get("date", "")) == today)


# ---------- sent records (per user) ----------
def sender_rows(sender):
    """All sent records for one account. Other users' records are never returned."""
    s = (sender or "").strip().lower()
    return [r for r in _read(SENT, SENT_COLS) if str(r.get("sender", "")).strip().lower() == s]


def log_send(sender, to, subject, professor, university):
    _append(SENT, SENT_COLS, {
        "sender": sender.strip().lower(), "date": datetime.date.today().isoformat(),
        "to": to.strip(), "subject": subject, "professor": professor, "university": university,
    })


def sent_today(rows) -> int:
    today = datetime.date.today().isoformat()
    return sum(1 for r in rows if str(r.get("date")) == today)


def days_since(rows, professor, university, to=""):
    """Days since this account last emailed this professor (name+university, or same address).
    None if never."""
    p = (professor or "").strip().lower()
    u = (university or "").strip().lower()
    t = (to or "").strip().lower()
    latest = None
    for r in rows:
        same_prof = str(r.get("professor", "")).strip().lower() == p and \
                    str(r.get("university", "")).strip().lower() == u
        same_addr = bool(t) and str(r.get("to", "")).strip().lower() == t
        if not (same_prof or same_addr):
            continue
        try:
            d = datetime.date.fromisoformat(str(r.get("date", "")))
        except ValueError:
            continue
        if latest is None or d > latest:
            latest = d
    return None if latest is None else (datetime.date.today() - latest).days
