"""RadGuide MCP server (Model Context Protocol, stdio transport).

Exposes deterministic, auditable tools so critical logic is never left to the LLM:
  match_symptoms, get_disease_profile, lookup_term, followup_interval,
  recommend_modality, cardiology_followup
Run standalone for inspection:  python -m mcp_server.server
"""
import difflib, json, math, re
from pathlib import Path
from mcp.server.fastmcp import FastMCP

DATA = Path(__file__).resolve().parents[1] / "data"
_prof = json.loads((DATA / "disease_profiles.json").read_text())
GLOBAL, DISEASES = _prof["global"], _prof["diseases"]
GLOSSARY = json.loads((DATA / "glossary.json").read_text())
KB = json.loads((DATA / "knowledge_base.json").read_text())
KB_TEXT = " ".join((d["title"] + " " + d["text"]).lower() for d in KB if d["id"] != "KB-DATA-LIMITS")


def _in_kb(name: str) -> bool:
    return bool(re.search(r"\b" + re.escape(name.lower()) + r"\b", KB_TEXT))

mcp = FastMCP("radguide-tools", log_level="WARNING")
NO_CARDIO = "No cardiologist intervention required."

# ---- cardiology knowledge (names follow the dataset's disease labels) -------------------------
CARDIO = {
    "ischemic": (["coronary atherosclerosis", "ischemic heart disease", "heart attack", "myocardial infarction",
                  "angina", "coronary artery disease"],
                 "Blood-flow (ischemic) heart problem. Cardiology evaluation is typically involved; the doctor may discuss an ECG, heart-injury blood tests, a stress test, coronary CT angiography or catheter angiography."),
    "rhythm": (["atrial fibrillation", "atrial flutter", "arrhythmia", "heart block", "sinus bradycardia",
                "paroxysmal supraventricular tachycardia", "paroxysmal ventricular tachycardia",
                "premature atrial contractions", "premature ventricular contractions", "cardiac arrest"],
               "Heart-rhythm problem. Cardiology (sometimes an electrophysiology specialist) is typically involved; the doctor may discuss an ECG, a wearable rhythm monitor and an echocardiogram."),
    "structural": (["heart failure", "cardiomyopathy", "hypertrophic obstructive cardiomyopathy",
                    "congenital heart defect", "aortic valve disease", "mitral valve disease",
                    "pulmonic valve disease", "tricuspid valve disease", "hypertensive heart disease", "heart contusion"],
                   "Heart muscle or valve problem. Cardiology follow-up is typically involved; the doctor may discuss an echocardiogram, blood tests and ongoing monitoring."),
    "inflammatory": (["myocarditis", "pericarditis", "endocarditis"],
                     "Inflammation or infection of the heart or its lining. Cardiology involvement is typically needed; the doctor may discuss an ECG, echocardiogram, blood tests and sometimes cardiac MRI."),
    "vascular": (["abdominal aortic aneurysm", "thoracic aortic aneurysm", "pulmonary hypertension", "malignant hypertension"],
                 "Large-vessel or pressure-related problem. Cardiology or vascular specialists are typically involved; the doctor may discuss imaging surveillance such as ultrasound, CT or MRI."),
}
GENERIC_CARDIAC = re.compile(r"\b(cardiac|cardio\w*|heart|coronary|myocard\w*|aort\w*|ventricul\w*|atrial)\b")
NEGATED = re.compile(r"\b(no|without|negative for|ruled out|rule out)\W+(\w+\W+){0,3}(cardiac|heart|coronary|myocard\w*|cardio\w*)")


def _norm_symptom(s: str):
    s = s.strip().lower()
    if s in GLOBAL:
        return s
    sub = [c for c in GLOBAL if s and (s in c or c in s)]
    if sub:
        return min(sub, key=len) if len(sub) > 1 and all(s in c for c in sub) else sub[0]
    m = difflib.get_close_matches(s, list(GLOBAL), n=1, cutoff=0.7)
    return m[0] if m else None


