"""Test fixtures from real API responses, anonymised (standard library only).

  python3 scripts/collect_api.py . --data /tmp/rec-data --record /tmp/rec      # one real collection
  python3 tools/make_api_fixtures.py /tmp/rec tests/fixtures/api

Reads the responses written by --record and writes one small fixture per source and kind of
response to tests/fixtures/api/<name>.json: {"source", "recorded", "url", "status", "body"}.

What is kept, because the tests are about it: the field names and nesting, every type (null, number,
boolean, string), dates and their formats, titles, places, salary and contract fields, and HTML
markup. What is changed:
  - lists of jobs are cut to a few items, picked to cover the shapes that differ (with and without
    salary, remote, hybrid, junior, ...);
  - company names and board slugs become fictional ones, the same everywhere in the fixture
    (your employer list and searches stay private);
  - job IDs become fake ones, in their own format, also inside URLs: no fixture leads to a real posting;
  - search words in URLs become the demo search; Adzuna's job links lose their tracking tokens;
    coordinates are rounded to one decimal;
  - descriptions and other free text keep their markup, entities, numbers and a few domain words;
    every other word becomes a filler word. Emails, phone numbers and links in text are replaced.
Check the output by eye before committing it: the tool cannot know every name.
"""

import hashlib
import json
import re
import sys
import urllib.parse
from pathlib import Path

ITEMS = 4   # jobs kept per list

FICTIONAL = ["Contoso", "Fabrikam", "Northwind Traders", "Tailspin Toys", "Woodgrove Bank", "Litware",
             "Adventure Works", "Wingtip Toys", "Proseware", "Lucerne Publishing", "Coho Winery",
             "Alpine Ski House", "Wide World Importers", "Margie's Travel", "Trey Research", "Blue Yonder Airlines",
             "Fourth Coffee", "Humongous Insurance", "Graphic Design Institute", "School of Fine Art"]
FILLER = ("lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor incididunt ut labore "
          "et dolore magna aliqua enim ad minim veniam quis nostrud exercitation ullamco laboris nisi aliquip "
          "ex ea commodo consequat duis aute irure in reprehenderit voluptate velit esse cillum fugiat nulla "
          "pariatur excepteur sint occaecat cupidatat non proident sunt culpa qui officia deserunt mollit anim "
          "id est laborum").split()
# words the collector or a reader of the tests cares about: kept as they are
DOMAIN = set("""junior graduate entry level senior lead principal staff head mid trainee apprentice intern internship
remote hybrid onsite office days week weeks month months year years per annum day hour salary bonus equity
permanent contract temporary full part time fulltime parttime stack front back end frontend backend uk london manchester bristol leeds edinburgh
data engineer engineering developer software analyst analytics scientist platform pipeline pipelines sql python
dbt airflow spark kafka aws azure gcp snowflake databricks etl elt warehouse javascript typescript react node java
experience required essential desirable skills role team visa sponsorship right work and or the of to in a with
for on we you our your""".split())

PROTECT = re.compile(
    r"&lt;.*?&gt;|<[^>]*>|&#?\w+;"                     # markup, escaped markup, entities
    r"|[\w.+-]+@[\w-]+(\.[\w-]+)+"                       # email
    r"|https?://[^\s<>\"'&]+"                            # link
    r"|\+?\d[\d ()-]{8,}\d"                              # phone
    r"|[A-Za-z]+", re.S)

TEXT_KEYS = {"description", "descriptionHtml", "descriptionPlain", "additionalPlain", "content", "summary",
             "jobDescription", "key_responsibilities", "skills_knowledge_expertise", "benefits", "additional",
             "lists", "text_html"}
KEEP_KEYS = {"title", "jobTitle", "text", "name", "location", "locationName", "display_name", "addressLocality",
             "addressRegion", "addressCountry", "workplaceType", "employmentType", "contractType", "contract_type",
             "contract_time", "currency", "currencyCode", "unitText", "jobLocationType", "salary", "tags",
             "compensationTierSummary", "scrapeableCompensationSalarySummary", "tierSummary", "experience",
             "employment_type", "department", "team", "city", "country", "fullLocation", "compensationType",
             "interval", "language", "@type", "@context", "industry", "area", "label", "category", "__CLASS__",
             "_company", "_location", "company_name", "employerName"}
