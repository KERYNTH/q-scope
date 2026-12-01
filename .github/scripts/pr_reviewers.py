#!/usr/bin/env python3
"""Request reviews, add area labels and mention the right admins on a pull request.

Owners come from .github/CODEOWNERS read from the BASE branch (never from the pull request), so a
pull request cannot change who gets asked to review it. The rules follow GitHub's own CODEOWNERS
behaviour: for each changed file the LAST matching pattern wins. The "main admins" are the owners
of the catch-all `*` line and are always requested. Area admins (for example backend or frontend)
are whoever the more specific lines name for the files that changed.

Pattern support is the common subset: leading `/` (anchored), trailing `/` (a directory), `*`, `?`,
and a leading or trailing `**`. This script only calls the `gh` command line tool, and it never runs
code from the pull request.

Environment: GH_TOKEN, REPO, PR_NUMBER, PR_AUTHOR, CODEOWNERS_PATH (default .github/CODEOWNERS).
Test mode: set DRY_RUN=1 and FILES (newline-separated changed files); nothing is sent to GitHub.
"""

import os
import re
import subprocess
import sys

MARKER = "<!-- admin-review-request -->"

# (label, colour, path prefixes). The first area a file matches is its area.
AREAS = [
    ("area: api-contract", "1D76DB", ("docs/api/",)),
    ("area: backend", "0E8A16", ("backend/",)),
    ("area: frontend", "5319E7", ("frontend/",)),
    ("area: ci", "FBCA04", (".github/", "infrastructure/", "scripts/", "Makefile")),
    ("area: legal", "B60205", ("LICENSE", "NOTICE", "SECURITY.md", "CODE_OF_CONDUCT.md")),
    ("area: docs", "C5DEF5", ("docs/", "research/", "README.md", "CONTRIBUTING.md")),
]
OTHER = ("area: other", "EDEDED")


def parse_codeowners(text):
    """Return a list of (pattern, owners) in file order. Comments and blank lines are skipped."""
    rules = []
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0].strip() if not raw.lstrip().startswith("#") else ""
        if not line:
            continue
        parts = line.split()
        owners = [p for p in parts[1:] if p.startswith("@")]
        if owners:
            rules.append((parts[0], owners))
    return rules


def pattern_to_regex(pattern):
    anchored = pattern.startswith("/")
    body = pattern.lstrip("/")
    body = body.rstrip("/")
    prefix = ""
    if body.startswith("**/"):
        body = body[3:]
        prefix = r"(?:.*/)?"
    elif "/" not in body and not anchored:
        prefix = r"(?:.*/)?"
    out = []
    i = 0
    while i < len(body):
        char = body[i]
        if char == "*":
            if body[i : i + 2] == "**":
                out.append(".*")
                i += 2
                continue
            out.append("[^/]*")
        elif char == "?":
            out.append("[^/]")
        else:
            out.append(re.escape(char))
        i += 1
    return re.compile("^" + prefix + "".join(out) + "(?:/.*)?$")


def owners_for(path, compiled_rules):
    """The owners of the last pattern that matches the path (GitHub's rule)."""
    found = []
    for regex, owners in compiled_rules:
        if regex.match(path):
            found = owners
    return found


def area_of(path):
    for label, colour, prefixes in AREAS:
        if any(path == p or path.startswith(p) for p in prefixes):
            return label, colour
    return OTHER


def plan(files, rules, author):
    """Work out who to request, which labels to add, and the per-area owners. Pure, no I/O."""
    compiled = [(pattern_to_regex(pattern), owners) for pattern, owners in rules]
    main_owners = []
    for pattern, owners in rules:
        if pattern == "*":
            main_owners = owners
    per_area = {}
    colours = {}
    for path in files:
        label, colour = area_of(path)
        colours[label] = colour
        per_area.setdefault(label, [])
        # Area admins are the owners that are not already main admins.
        for owner in owners_for(path, compiled):
            if owner not in main_owners and owner not in per_area[label]:
                per_area[label].append(owner)
    everyone = []
    for owner in main_owners + [o for owners in per_area.values() for o in owners]:
        if owner not in everyone:
            everyone.append(owner)
    author_tag = "@" + author.lower() if author else ""
    reviewers = [o for o in everyone if o.lower() != author_tag]
    return {
        "main_owners": main_owners,
        "per_area": per_area,
        "colours": colours,
        "reviewers": reviewers,
        "author_is_only_owner": bool(everyone) and not reviewers,
    }


