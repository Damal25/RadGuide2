import os
os.environ.setdefault("ALLOW_OFFLINE", "true")   # tests run without an LLM key
os.environ.setdefault("GOOGLE_API_KEY", "")
os.environ.setdefault("DEBUG_TRACE", "true")
