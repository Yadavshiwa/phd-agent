"""One place for all AI calls: local Ollama or any free OpenAI-compatible online API."""
import json
import re
import requests
from config import LOCAL_CHAT_MODEL

# Base URL + a default model name. Free-tier model names change over time,
# so the model name is editable in the app sidebar.
PRESETS = {
    "Groq": ("https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"),
    "Google Gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.0-flash"),
    "OpenRouter": ("https://openrouter.ai/api/v1", "meta-llama/llama-3.3-70b-instruct:free"),
}


def ollama_available() -> bool:
    try:
        requests.get("http://localhost:11434", timeout=0.6)
        return True
    except Exception:
        return False


def _extract_json(raw: str) -> dict:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw, re.S)
        return json.loads(m.group(0)) if m else {}


def chat_json(prompt: str, settings: dict) -> dict:
    """settings: {engine: 'local'|'online', base_url, api_key, model}"""
    if settings.get("engine") == "local":
        import ollama  # only needed when running on your own PC
        r = ollama.chat(
            model=LOCAL_CHAT_MODEL,
            messages=[{"role": "user", "content": prompt}],
            format="json", think=False,
            options={"num_ctx": 8192, "temperature": 0.2},
        )
        return _extract_json(r["message"]["content"])

    if not settings.get("api_key"):
        raise ValueError("Paste your free API key in the sidebar first.")
    resp = requests.post(
        settings["base_url"].rstrip("/") + "/chat/completions",
        headers={"Authorization": f"Bearer {settings['api_key']}"},
        json={
            "model": settings["model"],
            "messages": [{"role": "user", "content": prompt + "\n\nReturn ONLY the JSON object."}],
            "temperature": 0.2,
        },
        timeout=90,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"AI service error {resp.status_code}: {resp.text[:300]}")
    return _extract_json(resp.json()["choices"][0]["message"]["content"])
