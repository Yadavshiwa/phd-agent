"""Rank professors against the applicant's interests.
local  -> Ollama embeddings (best quality, your own PC)
tfidf  -> keyword similarity with scikit-learn (free, works anywhere, no API)"""
import numpy as np

BONUS_WORDS = ("hindi", "indian language")


def _docs(table):
    return (table["papers"].apply(lambda p: " ; ".join(p)) + " . " + table["abstracts"]).tolist()


def _local_scores(docs, profile_texts):
    import ollama
    from config import LOCAL_EMBED_MODEL

    def emb(texts):
        return np.array([ollama.embed(model=LOCAL_EMBED_MODEL, input=(t or "")[:2000])["embeddings"][0]
                         for t in texts])
    d, p = emb(docs), emb(profile_texts)
    d = d / (np.linalg.norm(d, axis=1, keepdims=True) + 1e-9)
    p = p / (np.linalg.norm(p, axis=1, keepdims=True) + 1e-9)
    return (d @ p.T).max(axis=1)


def _tfidf_scores(docs, profile_texts):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), min_df=1)
    m = vec.fit_transform(docs + profile_texts)
    sim = cosine_similarity(m[: len(docs)], m[len(docs):]).max(axis=1)
    return sim / (sim.max() + 1e-9)  # relative 0-1


def rank(table, profile_texts, mode="tfidf"):
    if table.empty:
        return table
    docs = _docs(table)
    sim = _local_scores(docs, profile_texts) if mode == "local" else _tfidf_scores(docs, profile_texts)
    bonus = np.array([0.03 if any(w in d.lower() for w in BONUS_WORDS) else 0.0 for d in docs])
    out = table.copy()
    out["match_score"] = (np.clip(sim + bonus, 0, 1) * 10).round(2)
    out["best_paper"] = out["papers"].apply(lambda p: p[0] if p else "")
    return out.sort_values("match_score", ascending=False).reset_index(drop=True)
