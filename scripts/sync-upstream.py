#!/usr/bin/env python3
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

UPSTREAM_URL = "https://github.com/SimonSchubert/omalauncher.git"
TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
PRESERVED_PATHS = {
    ".github/workflows/ci.yml",
    ".github/workflows/release.yml",
    "README.md",
    ".gitignore",
    "app/src/main/res/drawable/ic_launcher_background.xml",
    "app/src/main/res/drawable/ic_launcher_foreground.xml",
    "app/src/main/res/drawable/ic_launcher_monochrome.xml",
}
EXTRA_GITIGNORE = [
    "ProjektLink-Launcher.apk",
    "__pycache__/",
]


def run_git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        check=check,
    )


def version_key(tag: str) -> tuple[int, int, int]:
    m = TAG_RE.match(tag)
    if not m:
        return (0, 0, 0)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def ensure_upstream(root: Path) -> None:
    res = run_git(root, "remote", "get-url", "upstream", check=False)
    if res.returncode != 0:
        run_git(root, "remote", "add", "upstream", UPSTREAM_URL)
    elif res.stdout.decode().strip() != UPSTREAM_URL:
        run_git(root, "remote", "set-url", "upstream", UPSTREAM_URL)


def list_upstream_tags(root: Path) -> list[str]:
    out = run_git(root, "ls-remote", "--tags", "--refs", "upstream", "refs/tags/v*").stdout.decode()
    tags: list[str] = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 2 and parts[1].startswith("refs/tags/"):
            tag = parts[1].removeprefix("refs/tags/")
            if TAG_RE.match(tag):
                tags.append(tag)
    tags.sort(key=version_key)
    return tags


def fetch_upstream_tag(root: Path, tag: str) -> str:
    local_ref = f"refs/tags/upstream-{tag}"
    run_git(root, "fetch", "--no-tags", "upstream", f"+refs/tags/{tag}:{local_ref}")
    return f"upstream-{tag}"


def sync_gitignore(root: Path, target_ref: str) -> None:
    base = run_git(root, "show", f"{target_ref}:.gitignore").stdout.decode("utf-8")
    lines = base.rstrip("\n").splitlines()
    for entry in EXTRA_GITIGNORE:
        if entry not in lines:
            lines.append(entry)
    (root / ".gitignore").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("target_tag", nargs="?", default=None)
    parser.add_argument("--root", default=".")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--github-output", default=None)
    args = parser.parse_args()

    root = Path(args.root).resolve()
    ensure_upstream(root)

    tag_file = root / ".projekt-link-upstream-tag"
    if tag_file.is_file():
        old_tag = tag_file.read_text(encoding="utf-8").strip()
    else:
        gradle_text = (root / "app/build.gradle.kts").read_text(encoding="utf-8")
        m = re.search(r'^\s*versionName\s*=\s*"([^"]+)"', gradle_text, re.MULTILINE)
        if not m:
            raise RuntimeError("Cannot determine current upstream tag")
        old_tag = f"v{m.group(1)}"

    if args.target_tag:
        target_tag = args.target_tag if args.target_tag.startswith("v") else f"v{args.target_tag}"
        if not TAG_RE.match(target_tag):
            raise RuntimeError(f"Invalid tag format: {target_tag}")
    else:
        tags = list_upstream_tags(root)
        if not tags:
            raise RuntimeError("No upstream release tags found")
        target_tag = tags[-1]

    def write_output(updated: bool) -> None:
        if args.github_output:
            with open(args.github_output, "a", encoding="utf-8") as fh:
                fh.write(f"updated={'true' if updated else 'false'}\n")
                fh.write(f"old_tag={old_tag}\n")
                fh.write(f"target_tag={target_tag}\n")
                fh.write(f"version={target_tag.lstrip('v')}\n")

    if not args.force and version_key(target_tag) <= version_key(old_tag):
        print(f"Already up to date: current={old_tag}, latest={target_tag}")
        write_output(False)
        return 0

    print(f"Syncing upstream Omalauncher {old_tag} -> {target_tag}")
    old_ref = fetch_upstream_tag(root, old_tag)
    target_ref = fetch_upstream_tag(root, target_tag)

    raw = run_git(root, "diff", "--no-renames", "--name-status", "-z", old_ref, target_ref).stdout
    tokens = [t.decode("utf-8") for t in raw.split(b"\x00") if t]
    to_checkout: list[str] = []
    to_delete: list[str] = []
    gitignore_changed = False

    i = 0
    while i + 1 < len(tokens):
        status = tokens[i]
        path = tokens[i + 1]
        i += 2
        if path == ".gitignore":
            gitignore_changed = True
            continue
        if path in PRESERVED_PATHS:
            continue
        if status == "D":
            to_delete.append(path)
        else:
            to_checkout.append(path)

    for path in to_delete:
        if (root / path).exists() or (root / path).is_symlink():
            run_git(root, "rm", "-f", "--", path)

    chunk = 100
    for idx in range(0, len(to_checkout), chunk):
        batch = to_checkout[idx : idx + chunk]
        run_git(root, "checkout", target_ref, "--", *batch)

    if gitignore_changed:
        sync_gitignore(root, target_ref)

    branding_script = root / "scripts/apply-projekt-link-branding.py"
    subprocess.run(
        [sys.executable, str(branding_script), "--root", str(root), "--version", target_tag.lstrip("v")],
        check=True,
    )

    tag_file.write_text(f"{target_tag}\n", encoding="utf-8")
    write_output(True)
    print(f"Synced to {target_tag}: {len(to_checkout)} updated/added, {len(to_delete)} removed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
