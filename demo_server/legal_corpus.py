"""Private, provenance-aware article-level legal corpus for EHS review.

This database is distinct from the report's 82 bibliographic source leads.
Official-origin pages are collected for research, NOT self-certified as
current/applicable laws. Technical standards require separately licensed text.
No model calls, external uploads, or customer document storage occur here.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
import json
import os
import re
import sqlite3
import unicodedata

_ALLOWED_DOMAINS = (
    "gov.cn", "npc.gov.cn", "moj.gov.cn", "mem.gov.cn",
    "samr.gov.cn", "shanxi.gov.cn", "moe.gov.cn",
    "119.gov.cn", "miit.gov.cn",
)
_ARTICLE = re.compile(r"^\s*第?\s*([零〇一二两三四五六七八九十百千]{1,9})\s*条")
_HEADINGS = re.compile(r"^第[一二三四五六七八九十百千]+[章节]|^附[则录]|^目\s*录")
_STOP = {"安全", "生产", "要求", "标准", "规范", "有关", "检查", "现场", "设备", "问题", "规定"}

def db_path() -> Path:
    override = os.environ.get("EHS_OFFICIAL_LAW_DB", "").strip()
    if override:
        return Path(override).expanduser()
    app = os.environ.get("LOCALAPPDATA", "").strip()
    root = Path(app) if app else Path.home() / ".local" / "share"
    return root / "EHSInspectorAgent" / "rag" / "official_laws.sqlite3"

def _db() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000")
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS documents(
        doc_id TEXT PRIMARY KEY, title TEXT NOT NULL, category TEXT NOT NULL,
        issuing_body TEXT NOT NULL, jurisdiction TEXT NOT NULL,
        effective_from TEXT NOT NULL, effective_to TEXT,
        official_url TEXT NOT NULL, source_sha256 TEXT NOT NULL,
        retrieved_at TEXT NOT NULL, provenance TEXT NOT NULL,
        review_status TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS clauses(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        doc_id TEXT NOT NULL REFERENCES documents(doc_id),
        article_no INTEGER NOT NULL, article_label TEXT NOT NULL,
        heading TEXT, body TEXT NOT NULL, body_sha256 TEXT NOT NULL,
        UNIQUE(doc_id, article_no)
    );
    CREATE INDEX IF NOT EXISTS idx_law_clause_doc ON clauses(doc_id);
    """)
    try:
        conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS clauses_fts USING fts5(doc_id UNINDEXED, title, body, tokenize='trigram')")
    except sqlite3.OperationalError:
        pass  # LIKE fallback remains available on older SQLite builds.
    conn.commit()
    return conn

def _han_number(s: str) -> int:
    digits = {"零":0,"〇":0,"一":1,"二":2,"两":2,"三":3,"四":4,
              "五":5,"六":6,"七":7,"八":8,"九":9}
    total = 0
    segment = 0
    for c in s:
        if c in digits:
            segment = digits[c]
        elif c in ("十","百","千"):
            total += (segment or 1) * {"十":10,"百":100,"千":1000}[c]
            segment = 0
        else:
            raise ValueError("Unknown article number")
    return total + segment

