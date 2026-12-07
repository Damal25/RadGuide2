"""LangGraph workflow:  guard -> classify -> retrieve -> plan_tools -> call_tools -> generate -> check -> finalize
(refinements skip straight guard -> generate and reuse the stored RAG/MCP context)."""
import json, operator, re
from typing import Annotated, TypedDict
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import END, StateGraph
from . import config, prompt_builder as pb, rag, safety, visuals
from .llm import get_llm
from .mcp_client import hub

PROMPT = ChatPromptTemplate.from_messages([("system", "{system}"), ("human", "{user}")])
_prof = json.loads((config.DATA / "disease_profiles.json").read_text())
SYMPTOMS = sorted(_prof["global"], key=len, reverse=True)
DISEASE_NAMES = sorted(_prof["diseases"], key=len, reverse=True)
GLOSSARY = sorted(json.loads((config.DATA / "glossary.json").read_text()), key=len, reverse=True)
CARDIAC_CLINICAL = re.compile(r"\bheart|cardi|coronary|atrial|ventric|aort", re.I)


class S(TypedDict, total=False):
    mode: str; request: str; diagnosis: str; symptoms: list; modalities: list; profile: dict
    instruction: str; previous_report: dict; history: list
    phi_found: list; emergency: bool; intent: str
    retrieved: list; tool_calls: list; plan: list
    system: str; user: str; raw: str; report: dict; attempts: int; violations: list; mismatch: bool; stricter: str
    provider: str; trace: Annotated[list, operator.add]


def _has(text, word): return re.search(r"\b" + re.escape(word) + r"\b", text, re.I) is not None


# ---- nodes -----------------------------------------------------------------------------------
async def guard(s: S):
    req, f1 = safety.redact_phi(s.get("request", ""))
    dx, f2 = safety.redact_phi(s.get("diagnosis", "") or "")
    ins, f3 = safety.redact_phi(s.get("instruction", "") or "")
    found = sorted(set(f1 + f2 + f3))
    emerg = safety.is_emergency(" ".join([req, dx, ins, " ".join(s.get("symptoms") or [])]))
    return {"request": req, "diagnosis": dx, "instruction": ins, "phi_found": found, "emergency": emerg,
            "attempts": 0, "trace": [{"step": "guard", "detail": f"PHI redacted: {', '.join(found) or 'none'}; emergency signs: {emerg}"}]}


async def classify(s: S):
    t = (s["request"] + " " + (s.get("diagnosis") or "")).lower()
    if re.search(r"\b(vs|versus|compare)\b", t): intent = "compare_modalities"
    elif re.search(r"which imaging|appropriate|should (i|we) order|what imaging|recommend", t): intent = "recommend_imaging"
    elif s.get("symptoms"): intent = "symptom_question"
    else: intent = "explain_report"
    return {"intent": intent, "trace": [{"step": "classify", "detail": f"intent = {intent}"}]}


async def retrieve(s: S):
    q = f'{s["request"]} {s.get("diagnosis") or ""}'
    hits = rag.retrieve(q, s["profile"].get("role", ""), s.get("modalities"), k=4)
    return {"retrieved": hits, "trace": [{"step": "retrieve (RAG)", "detail": f"{rag.get_store().embed_name} embeddings + Chroma; " +
            (", ".join(f"{h['id']} ({h['score']})" for h in hits) or "no passage above threshold")}]}


def _rule_plan(s: S):
    text = f'{s["request"]} {s.get("diagnosis") or ""}'
    plan = []
    for term in [t for t in GLOSSARY if _has(text, t)][:5]:
        plan.append({"name": "lookup_term", "args": {"term": term}})
    m = re.search(r"(\d+(?:\.\d+)?)\s*mm", text)
    if m and re.search(r"nodule", text, re.I):
        gg = bool(re.search(r"ground[- ]glass|subsolid", text, re.I))
        risk = "high" if re.search(r"smok|spiculat|family history of lung", text, re.I) else "low"
        plan.append({"name": "followup_interval", "args": {"size_mm": float(m.group(1)), "nodule_type": "ground_glass" if gg else "solid", "risk": risk}})
    if s.get("intent") in ("compare_modalities", "recommend_imaging") or re.search(r"back pain|stroke|chest pain|nodule", text, re.I):
        plan.append({"name": "recommend_modality", "args": {"scenario": text[:300]}})
    syms = list(s.get("symptoms") or []) + [x for x in SYMPTOMS if _has(s["request"], x)]
    if syms:
        plan.append({"name": "match_symptoms", "args": {"symptoms": list(dict.fromkeys(syms))[:12], "top_k": 5}})
    for d in [d for d in DISEASE_NAMES if _has(text, d.split(" (")[0])][:3]:
        plan.append({"name": "get_disease_profile", "args": {"disease": d}})
    return plan