@mcp.tool()
def match_symptoms(symptoms: list[str], top_k: int = 5) -> dict:
    """Rank diseases from the 773-disease symptom dataset that often co-occur with the given symptoms.
    Statistical pattern only (log-lift naive Bayes); never a diagnosis."""
    matched, unmatched = [], []
    for s in symptoms:
        n = _norm_symptom(s)
        (matched if n else unmatched).append(n or s)
    matched = list(dict.fromkeys(matched))
    if not matched:
        return {"matched_symptoms": [], "unmatched_symptoms": unmatched, "candidates": [],
                "note": "No symptoms could be matched to the dataset vocabulary."}
    eps, scores = 0.005, {}
    for d, p in DISEASES.items():
        scores[d] = sum(math.log((p["symptoms"].get(s, 0.0) + eps) / (GLOBAL[s] + eps)) for s in matched)
    top = sorted(scores.items(), key=lambda x: -x[1])[:top_k]
    z = sum(math.exp(v - top[0][1]) for _, v in top)
    return {"matched_symptoms": matched, "unmatched_symptoms": unmatched,
            "candidates": [{"disease": d, "relative_score": round(math.exp(v - top[0][1]) / z, 3),
                            "explained_in_knowledge_base": _in_kb(d.split(" (")[0])} for d, v in top],
            "note": "Dataset co-occurrence only. The dataset has no disease definitions, severity, age, sex or test results."}


@mcp.tool()
def get_disease_profile(disease: str) -> dict:
    """Typical symptoms (with prevalence) for a disease label in the dataset, plus whether the knowledge base explains it."""
    name = disease.strip().lower()
    hit = name if name in DISEASES else (difflib.get_close_matches(name, list(DISEASES), n=1, cutoff=0.8) or [None])[0]
    if not hit:
        return {"found": False, "disease": disease,
                "note": "Not in the symptom dataset. Insufficient information in the available data."}
    p = DISEASES[hit]
    top = list(p["symptoms"].items())[:8]
    return {"found": True, "disease": hit, "records": p["n"],
            "top_symptoms": [{"symptom": s, "prevalence": v} for s, v in top],
            "explained_in_knowledge_base": _in_kb(hit.split(" (")[0]),
            "note": "The dataset lists symptoms only; it does not explain what this disease is."}


@mcp.tool()
def lookup_term(term: str) -> dict:
    """Plain-language definition of an imaging report phrase (e.g. 'ground-glass', 'hypodense')."""
    t = term.strip().lower()
    if t in GLOSSARY:
        return {"found": True, "term": t, "definition": GLOSSARY[t]}
    m = difflib.get_close_matches(t, list(GLOSSARY), n=1, cutoff=0.75)
    if m:
        return {"found": True, "term": m[0], "definition": GLOSSARY[m[0]]}
    return {"found": False, "term": term, "definition": "Insufficient information in the glossary."}


@mcp.tool()
def followup_interval(size_mm: float, nodule_type: str = "solid", risk: str = "low") -> dict:
    """Fleischner-2017-style follow-up for a SOLITARY incidental lung nodule in adults 35+ without cancer or
    immunosuppression. nodule_type: 'solid' or 'ground_glass'; risk: 'low' or 'high'. Educational, not clinical advice."""
    t, r = nodule_type.lower().replace("-", "_").replace(" ", "_"), risk.lower()
    if t in ("ground_glass", "groundglass", "subsolid"):
        rec = ("No routine follow-up." if size_mm < 6 else
               "CT at 6-12 months to confirm persistence; if unchanged, then CT about every 2 years until 5 years.")
    elif size_mm < 6:
        rec = "No routine follow-up." if r == "low" else "Optional CT at 12 months."
    elif size_mm <= 8:
        rec = ("CT at 6-12 months, then consider CT at 18-24 months." if r == "low"
               else "CT at 6-12 months, then CT at 18-24 months.")
    else:
        rec = "Consider CT at 3 months, PET/CT, or tissue sampling."
    return {"size_mm": size_mm, "nodule_type": t, "risk": r, "guideline_style_recommendation": rec,
            "caveat": "General rule for incidental solitary nodules; the radiologist and doctor decide using the full picture.",
            "kb_id": "KB-CHEST-GGN"}


