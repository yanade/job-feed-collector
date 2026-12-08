"""profile_store.py: the manifest, facts, bullets, Do not say, interview logs and contacts."""

import shutil
from pathlib import Path

import pytest

import profile_store as P
from conftest import REPO

K = "experience/_template/knowledge.md"
B = "experience/_template/bullets.md"
M = "profile.toml"
I = "experience/_template/interview.md"


FILLED_SEARCH = [('"YOUR TARGET ROLE"', '"data engineer"'), ('"YOUR TOWN"', '"Bristol"'),
                 ('"YOUR COUNTRY"', '"UK"')]


@pytest.fixture
def raw_template(tmp_path):
    """A fresh copy of templates/profile/ with the manifest named profile.toml, nothing filled in."""
    folder = tmp_path / "p"
    shutil.copytree(REPO / "templates" / "profile", folder)
    (folder / "profile.example.toml").rename(folder / "profile.toml")
    return folder


@pytest.fixture
def template(raw_template):
    """The template with its search placeholders filled in, as after /profile search."""
    for old, new in FILLED_SEARCH:
        edit(raw_template, "profile.toml", old, new)
    return raw_template


def open_questions(profile):
    return [w for w in profile["warnings"] if "open question" in w]


def edit(folder, path, old, new):
    f = folder / path
    text = f.read_text()
    assert old in text, (path, old)
    f.write_text(text.replace(old, new))


def errors_after(folder, path, old, new):
    edit(folder, path, old, new)
    return P.load_profile(folder)[1]


def test_demo_profile_is_clean_and_parsed():
    profile, errors = P.load_profile(REPO / "examples" / "alex")
    assert errors == []
    items = profile["items"]
    assert items["HF-F1"]["kind"] == "fact" and items["HF-B1"]["kind"] == "bullet"
    assert items["HF-X2"]["kind"] == "dont"
    assert items["HF-B1"]["relies_on"] == ["HF-F1", "HF-F2", "HF-F3"]
    assert items["HF-B1"]["text"].startswith("Automated the daily load")
    assert items["HF-F1"]["file"] == "experience/harbourline/knowledge.md"
    assert not any("Story" in i["text"] or "regional haulage" in i["text"] for i in items.values()), \
        "story text is never an item"


def test_template_with_search_filled_in_is_clean(template):
    profile, errors = P.load_profile(template)
    assert errors == []
    assert sorted(profile["items"]) == ["EX-B1", "EX-F1", "EX-F2", "EX-X1"]
    assert list(profile["interviews"]) == ["EX"] and open_questions(profile) == []


# ---- template placeholders (issue #8)

def test_the_untouched_template_does_not_pass(raw_template):
    """Seen in a synthetic interview run: the template's search settings passed as the person's own."""
    profile, errors = P.load_profile(raw_template)
    assert sorted(e.split(" still")[0] for e in errors) == [
        "profile.toml: search.locations", "profile.toml: search.right_to_work", "profile.toml: search.target_roles"]
    assert all("/profile search" in e for e in errors)
    warned = " ".join(profile["warnings"])
    for what in ("person.name", "person.email", "person.location", "'EX' is still the template's example entry"):
        assert what in warned


@pytest.mark.parametrize("old, new", [('"YOUR TOWN"', '"your town"'), ('"YOUR TOWN"', '"Your City"')])
def test_a_placeholder_is_caught_in_any_case_and_the_old_one_too(template, old, new):
    edit(template, M, '"Bristol"', new)
    assert any("search.locations still has the template's" in e for e in P.load_profile(template)[1])


def test_a_real_choice_that_was_once_the_example_is_not_flagged(template):
    """"data engineer" was the old template's role, but it is also a real choice."""
    profile, errors = P.load_profile(template)
    assert profile["manifest"]["search"]["target_roles"] == ["data engineer"] and errors == []


def test_a_filled_in_profile_has_no_placeholder_warnings():
    profile, errors = P.load_profile(REPO / "examples" / "alex")
    assert errors == [] and profile["warnings"] == []


