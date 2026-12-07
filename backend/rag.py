"""RAG: chunk -> embed -> Chroma vector store -> hybrid (semantic + keyword) retrieval with metadata boosts."""
import json, os, re, hashlib
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_chroma import Chroma
from sklearn.feature_extraction.text import HashingVectorizer
from . import config


class LocalHashingEmbeddings(Embeddings):
    """Dependency-free embeddings (hashed word 1-2grams, L2-normalised) so RAG works with no API key."""
    def __init__(self):
        self.v = HashingVectorizer(n_features=2048, alternate_sign=False, norm="l2",
                                   ngram_range=(1, 2), stop_words="english")

    def embed_documents(self, texts):
        return self.v.transform(texts).toarray().tolist()

    def embed_query(self, text):
        return self.embed_documents([text])[0]


def get_embeddings():
    if config.EMBED_PROVIDER == "gemini" and os.getenv("GOOGLE_API_KEY"):  # opt-in; local embeddings are the default
        try:
            from langchain_google_genai import GoogleGenerativeAIEmbeddings
            return "gemini", GoogleGenerativeAIEmbeddings(model="models/gemini-embedding-001")
        except Exception as e:
            print("Gemini embeddings unavailable:", e)
    return "local", LocalHashingEmbeddings()


STOP = set("the a an and or of to in for on with is are what does mean my me i it this that how which about say report result results scan imaging doctor tell know need can you please explain look looks used use safe have has get was were will would could should there their they them been being from into than then also very just like".split())
_store = None


def _kb_docs():
    kb = json.loads((config.DATA / "knowledge_base.json").read_text())
    splitter = RecursiveCharacterTextSplitter(chunk_size=900, chunk_overlap=120)  # ~300-500 tokens
    docs = []
    for d in kb:
        for i, chunk in enumerate(splitter.split_text(d["text"])):
            docs.append(Document(page_content=f'{d["title"]}. {chunk} Keywords: {", ".join(d.get("tags", []))}', id=f'{d["id"]}#{i}', metadata={
                "kb_id": d["id"], "title": d["title"], "source": d["source"], "chunk": chunk, "visual": d.get("visual", ""), "img": json.dumps(d.get("img", [])),
                "modality": ",".join(d["modality"]), "audience": d["audience"]}))
    return docs, hashlib.md5(json.dumps(kb).encode()).hexdigest()[:8]


def get_store():
    global _store
    if _store is None:
        name, emb = get_embeddings()
        docs, h = _kb_docs()
        def build(nm, em):
            st = Chroma(collection_name=f"radguide_{nm}_{h}", embedding_function=em,
                        persist_directory=str(config.CHROMA_DIR), collection_metadata={"hnsw:space": "cosine"})
            if st._collection.count() == 0:
                st.add_documents(docs, ids=[d.id for d in docs])
            st.embed_name = nm
            return st
        try:
            _store = build(name, emb)
        except Exception as e:  # e.g. bad key / no network for remote embeddings -> never block startup
            print("Embeddings fallback to local:", str(e)[:120])
            _store = build("local", LocalHashingEmbeddings())
    return _store


def _stem(w):
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w


def _tokens(t):
    return {_stem(w) for w in re.findall(r"[a-z0-9\-/]+", t.lower()) if len(w) > 2 and w not in STOP}


def retrieve(query: str, role: str = "", modalities=None, k: int = 4, min_score: float = 0.12):
    """Hybrid retrieval: 0.7 * cosine similarity + 0.3 * keyword overlap, then metadata boosts."""
    modalities = [m.lower() for m in (modalities or [])]
    store = get_store()
    hits = store.similarity_search_with_score(query, k=10)  # cosine distance
    q = _tokens(query)
    out = []
    for doc, dist in hits:
        sem = max(0.0, 1 - dist)
        kw = len(q & _tokens(doc.page_content + " " + doc.metadata["title"])) / max(len(q), 1)
        score = 0.7 * sem + 0.3 * kw
        mods = [m for m in doc.metadata["modality"].split(",") if m]
        if modalities and any(m in mods for m in modalities):
            score += 0.08
        if doc.metadata["audience"] in ("all", {"patient": "patient", "student": "all", "clinician": "clinician"}.get(role, "all")):
            score += 0.03
        out.append({"id": doc.metadata["kb_id"], "title": doc.metadata["title"], "source": doc.metadata["source"],
                    "text": doc.metadata["chunk"], "visual": doc.metadata["visual"], "img": json.loads(doc.metadata.get("img", "[]")), "score": round(score, 3), "semantic": round(sem, 3), "keyword": round(kw, 3)})
    out = sorted(out, key=lambda x: -x["score"])
    return [o for o in out if o["score"] >= min_score][:k]