def _compact(t: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", t or "")).strip()

def _lines_from_html(content: bytes) -> list[str]:
    from lxml import html
    # lxml detects meta charset in official government site HTML.
    doc = html.fromstring(content)
    for el in doc.xpath("//script | //style | //nav | //footer | //form | //noscript"):
        el.drop_tree()
    candidates = []
    for node in doc.xpath("//body | //main | //article | //section | //div"):
        blocks = node.xpath(".//p | .//h1 | .//h2 | .//h3 | .//h4 | .//li")
        if len(blocks) < 7:
            continue
        lines = []
        for block in blocks:
            # Avoid nested paragraphs and hidden advertising blocks.
            txt = _compact("".join(block.itertext()))
            if txt and len(txt) < 20000:
                lines.append(txt)
        articles = []
        for x in lines:
            match = _ARTICLE.match(x)
            if match:
                articles.append(_han_number(match.group(1)))
        unique = set(articles)
        if len(unique) < 4:
            continue
        duplicated = len(articles) - len(unique)
        if 1 not in unique:
            continue
        candidates.append((len(unique), -duplicated, -sum(len(x) for x in lines), lines))
    if not candidates:
        raise ValueError("Cannot identify government HTML article body")
    candidates.sort(key=lambda x: x[:3], reverse=True)
    return candidates[0][3]

def _extract(content: bytes, title: str, *, min_articles: int) -> list[dict]:
    lines = _lines_from_html(content)
    from lxml import html
    full = html.fromstring(content).text_content()
    plain_title = re.sub(r"\s+", "", title)
    if plain_title not in re.sub(r"\s+", "", full):
        raise ValueError("Official page does not contain the expected document title: " + title)
    articles = []
    current = None
    chapter = ""
    for line in lines:
        if _HEADINGS.match(line) and len(line) < 100:
            chapter = line
        match = _ARTICLE.match(line)
        if match:
            number = _han_number(match.group(1))
            if current:
                articles.append(current)
            current = {"number": number, "label": "第" + match.group(1) + "条",
                       "heading": chapter, "body": line}
        elif current:
            current["body"] += "\n" + line
    if current:
        articles.append(current)
    ordered = []
    seen = set()
    for a in articles:
        if a["number"] not in seen:
            ordered.append(a)
            seen.add(a["number"])
    nums = [a["number"] for a in ordered]
    if (len(ordered) < min_articles or not nums or nums[0] != 1
            or nums != list(range(1, max(nums) + 1))
            or len(ordered) > 600):
        raise ValueError("Clause numbering incomplete/duplicated: " + title
                         + " count=" + str(len(ordered))
                         + " first=" + str(nums[:4]) + " last=" + str(nums[-4:]))
    return ordered

def _validate_source(source: dict) -> None:
    required = ("id","title","category","issuing_body","jurisdiction",
                "effective_from","official_url","min_articles")
    if any(not source.get(k) for k in required):
        raise ValueError("Manifest entry misses required metadata")
    url = urlsplit(str(source["official_url"]))
    host = (url.hostname or "").lower()
    if url.scheme != "https" or not any(host == x or host.endswith("." + x)
                                       for x in _ALLOWED_DOMAINS):
        raise ValueError("Not an approved HTTPS government domain")
    date.fromisoformat(source["effective_from"])
    if source.get("effective_to"):
        date.fromisoformat(source["effective_to"])
    if not 2 <= int(source["min_articles"]) <= 600:
        raise ValueError("Invalid minimum article count")

def import_source(source: dict, *, proxy: str | None = None) -> dict:
    """Fetch approved government URL; refuse partial HTML and nonsequential text.

    Use an official publisher's published version only. Import never marks the
    clauses human-verified/currently applicable.
    """
    import requests
    _validate_source(source)
    proxies = {"http": proxy, "https": proxy} if proxy else None
    response = requests.get(source["official_url"], timeout=(12,40), proxies=proxies,
                            headers={"User-Agent":"EHSInspector-legal-source-import/0.1",
                                     "Accept":"text/html"})
    response.raise_for_status()
    redirect_url = urlsplit(response.url)
    host = (redirect_url.hostname or "").lower()
    if redirect_url.scheme != "https" or not any(host == x or host.endswith("." + x)
                        for x in _ALLOWED_DOMAINS):
        raise ValueError("Government source redirected to unapproved host")
    if len(response.content) > 8_000_000 or len(response.content) < 1000:
        raise ValueError("Unexpected government page size")
    page = response.content
    entries = _extract(page, source["title"], min_articles=int(source["min_articles"]))
    identity = source["id"]
    digest = sha256(page).hexdigest()
    with _db() as conn:
        conn.execute("""INSERT INTO documents
            (doc_id,title,category,issuing_body,jurisdiction,effective_from,
             effective_to,official_url,source_sha256,retrieved_at,provenance,review_status)
             VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
             ON CONFLICT(doc_id) DO UPDATE SET
             title=excluded.title,category=excluded.category,
             issuing_body=excluded.issuing_body,jurisdiction=excluded.jurisdiction,
             effective_from=excluded.effective_from,effective_to=excluded.effective_to,
             official_url=excluded.official_url,source_sha256=excluded.source_sha256,
             retrieved_at=excluded.retrieved_at,provenance=excluded.provenance,
             review_status=excluded.review_status""",
             (identity,source["title"],source["category"],source["issuing_body"],
              source["jurisdiction"],source["effective_from"],source.get("effective_to"),
              response.url,digest,datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "OFFICIAL_GOV_SITE_FETCHED","AWAITING_HUMAN_LEGAL_REVIEW"))
        # Avoid collisions between old row IDs and FTS ids during refresh.
        try:
            old = [row[0] for row in conn.execute(
                "SELECT id FROM clauses WHERE doc_id=?", (identity,))]
            conn.executemany("DELETE FROM clauses_fts WHERE rowid=?", ((id_,) for id_ in old))
        except sqlite3.OperationalError:
            pass
        conn.execute("DELETE FROM clauses WHERE doc_id=?", (identity,))
        for x in entries:
            cur = conn.execute("""INSERT INTO clauses(doc_id,article_no,article_label,
                             heading,body,body_sha256) VALUES (?,?,?,?,?,?)""",
                        (identity,x["number"],x["label"],x["heading"],x["body"],
                         sha256(x["body"].encode("utf-8")).hexdigest()))
            try:
                conn.execute("INSERT INTO clauses_fts(rowid,doc_id,title,body) VALUES(?,?,?,?)",
                             (cur.lastrowid, identity,source["title"],x["body"]))
            except sqlite3.OperationalError:
                pass
    return {"document": source["title"], "articles":len(entries),
            "source":response.url, "provenance":"OFFICIAL_GOV_SITE_FETCHED",
            "verification":"AWAITING_HUMAN_LEGAL_REVIEW"}

def corpus_status() -> dict:
    if not db_path().is_file():
        return {"ready":False,"documents_count":0,"articles_count":0,
                "review_status":"NOT_LOADED"}
    try:
        with _db() as conn:
            docs=conn.execute("SELECT count(*) FROM documents").fetchone()[0]
            count=conn.execute("SELECT count(*) FROM clauses").fetchone()[0]
            return {"ready":count>0,"documents_count":docs,"articles_count":count,
                    "review_status":"AWAITING_HUMAN_LEGAL_REVIEW",
                    "source_type":"GOVERNMENT_PUBLISHED_FULL_TEXT"}
    except (sqlite3.Error,OSError):
        return {"ready":False,"documents_count":0,"articles_count":0,
                "review_status":"DATABASE_UNAVAILABLE"}

def search_articles(query: str, *, limit: int = 6,
                    on_date: str | None = None,
                    jurisdiction: str = "山西") -> list[dict]:
    """Retrieve article-level text; do not infer legal applicability.

    The caller receives full local article text for review. Model payloads
    should be separately truncated and always carry the review warning.
    """
    if not isinstance(query,str) or not query.strip() or len(query)>300:
        return []
    limit=max(1,min(int(limit),12))
    asof=date.fromisoformat(on_date) if on_date else date.today()
    asof=asof.isoformat()
    if not db_path().is_file():
        return []
    # Plain substring scoring works for short Chinese technical phrases; FTS5
    # trigram does not reliably index 1-2 character terms.
    keywords = [_compact(x).lower() for x in re.split(r"[\s,，;；/|]+",query) if x.strip()]
    if not keywords:
        return []
    with _db() as conn:
        rows=conn.execute("""
            SELECT c.id,c.doc_id,c.article_no,c.article_label,c.body,c.heading,
                   d.title,d.category,d.issuing_body,d.jurisdiction,
                   d.effective_from,d.effective_to,d.official_url,d.review_status
              FROM clauses c JOIN documents d ON c.doc_id=d.doc_id
             WHERE d.effective_from<=? AND (d.effective_to IS NULL OR d.effective_to>=?)
               AND (d.jurisdiction=? OR d.jurisdiction='全国')
            """,(asof,asof,jurisdiction)).fetchall()
    scored=[]
    for row in rows:
        body=row["body"].lower()
        title=row["title"].lower()
        matched=[word for word in keywords if word in body or word in title]
        if not matched:
            continue
        score=sum(min(20,len(x))* (3 if x in body else 1) for x in matched)
        score+=len(matched)*4
        scored.append((score,row,matched))
    scored.sort(key=lambda x:(-x[0],x[1]["title"],x[1]["article_no"]))
    return [{
        "source_id":r["doc_id"]+":"+str(r["article_no"]),
        "title":r["title"],"category":r["category"],"clause":r["article_label"],
        "text":r["body"],"heading":r["heading"],
        "effective_from":r["effective_from"],"effective_to":r["effective_to"],
        "official_url":r["official_url"],"issuing_body":r["issuing_body"],
        "jurisdiction":r["jurisdiction"],"matched_terms":matched,
        "provenance":"OFFICIAL_GOV_SITE_FETCHED",
        "verification":r["review_status"],
        "applicability":"NOT_EVALUATED"
    } for _,r,matched in scored[:limit]]
