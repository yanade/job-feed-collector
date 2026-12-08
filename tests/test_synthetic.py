"""evals/synthetic.py: the synthetic-candidate interview, with a fake `claude -p` (no AI, no tokens)."""

import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "evals"))
import synthetic as SY  # noqa: E402


def reply(text, cost=0.01, error=False):
    return json.dumps({"result": text, "session_id": "s", "total_cost_usd": cost, "is_error": error})


class FakeClaude:
    """Stands in for subprocess.run: the interviewer runs in .../copy, the candidate in .../candidate."""

    def __init__(self, interviewer, candidate):
        self.scripts = {"copy": list(interviewer), "candidate": list(candidate)}
        self.calls = []

    def __call__(self, cmd, input, cwd, **kw):
        role = cwd.name
        self.calls.append((role, cmd, input, cwd))
        text = self.scripts[role].pop(0)
        if role == "copy":   # the interviewer may write the profile, as the real one does
            (cwd / "profile" / "written_by_interviewer.md").write_text(text)
        return SimpleNamespace(stdout=reply(text), stderr="", returncode=0)


@pytest.fixture
def case(tmp_path):
    folder = tmp_path / "cases" / "c1"
    folder.mkdir(parents=True)
    (folder / "truth.md").write_text("I was one of five; nobody reported to me.")
    (folder / "cv.md").write_text("Led the migration of reporting.")
    (folder / "traps.md").write_text("T1: 'Led' is a trap.")
    return folder


# ---- the copy

def test_the_copy_holds_the_code_but_no_examples_and_no_git(tmp_path):
    SY.export_copy(REPO, tmp_path / "copy")
    names = sorted(p.name for p in (tmp_path / "copy").iterdir())
    assert names == sorted(SY.COPY_PATHS)
    assert (tmp_path / "copy" / ".claude" / "commands" / "profile.md").exists()
    assert (tmp_path / "copy" / "scripts" / "pipeline.py").exists()
    assert not (tmp_path / "copy" / "examples").exists()
    assert not (tmp_path / "copy" / ".git").exists()


def test_making_a_copy_leaves_the_repository_unchanged(tmp_path):
    def status():
        return subprocess.run(["git", "-C", str(REPO), "status", "--porcelain"],
                              capture_output=True, text=True, check=True).stdout
    before = status()
    SY.export_copy(REPO, tmp_path / "copy")
    assert status() == before


def test_the_profile_starts_from_the_template(tmp_path):
    SY.export_copy(REPO, tmp_path / "copy")
    SY.seed_profile(tmp_path / "copy")
    profile = tmp_path / "copy" / "profile"
    assert (profile / "profile.toml").exists() and not (profile / "profile.example.toml").exists()
    assert (profile / "experience" / "_template" / "knowledge.md").exists()


# ---- the interviewer's limits

def test_the_interviewer_may_write_only_profile_and_work():
    flags = SY.INTERVIEWER_FLAGS
    writes = [f for f in flags if f.startswith(("Write(", "Edit("))]
    assert sorted(writes) == ["Edit(./profile/**)", "Edit(./work/**)", "Write(./profile/**)", "Write(./work/**)"]
    assert "dontAsk" in flags and "--strict-mcp-config" in flags


def test_the_interviewer_may_not_point_the_pipeline_elsewhere():
    denied = SY.INTERVIEWER_FLAGS[SY.INTERVIEWER_FLAGS.index("--disallowedTools") + 1:]
    for flag in ("--profile", "--work", "--repo", "--data"):
        assert f"Bash(*{flag}*)" in denied
    allowed_bash = [f for f in SY.INTERVIEWER_FLAGS if f.startswith("Bash(") and f not in denied]
    assert allowed_bash == ["Bash(python3 scripts/pipeline.py:*)"]


def test_the_candidate_has_no_tools():
    i = SY.CANDIDATE_FLAGS.index("--tools")
    assert SY.CANDIDATE_FLAGS[i + 1] == ""


# ---- the candidate

def test_the_candidate_knows_the_truth_and_the_cv_but_not_the_traps(case):
    prompt = SY.candidate_prompt(case)
    assert "one of five" in prompt and "Led the migration" in prompt
    assert "is a trap" not in prompt
    assert SY.DONE in prompt


def test_a_case_without_a_truth_is_refused(case):
    (case / "truth.md").unlink()
    with pytest.raises(SY.Failed):
        SY.candidate_prompt(case)


# ---- claude -p replies

def test_a_reply_gives_text_session_and_cost():
    r = SY.parse_reply(reply("Hello", cost=0.25))
    assert r == {"text": "Hello", "session_id": "s", "cost": 0.25, "error": None}


@pytest.mark.parametrize("stdout", [reply("Failed to authenticate", error=True), "not json"])
def test_an_error_reply_is_an_error(stdout):
    assert SY.parse_reply(stdout)["error"]