async def plan_tools(s: S):
    plan, how = _rule_plan(s), "rule-based planner (offline)"
    provider, llm = get_llm()
    if llm is not None:
        try:
            msg = (f"Intent: {s['intent']}\nRequest: {s['request']}\nDoctor diagnosis: {s.get('diagnosis') or 'none'}\n"
                   f"Symptoms: {', '.join(s.get('symptoms') or []) or 'none'}\nCall every tool that would ground the answer. "
                   "Do not call cardiology_followup (it is added automatically).")
            r = await llm.bind_tools([t for t in hub.tool_specs() if t["name"] != "cardiology_followup"]).ainvoke(
                [("system", "You are a tool planner for a medical-imaging education assistant."), ("human", msg)])
            calls = [{"name": c["name"], "args": c["args"]} for c in (r.tool_calls or [])]
            if calls: plan, how = calls, f"{provider} tool-calling (LLM decided)"
        except Exception as e:
            how = f"rule-based planner (LLM tool-calling failed: {type(e).__name__})"
    return {"plan": plan, "trace": [{"step": "plan_tools", "detail": f"{how}: {', '.join(p['name'] for p in plan) or 'none'} + cardiology_followup"}]}


async def call_tools(s: S):
    calls, cands = [], []
    for p in s["plan"] + [{"name": "cardiology_followup", "args": {}}]:
        args = dict(p["args"])
        if p["name"] == "cardiology_followup":
            args = {"diagnosis_text": s.get("diagnosis") or "", "request_text": s["request"] + " " + " ".join(s.get("symptoms") or []),
                    "dataset_candidates": cands}
        try:
            res = await hub.call(p["name"], args)
        except Exception as e:
            res = {"error": str(e)}
        if p["name"] == "match_symptoms":
            cands = [c["disease"] for c in res.get("candidates", [])]
        calls.append({"tool": p["name"], "args": args, "result": res})
    return {"tool_calls": calls, "trace": [{"step": "call_tools (MCP)", "detail": f"{len(calls)} calls over stdio JSON-RPC: " + ", ".join(c["tool"] for c in calls)}]}


def _parse(raw: str):
    raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    return json.loads(raw[raw.index("{"): raw.rindex("}") + 1])


def _first_sentences(t, n=2): return " ".join(re.split(r"(?<=[.!?])\s+", t)[:n])


def _sents(t): return [x for x in re.split(r"(?<=[.!?])\s+", t.strip()) if x]


def _pick(text, q, n=3):
    """Choose the sentences of a passage that best overlap the question; return (chosen, remaining)."""
    ss = _sents(text)
    top = sorted(((len(q & rag._tokens(x)), -i, i) for i, x in enumerate(ss)), reverse=True)[:n]
    idx = sorted(i for sc, _, i in top if sc > 0) or list(range(min(2, len(ss))))
    return " ".join(ss[i] for i in idx), " ".join(ss[i] for i in range(len(ss)) if i not in idx)


COVERED = 0.30


