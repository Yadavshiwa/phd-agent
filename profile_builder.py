"""Turn the user's background text into search keywords."""
from llm import chat_json

PROMPT = """You help a PhD applicant find supervisors.
Read the background below and return ONLY valid JSON with these keys:
- "summary": two sentences describing the applicant
- "core_keywords": 8-12 research keywords for matching supervisors
- "bridge_keywords": 4-8 adjacent-field keywords where the background is an asset
- "two_profiles": a list of exactly 2 short research-interest statements (each 1-2 sentences)
Do not invent qualifications that are not in the background.

BACKGROUND:
{text}
"""


def build_profile(background: str, settings: dict) -> dict:
    return chat_json(PROMPT.format(text=background), settings)
