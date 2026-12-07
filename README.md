# RadGuide: A Profile-Aware AI Assistant for Medical Imaging

**Author:** Hamid Damala (GitHub: Damal25) | **Domain:** Health and wellness / medical imaging education
Educational and decision-support tool. **Not a diagnostic device.**

RadGuide takes a user profile (role, expertise, language, reading level, format), a free-text request, an optional
doctor's diagnosis and symptoms, and returns a structured, cited report that the user can refine in a versioned thread.

## The four techniques, and where they live

| Technique | What it does here | Code |
|---|---|---|
| **Prompt engineering** | Fixed system prompt + dynamic profile block + role-specific few-shot example + delimited user input + JSON output schema + internal-only reasoning + refinement template | `prompts/`, `backend/prompt_builder.py` |
| **LangChain / LangGraph** | LCEL chain `ChatPromptTemplate -> LLM -> StrOutputParser`; LangGraph state machine `guard -> classify -> retrieve -> plan_tools -> call_tools -> generate -> check -> finalize` with a regenerate loop on safety failure | `backend/graph.py`, `backend/llm.py` |
| **RAG** | 55 curated knowledge-base topics (including cardiac MRI/CT, stress imaging, valves, aortic dissection, and common fractures) -> embeddings -> Chroma (cosine) -> hybrid retrieval (0.7 semantic + 0.3 keyword + role/modality boosts) with a relevance threshold | `data/knowledge_base.json`, `backend/rag.py` |
| **MCP** | A real MCP server (stdio, JSON-RPC) with 6 tools; the backend is the MCP host/client. The LLM chooses tools via tool-calling (rule-based planner when offline) | `mcp_server/server.py`, `backend/mcp_client.py` |

MCP tools: `match_symptoms`, `get_disease_profile`, `lookup_term`, `followup_interval` (Fleischner-style nodule rules),
`recommend_modality`, `cardiology_followup`.

## Architecture

```
Browser (profile in localStorage) --REST--> FastAPI
   LangGraph:  guard (PHI redaction, emergency check)
            -> classify (intent)
            -> retrieve  ----------> Chroma vector store (RAG)
            -> plan_tools --LLM tool-calling--> MCP client ==stdio==> MCP server (6 tools, symptom dataset profiles)
            -> generate  ----------> LLM (Gemini or Claude) via LangChain LCEL
            -> check (diagnostic-claim filter; regenerate once; withhold if still unsafe)
            -> finalize (cardiology rule, citation filter, limitations, disclaimer)
   SQLite: report versions + feedback   <-- refinements reuse stored RAG/MCP context and full history
```

## Dataset and its limits

`scripts/build_profiles.py` condenses the Kaggle *Diseases and Symptoms* dataset (246,945 rows, 773 diseases, 377 symptoms)
into `data/disease_profiles.json` (symptom prevalence per disease). The raw CSV is not committed.

**Data limitations (shown in every report):** the dataset has limited information. It lists diseases and symptoms, but it does
not explain what a disease is (for example, it does not explain what lymphoma is), and with so little data on symptoms and diseases
RadGuide cannot do more than show patterns. Conditions outside the curated knowledge base are listed as "not explained by the available data".
Dataset matches are co-occurrence patterns only; some rankings look unintuitive because of the dataset itself.

**Cardiology rule:** the `cardiology_followup` tool checks the doctor's diagnosis. If there is no related cardiological intervention,
the report states exactly: **"No cardiologist intervention required."** This is enforced in code, not left to the LLM.

## Front end vs back end

The browser shows only the user experience: profile, question, answer, references, illustrations and refinement. Prompt engineering, LangChain/LangGraph,
RAG and MCP run entirely on the server. Their step-by-step log prints in the server terminal; set `DEBUG_TRACE=true` to include it in API responses while developing.

## Online AI mode (required for accurate answers)

RadGuide is designed to run with a real LLM. The model answers the exact question first, may use well-established general medical knowledge
beyond the knowledge base (each finding is badged *knowledge base* or *general knowledge*), reports its own confidence, and a second
**reviewer pass** re-checks medical accuracy and question match. A deterministic check regenerates answers that drift off-topic or contain
diagnostic claims. At startup the server makes one tiny test call and the status chip (top right) shows **AI connected** or the exact reason it is not (missing key, rejected key, quota, wrong model name, no network). Without a working connection it refuses to answer (HTTP 503) unless `ALLOW_OFFLINE=true` is set for demos.
Use `GEMINI_MODEL=gemini-2.5-pro` or a Claude model for best accuracy.

## Real example scans (CT, MRI, X-ray)

For the specific problem asked about, the model names 2-4 image searches (modality + precise finding, e.g. `scaphoid fracture` CT/MRI/X-ray, `cardiac MRI late gadolinium enhancement`).
The backend (`backend/images.py`) fetches openly licensed teaching images from **Wikimedia Commons**, keeps only images with a free licence and a matching
modality word in the title or description, and the page shows them in CT / MRI / X-ray tabs with author, licence and source link. Results are cached for 6 hours.
These are reference examples, not the user's own scans. Requires an internet connection; if none is found the page says so and links to image libraries.

## Imaging illustrations

Where useful, reports include original labeled schematics (chest X-ray: consolidation, pneumothorax, effusion; chest CT nodule; lumbar disc;
head CT stroke or bleed; fracture; echo four-chamber) plus links to real example scans on Radiopaedia and Wikimedia Commons.
The schematics are illustrations, not patient scans. The model chooses them from a fixed list of keys, so it cannot inject arbitrary markup.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                    # add GOOGLE_API_KEY or ANTHROPIC_API_KEY (optional)
uvicorn backend.main:app --reload                       # open http://127.0.0.1:8000
pytest -q                                               # offline tests
```

- **No API key:** the app refuses to answer (online mode required). With `ALLOW_OFFLINE=true` it runs a demo mode. RAG, MCP tools, safety layer and LangGraph all run; the report is assembled from retrieved
  passages and tool results, and refinements cannot rewrite text.
- **With a key:** Gemini (`GOOGLE_API_KEY`, course default) or Claude (`ANTHROPIC_API_KEY`) drafts, personalizes, translates and refines.
- Rebuild profiles (optional): `python scripts/build_profiles.py Disease_and_symptoms_dataset.csv`.
- Keys live only in `.env` (git-ignored).

## Safety, privacy and ethics

PHI regex redaction before any LLM call; emergency-sign banner; no-diagnosis system rules plus an output filter that regenerates, then withholds,
unsafe drafts; grounded citations with "insufficient information" fallbacks; persistent disclaimer and limitations; only redacted requests are stored.

## Known limitations

Knowledge base (55 topics) is a fallback and grounding aid, not a complete medical reference; its original-text summaries should be verified against the cited societies; the symptom dataset has no
definitions, severity, age or sex; classification uses simple rules; hosted-LLM paths (tool-calling, translation, refinement) need a key and
were exercised in tests only with a fake chat model.
