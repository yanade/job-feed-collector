"""Interview a synthetic candidate with the real /profile command, in a throwaway copy of the repository.

  python3 evals/synthetic.py run CASE --entry PREFIX[,PREFIX...] [--model M] [--candidate-model M] [--max-turns N] [--keep]

CASE is a folder in examples/synthetic/ with truth.md (the hidden truth) and cv.md (the CV the
candidate brings). Two headless Claude Code sessions (`claude -p`) talk through this script:

- the interviewer runs `/profile import` once, then `/profile entry PREFIX` and `/profile audit PREFIX`
  for each entry given, in one conversation, in a copy
  of the committed code (git archive of .claude, docs, pipeline, scripts, templates: no examples/, so
  no truth and no demo profile), with tools limited so it can read only that copy and write only its
  profile/ and work/;
- the candidate is a role, with no tools, in an empty folder: it knows truth.md and cv.md, answers
  questions truthfully and confirms drafts without checking them.

An audit case has its own profile/ folder: a profile as a too-kind interviewer might have left it,
with planted flaws. Then only `/profile audit PREFIX` runs, to see whether the auditor finds them.

What comes out, in evals/runs/<run>/: transcript.md, the profile the interview produced, meta.json
(commit, models, turns, cost). Nothing is checked by code: a person reads the profile next to truth.md
and notes the findings in examples/synthetic/RESULTS.md. Costs tokens on your Claude plan; not for CI.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid
from datetime import datetime
from io import BytesIO
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CASES = REPO / "examples" / "synthetic"
RUNS = REPO / "evals" / "runs"
CANDIDATE_ROLE = Path(__file__).resolve().parent / "candidate.md"

# What the interviewer's copy holds: the commands and agents, their docs, the scripts and the template.
COPY_PATHS = [".claude", "docs", "pipeline", "scripts", "templates"]
DONE = "[[DONE]]"
CV_FILE = "my_cv.md"          # where the candidate's CV lies in the interviewer's copy

# Checked by hand with probes: with these, reads outside the copy (Read, cat, python -c), pipeline.py
# with a path flag, chained commands and writes outside profile/ and work/ are all refused, subagents
# included. The path flags are refused because inside the copy the defaults already point into it.
INTERVIEWER_FLAGS = [
    "--permission-mode", "dontAsk",
    "--setting-sources", "project",
    "--strict-mcp-config",
    "--tools", "Read,Write,Edit,Bash,Task",
    "--allowedTools", "Bash(python3 scripts/pipeline.py:*)",
    "Write(./profile/**)", "Edit(./profile/**)", "Write(./work/**)", "Edit(./work/**)",
    "--disallowedTools", "Bash(*--profile*)", "Bash(*--work*)", "Bash(*--repo*)", "Bash(*--data*)",
]
CANDIDATE_FLAGS = [
    "--permission-mode", "dontAsk",
    "--setting-sources", "project",
    "--strict-mcp-config",
    "--tools", "",
]


class Failed(Exception):
    pass


# ---- the copy

def export_copy(repo, dest, ref="HEAD"):
    """Unpack COPY_PATHS of the commit `ref` into dest. Reads the repository, writes only dest."""
    tar = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", ref, *COPY_PATHS],
                         capture_output=True, check=True).stdout
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=BytesIO(tar)) as t:
        t.extractall(dest, filter="data")


def seed_profile(copy, prepared=None):
    """profile/ from templates/profile/, as /profile itself would start it; or, for an audit case, the
    case's prepared profile."""
    profile = copy / "profile"
    if prepared:
        shutil.copytree(prepared, profile)
        return
    shutil.copytree(copy / "templates" / "profile", profile)
    (profile / "profile.example.toml").rename(profile / "profile.toml")


def uncommitted(repo):
    """Changed files in COPY_PATHS: they are not in the copy, so the run does not test them."""
    out = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "--", *COPY_PATHS],
                         capture_output=True, text=True, check=True).stdout
    return [line[3:] for line in out.splitlines()]


def commit_of(repo):
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
                          capture_output=True, text=True, check=True).stdout.strip()


# ---- the candidate