def offline_report(s: S):
    """Demo fallback (no LLM key): answer built ONLY from the passages most relevant to the question."""
    q = rag._tokens(s["request"] + " " + (s.get("diagnosis") or ""))
    r = [d for d in s["retrieved"] if d["id"] != "KB-DATA-LIMITS"]
    tc = {c["tool"]: c["result"] for c in s["tool_calls"] if c["tool"] != "lookup_term"}
    terms = [c["result"] for c in s["tool_calls"] if c["tool"] == "lookup_term" and c["result"].get("found")]
    covered = [d for d in r if d["score"] >= COVERED][:2]
    kf, used, steps = [], [], []
    if covered:
        ans, rest = _pick(covered[0]["text"], q)
        direct = f"{ans} [{covered[0]['id']}]"
        used.append(covered[0]["id"])
        if rest: kf.append({"term": f"More detail: {covered[0]['title']}", "explanation": f"{rest} [{covered[0]['id']}]", "basis": "kb"})
        if len(covered) > 1 and covered[1]["score"] >= 0.50:
            a2, _ = _pick(covered[1]["text"], q, 2)
            kf.append({"term": covered[1]["title"], "explanation": f"{a2} [{covered[1]['id']}]", "basis": "kb"}); used.append(covered[1]["id"])
        conf = "high" if covered[0]["score"] >= 0.5 else "medium"
    else:
        direct = ("RadGuide's built-in knowledge base does not cover this question, so no specific answer is given here rather than guessing. "
                  "Online AI mode (an API key in .env) answers general medical questions directly.")
        conf = "low"
    for t in terms: kf.append({"term": t["term"], "explanation": t["definition"], "basis": "kb"})
    if "followup_interval" in tc:
        f = tc["followup_interval"]
        kf.insert(0, {"term": f"Typical follow-up for a {f['size_mm']:g} mm {f['nodule_type'].replace('_', ' ')} nodule ({f['risk']} risk assumed)",
                      "explanation": f"{f['guideline_style_recommendation']} {f['caveat']} [KB-CHEST-GGN]", "basis": "kb"})
    if "recommend_modality" in tc and tc["recommend_modality"].get("kb_id"):
        m = tc["recommend_modality"]; kf.insert(0, {"term": f"Imaging for {m['scenario']}", "explanation": f"{m['recommendation']} [{m['kb_id']}]", "basis": "kb"})
    if "match_symptoms" in tc and tc["match_symptoms"].get("candidates"):
        kf.append({"term": "Diseases that often go with the listed symptoms (dataset pattern only)",
                   "explanation": ", ".join(c["disease"] for c in tc["match_symptoms"]["candidates"]) + ". This is not a diagnosis.", "basis": "kb"})
    cardio = tc.get("cardiology_followup", {})
    unexp = [c["result"]["disease"] for c in s["tool_calls"] if c["tool"] == "get_disease_profile" and c["result"].get("found") and not c["result"].get("explained_in_knowledge_base")]
    if unexp: direct = f"The available data does not explain what {', '.join(unexp)} is, so RadGuide cannot describe it in offline mode. " + (direct if covered else "")
    if cardio.get("cardiology_related"): steps.append("Ask your doctor whether a cardiology referral is needed.")
    steps += ["Review the results with your clinician before making decisions.", "Write down your symptoms and when they started."]
    qs = {"patient": ["What is the safest next step for my situation?", "Do I need follow-up tests, and when?", "Which symptoms mean I should seek urgent care?"],
          "student": ["Which imaging features separate the main possibilities?", "Which guideline supports this recommendation?"],
          "clinician": ["Do any red flags change the imaging choice?"]}[s["profile"].get("role", "patient")]
    if (s["profile"].get("language") or "English").lower() not in ("english", "en"):
        direct += " (Offline mode cannot translate; add an API key for other languages.)"
    return {"direct_answer": direct, "summary": "", "key_findings": kf, "next_steps": steps, "questions_for_doctor": qs,
            "cardiology_followup": cardio.get("message", config.NO_CARDIO), "confidence": conf, "knowledge_basis": "knowledge_base" if covered else "none",
            "visuals": None, "image_search_terms": covered[0]["title"] if covered else "", "sources_used": used}


async def generate(s: S):
    provider, llm = get_llm()
    refine = s.get("mode") == "refine"
    system = pb.system_prompt(s["profile"]).replace("<<VISUALS>>", ", ".join(f"{k}:{v}" for k, vs in visuals.ALLOWED.items() for v in vs))
    user = (pb.refine_prompt if refine else pb.user_prompt)(s, s.get("stricter", ""))
    if llm is None:
        report = dict(s["previous_report"]) if refine else offline_report(s)
        if refine: report["notice"] = "Offline mode: this refinement could not be applied because no LLM API key is configured. The previous version is shown unchanged."
        note = "offline mode: refinement needs an LLM API key, previous version kept" if refine else "offline mode: report assembled from RAG + MCP results (no LLM key)"
        return {"system": system, "user": user, "report": report, "provider": "offline", "attempts": s.get("attempts", 0) + 1,
                "trace": [{"step": "generate", "detail": note}]}
    raw = await (PROMPT | llm | StrOutputParser()).with_retry(stop_after_attempt=2).ainvoke({"system": system, "user": user})
    try:
        report = _parse(raw)
    except Exception:
        report = offline_report(s) if not refine else dict(s["previous_report"])
    return {"system": system, "user": user, "raw": raw, "report": report, "provider": provider, "attempts": s.get("attempts", 0) + 1,
            "trace": [{"step": "generate", "detail": f"{provider} via LangChain LCEL (prompt | llm | parser), attempt {s.get('attempts', 0) + 1}"}]}


