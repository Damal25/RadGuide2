"""Safety layer: PHI redaction (input), emergency detection, diagnosis-claim check (output)."""
import re

PHI = [
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")),
    ("phone", re.compile(r"(?<!\d)(?:\+?1[ -.]?)?\(?\d{3}\)?[ -.]\d{3}[ -.]\d{4}\b")),
    ("MRN", re.compile(r"\b(?:MRN|medical record(?: number)?|patient id)\s*[:#]?\s*\w+", re.I)),
    ("date of birth", re.compile(r"\b(?:DOB|date of birth|born)\s*[:]?\s*\d{1,2}[/-]\d{1,2}[/-]\d{2,4}", re.I)),
    ("name", re.compile(r"\b(?i:patient name|name)\s*:\s*[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+")),
]
EMERGENCY = re.compile(
    r"(face droop\w*|slurred speech|sudden (?:weakness|numbness|confusion|vision loss)|worst headache|"
    r"crushing chest|severe chest pain|chest pain.{0,40}(?:shortness of breath|arm|jaw|sweat)|"
    r"can'?t breathe|trouble breathing|coughing up blood|fainted|passed out)", re.I)
DIAGNOSTIC = re.compile(
    r"\b(you (?:definitely |certainly )?(?:have|are suffering from)|this (?:confirms|proves|is definitely)|"
    r"you(?:'ve| have) been diagnosed with|you need to (?:take|start|stop)|take \d+\s?(?:mg|ml))\b", re.I)


def redact_phi(text: str):
    found = []
    for label, rx in PHI:
        if rx.search(text):
            found.append(label)
            text = rx.sub(f"[REDACTED {label.upper()}]", text)
    return text, found


def is_emergency(text: str) -> bool:
    return bool(EMERGENCY.search(text or ""))


def output_violations(report_text: str):
    return [m.group(0) for m in DIAGNOSTIC.finditer(report_text)]
