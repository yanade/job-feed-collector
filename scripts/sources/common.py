"""Shared by every source: the network (replaced by a fake in the tests) and the vacancy record.
"""

import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import collect as C
import collector_settings as CS

USER_AGENT = "job-collector/1.0"
TIMEOUT = 30


def http_get(url, headers=None):
    """(status, final url, body text). Never raises on an HTTP error status."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    # Keep bearer credentials on the original request if the server redirects.
    if req.get_header("Authorization", "").startswith("Bearer "):
        req.add_unredirected_header("Authorization", req.headers.pop("Authorization"))
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.geturl(), r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, url, ""


SECRET_PARAMS = {"app_id", "app_key"}   # Adzuna's keys travel in the query string


def public_url(url):
    """The URL without its key parameters: safe to write down."""
    u = urllib.parse.urlsplit(url or "")
    q = [(k, v) for k, v in urllib.parse.parse_qsl(u.query, keep_blank_values=True) if k not in SECRET_PARAMS]
    return urllib.parse.urlunsplit(u._replace(query=urllib.parse.urlencode(q)))


def recorder(fetch, folder):
    """fetch, also writing each response to folder/NNN.json: the public URL, status, final URL and body.
    Headers (Reed's key) are never written. Used by --record to make test fixtures from real replies."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    count = [len(list(folder.glob("*.json")))]

    def recording(url, headers=None):
        status, final, body = fetch(url, headers)
        count[0] += 1
        (folder / f"{count[0]:03d}.json").write_text(json.dumps(
            {"url": public_url(url), "status": status, "final_url": public_url(final), "body": body},
            ensure_ascii=False, indent=1) + "\n")
        return status, final, body
    return recording


class HTTPStatus(RuntimeError):
    def __init__(self, status):
        super().__init__(f"HTTP {status}")
        self.status = status


def get_text(fetch, url, headers=None):
    status, _, body = fetch(url, headers)
    if status != 200:
        raise HTTPStatus(status)
    return body


def get_json(fetch, url, headers=None):
    return json.loads(get_text(fetch, url, headers))


def text_of(s, limit=None):
    s = re.sub(r"<[^>]+>", " ", html.unescape(html.unescape(str(s or ""))))
    return C.norm(s)[:limit or CS.current().snippet_max]


def full_text(s):
    """The whole description as plain text, for judging the vacancy without opening its page."""
    return text_of(s, CS.current().description_max)


def iso_day(value):
    """'2026-11-25T10:00:00Z', '25/11/2026', an RFC 822 date or milliseconds -> 'YYYY-MM-DD'; else 'unknown'."""
    if value in (None, ""):
        return "unknown"
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc).date().isoformat()
    v = str(value)
    m = re.match(r"(\d{4}-\d{2}-\d{2})", v)
    if m:
        return m.group(1)
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", v)
    if m:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
    try:
        return parsedate_to_datetime(v).date().isoformat()
    except (TypeError, ValueError):
        return "unknown"


def vacancy(source, vid, title, company, location, link, posted, snippet, query, **extra):
    return {"key": f"{source}:{vid}", "source": source, "title": C.clean_title(title),
            "company": C.norm(company) or "unknown", "location": C.norm(location) or "unknown",
            "link": C.norm(link), "posted": posted, "snippet": text_of(snippet),
            "query": query, **extra}
