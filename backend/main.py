"""FastAPI app: REST API + static front-end.   Run: uvicorn backend.main:app --reload"""
import asyncio, logging, re
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import config, images, rag, store
from .graph import GRAPH
from .llm import STATUS, friendly, get_llm, probe
from .mcp_client import hub

CORE = ("direct_answer", "summary", "key_findings", "next_steps", "questions_for_doctor", "cardiology_followup", "confidence", "knowledge_basis", "image_search_terms", "image_queries")


@asynccontextmanager
async def lifespan(app):
    await hub.start()
    rag.get_store()
    task = asyncio.create_task(probe())  # background: never delay server start
    get_llm()
    print(f"[RadGuide] AI status: {STATUS['state']} {STATUS['detail']}")
    yield
    task.cancel()
    await hub.stop()


log = logging.getLogger("radguide")
app = FastAPI(title="RadGuide", version="1.0", lifespan=lifespan)


class Profile(BaseModel):
    role: str = "patient"; expertise: str = "layperson"; language: str = "English"; reading_level: str = "8th grade"
    length: str = "detailed"; format: str = "bullets"; specialty: str = ""; consent: bool = False


class ReportReq(BaseModel):
    profile: Profile
    request: str = Field(min_length=3, max_length=4000)
    diagnosis: str = Field("", max_length=1500)
    symptoms: list[str] = []
    modalities: list[str] = []


class RefineReq(BaseModel):
    session_id: str
    instruction: str = Field(min_length=2, max_length=600)


class FeedbackReq(BaseModel):
    session_id: str; version: int; rating: int = Field(ge=-1, le=1); comment: str = ""


def _payload(sid, version, st):
    out = {"session_id": sid, "version": version, "language": st["profile"].get("language", "English"), "report": st["report"]}
    if config.DEBUG_TRACE:  # developers only
        out.update(trace=st["trace"], retrieved=st["retrieved"], tool_calls=st["tool_calls"], prompt={"system": st["system"], "user": st["user"][:6000]})
    return out


async def _need_online():
    if config.ALLOW_OFFLINE and get_llm()[1] is None:
        return
    if get_llm()[1] is None:
        raise HTTPException(503, "Online AI mode is not active. " + STATUS["detail"])
    await probe()
    if STATUS["state"] in ("error", "checking"):
        raise HTTPException(503, STATUS["detail"] if STATUS["state"] == "error" else "The AI connection is still being checked. Try again in a few seconds.")


async def _run(state):
    try:
        st = await GRAPH.ainvoke(state)
    except HTTPException:
        raise
    except Exception as e:
        log.exception("pipeline failed")
        raise HTTPException(502, friendly(e))
    for t in st.get("trace", []):  # pipeline details stay in the server log, never in the browser
        print(f"[RadGuide] {t['step']}: {t['detail']}")
    return st


@app.get("/api/health")
async def health():
    name, llm = get_llm()
    if llm is not None and STATUS["state"] == "error":
        await probe()
    ready = llm is not None and STATUS["state"] == "ready"
    return {"ready": ready, "checking": llm is not None and STATUS["state"] == "checking", "provider": name, "model": (config.GEMINI_MODEL if name == "gemini" else config.ANTHROPIC_MODEL) if llm else "",
            "detail": "" if ready else STATUS["detail"], "demo_mode": config.ALLOW_OFFLINE and llm is None}


@app.post("/api/report")
async def report(req: ReportReq):
    await _need_online()
    if not req.profile.consent:
        raise HTTPException(400, "Please confirm that you will not enter personally identifying information.")
    sid = store.new_session()
    st = await _run({"mode": "new", "request": req.request, "diagnosis": req.diagnosis, "symptoms": [s.strip() for s in req.symptoms if s.strip()],
                              "modalities": req.modalities, "profile": req.profile.model_dump(), "trace": []})
    ctx = {k: st[k] for k in ("retrieved", "tool_calls", "diagnosis", "symptoms", "modalities", "system", "user", "trace")}
    store.save_version(sid, 1, "", st["request"], st["profile"], st["report"], ctx)
    return _payload(sid, 1, st)


@app.post("/api/refine")
async def refine(req: RefineReq):
    await _need_online()
    vs = store.get_versions(req.session_id)
    if not vs:
        raise HTTPException(404, "Unknown session")
    last = vs[-1]
    profile = dict(last["profile"])
    m = re.search(r"translate\b.*?\bto\s+([A-Za-z]+)", req.instruction, re.I)
    if m:
        profile["language"] = m.group(1).capitalize()
    c = last["context"]
    st = await _run({"mode": "refine", "request": last["request"], "instruction": req.instruction, "profile": profile,
                              "diagnosis": c["diagnosis"], "symptoms": c["symptoms"], "modalities": c["modalities"],
                              "retrieved": c["retrieved"], "tool_calls": c["tool_calls"],
                              "previous_report": {k: last["report"].get(k) for k in CORE},
                              "history": [{"version": v["version"], "instruction": v["instruction"]} for v in vs], "trace": []})
    v = last["version"] + 1
    ctx = dict(c, system=st["system"], user=st["user"], trace=st["trace"])
    store.save_version(req.session_id, v, req.instruction, last["request"], profile, st["report"], ctx)
    return _payload(req.session_id, v, st)


@app.get("/api/session/{sid}")
async def session(sid: str):
    vs = store.get_versions(sid)
    if not vs:
        raise HTTPException(404, "Unknown session")
    return [{"version": v["version"], "instruction": v["instruction"], "report": v["report"]} for v in vs]


class ImgQuery(BaseModel):
    modality: str = Field(max_length=12)
    query: str = Field(min_length=2, max_length=90)


class ImgReq(BaseModel):
    queries: list[ImgQuery] = Field(max_length=4)


@app.post("/api/images")
async def example_images(req: ImgReq):
    return await images.gallery([q.model_dump() for q in req.queries])


@app.post("/api/feedback")
async def feedback(f: FeedbackReq):
    store.save_feedback(f.session_id, f.version, f.rating, f.comment)
    return {"ok": True}


@app.get("/")
async def index():
    return FileResponse(config.FRONTEND / "index.html")


app.mount("/static", StaticFiles(directory=config.FRONTEND), name="static")