def run_gh(args, dry_run, allow_failure=False):
    if dry_run:
        print("DRY RUN: gh " + " ".join(args))
        return ""
    result = subprocess.run(["gh", *args], capture_output=True, text=True)
    if result.returncode != 0 and not allow_failure:
        raise RuntimeError(result.stderr.strip() or "gh command failed")
    if result.returncode != 0:
        print(f"::warning::gh {' '.join(args[:2])} failed: {result.stderr.strip()}")
    return result.stdout


def build_comment(result, base_branch):
    lines = [MARKER]
    main = " ".join(result["main_owners"]) or "the maintainers"
    lines.append(
        f"{main}, this pull request into `{base_branch}` needs an approving review from an admin "
        "before it can be merged."
    )
    lines.append("")
    if result["per_area"]:
        lines.append("Area admins tagged, by area of the change:")
        for label in sorted(result["per_area"]):
            owners = " ".join(result["per_area"][label]) or "no separate area admin yet (the main admin reviews)"
            lines.append(f"- **{label.replace('area: ', '')}**: {owners}")
        lines.append("")
    lines += [
        "To merge it needs:",
        "- an approving review from an admin (code owner)",
        "- passing checks: backend, api-contract, frontend and dco",
        "- all review conversations resolved",
        "",
        "New commits after an approval need a fresh approval.",
    ]
    return "\n".join(lines)


def main():
    dry_run = os.environ.get("DRY_RUN") == "1"
    repo = os.environ.get("REPO", "")
    number = os.environ.get("PR_NUMBER", "0")
    author = os.environ.get("PR_AUTHOR", "")
    base_branch = os.environ.get("BASE_BRANCH", "main")
    codeowners_path = os.environ.get("CODEOWNERS_PATH", ".github/CODEOWNERS")

    with open(codeowners_path, encoding="utf8") as handle:
        rules = parse_codeowners(handle.read())
    if not rules:
        print("::error::No owners found in CODEOWNERS; nobody can be requested.")
        return 1

    if os.environ.get("FILES") is not None:
        files = [f for f in os.environ["FILES"].splitlines() if f.strip()]
    else:
        listing = run_gh(
            ["api", "--paginate", f"repos/{repo}/pulls/{number}/files", "--jq", ".[].filename"],
            dry_run,
        )
        files = [f for f in listing.splitlines() if f.strip()]

    result = plan(files, rules, author)
    print("Changed files:", len(files))
    print("Main admins:", result["main_owners"])
    print("Areas:", result["per_area"])
    print("Reviewers to request:", result["reviewers"])

    if result["author_is_only_owner"]:
        print("::warning::The author is the only admin listed for these files; another admin must review.")

    # Request reviews one by one so one unknown name does not block the others.
    for owner in result["reviewers"]:
        run_gh(["pr", "edit", number, "--repo", repo, "--add-reviewer", owner.lstrip("@")], dry_run, True)

    # Area labels (created on first use).
    labels = sorted(result["colours"])
    for label in labels:
        run_gh(["label", "create", label, "--repo", repo, "--color", result["colours"][label], "--force"], dry_run, True)
    if labels:
        run_gh(["pr", "edit", number, "--repo", repo, "--add-label", ",".join(labels)], dry_run, True)

    # One comment per pull request.
    existing = run_gh(["pr", "view", number, "--repo", repo, "--json", "comments", "--jq", ".comments[].body"], dry_run, True)
    if MARKER in existing:
        print("Admins were already mentioned on this pull request.")
        return 0
    run_gh(["pr", "comment", number, "--repo", repo, "--body", build_comment(result, base_branch)], dry_run, True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
