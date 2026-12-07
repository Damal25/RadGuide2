"""Real example scans for teaching: searches Wikimedia Commons (openly licensed images) and returns
thumbnails with author + licence attribution. These are reference examples of a condition, never the user's own scans."""
import asyncio, html, re, time
import httpx

API = "https://commons.wikimedia.org/w/api.php"
HEADERS = {"User-Agent": "RadGuide/1.0 (educational medical-imaging project; https://github.com/Damal25)"}
LABEL = {"ct": "CT", "mri": "MRI", "xray": "X-ray", "ultrasound": "Ultrasound", "echo": "Echo"}
ORDER = ["ct", "mri", "xray", "echo", "ultrasound"]
WORD = {"ct": "CT", "mri": "MRI", "xray": "radiograph", "ultrasound": "ultrasound", "echo": "echocardiogram"}
KEYS = {"ct": ("ct", "computed tomograph", "cta", "tomograph"), "mri": ("mri", "magnetic resonance", "t1", "t2", "flair", "dwi", "lge", "cmr", "stir"),
        "xray": ("x-ray", "xray", "radiograph", "roentgen", "plain film", "cxr", "mammogra", "dexa", "angiogra", "xr "),
        "ultrasound": ("ultrasound", "sonogra", "doppler", "usg", "echo"), "echo": ("echo", "doppler", "ultrasound", "sonogra", "tte", "tee")}
FREE = ("cc", "public domain", "pd", "gfdl", "attribution")
_cache: dict = {}
TTL = 6 * 3600


def _clean(s: str, n: int = 160) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()[:n]


def _mentions(text: str, modality: str) -> bool:
    """Whole-word match so 'ct' does not match inside 'fracture'; longer stems may match as prefixes."""
    for k in KEYS.get(modality, ()):
        pat = r"(?<![a-z0-9])" + re.escape(k.strip()) + (r"(?![a-z0-9])" if len(k.strip()) <= 4 else "")
        if re.search(pat, text):
            return True
    return False


def parse(data: dict, modality: str, limit: int = 4):
    pages = data.get("query", {}).get("pages", [])
    pages = list(pages.values()) if isinstance(pages, dict) else pages
    out = []
    for p in sorted(pages, key=lambda x: x.get("index", 999)):
        info = (p.get("imageinfo") or [{}])[0]
        if info.get("mime") not in ("image/jpeg", "image/png", "image/gif", "image/webp"):
            continue
        thumb = info.get("thumburl") or info.get("url") or ""
        if not thumb.startswith("https://upload.wikimedia.org/"):
            continue
        meta = info.get("extmetadata") or {}
        val = lambda k: (meta.get(k) or {}).get("value", "")
        lic = _clean(val("LicenseShortName"), 40)
        if not lic or not any(f in lic.lower() for f in FREE):
            continue
        title = re.sub(r"\.(jpe?g|png|gif|webp)$", "", (p.get("title") or "").removeprefix("File:"), flags=re.I).replace("_", " ")
        desc = _clean(val("ImageDescription"))
        text = (title + " " + desc).lower()
        if not _mentions(text, modality):
            continue
        out.append({"title": title[:110], "thumb": thumb, "page": info.get("descriptionurl", ""), "license": lic,
                    "artist": _clean(val("Artist"), 70) or "Unknown author", "description": desc})
        if len(out) >= limit:
            break
    return out


async def fetch_json(params: dict) -> dict:
    async with httpx.AsyncClient(timeout=9, headers=HEADERS) as c:
        r = await c.get(API, params=params)
        r.raise_for_status()
        return r.json()


async def search(modality: str, query: str, limit: int = 4):
    q = query.strip()[:90]
    if not _mentions(q.lower(), modality):
        q = f"{q} {WORD[modality]}"
    key = (modality, q.lower())
    if key in _cache and time.time() - _cache[key][0] < TTL:
        return _cache[key][1], True
    data = await fetch_json({"action": "query", "format": "json", "formatversion": "2", "generator": "search", "gsrsearch": f"{q} filetype:bitmap",
                             "gsrnamespace": "6", "gsrlimit": "20", "prop": "imageinfo", "iiprop": "url|mime|extmetadata", "iiurlwidth": "640",
                             "iiextmetadatafilter": "ImageDescription|Artist|LicenseShortName"})
    res = parse(data, modality, limit)
    _cache[key] = (time.time(), res)
    return res, True


async def gallery(queries: list):
    """queries: [{"modality": "ct", "query": "scaphoid fracture"}] (max 4). Returns groups ordered CT, MRI, X-ray, echo, ultrasound."""
    qs = [q for q in queries if isinstance(q, dict) and q.get("modality") in LABEL and str(q.get("query", "")).strip()][:4]
    results = await asyncio.gather(*(search(q["modality"], q["query"]) for q in qs), return_exceptions=True)
    groups, seen, reached = {}, set(), False
    for q, r in zip(qs, results):
        if isinstance(r, Exception):
            continue
        reached = True
        for im in r[0]:
            if im["page"] in seen:
                continue
            seen.add(im["page"])
            groups.setdefault(q["modality"], []).append(im)
    return {"reached": reached, "groups": [{"modality": m, "label": LABEL[m], "images": groups[m][:4]} for m in ORDER if m in groups]}
