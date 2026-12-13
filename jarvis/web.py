"""Look things up on the public web so Jarvis is not stuck with training-cutoff answers."""
import html as htmlmod
import re
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from html.parser import HTMLParser
from urllib.parse import parse_qs, quote, unquote, urlparse

import requests

_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_0) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.0 Safari/605.1.15"
)
_HEADERS = {"User-Agent": _UA, "Accept-Language": "en-GB,en;q=0.9", "Accept": "text/html,application/json"}

_SEARCH_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="web-search")
_SEARCH_BUDGET = 4.5
_SOURCE_GRACE = 0.45
_PAGE_BUDGET = 1.25

_SKIP_HOSTS = {
    "duckduckgo.com",
    "google.com",
    "bing.com",
    "facebook.com",
    "instagram.com",
    "x.com",
    "twitter.com",
}


class _LiteParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.results = []
        self._href = None
        self._in_title = False
        self._in_snip = False
        self._title = []
        self._snip = []

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        cls = d.get("class", "")
        href = d.get("href", "")
        if tag == "a" and "result-link" in cls:
            self._href = href
            self._in_title = True
            self._title = []
        elif "result-snippet" in cls:
            self._in_snip = True
            self._snip = []

    def handle_endtag(self, tag):
        if tag == "a" and self._in_title:
            self._in_title = False
            title = _clean("".join(self._title))
            url = _unwrap_ddg(self._href or "")
            if title and url:
                self.results.append({"title": title, "url": url, "snippet": ""})
            self._href = None
        if self._in_snip and tag in {"td", "div", "span", "a"}:
            self._in_snip = False
            snip = _clean("".join(self._snip))
            if snip and self.results and not self.results[-1]["snippet"]:
                self.results[-1]["snippet"] = snip

    def handle_data(self, data):
        if self._in_title:
            self._title.append(data)
        elif self._in_snip:
            self._snip.append(data)


class _TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self._skip = 0
        self._bits = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "svg", "nav", "footer", "header"}:
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript", "svg", "nav", "footer", "header"}:
            self._skip = max(0, self._skip - 1)
        if tag in {"p", "br", "li", "h1", "h2", "h3", "div"} and self._skip == 0:
            self._bits.append("\n")

    def handle_data(self, data):
        if self._skip == 0:
            self._bits.append(data)

    def text(self) -> str:
        raw = _clean(" ".join(self._bits))
        lines = [ln.strip() for ln in re.split(r"\n+", raw)]
        return "\n".join(ln for ln in lines if ln)


def _clean(text: str) -> str:
    text = htmlmod.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _unwrap_ddg(href: str) -> str:
    if not href:
        return ""
    href = htmlmod.unescape(href)
    if href.startswith("//"):
        href = "https:" + href
    parsed = urlparse(href)
    qs = parse_qs(parsed.query)
    if "uddg" in qs:
        return unquote(qs["uddg"][0])
    return href


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower().lstrip("www.")
    except Exception:
        return ""


def _get(url: str, timeout: float = 6, **kwargs):
    headers = dict(_HEADERS)
    headers.update(kwargs.pop("headers", {}))
    return requests.get(url, timeout=timeout, allow_redirects=True, headers=headers, **kwargs)


def _ddg_html(query: str):
    r = _get("https://html.duckduckgo.com/html/", params={"q": query}, timeout=4)
    r.raise_for_status()
    out = []
    seen = set()
    for m in re.finditer(
        r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?'
        r'class="result__snippet"[^>]*>(.*?)</(?:a|td|div)',
        r.text,
        re.I | re.S,
    ):
        url = _unwrap_ddg(htmlmod.unescape(m.group(1)))
        title = _clean(m.group(2))
        snippet = _clean(m.group(3))
        host = _host(url)
        if not url.startswith("http") or host in _SKIP_HOSTS or url in seen or not title:
            continue
        seen.add(url)
        out.append({"title": title, "url": url, "snippet": snippet})
        if len(out) >= 6:
            break
    return out


