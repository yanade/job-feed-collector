"""Checks for profile_store.py. Usage: python3 scripts/test_profile_store.py"""

import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
import profile_store as P  # noqa: E402


def from_template(tmp):
    """A fresh copy of templates/profile/ with the manifest named profile.toml."""
    folder = Path(tmp) / "p"
    shutil.copytree(REPO / "templates" / "profile", folder)
    (folder / "profile.example.toml").rename(folder / "profile.toml")
    return folder


def errors_after(tmp, path, old, new):
    folder = from_template(tmp)
    f = folder / path
    text = f.read_text()
    assert old in text, (path, old)
    f.write_text(text.replace(old, new))
    errors = P.load_profile(folder)[1]
    shutil.rmtree(folder)
    return errors


def has(errors, part):
    assert any(part in e for e in errors), (part, errors)


def main():
    # the demo profile and the template are both clean
    profile, errors = P.load_profile(REPO / "examples" / "alex")
    assert errors == [], errors
    items = profile["items"]
    assert items["HF-F1"]["kind"] == "fact" and items["HF-B1"]["kind"] == "bullet"
    assert items["HF-X2"]["kind"] == "dont"
    assert items["HF-B1"]["relies_on"] == ["HF-F1", "HF-F2", "HF-F3"]
    assert items["HF-B1"]["text"].startswith("Automated the daily load")
    assert items["HF-F1"]["file"] == "experience/harbourline/knowledge.md"
    assert not any("Story" in i["text"] or "regional haulage" in i["text"] for i in items.values())

    with tempfile.TemporaryDirectory() as tmp:
        folder = from_template(tmp)
        profile, errors = P.load_profile(folder)
        assert errors == [], errors
        assert sorted(profile["items"]) == ["EX-B1", "EX-F1", "EX-F2", "EX-X1"]
        assert list(profile["interviews"]) == ["EX"] and profile["warnings"] == []
        shutil.rmtree(folder)

        K = "experience/_template/knowledge.md"
        B = "experience/_template/bullets.md"
        M = "profile.toml"
        has(errors_after(tmp, K, "[EX-F2]", "[EX-F1]"), "EX-F1 is used twice")
        has(errors_after(tmp, K, "[EX-F2]", "[XY-F2]"), "must start with this entry's prefix EX")
        has(errors_after(tmp, K, "[EX-F2]", "[EX-B2]"), "must look like EX-F1")
        has(errors_after(tmp, K, "- [EX-F2] Another one.", "Another one."), "expected '- [ID] text'")
        has(errors_after(tmp, K, "## Facts", "## Fact list"), "no '## Facts' section")
        has(errors_after(tmp, B, "Relies on: EX-F1", "Relies on: EX-F9"), "relies on EX-F9")
        has(errors_after(tmp, B, "Relies on: EX-F1", "Relies on: EX-X1"), "relies on EX-X1")
        has(errors_after(tmp, B, "Relies on: EX-F1", ""), "no 'Relies on:' facts")
        has(errors_after(tmp, B, "One CV bullet built from the facts.\n", ""), "EX-B1 has no text")
        has(errors_after(tmp, M, 'id = "EX"', 'id = "ex1"'), "must be 2-4 capital letters")
        has(errors_after(tmp, M, 'bullets = "experience/_template/bullets.md"',
                         'bullets = "experience/_template/missing.md"'), "not found")
        has(errors_after(tmp, M, 'bullets = "experience/_template/bullets.md"',
                         'bullets = "../../outside.md"'), "inside the profile folder")
        has(errors_after(tmp, M, 'type = "job"', 'type = "hobby"'), "type 'hobby'")
        has(errors_after(tmp, M, "apply_min = 70", "apply_min = 30"), "stretch_min <= apply_min")
        has(errors_after(tmp, M, 'levels = ["entry", "junior"]', 'levels = ["intern"]'), "search.levels")
        has(errors_after(tmp, M, "needs_sponsorship = false", 'needs_sponsorship = "no"'),
            "needs_sponsorship must be bool")
        has(errors_after(tmp, M, "schema_version = 1", "schema_version = 1\n[[["), "profile.toml")
        # v1.1 settings: levels, office days, weights
        has(errors_after(tmp, M, 'levels = ["entry", "junior"]', "levels = []"), "at least one level")
        has(errors_after(tmp, M, "level_stretch = 1", "level_stretch = 9"), "level_stretch must be 0 to 4")
        has(errors_after(tmp, M, "level_stretch = 1", 'level_stretch = "one"'), "level_stretch must be int")
        has(errors_after(tmp, M, "max_office_days = 5", "max_office_days = 6"), "max_office_days must be 0 to 5")
        has(errors_after(tmp, M, "relocate = false", "relocate = 1"), "relocate must be bool")
        has(errors_after(tmp, M, "core = 3", "core = 0"), "weights.core must be above 0")
        has(errors_after(tmp, M, "partial_factor = 0.5", "partial_factor = 2"), "partial_factor must be 0 to 1")
        has(errors_after(tmp, M, "minor = 1", "minor = 1\nmajor = 4"), "weights.major is unknown")
        has(errors_after(tmp, M, "soft_conflict_penalty = 10", "soft_conflict_penalty = -1"), "must not be negative")
        has(errors_after(tmp, M, "uncertainty_steps = 1", "uncertainty_steps = 5"),
            "uncertainty_steps must be 0, 1 or 2")
        # left out, they get their defaults
        folder = from_template(tmp)
        f = folder / M
        text = f.read_text()
        start = text.index("[scoring.weights]")
        text = text[:start] + text[text.index("[[experience]]"):]
        for line in ("level_stretch = 1", "max_office_days = 5", "relocate = false"):
            text = text.replace(line, "")
        f.write_text(text)
        profile, errors = P.load_profile(folder)
        assert errors == [], errors
        s = profile["manifest"]["search"]
        assert (s["level_stretch"], s["max_office_days"], s["relocate"]) == (1, 5, False)
        assert profile["manifest"]["scoring"]["weights"] == P.WEIGHT_DEFAULTS
        shutil.rmtree(folder)
        # interview.md: every fact and Do not say item needs a source row (CV or P)
        I = "experience/_template/interview.md"
        has(errors_after(tmp, I, "| A limit | What is not true, and what is | P | EX-X1 |\n", ""),
            "EX-X1 has no row with a source")
        has(errors_after(tmp, I, "| One line in your words | P |", "| One line in your words | R |"),
            "only CV (the source CV) and P (the person said it) count, nothing invented")
        has(errors_after(tmp, I, "| One line in your words | P |", "| One line in your words |  |"),
            "has no source (CV or P)")
        has(errors_after(tmp, I, "| P | EX-F1 |", "| P | EX-F1, EX-F9 |"), "EX-F9 is not an ID")
        has(errors_after(tmp, I, "| P | EX-F1 |", "| P | EX-F1, EX-B1 |"), "EX-B1 is a bullet")
        has(errors_after(tmp, I, "| P | EX-F1 |", "| EX-F1 |"), "expected 4 columns")
        has(errors_after(tmp, I, "| Topic | Answer | Source | Facts |", "| Topic | Answer | Facts |"),
            "the table must start with")
        has(errors_after(tmp, I, "## Open questions\n", "## Open questions\nNot a list line\n"),
            "expected '- question'")
        assert errors_after(tmp, I, "| CV | EX-F2 |", "| CV, P | EX-F2 |") == []
        assert errors_after(tmp, I, "One line in your words", "Pipes \\| inside an answer") == []
        folder = from_template(tmp)
        f = folder / I
        f.write_text(f.read_text().replace("## Open questions\n", "## Open questions\n\n- How many users?\n"))
        profile, errors = P.load_profile(folder)
        assert errors == [] and len(profile["warnings"]) == 1 and "open question: How many users?" in \
            profile["warnings"][0], (errors, profile["warnings"])
        assert [r["ids"] for r in profile["interviews"]["EX"]["rows"]] == [["EX-F1"], ["EX-F2"], ["EX-X1"]]
        # questions to ask later only strengthen a claim: kept, never a warning
        f.write_text(f.read_text() + "\n- How many rows a day?\n- Team size?\n")
        profile, errors = P.load_profile(folder)
        assert errors == [] and len(profile["warnings"]) == 1, (errors, profile["warnings"])
        iv = profile["interviews"]["EX"]
        assert [q for _, q in iv["open"]] == ["How many users?"], iv
        assert [q for _, q in iv["later"]] == ["How many rows a day?", "Team size?"], iv
        (folder / I).unlink()                     # without interview.md the profile is checked as before
        assert P.load_profile(folder)[1] == []
        shutil.rmtree(folder)
        has(errors_after(tmp, I, "## Could ask later", "## Could ask later\nNot a list line"),
            "under '## Could ask later' expected '- question'")
        # contacts from [person] stay in profile.toml
        has(errors_after(tmp, K, "Another one.", "Another one, mail me at YOU@example.com."),
            "contains the email from [person]")
        folder = from_template(tmp)
        m = folder / M
        m.write_text(m.read_text().replace('phone = ""', 'phone = "+44 7700 900123"'))
        assert P.load_profile(folder)[1] == []
        (folder / "source").mkdir()
        (folder / "source" / "cv.md").write_text("Call +44 (7700) 900-123 any time.\n")
        has(P.load_profile(folder)[1], "source/cv.md: contains the phone from [person]")
        (folder / "source" / "cv.md").write_text("Phone removed.\n")
        assert P.load_profile(folder)[1] == []
        shutil.rmtree(folder)
        # a comment that holds an ID-like line is ignored
        assert errors_after(tmp, K, "## Facts", "## Facts\n<!--\n- [EX-F1] in a comment\n-->") == []
        # two entries may not share a prefix
        folder = from_template(tmp)
        m = folder / "profile.toml"
        m.write_text(m.read_text() + m.read_text()[m.read_text().index("[[experience]]"):])
        has(P.load_profile(folder)[1], "'EX' is used twice")
        shutil.rmtree(folder)

        # which profile is used
        repo = Path(tmp) / "repo"
        assert P.find_profile(repo) == repo / "examples" / "alex"
        assert P.find_profile(repo, "elsewhere") == Path("elsewhere")
        (repo / "profile").mkdir(parents=True)
        (repo / "profile" / "profile.toml").write_text("")
        assert P.find_profile(repo) == repo / "profile"
        assert P.load_profile(Path(tmp) / "none")[1][0].endswith("not found")
    print("profile_store checks passed")


if __name__ == "__main__":
    main()
