"""One page of title matches for checking a query before running a collection."""

from urllib.parse import urlencode, urlsplit

from sources.common import get_json, iso_day, vacancy


class PreviewError(ValueError):
    """Input problems the caller can correct."""


def preview(fetch, mode, title, key=""):
    title = title.strip()
    if not title:
        raise PreviewError("give a role to search for")
    params = {"title": title, "limit": 10}
    headers = {}
    if mode == "sample":
        path = "demo/jobs"
    elif mode == "account":
        if not key.strip():
            raise PreviewError("set THEJOBSAPI_KEY for account searches")
        path = "jobs"
        headers["Authorization"] = "Bearer " + key.strip()
        params["country"] = "GB"
    else:
        raise PreviewError("choose sample or account")

    data = get_json(fetch, "https://api.thejobsapi.com/v1/" + path + "?" + urlencode(params), headers)
    label = "UK account search"
    if mode == "sample":
        sample = data["sample"]
        label = f"US sample: {sample['matched']} of {sample['size']} matched"
    jobs = []
    for item in data["jobs"]:
        link = item.get("url") or item.get("apply_url") or ""
        url = urlsplit(link)
        if (not item.get("id") or not item.get("title")
                or url.scheme not in ("https", "http") or not url.hostname):
            continue
        locations = [p["label"] for p in item.get("locations") or [] if p.get("label")]
        jobs.append(vacancy("thejobsapi", item["id"], item["title"], item.get("organization"),
                            ", ".join(locations) or ("Remote" if item.get("remote") else ""),
                            link, iso_day(item.get("posted_at")), item.get("description_text"), title))
    return label, jobs
