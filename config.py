"""Shared settings for the PhD agent."""
LOCAL_CHAT_MODEL = "qwen3:8b"
LOCAL_EMBED_MODEL = "nomic-embed-text"


REGIONS = ["India", "Abroad"]

ABROAD_COUNTRIES = {
    "United States": "US", "Canada": "CA", "United Kingdom": "GB",
    "Germany": "DE", "Netherlands": "NL", "Switzerland": "CH",
    "Australia": "AU", "Singapore": "SG", "Hong Kong": "HK",
    "Sweden": "SE", "Denmark": "DK", "Finland": "FI", "Norway": "NO",
    "France": "FR", "Japan": "JP", "South Korea": "KR",
}

EXAMS_INDIA = [
    "UGC-NET (JRF)", "UGC-NET (Assistant Professor only)", "CSIR-UGC NET",
    "GATE", "JEST", "ICMR-JRF", "DBT-JRF", "State SET/SLET",
    "University/institute entrance test", "Interview-only admission",
]
EXAMS_ABROAD = [
    "GRE General", "GRE Subject", "TOEFL", "IELTS", "PTE",
    "Duolingo English Test", "GMAT", "No test required",
]

# Seed keywords for the profile (editable in the app).
DEFAULT_KEYWORDS = [
    "psycholinguistics", "language and cognition", "cognitive linguistics",
    "multilingualism", "bilingualism", "Hindi", "language acquisition",
    "reading comprehension", "language policy", "multilingual governance",
    "public communication", "plain language", "behavioural public administration",
]
