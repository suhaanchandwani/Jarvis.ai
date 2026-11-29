"""Fetch a picture from the public web and show it on the overlay."""
import os
import re
import tempfile
from urllib.parse import quote, urlparse

from .web import _get

_emit = None
LAST_PATH = ""
LAST_QUERY = ""


def attach(emit=None):
    global _emit
    _emit = emit


def _subject(query: str) -> str:
    q = re.sub(
        r"\b(images?|pictures?|photos?|pics?|of|a|an|the|some|please)\b",
        " ",
        query or "",
        flags=re.I,
    )
    return re.sub(r"\s+", " ", q).strip(" .")


def _wiki_image(query: str):
    r = _get(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": 4,
            "format": "json",
        },
        timeout=8,
        headers={"Accept": "application/json"},
    )
    if r.status_code != 200:
        return "", ""
    hits = (((r.json() or {}).get("query") or {}).get("search") or [])
    titles = [((h.get("title") or "").strip()) for h in hits]
    titles = [t for t in titles if t and not t.lower().startswith("list of")]
    for title in titles[:3]:
        slug = quote(title.replace(" ", "_"), safe="()_,:-")
        s = _get(
            f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}",
            timeout=8,
            headers={"Accept": "application/json"},
        )
        if s.status_code != 200:
            continue
        data = s.json() or {}
        src = (data.get("originalimage") or data.get("thumbnail") or {}).get("source") or ""
        if src.startswith("https://"):
            return src, (data.get("title") or title)
    return "", ""


def _openverse_image(query: str):
    try:
        r = _get(
            "https://api.openverse.engineering/v1/images/",
            params={"q": query, "page_size": 12, "license_type": "commercial,modification"},
            timeout=12,
            headers={"Accept": "application/json"},
        )
        if r.status_code != 200:
            return "", ""
        for hit in (r.json() or {}).get("results") or []:
            url = (hit.get("url") or "").strip()
            if not url.startswith("https://"):
                continue
            title = (hit.get("title") or query or "Image").strip()
            mime = (hit.get("mime_type") or "").lower()
            if mime and "image" not in mime:
                continue
            return url, title
    except Exception:
        pass
    return "", ""


def _commons_image(query: str):
    r = _get(
        "https://commons.wikimedia.org/w/api.php",
        params={
            "action": "query",
            "generator": "search",
            "gsrsearch": query,
            "gsrnamespace": 6,
            "gsrlimit": 8,
            "prop": "imageinfo",
            "iiprop": "url|mime|size",
            "iiurlwidth": 1400,
            "format": "json",
        },
        timeout=10,
        headers={"Accept": "application/json"},
    )
    if r.status_code != 200:
        return "", ""
    pages = ((r.json() or {}).get("query") or {}).get("pages") or {}
    if not isinstance(pages, dict):
        return "", ""
    for page in pages.values():
        info = (page.get("imageinfo") or [{}])[0]
        mime = (info.get("mime") or "").lower()
        if mime not in {"image/jpeg", "image/png", "image/webp"}:
            continue
        src = info.get("thumburl") or info.get("url") or ""
        if not src.startswith("https://"):
            continue
        title = re.sub(r"^File:", "", page.get("title") or "Image")
        title = re.sub(r"\.[A-Za-z0-9]{2,4}$", "", title).replace("_", " ")
        return src, title
    return "", ""


def _save(url: str, subject: str) -> str:
    r = _get(url, timeout=20)
    if r.status_code >= 400 or not r.content:
        return ""
    ctype = (r.headers.get("Content-Type") or "").lower()
    if "png" in ctype:
        ext = ".png"
    elif "webp" in ctype:
        ext = ".webp"
    else:
        path = urlparse(url).path.lower()
        ext = ".png" if path.endswith(".png") else ".jpg"
    safe = re.sub(r"[^a-z0-9]+", "-", (subject or "photo").lower()).strip("-")[:40] or "photo"
    dest = os.path.join(tempfile.gettempdir(), f"jarvis-{safe}{ext}")
    with open(dest, "wb") as f:
        f.write(r.content)
    return dest


def resolve_file(query: str = ""):
    """Find a picture and write it to disk. Returns (path, caption) or ('', '')."""
    global LAST_PATH, LAST_QUERY
    raw = (query or "").strip()
    subject = _subject(raw) if raw.lower() not in {"this", "that", "it", "last"} else raw.lower()
    if subject in {"this", "that", "it", "last", ""}:
        if LAST_PATH and os.path.isfile(LAST_PATH):
            return LAST_PATH, LAST_QUERY or "photo"
        return "", ""
    url, caption = "", ""
    queries = [subject, f"{subject} photograph"]
    if " " in subject:
        words = subject.split()
        if len(words) > 1:
            queries.append(" ".join(words[-2:]))
    try:
        for q in queries:
            url, caption = _wiki_image(q)
            if url:
                break
        if not url:
            for q in queries:
                url, caption = _commons_image(q)
                if url:
                    break
        if not url:
            for q in queries:
                url, caption = _openverse_image(q)
                if url:
                    break
    except Exception:
        url = ""
    if not url:
        return "", ""
    path = _save(url, subject)
    if not path:
        return "", ""
    LAST_PATH, LAST_QUERY = path, caption or subject
    if _emit is not None:
        try:
            _emit(type="image", url=url, caption=caption or subject)
        except Exception:
            pass
    return path, caption or subject


def show_image(query: str = "") -> str:
    subject = _subject(query)
    if not subject:
        return "Of what?"
    path, caption = resolve_file(subject)
    if not path:
        return f"I couldn't find a picture of {subject}."
    return "Here."