async def verify(s: S):
    """Second LLM pass: medical-accuracy + 'does it answer the exact question' review of the draft."""
    provider, llm = get_llm()
    if llm is None or not config.VERIFY or s.get("mode") == "refine":
        return {"trace": [{"step": "verify", "detail": "skipped"}]}
    try:
        user = (f"{pb._read('verify.md')}\n<question>\n{s['request']}\n</question>\n<doctor_diagnosis>{s.get('diagnosis') or '(none)'}</doctor_diagnosis>\n"
                f"<retrieved_context>\n{pb._ctx(s['retrieved'])}\n</retrieved_context>\n<tool_results>\n{pb._tools(s['tool_calls'])}\n</tool_results>\n"
                f"<draft>\n{json.dumps(s['report'], ensure_ascii=False)}\n</draft>\nReturn the corrected JSON now.")
        raw = await (PROMPT | llm | StrOutputParser()).ainvoke({"system": "You are a careful medical-accuracy reviewer.", "user": user})
        fixed = _parse(raw)
        if fixed.get("direct_answer") or fixed.get("summary"):
            return {"report": fixed, "trace": [{"step": "verify", "detail": f"{provider} reviewer pass applied (accuracy + question match)"}]}
    except Exception as e:
        return {"trace": [{"step": "verify", "detail": f"reviewer pass failed ({type(e).__name__}); draft kept"}]}
    return {"trace": [{"step": "verify", "detail": "reviewer returned no usable JSON; draft kept"}]}


def _content(t): return rag._tokens(t)


async def check(s: S):
    text = json.dumps(s["report"], ensure_ascii=False)
    v = safety.output_violations(text)
    q = _content(s["request"])
    ans = _content(" ".join([str(s["report"].get("direct_answer", "")), str(s["report"].get("summary", "")), json.dumps(s["report"].get("key_findings", []))]))
    overlap = len(q & ans) / max(len(q), 1)
    mismatch = get_llm()[1] is not None and s.get("mode") != "refine" and len(q) >= 2 and overlap < 0.34
    out = {"violations": v, "mismatch": mismatch, "trace": [{"step": "check", "detail": f"diagnostic/treatment claims: {v or 'none'}; question-match overlap {overlap:.0%}" + (" (too low, regenerating)" if mismatch else "")}]}
    if mismatch and not v: out["stricter"] = f"Your draft did not answer the question asked. Answer exactly this question in direct_answer, using its key terms: {s['request'][:300]}"
    if v: out["stricter"] = f"Your previous draft contained diagnostic or treatment claims ({v}). Rewrite as educational, non-diagnostic statements."
    return out


def _route_check(s: S): return "generate" if (s.get("violations") or s.get("mismatch")) and s["attempts"] < 2 else "finalize"


