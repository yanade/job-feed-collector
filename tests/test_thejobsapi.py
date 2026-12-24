"""Title previews never run the daily collector or save its state."""

import json
import urllib.request

import pytest

import collect_api
from sources.thejobsapi import preview


def test_sample_preview(monkeypatch, tmp_path, capsys):
    def fetch(url, headers):
        assert url == "https://api.thejobsapi.com/v1/demo/jobs?title=data+engineer&limit=10"
        assert not headers
        job = {"id": 21, "title": "Data Engineer", "organization": "Example",
               "locations": [{"label": "Plano, TX"}], "url": "https://example.org/21"}
        return 200, url, json.dumps({"sample": {"size": 500, "matched": 1}, "jobs": [job]})

    monkeypatch.setattr(collect_api, "http_get", fetch)
    monkeypatch.setenv("THEJOBSAPI_KEY", "unused")
    collect_api.main([str(tmp_path), "--preview-thejobsapi", "sample", "data engineer"])
    assert capsys.readouterr().out.splitlines() == [
        "US sample: 1 of 500 matched, showing 1",
        "Data Engineer | Example | Plano, TX | https://example.org/21"]
    assert not list(tmp_path.iterdir())


def test_account_preview(monkeypatch, tmp_path, capsys):
    def denied(req, timeout):
        assert req.full_url == "https://api.thejobsapi.com/v1/jobs?title=engineer&limit=10&country=GB"
        assert req.get_header("Authorization") == "Bearer test-key"
        assert "Authorization" not in req.headers  # no bearer token on a redirect
        raise urllib.error.HTTPError(req.full_url, 429, "test-key", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", denied)
    monkeypatch.setenv("THEJOBSAPI_KEY", "test-key")
    with pytest.raises(SystemExit):
        collect_api.main([str(tmp_path), "--preview-thejobsapi", "account", "engineer"])
    error = capsys.readouterr().err
    assert "HTTP 429" in error and "test-key" not in error
    assert not list(tmp_path.iterdir())


def test_account_without_key_makes_no_request():
    with pytest.raises(ValueError, match="THEJOBSAPI_KEY"):
        preview(None, "account", "engineer")


def test_account_results():
    def fetch(url, headers):
        assert headers == {"Authorization": "Bearer test-key"}
        posting = {"id": 52, "title": "Engineer", "apply_url": "https://example.org/apply",
                   "remote": True, "posted_at": "2026-12-21T09:30:00Z"}
        return 200, url, json.dumps({"jobs": [posting, dict(posting, apply_url="javascript:bad")]})

    label, jobs = preview(fetch, "account", "engineer", "test-key")
    assert label == "UK account search"
    assert [(j["key"], j["location"], j["posted"]) for j in jobs] == [
        ("thejobsapi:52", "Remote", "2026-12-21")]
