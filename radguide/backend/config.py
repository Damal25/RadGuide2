import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", override=True)
load_dotenv(".env")  # also honour a .env in the folder the server was started from
for _k in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY"):
    if os.getenv(_k) is not None:  # strip stray spaces/quotes pasted into .env
        os.environ[_k] = os.environ[_k].strip().strip('"').strip("'")
DATA = ROOT / "data"
PROMPTS = ROOT / "prompts"
FRONTEND = ROOT / "frontend"
DB_PATH = Path(os.getenv("RADGUIDE_DB", DATA / "radguide.sqlite"))
CHROMA_DIR = Path(os.getenv("RADGUIDE_CHROMA", DATA / "chroma"))
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "auto").lower()  # auto | gemini | anthropic | offline
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
ALLOW_OFFLINE = os.getenv("ALLOW_OFFLINE", "false").lower() == "true"  # demo-only fallback without an LLM key
VERIFY = os.getenv("VERIFY_PASS", "true").lower() == "true"  # second LLM pass: medical-accuracy + question-match review
if os.getenv("GEMINI_API_KEY") and not os.getenv("GOOGLE_API_KEY"):
    os.environ["GOOGLE_API_KEY"] = os.environ["GEMINI_API_KEY"]
EMBED_PROVIDER = os.getenv("EMBED_PROVIDER", "auto").lower()  # auto | gemini | local

NO_CARDIO = "No cardiologist intervention required."
DATA_LIMITATIONS = (
    "The symptom dataset has limited information: it lists diseases and the symptoms that go with them, "
    "but it does not explain what a disease is (for example, it does not explain what lymphoma is). "
    "Because it lacks more data on symptoms and diseases, RadGuide can only show patterns and cannot go further. "
    "Only conditions covered by the curated knowledge base are explained."
)
DISCLAIMER = ("RadGuide is an educational and decision-support tool, not a diagnostic device. "
              "Always review imaging results directly with a qualified clinician.")

DEBUG_TRACE = os.getenv("DEBUG_TRACE", "false").lower() == "true"  # developers only: include pipeline trace in API responses