async def finalize(s: S):
    rep, tc = dict(s["report"]), {c["tool"]: c["result"] for c in s["tool_calls"] if c["tool"] != "lookup_term"}
    withheld = bool(s.get("violations"))  # still unsafe after regeneration -> do not show the draft
    if withheld:
        rep = dict(s["previous_report"]) if s.get("mode") == "refine" else offline_report(s)
        rep["notice"] = "The AI draft was withheld because it contained diagnostic or treatment language. A grounded, non-diagnostic summary is shown instead."
    cardio = tc.get("cardiology_followup", {})
    cf = (rep.get("cardiology_followup") or "").strip()
    if not cardio.get("cardiology_related"):
        cf = config.NO_CARDIO  # deterministic rule: no related cardiology -> exact phrase
    elif not cf or cf == config.NO_CARDIO or cf.startswith("No cardiologist"):
        cf = " ".join(m["discussion"] for m in cardio.get("matched", [])[:2]) or cardio.get("message", "")
    rep["cardiology_followup"] = cf
    text = json.dumps(rep, ensure_ascii=False)
    ids = set(rep.get("sources_used") or []) | set(re.findall(r"KB-[A-Z\-]+", text))
    by_id = {r["id"]: r for r in s["retrieved"]}
    rep["sources"] = [{"id": i, "title": by_id[i]["title"], "source": by_id[i]["source"]} for i in sorted(ids) if i in by_id]
    rep.pop("sources_used", None)
    unexplained = [c["result"]["disease"] for c in s["tool_calls"] if c["tool"] == "get_disease_profile"
                   and c["result"].get("found") and not c["result"].get("explained_in_knowledge_base")]
    rep.update({"data_limitations": config.DATA_LIMITATIONS, "unexplained_conditions": unexplained, "disclaimer": config.DISCLAIMER,
                "emergency": s["emergency"], "phi_redacted": s["phi_found"], "provider": s["provider"],
                "symptom_patterns": tc.get("match_symptoms", {}).get("candidates", [])})
    for k in ("key_findings", "next_steps", "questions_for_doctor"): rep.setdefault(k, [])
    rep["direct_answer"] = rep.get("direct_answer") or rep.get("summary", "")
    if rep.get("summary") == rep["direct_answer"]: rep["summary"] = ""
    rep["confidence"] = rep.get("confidence") if rep.get("confidence") in ("high", "medium", "low") else "medium"
    rep.setdefault("knowledge_basis", "mixed")
    for f in rep["key_findings"]: f.setdefault("basis", "general")
    # imaging illustrations: model's choice if given, else from the most relevant passages / tools
    keys = rep.get("visuals")
    if keys is None:
        keys = [d["visual"] for d in s["retrieved"] if d.get("visual") and d["score"] >= COVERED and d["id"] in ids]
    if "followup_interval" in tc: keys = ["chest_ct:nodule"] + list(keys or [])
    imgs = [m for m in (visuals.make(k) for k in dict.fromkeys(keys or [])) if m][:2]
    topic = rep.get("image_search_terms") or (s.get("diagnosis") or "") or (rep["sources"][0]["title"] if rep["sources"] else "")
    rep["images"] = imgs
    rep["image_links"] = visuals.links(topic) if (imgs or topic) and topic else []
    rep.pop("visuals", None)
    ALLOWED_M = {"ct", "mri", "xray", "ultrasound", "echo"}
    iq = [q for q in (rep.get("image_queries") or []) if isinstance(q, dict) and q.get("modality") in ALLOWED_M and str(q.get("query", "")).strip()]
    if not iq:  # fall back to the curated image searches of the most relevant topics
        top = [d for d in s["retrieved"] if d["score"] >= COVERED and d.get("img") and d["id"] in ids][:2]
        iq = [{"modality": m, "query": qq} for i, d in enumerate(top) for m, qq in d["img"][: (4 if i == 0 else 2)]]
    rep["image_queries"] = [{"modality": q["modality"], "query": str(q["query"])[:90]} for q in iq][:4]
    rep["question"] = s["request"]
    return {"report": rep, "trace": [{"step": "finalize", "detail": f"cardiology rule enforced; {len(rep['sources'])} cited sources; {len(unexplained)} unexplained condition(s)"}]}


def build():
    g = StateGraph(S)
    for n, f in [("guard", guard), ("classify", classify), ("retrieve", retrieve), ("plan_tools", plan_tools),
                 ("call_tools", call_tools), ("generate", generate), ("verify", verify), ("check", check), ("finalize", finalize)]:
        g.add_node(n, f)
    g.set_entry_point("guard")
    g.add_conditional_edges("guard", lambda s: "generate" if s.get("mode") == "refine" else "classify", ["generate", "classify"])
    for a, b in [("classify", "retrieve"), ("retrieve", "plan_tools"), ("plan_tools", "call_tools"), ("call_tools", "generate"), ("generate", "verify"), ("verify", "check")]:
        g.add_edge(a, b)
    g.add_conditional_edges("check", _route_check, ["generate", "finalize"])
    g.add_edge("finalize", END)
    return g.compile()


GRAPH = build()
