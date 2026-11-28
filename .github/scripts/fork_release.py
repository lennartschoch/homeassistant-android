#!/usr/bin/env python3
"""Versions, tags and release environment of this fork. See FORK.md.

A fork release is `<base>-fork.<n>`, tagged `fork-v<base>-fork.<n>`:

- `<base>` is the newest upstream release tag (`YYYY.M.P`) reachable from the released commit.
- `<n>` is global and only rises: it does not restart for a new base, so the Android version code
  derived from it never goes down.

Usage:
    python3 .github/scripts/fork_release.py cut [--push] [--remote origin] [--branch main]
    python3 .github/scripts/fork_release.py env --tag fork-v2026.11.2-fork.1
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys

TAG_PREFIX = "fork-v"
UPSTREAM_TAG = re.compile(r"^(\d{4})\.(\d{1,2})\.(\d{1,2})$")
FORK_VERSION = re.compile(r"^(?P<base>(\d{4})\.(\d{1,2})\.(\d{1,2}))-fork\.(?P<n>\d+)$")

# versionCode = (YY * 10^7) + (MM * 10^5) + (patch * 10^3) + n, with n < 1000 and patch < 100.
# 2026.11.2-fork.7 gives 261102007; the Android limit of 2_100_000_000 is reached in year 2210.
MAX_FORK_NUMBER = 999
MAX_PATCH = 99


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


def cmd_env(args: argparse.Namespace) -> None:
    tag = args.tag
    if not tag.startswith(TAG_PREFIX):
        raise SystemExit(f"{tag} does not start with {TAG_PREFIX}")
    version = tag.removeprefix(TAG_PREFIX)
    m = FORK_VERSION.match(version)
    if not m:
        raise SystemExit(f"{tag} is not {TAG_PREFIX}<YYYY.M.P>-fork.<n>")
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


def cmd_cut(args: argparse.Namespace) -> None:
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if branch != args.branch:
        raise SystemExit(f"Check out {args.branch} before a release (currently on {branch}).")
    if git("status", "--porcelain"):
        raise SystemExit("The worktree has changes. Commit or discard them before a release.")
    base = base_version()
    version = f"{base}-fork.{next_fork_number()}"
    tag = f"{TAG_PREFIX}{version}"
    code = version_code(version)
    git("tag", "-a", tag, "-m", f"Home Assistant fork {version} (upstream {base})")
    print(f"{tag}\n  version {version}\n  version code {code}")
    if args.push:
        subprocess.run(["git", "push", args.remote, args.branch, tag], check=True)
    else:
        print(f"\nPush it with:\n  git push {args.remote} {args.branch} {tag}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    cut = sub.add_parser("cut", help="Tag the next fork release on the current commit")
    cut.add_argument("--push", action="store_true")
    cut.add_argument("--remote", default="origin")
    cut.add_argument("--branch", default="main")
    cut.set_defaults(func=cmd_cut)
    env = sub.add_parser("env", help="Print the release environment of a fork tag")
    env.add_argument("--tag", required=True)
    env.set_defaults(func=cmd_env)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    sys.exit(main())
