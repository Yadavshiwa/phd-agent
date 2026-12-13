"""Read a resume or statement of purpose (PDF or DOCX) and turn it into the applicant background."""
import io

from llm import chat_json

PROMPT = """From the applicant documents below, write the applicant's background for a PhD application.
Return ONLY JSON with one key, "background": a plain-text paragraph of 100-150 words covering degrees
(with institution and year where given), work and research experience, publications (titles only if
given), languages, skills and research interests.
Use ONLY facts found in the documents. Do not invent anything.

DOCUMENTS:
{text}
"""


def extract_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        pages = PdfReader(io.BytesIO(data)).pages
        text = "\n".join((p.extract_text() or "") for p in pages)
    elif name.endswith(".docx"):
        import docx
        d = docx.Document(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs]
        for table in d.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        text = "\n".join(parts)
    else:
        raise ValueError("Only PDF or DOCX files can be read.")
    text = text.strip()
    if len(text) < 50:
        raise ValueError(f"Could not read text from {filename}. If it is a scanned PDF, "
                         "upload a text-based PDF or a DOCX file.")
    return text


def summarize_documents(texts: dict, settings: dict) -> str:
    """texts: {"RESUME": "...", "STATEMENT OF PURPOSE": "..."}"""
    joined = "\n\n".join(f"{label}:\n{t[:8000]}" for label, t in texts.items())
    out = chat_json(PROMPT.format(text=joined), settings)
    return str(out.get("background", "")).strip()
