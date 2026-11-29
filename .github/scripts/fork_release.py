#!/usr/bin/env python3
"""Versions, tags and release environment of this fork. See FORK.md.

A fork release is `<base>-fork.<n>`, tagged `fork-v<base>-fork.<n>`:

- `<base>` is the newest upstream release tag (`YYYY.M.P`) reachable from the released commit.
- `<n>` is global and only rises: it does not restart for a new base, so the Android version code
  derived from it never goes down.

Usage:
    python3 .github/scripts/fork_release.py sync [--push] [--tag 2026.12.0] [--no-release]
    python3 .github/scripts/fork_release.py sync --continue --tag 2026.12.0 [--push]
    python3 .github/scripts/fork_release.py cut [--push] [--remote origin] [--branch main]
    python3 .github/scripts/fork_release.py env --tag fork-v2026.11.2-fork.1

`sync` exits 0 when it synced (or upstream was already included) and 2 when the merge has
conflicts: resolve them, `git add -A`, then run `sync --continue --tag <upstream tag>`.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

TAG_PREFIX = "fork-v"
UPSTREAM_TAG = re.compile(r"^(\d{4})\.(\d{1,2})\.(\d{1,2})$")
FORK_VERSION = re.compile(r"^(?P<base>(\d{4})\.(\d{1,2})\.(\d{1,2}))-fork\.(?P<n>\d+)$")

# versionCode = (YY * 10^7) + (MM * 10^5) + (patch * 10^3) + n, with n < 1000 and patch < 100.
# 2026.11.2-fork.7 gives 261102007; the Android limit of 2_100_000_000 is reached in year 2210.
MAX_FORK_NUMBER = 999
MAX_PATCH = 99

EXIT_CONFLICT = 2
# The only workflow the fork runs. Every upstream workflow is disabled in the repository settings.
FORK_WORKFLOW = ".github/workflows/fork-release.yml"
STATE_FILE = Path(".fork/state.json")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def base_version(rev: str = "HEAD") -> str:
    """The newest upstream release tag reachable from `rev`."""
    tags = git("tag", "--merged", rev).splitlines()
    versions = [tuple(int(p) for p in m.groups()) for t in tags if (m := UPSTREAM_TAG.match(t))]
    if not versions:
        raise SystemExit(
            "No upstream release tag (YYYY.M.P) is reachable. Fetch them: git fetch upstream --tags"
        )
    year, month, patch = max(versions)
    return f"{year}.{month}.{patch}"


def next_fork_number() -> int:
    highest = 0
    for tag in git("tag", "--list", f"{TAG_PREFIX}*").splitlines():
        if m := FORK_VERSION.match(tag.removeprefix(TAG_PREFIX)):
            highest = max(highest, int(m.group("n")))
    return highest + 1


def version_code(version: str) -> int:
    m = FORK_VERSION.match(version)
    if not m:
        raise SystemExit(f"{version} is not <YYYY.M.P>-fork.<n>")
    year, month, patch = (int(p) for p in m.group("base").split("."))
    n = int(m.group("n"))
    if n > MAX_FORK_NUMBER or patch > MAX_PATCH:
        raise SystemExit(f"{version} does not fit the version code scheme, see FORK.md")
    return (year % 100) * 10**7 + month * 10**5 + patch * 10**3 + n


def previous_fork_tag(tag: str) -> str:
    try:
        return git("describe", "--tags", "--abbrev=0", "--match", f"{TAG_PREFIX}*", f"{tag}^")
    except subprocess.CalledProcessError:
        return ""


def highest_released_code(excluding: str = "") -> tuple[int, str]:
    """The highest version code of the existing fork tags, and the tag that has it."""
    best = (0, "")
    for tag in git("tag", "--list", f"{TAG_PREFIX}*").splitlines():
        if tag == excluding:
            continue
        if FORK_VERSION.match(tag.removeprefix(TAG_PREFIX)):
            best = max(best, (version_code(tag.removeprefix(TAG_PREFIX)), tag))
    return best


def check_version_order(version: str, tag: str) -> None:
    """Fails when an earlier fork tag already has this or a higher version code.

    Android refuses an update whose version code is not higher than the installed one.
    """
    code = version_code(version)
    highest, highest_tag = highest_released_code(excluding=tag)
    if highest >= code:
        raise SystemExit(
            f"{tag} has version code {code}, but {highest_tag} already has {highest}. "
            "Android would refuse it as a downgrade."
        )


def assert_releasable_tree(branch: str) -> None:
    current = git("rev-parse", "--abbrev-ref", "HEAD")
    if current != branch:
        raise SystemExit(f"Check out {branch} first (currently on {current}).")
    if git("status", "--porcelain"):
        raise SystemExit("The worktree has changes. Commit or discard them first; do not stash them away.")


def cmd_env(args: argparse.Namespace) -> None:
    tag = args.tag
    if not tag.startswith(TAG_PREFIX):
        raise SystemExit(f"{tag} does not start with {TAG_PREFIX}")
    version = tag.removeprefix(TAG_PREFIX)
    m = FORK_VERSION.match(version)
    if not m:
        raise SystemExit(f"{tag} is not {TAG_PREFIX}<YYYY.M.P>-fork.<n>")
    check_version_order(version, tag)
    entries = {
        "FORK_TAG": tag,
        "FORK_VERSION": version,
        "FORK_BASE_VERSION": m.group("base"),
        "FORK_BUILD_NUMBER": m.group("n"),
        "FORK_VERSION_CODE": str(version_code(version)),
        "PREVIOUS_FORK_TAG": previous_fork_tag(tag),
    }
    for key, value in entries.items():
        print(f"{key}={value}")


def cut_release(branch: str, remote: str, push: bool) -> str:
    base = base_version()
    version = f"{base}-fork.{next_fork_number()}"
    tag = f"{TAG_PREFIX}{version}"
    check_version_order(version, tag)
    code = version_code(version)
    git("tag", "-a", tag, "-m", f"Home Assistant fork {version} (upstream {base})")
    print(f"{tag}\n  version {version}\n  version code {code}")
    if push:
        # The base release tag goes along, so Reckon in CI sees the same history as here.
        subprocess.run(["git", "push", remote, branch, base, tag], check=True)
        print(f"Pushed {branch} and {tag} to {remote}.")
        disable_upstream_workflows(remote)
    else:
        print(f"\nPush it with:\n  git push {remote} {branch} {base} {tag}")
    return tag


UPSTREAM_REPOSITORY = "home-assistant/android"


def fork_repository(remote: str) -> str:
    """`owner/name` of the fork, from the URL of `remote`. Never the upstream repository."""
    url = git("config", "--get", f"remote.{remote}.url")
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", url)
    if not m:
        raise SystemExit(f"{remote} ({url}) is not a GitHub repository.")
    repository = m.group(1)
    if repository.lower() == UPSTREAM_REPOSITORY:
        raise SystemExit(f"{remote} points at {UPSTREAM_REPOSITORY}, not at the fork.")
    return repository


def disable_upstream_workflows(remote: str) -> None:
    """Disables every workflow file of the fork repository except FORK_WORKFLOW.

    GitHub has no per-workflow switch in git, so a workflow that an upstream merge adds starts
    enabled. It only appears once the branch is pushed, so this runs after the push. The
    repository is always passed explicitly: without it, `gh` may resolve the upstream remote.
    """
    repository = fork_repository(remote)
    try:
        listing = subprocess.run(
            ["gh", "workflow", "list", "--all", "--json", "path,state", "-R", repository],
            check=True, capture_output=True, text=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError) as e:
        print(f"warning: could not list the workflows of {repository} ({e}); disable new ones by hand",
              file=sys.stderr)
        return
    for workflow in json.loads(listing):
        path = workflow["path"]
        # `dynamic/...` entries are GitHub features (Dependabot, CodeQL, Copilot), not files.
        if not path.startswith(".github/workflows/") or path == FORK_WORKFLOW:
            continue
        if workflow["state"] == "active":
            subprocess.run(["gh", "workflow", "disable", path, "-R", repository], check=False)
            print(f"Disabled the upstream workflow {path} in {repository}.")


def cmd_cut(args: argparse.Namespace) -> None:
    assert_releasable_tree(args.branch)
    cut_release(args.branch, args.remote, args.push)


def newest_upstream_tag(upstream: str) -> str:
    subprocess.run(["git", "fetch", "--quiet", upstream, "--tags", "--force"], check=True)
    versions = [
        (tuple(int(p) for p in m.groups()), t)
        for t in git("tag", "--list").splitlines()
        if (m := UPSTREAM_TAG.match(t))
    ]
    if not versions:
        raise SystemExit(f"{upstream} has no release tags (YYYY.M.P).")
    return max(versions)[1]


def is_ancestor(rev: str) -> bool:
    return subprocess.run(["git", "merge-base", "--is-ancestor", rev, "HEAD"]).returncode == 0


def write_state(tag: str) -> None:
    STATE_FILE.parent.mkdir(exist_ok=True)
    state = {"upstreamTag": tag, "upstreamCommit": git("rev-list", "-n", "1", tag)}
    STATE_FILE.write_text(json.dumps(state, indent=2) + "\n")
    git("add", str(STATE_FILE))
    git("commit", "--quiet", "-m", f"chore(fork): record upstream {tag}")


def finish_sync(args: argparse.Namespace, tag: str) -> None:
    write_state(tag)
    if args.no_release:
        if args.push:
            subprocess.run(["git", "push", args.remote, args.branch, tag], check=True)
            disable_upstream_workflows(args.remote)
        print(f"Merged upstream {tag} without a release.")
        return
    cut_release(args.branch, args.remote, args.push)


def cmd_sync(args: argparse.Namespace) -> None:
    if args.continue_:
        if not args.tag:
            raise SystemExit("--continue needs --tag <upstream tag>.")
        if git("diff", "--name-only", "--diff-filter=U"):
            print("Conflicts remain. Resolve them and `git add -A` first.", file=sys.stderr)
            sys.exit(EXIT_CONFLICT)
        if subprocess.run(["git", "rev-parse", "--verify", "--quiet", "MERGE_HEAD"],
                          capture_output=True).returncode == 0:
            git("commit", "--quiet", "--no-edit")
        if not is_ancestor(args.tag):
            raise SystemExit(f"{args.tag} is not merged into {args.branch}.")
        assert_releasable_tree(args.branch)
        finish_sync(args, args.tag)
        return

    assert_releasable_tree(args.branch)
    tag = args.tag or newest_upstream_tag(args.upstream)
    if is_ancestor(tag):
        print(f"Upstream {tag} is already part of {args.branch}; nothing to do.")
        return
    merge = subprocess.run(["git", "merge", "--no-ff", "--no-edit", "-m", f"Merge upstream {tag}", tag])
    if merge.returncode != 0:
        push = " --push" if args.push else ""
        print(
            f"\nThe merge of {tag} has conflicts.\n"
            "1. Resolve them (see .agents/skills/fork-sync/SKILL.md).\n"
            "2. git add -A\n"
            f"3. python3 .github/scripts/fork_release.py sync --continue --tag {tag}{push}",
            file=sys.stderr,
        )
        sys.exit(EXIT_CONFLICT)
    finish_sync(args, tag)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    cut = sub.add_parser("cut", help="Tag the next fork release on the current commit")
    cut.add_argument("--push", action="store_true")
    cut.add_argument("--remote", default="origin")
    cut.add_argument("--branch", default="main")
    cut.set_defaults(func=cmd_cut)
    sync = sub.add_parser("sync", help="Merge the newest upstream release and tag a fork release")
    sync.add_argument("--push", action="store_true")
    sync.add_argument("--tag", default="", help="Upstream release tag; the newest one by default")
    sync.add_argument("--continue", dest="continue_", action="store_true")
    sync.add_argument("--no-release", action="store_true", help="Merge without tagging a release")
    sync.add_argument("--upstream", default="upstream")
    sync.add_argument("--remote", default="origin")
    sync.add_argument("--branch", default="main")
    sync.set_defaults(func=cmd_sync)
    env = sub.add_parser("env", help="Print the release environment of a fork tag")
    env.add_argument("--tag", required=True)
    env.set_defaults(func=cmd_env)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    sys.exit(main())
