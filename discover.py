"""Find researchers via the free OpenAlex API."""
import time
import requests
import pandas as pd
from config import ABROAD_COUNTRIES

BASE = "https://api.openalex.org/works"


def _abstract(inv):
    """OpenAlex stores abstracts as an inverted index; rebuild the text."""
    if not inv:
        return ""
    pos = {}
    for word, idxs in inv.items():
        for i in idxs:
            pos[i] = word
    return " ".join(pos[i] for i in sorted(pos))


def country_codes(regions, abroad_names):
    codes = []
    if "India" in regions:
        codes.append("IN")
    if "Abroad" in regions:
        codes += [ABROAD_COUNTRIES[n] for n in abroad_names if n in ABROAD_COUNTRIES]
    return codes


def search_works(query, codes, from_year=2023, pages=2, email=""):
    rows = []
    for code in codes:
        for page in range(1, pages + 1):
            params = {
                "search": query,
                "filter": f"institutions.country_code:{code},from_publication_date:{from_year}-01-01",
                "per-page": 50,
                "page": page,
                "mailto": email,
            }
            try:
                data = requests.get(BASE, params=params, timeout=30).json()
            except Exception:
                break
            for w in data.get("results", []):
                abstract = _abstract(w.get("abstract_inverted_index"))
                for a in w.get("authorships", []):
                    inst = (a.get("institutions") or [{}])[0]
                    if inst.get("country_code") != code:
                        continue
                    # Last or second-to-last authors are more often senior researchers.
                    rows.append({
                        "author": a["author"].get("display_name"),
                        "orcid": a["author"].get("orcid"),
                        "position": a.get("author_position"),
                        "university": inst.get("display_name"),
                        "country": code,
                        "paper": w.get("title"),
                        "year": w.get("publication_year"),
                        "abstract": abstract,
                        "paper_url": w.get("doi") or w.get("id"),
                    })
            time.sleep(0.3)  # be polite to the free API
    return pd.DataFrame(rows)


def build_professor_table(df: pd.DataFrame) -> pd.DataFrame:
    """Group papers per author. Keeps senior-author papers first."""
    if df.empty:
        return df
    df = df.dropna(subset=["author", "university"])
    senior = df[df["position"].isin(["last", "middle"])]
    use = senior if len(senior) >= 20 else df
    grouped = use.groupby(["author", "university", "country"], as_index=False).agg(
        orcid=("orcid", "first"),
        n_papers=("paper", "nunique"),
        papers=("paper", lambda s: list(dict.fromkeys(s))[:5]),
        abstracts=("abstract", lambda s: " ".join(list(s)[:3])),
        paper_urls=("paper_url", lambda s: list(dict.fromkeys(s))[:5]),
        last_year=("year", "max"),
    )
    return grouped