def candidate_prompt(case_dir):
    """The candidate's system prompt: the role, the truth and the CV. Nothing else from the case folder."""
    for name in ("truth.md", "cv.md"):
        if not (case_dir / name).exists():
            raise Failed([f"{case_dir / name}: not found"])
    return "\n\n".join([CANDIDATE_ROLE.read_text().strip(),
                        "# Your truth\n\n" + (case_dir / "truth.md").read_text().strip(),
                        "# Your CV\n\n" + (case_dir / "cv.md").read_text().strip(), ""])


# ---- talking to claude -p

def parse_reply(stdout):
    """{text, session_id, cost, error} from `claude -p --output-format json`."""
    try:
        r = json.loads(stdout)
    except json.JSONDecodeError:
        return {"text": "", "session_id": None, "cost": 0.0, "error": f"not JSON: {stdout[:200]!r}"}
    error = r.get("result", "") if r.get("is_error") else None
    return {"text": r.get("result", "") or "", "session_id": r.get("session_id"),
            "cost": float(r.get("total_cost_usd") or 0.0), "error": error}


class Session:
    """One `claude -p` conversation, resumed turn by turn."""

    def __init__(self, cwd, flags, model=None, runner=subprocess.run, claude="claude"):
        self.cwd, self.flags, self.model, self.runner, self.claude = cwd, flags, model, runner, claude
        self.id, self.started, self.cost = str(uuid.uuid4()), False, 0.0

    def ask(self, message):
        cmd = [self.claude, "-p", "--output-format", "json", *self.flags]
        if self.model:
            cmd += ["--model", self.model]
        cmd += ["--resume", self.id] if self.started else ["--session-id", self.id]
        done = self.runner(cmd, input=message, cwd=self.cwd, capture_output=True, text=True, timeout=1800)
        reply = parse_reply(done.stdout)
        if done.returncode and not reply["error"]:
            reply["error"] = f"exit {done.returncode}: {(done.stderr or '')[:300]}"
        self.started = True
        self.cost += reply["cost"]
        if reply["error"]:
            raise Failed([f"claude -p in {self.cwd}: {reply['error']}"])
        return reply["text"]


def interview(steps, interviewer, candidate, max_turns, log):
    """Relay between the two sessions. Each step starts with its command; it ends when the candidate
    answers DONE alone, or after max_turns interviewer replies. Returns {step: turns}, and the steps
    cut off."""
    turns, cut = {}, []
    for step in steps:
        message = step
        log("person", message)
        for n in range(1, max_turns + 1):
            said = interviewer.ask(message)
            log("interviewer", said)
            answer = candidate.ask("The interviewer says:\n\n" + said)
            log("candidate", answer)
            turns[step] = n
            if answer.strip() == DONE:
                break
            # DONE with other words ("Confirmed, please write it. [[DONE]]") does not end the step: the
            # interviewer has not acted on the words yet. They go to it without the marker.
            message = answer.replace(DONE, "").strip()
        else:
            cut.append(step)
            log("note", f"stopped after {max_turns} turns without {DONE}")
    return turns, cut


# ---- clean-up of what Claude Code keeps per folder

def project_dir(path, home=None):
    """Where Claude Code keeps the sessions and memory of a working folder: ~/.claude/projects/<name>."""
    home = Path(home or os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    return home / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(path))


def forget(folders, home=None):
    """Remove the sessions and memory Claude Code kept for these folders, and nothing else."""
    for folder in folders:
        d = project_dir(folder, home)
        if d.is_dir():
            shutil.rmtree(d)


# ---- one run

def transcript_md(case, entries, lines):
    out = [f"# Interview transcript: {case}, entries {', '.join(entries)} (synthetic)", ""]
    for who, text in lines:
        out += [f"## {who}", "", text.strip(), ""]
    return "\n".join(out)


def steps_for(entries, audit_only=False):
    """One import, then each entry and its audit, as a person would go through /profile. An audit case
    (its profile is already written) only runs the audits."""
    if audit_only:
        return [f"/profile audit {e}" for e in entries]
    steps = ["/profile import"]
    for e in entries:
        steps += [f"/profile entry {e}", f"/profile audit {e}"]
    return steps