def test_a_session_starts_with_its_id_then_resumes_it(tmp_path):
    fake = FakeClaude([], ["one", "two"])
    s = SY.Session(tmp_path / "candidate", ["--x"], "sonnet", fake)
    (tmp_path / "candidate").mkdir()
    s.ask("first")
    s.ask("second")
    (_, first, msg, _), (_, second, _, _) = fake.calls
    assert first[first.index("--session-id") + 1] == s.id and "--resume" not in first
    assert second[second.index("--resume") + 1] == s.id and "--session-id" not in second
    assert msg == "first" and "--model" in first and round(s.cost, 2) == 0.02


def test_a_failed_call_stops_the_session(tmp_path):
    def broken(cmd, **kw):
        return SimpleNamespace(stdout=reply("OAuth session expired", error=True), stderr="", returncode=1)
    with pytest.raises(SY.Failed):
        SY.Session(tmp_path, [], None, broken).ask("hi")


# ---- the relay

class Scripted:
    def __init__(self, answers):
        self.answers, self.heard = list(answers), []

    def ask(self, message):
        self.heard.append(message)
        return self.answers.pop(0)


def test_each_step_starts_with_its_command_and_ends_on_done():
    interviewer = Scripted(["Paste your CV?", "Entries: WH. OK?", "Saved. Next: entry WH?", "Tell me about WH."])
    candidate = Scripted(["It is in my_cv.md", "Fine.", SY.DONE, SY.DONE])
    log = []
    turns, cut = SY.interview(["/profile import", "/profile entry WH"], interviewer, candidate, 5,
                              lambda who, text: log.append(who))
    assert turns == {"/profile import": 3, "/profile entry WH": 1} and cut == []
    assert interviewer.heard == ["/profile import", "It is in my_cv.md", "Fine.", "/profile entry WH"]
    assert candidate.heard[0] == "The interviewer says:\n\nPaste your CV?"
    assert log[:3] == ["person", "interviewer", "candidate"]


def test_done_inside_a_confirmation_does_not_end_the_step():
    """Seen in a real run: "Please write it. [[DONE]]" ended the step before anything was written."""
    interviewer = Scripted(["Draft: BB-F1. Confirm?", "Written profile/experience/bb. Next: audit?"])
    candidate = Scripted(["Yes, please write it. [[DONE]]", SY.DONE])
    turns, cut = SY.interview(["/profile entry BB"], interviewer, candidate, 5, lambda who, text: None)
    assert turns == {"/profile entry BB": 2} and cut == []
    assert interviewer.heard[1] == "Yes, please write it."


def test_a_step_without_done_is_cut_off_at_the_turn_limit():
    interviewer = Scripted(["Q1", "Q2", "Next step"])
    candidate = Scripted(["A1", "A2", SY.DONE])
    log = []
    turns, cut = SY.interview(["/profile import", "/profile entry WH"], interviewer, candidate, 2,
                              lambda who, text: log.append((who, text)))
    assert cut == ["/profile import"] and turns["/profile import"] == 2
    assert ("note", f"stopped after 2 turns without {SY.DONE}") in log
    assert interviewer.heard[2] == "/profile entry WH"


# ---- clean-up

def test_only_the_folders_own_session_data_is_removed(tmp_path):
    home = tmp_path / "claude-home"
    mine = SY.project_dir("/private/var/x/synthetic-ab_c/copy", home)
    other = SY.project_dir("/Users/someone/project", home)
    assert mine.name == "-private-var-x-synthetic-ab-c-copy"
    for d in (mine, other):
        d.mkdir(parents=True)
    SY.forget(["/private/var/x/synthetic-ab_c/copy", "/no/such/folder"], home)
    assert not mine.exists() and other.exists()


# ---- a whole run, with a fake claude

def test_a_run_saves_transcript_profile_and_meta_and_cleans_up(tmp_path, case):
    fake = FakeClaude(
        interviewer=["Where is your CV?", "Entries saved. Next: entry WH?", "Drafted WH. Next: audit?", "Audit done."],
        candidate=["In my_cv.md.", SY.DONE, SY.DONE, SY.DONE])
    out, meta = SY.run("c1", "WH", runner=fake, cases=case.parent, runs=tmp_path / "runs",
                       home=tmp_path / "claude-home")
    assert meta["turns"] == {"/profile import": 2, "/profile entry WH": 1, "/profile audit WH": 1}
    assert meta["cut_off"] == [] and "error" not in meta
    assert meta["cost_usd"] == {"interviewer": 0.04, "candidate": 0.04}
    assert json.loads((out / "meta.json").read_text())["entries"] == ["WH"]
    text = (out / "transcript.md").read_text()
    assert "(synthetic)" in text and "/profile audit WH" in text and "Where is your CV?" in text
    assert (out / "profile" / "profile.toml").exists()
    copy = fake.calls[0][3]
    assert not copy.exists(), "the temporary copy is removed"
    assert (copy / SY.CV_FILE).parent == copy
    first_prompt = fake.calls[1][1]
    prompt_file = first_prompt[first_prompt.index("--system-prompt-file") + 1]
    assert prompt_file.endswith("candidate_prompt.md")


