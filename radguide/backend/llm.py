"""LLM provider selection + startup connection check. Returns (name, None) when no usable key is present."""
import asyncio, os, time
from functools import lru_cache
from . import config

STATUS = {"state": "none", "detail": "No API key found. Add GOOGLE_API_KEY or ANTHROPIC_API_KEY to the .env file in the radguide folder.", "checked": 0.0}


def friendly(e: Exception) -> str:
    t = f"{type(e).__name__} {e}".lower()
    if any(x in t for x in ("api key", "api_key", "401", "403", "permission", "unauthenticated", "invalid x-api-key", "authentication")):
        return "The AI provider rejected the API key. Create a new key (Gemini: aistudio.google.com/app/apikey), paste it into .env after GOOGLE_API_KEY=, save and restart."
    if any(x in t for x in ("429", "quota", "resource_exhausted", "rate limit", "overloaded")):
        return "The AI provider reported a quota or rate limit. Wait a minute and try again, or use another key or model."
    if any(x in t for x in ("404", "not found", "model")) and "model" in t:
        return "The configured model name is not available for this key. Set GEMINI_MODEL=gemini-2.5-flash (or ANTHROPIC_MODEL) in .env."
    if any(x in t for x in ("timeout", "connect", "network", "resolve")):
        return "Could not reach the AI provider. Check your internet connection, VPN or firewall."
    return f"The AI service returned an error: {str(e)[:180]}"


def get_llm():
    r = _build()
    if r[1] is not None and STATUS["state"] == "none":
        STATUS.update(state="checking", detail="Checking the AI connection…")
    return r


@lru_cache(maxsize=1)
def _build():
    p = config.LLM_PROVIDER
    errors = []
    for name in ("gemini", "anthropic"):
        if p not in ("auto", name):
            continue
        try:
            if name == "gemini" and os.getenv("GOOGLE_API_KEY"):
                from langchain_google_genai import ChatGoogleGenerativeAI
                return "gemini", ChatGoogleGenerativeAI(model=config.GEMINI_MODEL, google_api_key=os.environ["GOOGLE_API_KEY"], temperature=0.1, max_output_tokens=8192)
            if name == "anthropic" and os.getenv("ANTHROPIC_API_KEY"):
                from langchain_anthropic import ChatAnthropic
                return "anthropic", ChatAnthropic(model=config.ANTHROPIC_MODEL, api_key=os.environ["ANTHROPIC_API_KEY"], temperature=0.1, max_tokens=4000)
        except Exception as e:
            errors.append(f"{name}: {e}")
    if errors:
        STATUS.update(state="error", detail="Could not start the AI client. " + "; ".join(errors)[:200])
    return "offline", None


async def probe(force: bool = False):
    """Make one tiny real call so a bad key, quota or model name is reported clearly instead of a silent 'offline'."""
    name, llm = get_llm()
    if llm is None:
        return STATUS
    if not force and STATUS["state"] == "ready":
        return STATUS
    if time.time() - STATUS["checked"] < 8 and STATUS["state"] == "error":
        return STATUS
    try:
        await asyncio.wait_for(llm.ainvoke("Reply with the single word OK."), 20)
        STATUS.update(state="ready", detail="")
    except Exception as e:
        STATUS.update(state="error", detail=friendly(e))
        print(f"[RadGuide] AI connection check failed: {STATUS['detail']}")
    else:
        print("[RadGuide] AI connection OK")
    STATUS["checked"] = time.time()
    return STATUS