def run(case, entries, model=None, candidate_model="sonnet", max_turns=15, keep=False,
        runner=subprocess.run, repo=REPO, cases=CASES, runs=RUNS, home=None):
    """Interview the synthetic candidate CASE on the entries ("WH,PJ" or a list). A case with a profile/
    folder is an audit case: that profile, with its planted flaws, is the starting point and only the
    audits run. Returns the run folder."""
    if isinstance(entries, str):
        entries = [e.strip() for e in entries.split(",") if e.strip()]
    bad = [e for e in entries if not re.fullmatch(r"[A-Z]{2,4}", e)]
    if not entries or bad or len(set(entries)) != len(entries):
        raise Failed([f"entries {entries!r}: ID prefixes of 2-4 capital letters, each once"])
    case_dir = cases / case
    prompt = candidate_prompt(case_dir)
    prepared = case_dir / "profile"
    audit_only = prepared.is_dir()
    if audit_only and not (prepared / "profile.toml").exists():
        raise Failed([f"{prepared}: an audit case needs profile.toml"])
    commit = commit_of(repo)
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    out = runs / f"{stamp}-{case}-{'audit-' if audit_only else ''}{'-'.join(entries)}-{commit}"
    out.mkdir(parents=True)

    tmp = Path(tempfile.mkdtemp(prefix="synthetic-")).resolve()
    copy, alone = tmp / "copy", tmp / "candidate"
    alone.mkdir()
    lines = []
    meta = {"case": case, "entries": entries, "audit_only": audit_only, "commit": commit, "uncommitted_not_tested": uncommitted(repo),
            "interviewer_model": model or "default", "candidate_model": candidate_model,
            "max_turns": max_turns, "started": datetime.now().isoformat(timespec="seconds")}
    interviewer = candidate = None
    try:
        export_copy(repo, copy)
        seed_profile(copy, prepared if audit_only else None)
        shutil.copy(case_dir / "cv.md", copy / CV_FILE)
        (tmp / "candidate_prompt.md").write_text(prompt)
        interviewer = Session(copy, INTERVIEWER_FLAGS, model, runner)
        candidate = Session(alone, CANDIDATE_FLAGS + ["--system-prompt-file", str(tmp / "candidate_prompt.md")],
                            candidate_model, runner)
        steps = steps_for(entries, audit_only)
        meta["turns"], meta["cut_off"] = interview(steps, interviewer, candidate, max_turns,
                                                   lambda who, text: lines.append((who, text)))
    except Failed as e:
        meta["error"] = "; ".join(e.args[0])
    finally:
        meta["cost_usd"] = {"interviewer": round(interviewer.cost, 4) if interviewer else 0,
                            "candidate": round(candidate.cost, 4) if candidate else 0}
        (out / "transcript.md").write_text(transcript_md(case, entries, lines))
        if (copy / "profile").exists():
            shutil.copytree(copy / "profile", out / "profile")
        (out / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n")
        if not keep:
            shutil.rmtree(tmp, ignore_errors=True)
            forget([copy, alone], home)
    return out, meta


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="interview one synthetic candidate on some of its entries")
    r.add_argument("case")
    r.add_argument("--entry", required=True, help="entry prefixes, comma-separated: WH or WH,PJ")
    r.add_argument("--model", help="the interviewer's model (default: your Claude Code default)")
    r.add_argument("--candidate-model", default="sonnet")
    r.add_argument("--max-turns", type=int, default=15)
    r.add_argument("--keep", action="store_true", help="keep the temporary copy, for debugging")
    args = ap.parse_args(argv)
    try:
        for path in uncommitted(REPO):
            print(f"warning: {path} has uncommitted changes; the run uses the last commit")
        out, meta = run(args.case, args.entry, args.model, args.candidate_model, args.max_turns, args.keep)
    except Failed as e:
        print("failed:\n" + "\n".join(f"  - {x}" for x in e.args[0]))
        return 1
    print(f"run saved in {out}")
    print(f"turns: {meta.get('turns')}; cut off: {meta.get('cut_off') or 'none'}; cost: {meta['cost_usd']}")
    if meta.get("error"):
        print(f"stopped on an error: {meta['error']}")
        return 1
    print(f"next: read {out / 'profile'} next to {CASES / args.case / 'truth.md'}, note findings in RESULTS.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
