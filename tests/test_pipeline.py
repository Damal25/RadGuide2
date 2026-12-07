"""Run:  pytest -q   (offline; also exercises the LLM path with a fake chat model)"""
import json
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from backend import config, graph, images
from backend.main import app

PROFILE = {"role": "patient", "expertise": "layperson", "language": "English", "reading_level": "8th grade",
           "length": "detailed", "format": "bullets", "specialty": "", "consent": True}


def post(c, **kw):
    body = {"profile": PROFILE, "request": "x", "diagnosis": "", "symptoms": [], "modalities": []} | kw
    return c.post("/api/report", json=body)


def test_consent_required():
    with TestClient(app) as c:
        assert post(c, request="hello", profile=PROFILE | {"consent": False}).status_code == 400


def test_cardiology_rule_and_limits():
    with TestClient(app) as c:
        r = post(c, request="What does this mean?", diagnosis="Lymphoma").json()["report"]
        assert r["cardiology_followup"] == "No cardiologist intervention required."
        assert "lymphoma" in r["unexplained_conditions"] and "does not explain what lymphoma is" in r["data_limitations"]
        r = post(c, request="Explain", diagnosis="Atrial fibrillation").json()["report"]
        assert r["cardiology_followup"] != "No cardiologist intervention required."


def test_phi_and_emergency():
    with TestClient(app) as c:
        r = post(c, request="Name: Jane Roe, MRN: 12345. sudden weakness and slurred speech").json()["report"]
        assert r["emergency"] and {"name", "MRN"} <= set(r["phi_redacted"])


def test_llm_path_regenerates_on_diagnostic_claim(monkeypatch):
    bad = json.dumps({"summary": "You have cancer.", "key_findings": [], "next_steps": [], "questions_for_doctor": [],
                      "cardiology_followup": "x", "sources_used": []})
    good = json.dumps({"summary": "A hazy spot on CT [KB-CHEST-GGN].", "key_findings": [], "next_steps": ["Ask your doctor."],
                       "questions_for_doctor": [], "cardiology_followup": "x", "sources_used": ["KB-CHEST-GGN"]})
    fake = FakeListChatModel(responses=[bad, bad, good, good])
    monkeypatch.setattr(graph, "get_llm", lambda: ("fake", fake))
    with TestClient(app) as c:
        d = post(c, request="6 mm ground-glass nodule, what does it mean?", diagnosis="nodule").json()
        assert "You have" not in d["report"]["summary"] and d["report"]["provider"] == "fake"
        assert sum(t["step"] == "generate" for t in d["trace"]) == 2 and any(t["step"] == "verify" for t in d["trace"])
        assert d["report"]["cardiology_followup"] == "No cardiologist intervention required."


def test_unsafe_draft_is_withheld(monkeypatch):
    bad = json.dumps({"summary": "You have cancer.", "key_findings": [], "next_steps": [], "questions_for_doctor": [],
                      "cardiology_followup": "x", "sources_used": []})
    fake = FakeListChatModel(responses=[bad])
    monkeypatch.setattr(graph, "get_llm", lambda: ("fake", fake))
    with TestClient(app) as c:
        r = post(c, request="6 mm ground-glass nodule, what does it mean?", diagnosis="nodule").json()["report"]
        assert "You have" not in json.dumps(r) and "withheld" in r["notice"]


def test_answer_matches_question_and_shows_imaging():
    with TestClient(app) as c:
        d = post(c, request="What does pneumonia look like on a chest X-ray?").json()
        r = d["report"]
        assert r["question"].startswith("What does pneumonia") and "consolidation" in r["direct_answer"].lower()
        assert [s["id"] for s in r["sources"]] == ["KB-CXR-PNEUMONIA"] and r["images"] and "svg" in r["images"][0]["svg"]
        assert r["image_links"]


def test_uncovered_question_is_honest_not_a_wrong_answer():
    with TestClient(app) as c:
        r = post(c, request="How do I bake bread?").json()["report"]
        assert "does not cover" in r["direct_answer"] and r["confidence"] == "low" and not r["sources"]


def test_online_required_when_offline_not_allowed(monkeypatch):
    monkeypatch.setattr(config, "ALLOW_OFFLINE", False)
    with TestClient(app) as c:
        r = post(c, request="hello there")
        assert r.status_code == 503 and "API_KEY" in r.json()["detail"]