@mcp.tool()
def recommend_modality(scenario: str) -> dict:
    """Which imaging test is generally appropriate for a clinical scenario (small rule set)."""
    s = scenario.lower()
    if "back pain" in s or "lumbar" in s:
        red = any(w in s for w in ["red flag", "cancer", "fever", "weakness", "numb", "trauma", "incontinence", "infection"]) \
            and "no red flag" not in s and "without red flag" not in s
        return {"scenario": "low back pain", "kb_id": "KB-LBP",
                "recommendation": "Lumbar MRI is generally preferred." if red else
                "Imaging is usually not appropriate in the first 6 weeks without red flags."}
    if "stroke" in s:
        return {"scenario": "suspected stroke", "kb_id": "KB-STROKE",
                "recommendation": "Emergency care first. Non-contrast head CT (+/- CT angiography) is usually done first; MRI diffusion is more sensitive but slower."}
    if "chest pain" in s:
        return {"scenario": "chest pain", "kb_id": "KB-CHEST-PAIN",
                "recommendation": "Emergency evaluation if severe. ECG, blood tests and chest X-ray are usual first steps; echocardiogram, stress test or coronary CT angiography may follow."}
    if "nodule" in s:
        return {"scenario": "lung nodule", "kb_id": "KB-CHEST-GGN", "recommendation": "CT chest; interval depends on size and type."}
    return {"scenario": scenario, "kb_id": None,
            "recommendation": "Insufficient information in the available rules for this scenario."}


@mcp.tool()
def cardiology_followup(diagnosis_text: str = "", request_text: str = "", dataset_candidates: list[str] | None = None) -> dict:
    """Check whether the doctor's diagnosis is heart-related. Returns the exact phrase
    'No cardiologist intervention required.' when the diagnosis has no cardiology link.
    If no diagnosis is given, request text and dataset symptom matches are used only as a cautious hint."""
    has_dx = bool(diagnosis_text.strip())
    text = (diagnosis_text + " " + request_text).lower()
    neg = bool(NEGATED.search(text))
    hits = [] if neg else [{"condition": n, "category": cat, "discussion": why}
                           for cat, (names, why) in CARDIO.items() for n in names
                           if re.search(r"\b" + re.escape(n) + r"\b", text)]
    generic = bool(GENERIC_CARDIAC.search(text)) and not neg
    if hits or generic:
        return {"cardiology_related": True, "matched": hits or [{"condition": "heart-related wording", "category": "general",
                "discussion": "The text mentions the heart or blood vessels. Ask whether a cardiology referral is needed."}],
                "message": "Cardiology involvement may be appropriate; confirm with the treating doctor.", "kb_id": "KB-CARDIO-WHEN"}
    cardiac_names = [n for v in CARDIO.values() for n in v[0]]
    hint = [c for c in (dataset_candidates or []) if any(c.lower().startswith(n) for n in cardiac_names)]
    if hint and not has_dx:
        return {"cardiology_related": True, "matched": [{"condition": h, "category": "dataset pattern",
                "discussion": "The symptom pattern also appears with this heart condition in the dataset. No doctor's diagnosis was provided, so this is only a prompt to ask a clinician."} for h in hint],
                "message": "No doctor's diagnosis provided; cardiology may be worth discussing.", "kb_id": "KB-CARDIO-WHEN"}
    return {"cardiology_related": False, "matched": [], "message": NO_CARDIO, "kb_id": "KB-CARDIO-WHEN"}


if __name__ == "__main__":
    mcp.run(transport="stdio")
