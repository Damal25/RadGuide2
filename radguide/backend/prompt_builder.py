"""Prompt Engineering layer: modular templates (prompts/*.md|json) + dynamic profile block."""
import json
from . import config

_read = lambda n: (config.PROMPTS / n).read_text()
FEWSHOT = json.loads(_read("fewshot.json"))
ROLE = {"patient": "a patient or caregiver", "student": "a radiology or medical student", "clinician": "a referring clinician"}
EXPERTISE = {
    "layperson": "Write for someone with no medical training: everyday words, short sentences, define every medical term in parentheses the first time, use one simple analogy if it helps, stay reassuring but honest, never alarmist, avoid abbreviations.",
    "intermediate": "Write for someone with some health or science background: standard medical terms with a brief gloss for less common ones, explain the reasoning behind recommendations, mention typical thresholds and tests by name.",
    "expert": "Write for a clinician or advanced trainee: concise technical language, no basic definitions, lead with the decision-relevant point, include named criteria, thresholds, differentials and guideline context where well established, and flag evidence limits.",
}
LENGTH = {"brief": "Keep it tight: direct_answer 1-2 sentences, summary 1-2 sentences, at most 3 key_findings, at most 3 next_steps.",
          "detailed": "Be thorough: direct_answer 2-4 sentences, summary 3-5 sentences, 3-6 key_findings with specifics (names, numbers, thresholds), 3-5 next_steps and 3-5 questions."}
FORMAT = {"bullets": "Make findings, next steps and questions short, scannable, one-idea statements.",
          "narrative": "Write summary and findings as connected prose paragraphs rather than fragments."}


def profile_block(p: dict) -> str:
    lines = [
        f"- Role: {ROLE.get(p.get('role'), 'a general user')}",
        f"- Expertise: {p.get('expertise', 'layperson')} -> {EXPERTISE.get(p.get('expertise'), EXPERTISE['layperson'])}",
        f"- Reading level: {p.get('reading_level') or 'grade 8'}",
        f"- Language for ALL output text: {p.get('language') or 'English'}",
        f"- Length: {LENGTH.get(p.get('length'), LENGTH['detailed'])}",
        f"- Format: {FORMAT.get(p.get('format'), FORMAT['bullets'])}",
    ]
    if p.get("specialty"):
        lines.append(f"- Specialty interest: {p['specialty']} (prefer examples from this area when relevant)")
    return "\n".join(lines)


def system_prompt(profile: dict) -> str:
    return _read("system.md").replace("<<PROFILE>>", profile_block(profile))


def _ctx(retrieved):
    return "\n".join(f"[{r['id']}] ({r['title']}) {r['text']}" for r in retrieved) or "(no relevant passages retrieved)"


def _tools(calls):
    return "\n".join(f"{c['tool']}({json.dumps(c['args'])}) => {json.dumps(c['result'])}" for c in calls) or "(no tools called)"


def user_prompt(s: dict, stricter: str = "") -> str:
    role = s["profile"].get("role", "patient")
    shot = FEWSHOT.get(role, FEWSHOT["patient"])
    extra = f"\nSTRICTER INSTRUCTION: {stricter}" if stricter else ""
    return (
        f"<retrieved_context>\n{_ctx(s['retrieved'])}\n</retrieved_context>\n"
        f"<tool_results>\n{_tools(s['tool_calls'])}\n</tool_results>\n"
        f"<doctor_diagnosis>{s.get('diagnosis') or '(not provided)'}</doctor_diagnosis>\n"
        f"<reported_symptoms>{', '.join(s.get('symptoms') or []) or '(not provided)'}</reported_symptoms>\n"
        f"<modalities>{', '.join(s.get('modalities') or []) or '(not specified)'}</modalities>\n"
        f"<example_for_this_role>\nRequest: {shot['request']}\nJSON: {json.dumps(shot['answer'])}\n</example_for_this_role>\n"
        f"<user_request>\n{s['request']}\n</user_request>{extra}\nReturn the JSON object now."
    )


def refine_prompt(s: dict, stricter: str = "") -> str:
    hist = "\n".join(f"- v{h['version']}: {h['instruction'] or 'initial report'}" for h in s.get("history", []))
    extra = f"\nSTRICTER INSTRUCTION: {stricter}" if stricter else ""
    return (
        f"{_read('refine.md')}\n<conversation_history>\n{hist}\n</conversation_history>\n"
        f"<retrieved_context>\n{_ctx(s['retrieved'])}\n</retrieved_context>\n"
        f"<tool_results>\n{_tools(s['tool_calls'])}\n</tool_results>\n"
        f"<previous_report>\n{json.dumps(s['previous_report'])}\n</previous_report>\n"
        f"<new_instruction>\n{s['instruction']}\n</new_instruction>{extra}\nReturn the JSON object now."
    )