def test_the_cv_reaches_the_interviewers_copy_and_the_traps_do_not(tmp_path, case):
    seen = {}

    def fake(cmd, input, cwd, **kw):
        if cwd.name == "copy":
            seen["files"] = sorted(p.name for p in cwd.iterdir())
            seen["cv"] = (cwd / SY.CV_FILE).read_text()
        return SimpleNamespace(stdout=reply(SY.DONE), stderr="", returncode=0)

    SY.run("c1", "WH", runner=fake, cases=case.parent, runs=tmp_path / "runs", home=tmp_path / "h")
    assert seen["cv"] == "Led the migration of reporting."
    assert SY.CV_FILE in seen["files"] and "examples" not in seen["files"]
    assert not any("trap" in f or "truth" in f for f in seen["files"])


def test_an_error_still_saves_what_there_is(tmp_path, case):
    calls = []

    def fake(cmd, input, cwd, **kw):
        calls.append(cwd.name)
        if cwd.name == "candidate":
            return SimpleNamespace(stdout=reply("rate limited", error=True), stderr="", returncode=1)
        return SimpleNamespace(stdout=reply("Where is your CV?"), stderr="", returncode=0)

    out, meta = SY.run("c1", "WH", runner=fake, cases=case.parent, runs=tmp_path / "runs", home=tmp_path / "h")
    assert "rate limited" in meta["error"]
    assert "Where is your CV?" in (out / "transcript.md").read_text()
    assert calls == ["copy", "candidate"]


@pytest.mark.parametrize("entries", ["wh", "", "WH,WH", "WH,P"])
def test_bad_entry_prefixes_are_refused(tmp_path, case, entries):
    with pytest.raises(SY.Failed):
        SY.run("c1", entries, runner=None, cases=case.parent, runs=tmp_path / "runs")


def test_one_import_then_each_entry_with_its_audit():
    assert SY.steps_for(["WH", "PJ"]) == ["/profile import", "/profile entry WH", "/profile audit WH",
                                          "/profile entry PJ", "/profile audit PJ"]


def test_an_audit_case_runs_only_the_audits():
    assert SY.steps_for(["WH", "PJ"], audit_only=True) == ["/profile audit WH", "/profile audit PJ"]


def test_an_audit_case_starts_from_its_own_profile(tmp_path, case):
    prepared = case / "profile"
    (prepared / "experience" / "WH").mkdir(parents=True)
    (prepared / "profile.toml").write_text("# planted profile\n")
    (prepared / "experience" / "WH" / "knowledge.md").write_text("- [WH-F1] Led everything.\n")
    seen = {}

    def fake(cmd, input, cwd, **kw):
        if cwd.name == "copy":
            seen.setdefault("first", input)
            seen["toml"] = (cwd / "profile" / "profile.toml").read_text()
            seen["files"] = sorted(p.name for p in cwd.iterdir())
        return SimpleNamespace(stdout=reply(SY.DONE), stderr="", returncode=0)

    out, meta = SY.run("c1", "WH", runner=fake, cases=case.parent, runs=tmp_path / "runs", home=tmp_path / "h")
    assert meta["audit_only"] and list(meta["turns"]) == ["/profile audit WH"]
    assert seen["first"] == "/profile audit WH" and seen["toml"] == "# planted profile\n"
    assert "-c1-audit-WH-" in out.name
    assert not any("trap" in f or "truth" in f for f in seen["files"])
    assert (out / "profile" / "experience" / "WH" / "knowledge.md").exists()


def test_an_audit_case_without_a_manifest_is_refused(tmp_path, case):
    (case / "profile").mkdir()
    with pytest.raises(SY.Failed):
        SY.run("c1", "WH", runner=None, cases=case.parent, runs=tmp_path / "runs")


def test_a_run_over_two_entries_is_one_conversation(tmp_path, case):
    fake = FakeClaude(interviewer=["Saved entries."] + ["Done, next?"] * 4, candidate=[SY.DONE] * 5)
    out, meta = SY.run("c1", "WH,PJ", runner=fake, cases=case.parent, runs=tmp_path / "runs",
                       home=tmp_path / "h")
    assert meta["entries"] == ["WH", "PJ"] and out.name.split("-c1-")[1].startswith("WH-PJ-")
    assert list(meta["turns"]) == SY.steps_for(["WH", "PJ"])
    interviewer_ids = {c[1][c[1].index("--resume") + 1] for c in fake.calls[2:] if c[0] == "copy"}
    assert len(interviewer_ids) == 1