ID_KEYS = {"id", "jobId", "internal_job_id", "shortcode", "code", "requisition_id", "adref", "parent_id",
           "employerId", "employerProfileId"}
COMPANY_PATHS = {   # where each source names the employer
    "reed": [("results", "*", "employerName"), ("employerName",)],
    "adzuna": [("results", "*", "company", "display_name")],
    "dataengineeringjobs": [("items", "*", "_company"), ("items", "*", "_jobposting", "hiringOrganization", "name")],
    "greenhouse": [("jobs", "*", "company_name")],
}
QUERY_DEMO = {"keywords": "data engineer", "what_phrase": "junior data engineer", "locationName": "Bristol",
              "where": "Bristol"}


def source_of(url):
    u = urllib.parse.urlsplit(url)
    if u.netloc == "www.reed.co.uk":
        return "reed", ("reed_details" if "/api/1.0/jobs/" in u.path else "reed_search")
    if u.netloc == "api.adzuna.com":
        return "adzuna", "adzuna_search"
    if u.netloc == "dataengineeringjobs.co.uk":
        return "dataengineeringjobs", "dataengineeringjobs_feed"
    for host, name in (("greenhouse.io", "greenhouse"), ("lever.co", "lever"), ("ashbyhq.com", "ashby"),
                       ("pinpointhq.com", "pinpoint"), ("workable.com", "workable"),
                       ("smartrecruiters.com", "smartrecruiters"), ("teamtailor", "teamtailor")):
        if host in u.netloc:
            return name, name + "_board"
    return None, None


def walk(o, path):
    if not path:
        yield o
        return
    head, rest = path[0], path[1:]
    if head == "*" and isinstance(o, list):
        for x in o:
            yield from walk(x, rest)
    elif isinstance(o, dict) and head in o:
        yield from walk(o[head], rest)


def board_slug(url):
    p = urllib.parse.urlsplit(url).path.strip("/").split("/")
    for marker in ("boards", "job-board", "postings", "accounts", "companies"):
        if marker in p and p.index(marker) + 1 < len(p):
            return p[p.index(marker) + 1]
    host = urllib.parse.urlsplit(url).netloc.split(".")[0]
    return None if host in ("api", "www", "boards-api") else host