@pytest.mark.parametrize("path, old, new, message", [
    # facts and bullets
    (K, "[EX-F2]", "[EX-F1]", "EX-F1 is used twice"),
    (K, "[EX-F2]", "[XY-F2]", "must start with this entry's prefix EX"),
    (K, "[EX-F2]", "[EX-B2]", "must look like EX-F1"),
    (K, "- [EX-F2] Another one.", "Another one.", "expected '- [ID] text'"),
    (K, "## Facts", "## Fact list", "no '## Facts' section"),
    (B, "Relies on: EX-F1", "Relies on: EX-F9", "relies on EX-F9"),
    (B, "Relies on: EX-F1", "Relies on: EX-X1", "relies on EX-X1"),
    (B, "Relies on: EX-F1", "", "no 'Relies on:' facts"),
    (B, "One CV bullet built from the facts.\n", "", "EX-B1 has no text"),
    # manifest
    (M, 'id = "EX"', 'id = "ex1"', "must be 2-4 capital letters"),
    (M, 'bullets = "experience/_template/bullets.md"', 'bullets = "experience/_template/missing.md"', "not found"),
    (M, 'bullets = "experience/_template/bullets.md"', 'bullets = "../../outside.md"', "inside the profile folder"),
    (M, 'type = "job"', 'type = "hobby"', "type 'hobby'"),
    (M, "apply_min = 70", "apply_min = 30", "stretch_min <= apply_min"),
    (M, 'levels = ["entry", "junior"]', 'levels = ["intern"]', "search.levels"),
    (M, "needs_sponsorship = false", 'needs_sponsorship = "no"', "needs_sponsorship must be bool"),
    (M, "schema_version = 1", "schema_version = 1\n[[[", "profile.toml"),
    (M, 'levels = ["entry", "junior"]', "levels = []", "at least one level"),
    (M, "level_stretch = 1", "level_stretch = 9", "level_stretch must be 0 to 4"),
    (M, "level_stretch = 1", 'level_stretch = "one"', "level_stretch must be int"),
    (M, "max_office_days = 5", "max_office_days = 6", "max_office_days must be 0 to 5"),
    (M, "relocate = false", "relocate = 1", "relocate must be bool"),
    (M, "core = 3", "core = 0", "weights.core must be above 0"),
    (M, "partial_factor = 0.5", "partial_factor = 2", "partial_factor must be 0 to 1"),
    (M, "minor = 1", "minor = 1\nmajor = 4", "weights.major is unknown"),
    (M, "soft_conflict_penalty = 10", "soft_conflict_penalty = -1", "must not be negative"),
    (M, "uncertainty_steps = 1", "uncertainty_steps = 5", "uncertainty_steps must be 0, 1 or 2"),
    # interview.md: every fact and Do not say item needs a source row (CV or P)
    (I, "| A limit | What is not true, and what is | P | EX-X1 |\n", "", "EX-X1 has no row with a source"),
    (I, "| One line in your words | P |", "| One line in your words | R |",
     "only CV (the source CV) and P (the person said it) count, nothing invented"),
    (I, "| One line in your words | P |", "| One line in your words |  |", "has no source (CV or P)"),
    (I, "| P | EX-F1 |", "| P | EX-F1, EX-F9 |", "EX-F9 is not an ID"),
    (I, "| P | EX-F1 |", "| P | EX-F1, EX-B1 |", "EX-B1 is a bullet"),
    (I, "| P | EX-F1 |", "| EX-F1 |", "expected 4 columns"),
    (I, "| Topic | Answer | Source | Facts |", "| Topic | Answer | Facts |", "the table must start with"),
    (I, "## Open questions\n", "## Open questions\nNot a list line\n", "expected '- question'"),
    (I, "## Could ask later", "## Could ask later\nNot a list line", "under '## Could ask later' expected '- question'"),
    # contacts from [person] stay in profile.toml
    (K, "Another one.", "Another one, mail me at YOU@example.com.", "contains the email from [person]"),
])
def test_a_broken_profile_is_reported(template, path, old, new, message):
    errors = errors_after(template, path, old, new)
    assert any(message in e for e in errors), errors


@pytest.mark.parametrize("path, old, new", [
    (I, "| CV | EX-F2 |", "| CV, P | EX-F2 |"),
    (I, "One line in your words", "Pipes \\| inside an answer"),
    (K, "## Facts", "## Facts\n<!--\n- [EX-F1] in a comment\n-->"),    # comments are ignored
])
def test_valid_variants_pass(template, path, old, new):
    assert errors_after(template, path, old, new) == []


def test_optional_settings_get_their_defaults(template):
    f = template / M
    text = f.read_text()
    text = text[:text.index("[scoring.weights]")] + text[text.index("[[experience]]"):]
    for line in ("level_stretch = 1", "max_office_days = 5", "relocate = false"):
        text = text.replace(line, "")
    f.write_text(text)
    profile, errors = P.load_profile(template)
    assert errors == []
    s = profile["manifest"]["search"]
    assert (s["level_stretch"], s["max_office_days"], s["relocate"]) == (1, 5, False)
    assert profile["manifest"]["scoring"]["weights"] == P.WEIGHT_DEFAULTS


def test_open_questions_warn_and_questions_for_later_do_not(template):
    edit(template, I, "## Open questions\n", "## Open questions\n\n- How many users?\n")
    (template / I).write_text((template / I).read_text() + "\n- How many rows a day?\n- Team size?\n")
    profile, errors = P.load_profile(template)
    assert errors == []
    assert len(open_questions(profile)) == 1 and "open question: How many users?" in open_questions(profile)[0]
    iv = profile["interviews"]["EX"]
    assert [r["ids"] for r in iv["rows"]] == [["EX-F1"], ["EX-F2"], ["EX-X1"]]
    assert [q for _, q in iv["open"]] == ["How many users?"]
    assert [q for _, q in iv["later"]] == ["How many rows a day?", "Team size?"]


def test_without_interview_md_the_profile_is_checked_as_before(template):
    (template / I).unlink()
    assert P.load_profile(template)[1] == []


def test_the_phone_may_not_appear_in_source_files(template):
    edit(template, M, 'phone = ""', 'phone = "+44 7700 900123"')
    assert P.load_profile(template)[1] == []
    (template / "source").mkdir()
    (template / "source" / "cv.md").write_text("Call +44 (7700) 900-123 any time.\n")
    assert any("source/cv.md: contains the phone from [person]" in e for e in P.load_profile(template)[1])
    (template / "source" / "cv.md").write_text("Phone removed.\n")
    assert P.load_profile(template)[1] == []


def test_two_entries_may_not_share_a_prefix(template):
    m = template / M
    m.write_text(m.read_text() + m.read_text()[m.read_text().index("[[experience]]"):])
    assert any("'EX' is used twice" in e for e in P.load_profile(template)[1])


def test_which_profile_is_used(tmp_path):
    repo = tmp_path / "repo"
    assert P.find_profile(repo) == repo / "examples" / "alex"
    assert P.find_profile(repo, "elsewhere") == Path("elsewhere")
    (repo / "profile").mkdir(parents=True)
    (repo / "profile" / "profile.toml").write_text("")
    assert P.find_profile(repo) == repo / "profile"
    assert P.load_profile(tmp_path / "none")[1][0].endswith("not found")
