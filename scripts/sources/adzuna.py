"""Adzuna API: search results by query and place. Keys: ADZUNA_APP_ID, ADZUNA_APP_KEY.
No app_id or tracking parameters are kept in any link.
"""

import urllib.parse

import collect as C
import collector_settings as CS
from sources.common import get_json, iso_day, vacancy

ADZUNA_PAGE = 50         # Adzuna's largest page


def empty_warning(query):
    """Why an Adzuna query found nothing, for the summary. Adzuna answers an empty search with a normal
    reply, so without this a dead query shows only as "returned 0" day after day."""
    hint = ("a level word in the phrase (junior, graduate, ...) often finds nothing: name only the role, "
            "your level is read from the titles (junior_words, level_words)"
            if C.junior_in(query) or C.level_in(query) else "try a shorter phrase")
    return f"; warning: no jobs for the exact phrase '{query}', {hint}"


def adzuna(fetch, q, app_id, app_key, max_age):
    wheres = [None] if q["where"].lower() == "uk" else q["places"]
    out = []
    for where in wheres:
        for page in range(1, CS.current().adzuna_max_pages + 1):
            params = {"app_id": app_id, "app_key": app_key, "what_phrase": q["query"],
                      "results_per_page": ADZUNA_PAGE, "max_days_old": max_age, "sort_by": "date",
                      "content-type": "application/json"}
            if where:
                params.update(where=where, distance=round(CS.current().place_radius_miles * 1.6))
            d = get_json(fetch, f"https://api.adzuna.com/v1/api/jobs/gb/search/{page}?"
                         + urllib.parse.urlencode(params))
            rows = d.get("results") or []
            for j in rows:
                salary = "-".join(str(int(x)) for x in (j.get("salary_min"), j.get("salary_max")) if x)
                if j.get("salary_is_predicted") in (1, "1") and salary:
                    salary += " (estimated by Adzuna)"
                out.append(vacancy("adzuna", j["id"], j.get("title"), (j.get("company") or {}).get("display_name"),
                                   (j.get("location") or {}).get("display_name"),
                                   # redirect_url carries the app_id (utm_source): never written to data/
                                   f"https://www.adzuna.co.uk/jobs/details/{j['id']}",
                                   iso_day(j.get("created")), j.get("description"), q["id"],
                                   salary=salary, contract=j.get("contract_type") or ""))
            if len(rows) < ADZUNA_PAGE:
                break
    return out