class Anonymiser:
    def __init__(self, first=0):
        self.first = first   # where this fixture's fictional names start: no two fixtures share one
        self.names = {}   # original (lower) -> fictional
        self.ids = {}     # original id text -> fake id text

    def company(self, original):
        if not isinstance(original, str) or not original.strip():
            return
        key = original.strip().lower()
        if key not in self.names:
            i = (self.first + len(self.names)) % len(FICTIONAL)
            self.names[key] = FICTIONAL[i]

    def slug(self, slug):
        self.company(slug)
        return re.sub(r"[^a-z0-9]+", "", self.names[slug.lower()].lower())

    def fake_id(self, value):
        text = str(value)
        if text not in self.ids:
            n = len(self.ids) + 1
            if re.match(r"https?://", text):   # an ID that is a link: a fake last part
                fake = text.rstrip("/").rsplit("/", 1)[0] + f"/job-{n}"
            elif re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", text):
                fake = f"00000000-0000-4000-8000-{n:012d}"
            elif re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)+", text):   # a posting slug
                fake = f"example-job-{n}"
            elif text.isdigit():
                fake = str(10 ** (len(text) - 1) + n) if len(text) > 1 else str(n % 10)
            else:
                fake = re.sub(r"[A-Za-z]", "X", text[:-len(str(n))] if len(text) > len(str(n)) else "") + str(n)
            self.ids[text] = fake
        return self.ids[text]

    def collect_ids(self, o):
        if isinstance(o, dict):
            for k, v in o.items():
                if (k in ID_KEYS or is_identifier(o, k)) and isinstance(v, (int, str)) and not isinstance(v, bool) and str(v).strip():
                    self.fake_id(v)
                self.collect_ids(v)
        elif isinstance(o, list):
            for x in o:
                self.collect_ids(x)

    def replace_known(self, s):
        """Company names, slugs and job IDs, everywhere in a string."""
        for original in sorted(self.ids, key=len, reverse=True):   # whole-link IDs first
            if original.startswith("http"):
                s = s.replace(original, self.ids[original])
        for original in sorted(self.names, key=len, reverse=True):
            fictional = self.names[original]

            def same_case(m, fictional=fictional):
                found = m.group(0)
                if found.islower():   # a slug or a link: lower case, dashes for spaces
                    return re.sub(r"[^a-z0-9]+", "-" if "-" in found or " " in fictional else "",
                                  fictional.lower()).strip("-")
                return fictional.upper() if found.isupper() and len(found) > 3 else fictional
            for form in dict.fromkeys((original, re.sub(r"\s+", "-", original))):
                s = re.sub(rf"(?<![A-Za-z0-9]){re.escape(form)}(?![A-Za-z0-9])", same_case, s, flags=re.I)
        for original in sorted(self.ids, key=len, reverse=True):
            if len(original) >= 4:
                s = re.sub(rf"(?<![A-Za-z0-9]){re.escape(original)}(?![A-Za-z0-9])", self.ids[original], s)
        return s

    def scramble(self, s):
        def one(m):
            t = m.group(0)
            if t.startswith(("&lt;", "<")):
                return re.sub(r"(href|src)=(\\?[\"']|&quot;)[^\"'&\\]*", r"\1=\2https://example.com/", t)
            if t.startswith("&"):
                return t
            if "@" in t:
                return "person@example.com"
            if t.lower().startswith("http"):
                return "https://example.com/"
            if t[0] in "+0123456789":
                return re.sub(r"\d", "0", t)
            if t.lower() in DOMAIN or t in {n for n in self.names.values()} or len(t) == 1:
                return t
            w = FILLER[int(hashlib.sha1(t.lower().encode()).hexdigest(), 16) % len(FILLER)]
            return w.upper() if t.isupper() and len(t) > 1 else w.title() if t[0].isupper() else w
        return PROTECT.sub(one, s)

    def string(self, key, s):
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}([T ][\d:.]+)?(Z|[+-]\d{2}:?\d{2})?|/Date\(\d+\)/|\d{1,2}/\d{1,2}/\d{4}", s):
            return s
        s = self.replace_known(s)
        if key in TEXT_KEYS:
            return self.scramble(s)
        if re.match(r"https?://", s):
            return url(s)
        if key in KEEP_KEYS or key in ID_KEYS or " " not in s.strip():
            return s
        return self.scramble(s)

    def value(self, o, key=""):
        if isinstance(o, dict):
            return {k: self.value(v, "id" if is_identifier(o, k) else k) for k, v in o.items()}
        if isinstance(o, list):
            return [self.value(x, key) for x in o]
        if key in ID_KEYS and isinstance(o, int) and not isinstance(o, bool):
            return int(self.fake_id(o))
        if key in ID_KEYS and isinstance(o, str) and o.strip():
            return self.fake_id(o)
        if isinstance(o, str):
            return self.string(key, o)
        if key in ("latitude", "longitude") and isinstance(o, float):
            return round(o, 1)
        return o


def is_identifier(parent, key):
    """Schema.org's identifier {"@type": "PropertyValue", "value": <the posting's own ID>}."""
    return key == "value" and parent.get("@type") == "PropertyValue"


def url(s):
    u = urllib.parse.urlsplit(s)
    if u.netloc.endswith("adzuna.co.uk"):   # its job links carry tracking tokens tied to the account
        return urllib.parse.urlunsplit(u._replace(query=""))
    q = [(k, QUERY_DEMO.get(k, v)) for k, v in urllib.parse.parse_qsl(u.query, keep_blank_values=True)
         if k not in ("app_id", "app_key") and not k.startswith("utm_")]
    return urllib.parse.urlunsplit(u._replace(query=urllib.parse.urlencode(q)))


# which items to keep: the first item that has each shape, then the first ones up to ITEMS
def _s(j):
    return json.dumps(j).lower()