def _ddg_lite(query: str):
    r = _get("https://lite.duckduckgo.com/lite/", params={"q": query}, timeout=4)
    r.raise_for_status()
    parser = _LiteParser()
    parser.feed(r.text)
    out = []
    seen = set()
    for item in parser.results:
        url = item["url"]
        host = _host(url)
        if not url.startswith("http") or host in _SKIP_HOSTS or url in seen:
            continue
        seen.add(url)
        out.append(item)
        if len(out) >= 5:
            break
    return out


def _ddg_instant(query: str) -> str:
    r = _get(
        "https://api.duckduckgo.com/",
        params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
        timeout=4,
        headers={"Accept": "application/json"},
    )
    r.raise_for_status()
    data = r.json()
    bits = []
    abstract = (data.get("AbstractText") or "").strip()
    source = (data.get("AbstractSource") or "").strip()
    if abstract:
        bits.append(f"{source + ': ' if source else ''}{abstract}")
    for key in ("Answer", "Definition"):
        val = (data.get(key) or "").strip()
        if val:
            bits.append(val)
    heading = (data.get("Heading") or "").strip()
    infobox = data.get("Infobox") or {}
    content = infobox.get("content") if isinstance(infobox, dict) else None
    if heading and isinstance(content, list):
        facts = []
        for row in content[:8]:
            if not isinstance(row, dict):
                continue
            label = row.get("label") or ""
            value = row.get("value")
            if isinstance(value, dict):
                value = value.get("text") or ""
            if label and value:
                facts.append(f"{label}: {value}")
        if facts:
            bits.append(heading + " — " + "; ".join(facts))
    for topic in (data.get("RelatedTopics") or [])[:3]:
        if isinstance(topic, dict) and topic.get("Text"):
            bits.append(topic["Text"])
    return " ".join(bits)[:1500]


def _wiki_plain(text: str) -> str:
    text = re.sub(r"<ref[^>]*>.*?</ref>", " ", text or "", flags=re.S)
    text = re.sub(r"<ref[^>]*/>", " ", text)
    text = re.sub(r"\{\{[^{}]*\}\}", " ", text)
    text = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", text)
    text = text.replace("'''", "").replace("''", "")
    return _clean(text)


def _infobox(title: str) -> str:
    """The current holder lives in the infobox, not the opening paragraph."""
    r = _get(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "titles": title,
            "prop": "revisions",
            "rvslots": "main",
            "rvprop": "content",
            "rvsection": 0,
            "format": "json",
        },
        timeout=4,
        headers={"Accept": "application/json"},
    )
    if r.status_code != 200:
        return ""
    pages = ((r.json() or {}).get("query") or {}).get("pages") or {}
    if not pages:
        return ""
    rev = (next(iter(pages.values())).get("revisions") or [{}])[0]
    wt = ((rev.get("slots") or {}).get("main") or {}).get("*") or ""
    bits = []
    for key in ("incumbent", "incumbent_since", "officeholder", "monarch", "leader"):
        m = re.search(rf"\|\s*{key}\s*=\s*(.+)", wt)
        if not m:
            continue
        val = _wiki_plain(m.group(1))
        if val and val.lower() not in {"none", "n/a", "vacant"}:
            bits.append(f"{key.replace('_', ' ')}: {val}")
    return "; ".join(bits)


def _wikipedia(query: str) -> str:
    r = _get(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": 4,
            "format": "json",
            "utf8": 1,
        },
        timeout=4,
        headers={"Accept": "application/json"},
    )
    r.raise_for_status()
    hits = (((r.json() or {}).get("query") or {}).get("search") or [])
    titles = [(h.get("title") or "").strip() for h in hits]
    titles = [t for t in titles if t]
    if not titles:
        return ""
    title = next((t for t in titles if not t.lower().startswith("list of")), titles[0])
    slug = quote(title.replace(" ", "_"), safe="()_,:-")
    s = _get(
        f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}",
        timeout=4,
        headers={"Accept": "application/json"},
    )
    extract = ""
    if s.status_code == 200:
        extract = (s.json().get("extract") or "").strip()
    facts = _infobox(title)
    if not extract and not facts:
        return ""
    body = extract
    if facts:
        body = f"{facts}. {body}".strip()
    return f"Wikipedia ({title}): {body}"