def test_online_schema_and_model_chosen_visuals(monkeypatch):
    out = json.dumps({"direct_answer": "Pneumonia looks like a white patch (consolidation) in the lung on chest X-ray.", "summary": "Context.",
                      "key_findings": [{"term": "consolidation", "explanation": "Fluid-filled air spaces [KB-CXR-PNEUMONIA].", "basis": "kb"}],
                      "next_steps": ["Ask your doctor."], "questions_for_doctor": [], "cardiology_followup": "x", "confidence": "high",
                      "knowledge_basis": "knowledge_base", "visuals": ["chest_xray:consolidation", "bogus:key"], "image_search_terms": "lobar pneumonia chest x-ray",
                      "sources_used": ["KB-CXR-PNEUMONIA"]})
    fake = FakeListChatModel(responses=[out])
    monkeypatch.setattr(graph, "get_llm", lambda: ("fake", fake))
    with TestClient(app) as c:
        r = post(c, request="What does pneumonia look like on a chest X-ray?").json()["report"]
        assert [i["key"] for i in r["images"]] == ["chest_xray:consolidation"] and r["confidence"] == "high"
        assert r["cardiology_followup"] == "No cardiologist intervention required."


def test_pipeline_internals_hidden_from_browser(monkeypatch):
    monkeypatch.setattr(config, "DEBUG_TRACE", False)
    with TestClient(app) as c:
        d = post(c, request="What does pneumonia look like on a chest X-ray?").json()
        assert set(d) == {"session_id", "version", "language", "report"}
        h = c.get("/api/health").json()
        assert set(h) == {"ready", "checking", "provider", "model", "detail", "demo_mode"}


SAMPLE = {"query": {"pages": [
    {"pageid": 1, "title": "File:Scaphoid fracture MRI.jpg", "index": 2, "imageinfo": [{"mime": "image/jpeg", "thumburl": "https://upload.wikimedia.org/x/640px-a.jpg",
     "descriptionurl": "https://commons.wikimedia.org/wiki/File:Scaphoid_fracture_MRI.jpg",
     "extmetadata": {"LicenseShortName": {"value": "CC BY-SA 4.0"}, "Artist": {"value": "<a href='x'>Dr Example</a>"}, "ImageDescription": {"value": "MRI of a scaphoid fracture"}}}]},
    {"pageid": 2, "title": "File:Drawing.svg", "index": 1, "imageinfo": [{"mime": "image/svg+xml", "thumburl": "https://upload.wikimedia.org/y.png"}]},
    {"pageid": 3, "title": "File:Non free MRI.jpg", "index": 3, "imageinfo": [{"mime": "image/jpeg", "thumburl": "https://upload.wikimedia.org/z.jpg", "descriptionurl": "u", "extmetadata": {"LicenseShortName": {"value": "All rights reserved"}}}]},
    {"pageid": 4, "title": "File:Hand photo.jpg", "index": 4, "imageinfo": [{"mime": "image/jpeg", "thumburl": "https://evil.example/h.jpg", "descriptionurl": "u", "extmetadata": {"LicenseShortName": {"value": "CC0"}}}]}]}}


def test_image_parser_keeps_only_free_matching_wikimedia_images():
    out = images.parse(SAMPLE, "mri")
    assert len(out) == 1 and out[0]["license"] == "CC BY-SA 4.0" and out[0]["artist"] == "Dr Example" and "scaphoid" in out[0]["title"].lower()
    assert images.parse(SAMPLE, "ct") == []


def test_images_endpoint_groups_by_modality(monkeypatch):
    async def fake(params):
        return SAMPLE
    monkeypatch.setattr(images, "fetch_json", fake)
    images._cache.clear()
    with TestClient(app) as c:
        g = c.post("/api/images", json={"queries": [{"modality": "mri", "query": "scaphoid fracture"}, {"modality": "ct", "query": "scaphoid fracture"}]}).json()
        assert g["reached"] and [x["label"] for x in g["groups"]] == ["MRI"]


def test_images_endpoint_survives_network_failure(monkeypatch):
    async def boom(params):
        raise RuntimeError("offline")
    monkeypatch.setattr(images, "fetch_json", boom)
    images._cache.clear()
    with TestClient(app) as c:
        g = c.post("/api/images", json={"queries": [{"modality": "ct", "query": "aortic dissection"}]}).json()
        assert g == {"reached": False, "groups": []}


def test_cardiac_and_fracture_topics_get_ct_mri_xray_queries():
    with TestClient(app) as c:
        r = post(c, request="Scaphoid fracture: compare X-ray, CT and MRI").json()["report"]
        mods = {q["modality"] for q in r["image_queries"]}
        assert {"xray", "ct", "mri"} <= mods and "scaphoid" in r["image_queries"][0]["query"].lower()
        r = post(c, request="How does late gadolinium enhancement differ in myocarditis vs infarction on cardiac MRI?").json()["report"]
        assert "KB-CMR" in [x["id"] for x in r["sources"]] and any(q["modality"] == "mri" for q in r["image_queries"])
