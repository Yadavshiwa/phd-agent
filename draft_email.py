"""AI first draft of the email. You always review and edit before anything is sent."""
from llm import chat_json

PROMPT = """Write a short, polite, professional email (120-170 words) from a PhD applicant to a professor.
Rules:
- Use ONLY facts in the applicant background and the paper title below. Do not invent publications,
  grades, awards, or claims about what the paper says beyond what its title shows.
- Mention the paper by its exact title and say in general terms why it connects to the applicant's interests.
- Ask whether the professor is accepting PhD students for the coming cycle, and whether they would be
  open to a short conversation.
- ATTACHED DOCUMENTS: {attachments}. If this is not "none", say in one sentence that these documents are
  attached. If it is "none", do not mention any attachment.
- Plain text. Sign off with the applicant name given (or [Your name] if none).
Return ONLY JSON with keys "subject" and "body".

APPLICANT NAME: {name}
APPLICANT BACKGROUND: {background}
PROFESSOR: {prof}, {univ}
PAPER TITLE: {paper}
"""


def draft(name, background, prof, univ, paper, settings, attachments=()) -> dict:
    att = ", ".join(attachments) if attachments else "none"
    out = chat_json(PROMPT.format(name=name or "[Your name]",
                                  background=background or "(not provided)",
                                  prof=prof, univ=univ, paper=paper, attachments=att), settings)
    return {"subject": out.get("subject", ""), "body": out.get("body", "")}