SHAPES = {
    "reed_search": [lambda j: j.get("minimumSalary"), lambda j: not j.get("minimumSalary"),
                    lambda j: "junior" in _s(j.get("jobTitle"))],
    "adzuna_search": [lambda j: j.get("salary_is_predicted") in (1, "1"), lambda j: j.get("salary_min") and
                      j.get("salary_is_predicted") in (0, "0"), lambda j: "contract_type" in j],
    "dataengineeringjobs_feed": [lambda j: (j.get("_jobposting") or {}).get("baseSalary"),
                                 lambda j: "junior" in (j.get("tags") or []),
                                 lambda j: "remote" in (j.get("tags") or []) or
                                 (j.get("_jobposting") or {}).get("jobLocationType") == "TELECOMMUTE",
                                 lambda j: "hybrid" in (j.get("tags") or [])],
    "greenhouse_board": [lambda j: "engineer" in _s(j.get("title")), lambda j: "remote" in _s(j.get("location"))],
    "ashby_board": [lambda j: (j.get("compensation") or {}).get("compensationTierSummary"),
                    lambda j: j.get("workplaceType") == "Hybrid", lambda j: j.get("isListed") is False,
                    lambda j: "engineer" in _s(j.get("title"))],
}
LIST_KEY = {"reed_search": "results", "adzuna_search": "results", "dataengineeringjobs_feed": "items",
            "greenhouse_board": "jobs", "ashby_board": "jobs", "pinpoint_board": "data",
            "workable_board": "jobs", "smartrecruiters_board": "content"}


def pick(kind, items):
    chosen = []
    for shape in SHAPES.get(kind, []):
        hit = next((j for j in items if j not in chosen and shape(j)), None)
        if hit is not None:
            chosen.append(hit)
    for j in items:
        if len(chosen) >= ITEMS:
            break
        if j not in chosen:
            chosen.append(j)
    return [j for j in items if j in chosen]   # in their order in the reply


def best_recordings(folder):
    """One response per kind: the 200 reply with the most items (a details reply: the longest)."""
    best = {}
    for f in sorted(Path(folder).glob("*.json")):
        r = json.loads(f.read_text())
        src, kind = source_of(r["url"])
        if not kind or r["status"] != 200:
            continue
        try:
            body = json.loads(r["body"])
        except json.JSONDecodeError:
            continue
        size = len(body.get(LIST_KEY.get(kind, ""), []) or []) if isinstance(body, dict) else len(body)
        if kind == "reed_details":   # the fields the collector reads: the employer's own link, a salary
            ext = body.get("externalUrl") or ""
            size = 2 * bool(ext and "reed.co.uk" not in ext) + bool(body.get("salary"))
        size = size or len(r["body"]) / 1e9
        if kind not in best or size > best[kind][0]:
            best[kind] = (size, src, r, body)
    return best


def make(folder, out_dir, recorded):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for k, (kind, (_, src, r, body)) in enumerate(sorted(best_recordings(folder).items())):
        an = Anonymiser(first=5 * k)
        if isinstance(body, dict) and LIST_KEY.get(kind) in body:
            body = dict(body, **{LIST_KEY[kind]: pick(kind, body[LIST_KEY[kind]])})
        for path in COMPANY_PATHS.get(src, []):
            for name in walk(body, path):
                an.company(name)
        slug = board_slug(r["url"]) if kind.endswith("_board") else None
        new_url = r["url"]
        if slug:
            fake = an.slug(slug)
            new_url = new_url.replace(f"/{slug}/", f"/{fake}/").replace(f"/{slug}?", f"/{fake}?")
        an.collect_ids(body)
        if kind == "reed_details":
            jid = urllib.parse.urlsplit(r["url"]).path.rsplit("/", 1)[1]
            an.fake_id(jid)
        fixture = {"source": src, "recorded": recorded, "url": url(an.replace_known(new_url)),
                   "status": r["status"], "body": an.value(body)}
        path = out_dir / f"{kind}.json"
        path.write_text(json.dumps(fixture, indent=1, ensure_ascii=False) + "\n")
        written.append(path)
    return written


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) not in (2, 3):
        print("usage: python3 tools/make_api_fixtures.py RECORDING_FOLDER OUT_FOLDER [RECORDED_DATE]", file=sys.stderr)
        return 2
    from datetime import date
    for p in make(args[0], args[1], args[2] if len(args) == 3 else date.today().isoformat()):
        print(f"wrote {p} ({p.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