def _page_text(url: str, limit: int = 1400) -> str:
    try:
        r = _get(url, timeout=9)
        ctype = (r.headers.get("Content-Type") or "").lower()
        if r.status_code >= 400:
            return ""
        if ctype and "html" not in ctype and "xml" not in ctype and "text/" not in ctype:
            return ""
        parser = _TextParser()
        parser.feed(r.text[:200_000])
        return parser.text()[:limit]
    except Exception:
        return ""


def _search_query(query: str) -> str:
    q = query.strip()
    q = re.sub(
        r"^(please\s+)?(?:who|what)\s+the\s+(.+?)\s+(?:is|was|are)\b",
        r"\2",
        q,
        flags=re.I,
    )
    q = re.sub(
        r"^(please\s+)?(who|what|when|where|why|how|which)\s+(is|are|was|were|did|does|'s)\s+",
        "",
        q,
        flags=re.I,
    )
    q = re.sub(r"\b(current|currently|right now|today)\b", " ", q, flags=re.I)
    q = re.sub(r"\s+", " ", q).strip(" ?.")
    return q or query


def search_web(query: str = "", url: str = "") -> str:
    """Search the public web, or read a specific URL, and return a short digest."""
    query = (query or "").strip()
    url = (url or "").strip()
    if url:
        body = _page_text(url, limit=2200)
        if not body:
            return f"I could not read {url}."
        return f"From {url}: {body}"
    if not query:
        return "What should I look up?"

    lookup = _search_query(query)
    parts = []
    results = {}
    jobs = {
        _SEARCH_POOL.submit(_wikipedia, lookup): "wiki",
        _SEARCH_POOL.submit(_ddg_instant, lookup): "instant",
        _SEARCH_POOL.submit(_ddg_lite, query): "lite",
        _SEARCH_POOL.submit(_ddg_html, query): "html",
    }
    pending = set(jobs)
    deadline = time.monotonic() + _SEARCH_BUDGET
    while pending:
        done, pending = wait(pending, timeout=max(0, deadline - time.monotonic()),
                             return_when=FIRST_COMPLETED)
        if not done:
            break
        for job in done:
            try:
                value = job.result()
            except Exception:
                continue
            if not value:
                continue
            kind = jobs[job]
            if kind == "wiki":
                parts.append(value)
            elif kind == "instant":
                parts.append("Instant answer: " + value)
            else:
                for item in value:
                    current = results.get(item["url"])
                    if current is None or len(item.get("snippet", "")) > len(current.get("snippet", "")):
                        results[item["url"]] = item
        if sum(bool(item.get("snippet")) for item in results.values()) >= 3:
            deadline = min(deadline, time.monotonic() + _SOURCE_GRACE)
    for job in pending:
        job.cancel()

    def rank(item):
        host = _host(item["url"])
        return (host != "apple.com" and not host.endswith(".apple.com"),
                "sidecar" not in item["title"].lower())

    selected = sorted(results.values(), key=rank)[:4]
    snippets = sum(bool(item.get("snippet")) for item in selected)
    pages = {}
    if snippets < 3:
        pages = {_SEARCH_POOL.submit(_page_text, item["url"], 1600): item["url"]
                 for item in selected if not item.get("snippet")}
    done, pending = wait(pages, timeout=_PAGE_BUDGET)
    bodies = {}
    for job in done:
        try:
            bodies[pages[job]] = job.result()
        except Exception:
            pass
    for job in pending:
        job.cancel()
    for item in selected:
        chunk = bodies.get(item["url"]) or item.get("snippet")
        if chunk:
            parts.append(f"From {item['title']}: {chunk[:1200]}")
    text = "\n\n".join(parts).strip()
    if not text:
        return f"No useful web results for {query}."
    return text[:4500]
