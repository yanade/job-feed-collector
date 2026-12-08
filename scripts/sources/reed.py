"""Reed Jobseeker API: search results by query and place. Key: REED_API_KEY.
reed_details: the full text and details of one vacancy; collect_api asks it once, on the vacancy's first day.
"""

import base64
import urllib.parse

import collect as C
import collector_settings as CS
from sources.common import full_text, get_json, iso_day, vacancy

REED_PAGE = 100          # Reed's largest page


def reed_auth(key):
    return {"Authorization": "Basic " + base64.b64encode((key + ":").encode()).decode()}


def reed(fetch, q, key, max_age):
    wheres = [None] if q["where"].lower() == "uk" else q["places"]
    out = []
    for where in wheres:
        for page in range(CS.current().reed_max_pages):
            params = {"keywords": q["query"], "resultsToTake": REED_PAGE, "resultsToSkip": page * REED_PAGE}
            if where:
                params.update(locationName=where, distanceFromLocation=CS.current().place_radius_miles)
            d = get_json(fetch, "https://www.reed.co.uk/api/1.0/search?" + urllib.parse.urlencode(params),
                         reed_auth(key))
            rows = d.get("results") or []
            for j in rows:
                salary = "-".join(str(int(x)) for x in (j.get("minimumSalary"), j.get("maximumSalary")) if x)
                out.append(vacancy("reed", j["jobId"], j.get("jobTitle"), j.get("employerName"),
                                   j.get("locationName"), j.get("jobUrl"), iso_day(j.get("date")),
                                   j.get("jobDescription"), q["id"],
                                   expires=iso_day(j.get("expirationDate")), salary=salary))
            if len(rows) < REED_PAGE or (page + 1) * REED_PAGE >= (d.get("totalResults") or 0):
                break
    return out


def reed_details(fetch, key, api_key):
    """The fields of one Reed vacancy (key reed:<id>) from its details endpoint: the full description,
    and the place, salary, closing date, contract and employer's own link when Reed gives them."""
    d = get_json(fetch, f"https://www.reed.co.uk/api/1.0/jobs/{key.split(':', 1)[1]}", reed_auth(api_key))
    out = {"description": full_text(d.get("jobDescription")),
           "contract": ", ".join(x for x in (C.norm(d.get("contractType")),
                                             "full time" if d.get("fullTime") else "",
                                             "part time" if d.get("partTime") else "") if x)}
    if C.norm(d.get("locationName")):
        out["location"] = C.norm(d["locationName"])
    if C.norm(d.get("salary")):
        out["salary"] = C.norm(d["salary"])
    if iso_day(d.get("expirationDate")) != "unknown":
        out["expires"] = iso_day(d["expirationDate"])
    ext = C.norm(d.get("externalUrl"))
    if ext and "reed.co.uk" not in C.domain(ext):
        out["employer_link"] = ext
    return out
