#!/usr/bin/env python3
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

APP_NAME = "Projekt Link Launcher"
NOTIFICATION_LISTENER = "Projekt Link Launcher Widgets"
APP_ID = "de.projektlink.omalauncher"
RELEASES_URL = "https://api.github.com/repos/MikeBrot/projekt-link/releases?per_page=20"


def compute_version_code(version_name: str) -> int:
    clean = version_name.lstrip("v")
    parts = [int(p) for p in clean.split(".")[:3]]
    while len(parts) < 3:
        parts.append(0)
    return parts[0] * 10000 + parts[1] * 100 + parts[2]


def read_gradle_version(gradle_text: str) -> str:
    m = re.search(r'^\s*versionName\s*=\s*"([^"]+)"', gradle_text, re.MULTILINE)
    if not m:
        raise RuntimeError("versionName not found in app/build.gradle.kts")
    return m.group(1)


def apply_branding(root: Path, version_override: str | None) -> list[str]:
    changed: list[str] = []

    gradle_path = root / "app/build.gradle.kts"
    gradle_text = gradle_path.read_text(encoding="utf-8")
    ver = (version_override or read_gradle_version(gradle_text)).lstrip("v")
    ver_code = compute_version_code(ver)

    new_gradle = re.sub(
        r'(^\s*applicationId\s*=\s*)"[^"]+"',
        rf'\1"{APP_ID}"',
        gradle_text,
        count=1,
        flags=re.MULTILINE,
    )
    new_gradle = re.sub(
        r'(^\s*versionCode\s*=\s*)\d+',
        rf"\g<1>{ver_code}",
        new_gradle,
        count=1,
        flags=re.MULTILINE,
    )
    new_gradle = re.sub(
        r'(^\s*versionName\s*=\s*)"[^"]+"',
        rf'\1"{ver}"',
        new_gradle,
        count=1,
        flags=re.MULTILINE,
    )
    if new_gradle != gradle_text:
        gradle_path.write_text(new_gradle, encoding="utf-8")
        changed.append("app/build.gradle.kts")

    updates_path = root / "app/src/foss/kotlin/dev/omalauncher/LauncherUpdates.kt"
    updates_text = updates_path.read_text(encoding="utf-8")
    new_updates = re.sub(
        r'(const val RELEASES\s*=\s*)"[^"]+"',
        rf'\1"{RELEASES_URL}"',
        updates_text,
        count=1,
    )
    if new_updates != updates_text:
        updates_path.write_text(new_updates, encoding="utf-8")
        changed.append("app/src/foss/kotlin/dev/omalauncher/LauncherUpdates.kt")

    res_dir = root / "app/src/main/res"
    for strings_file in sorted(res_dir.glob("values*/strings.xml")):
        text = strings_file.read_text(encoding="utf-8")
        new_text = re.sub(
            r'(<string name="app_name">)[^<]*(</string>)',
            rf"\g<1>{APP_NAME}\g<2>",
            text,
        )
        new_text = re.sub(
            r'(<string name="notification_listener">)[^<]*(</string>)',
            rf"\g<1>{NOTIFICATION_LISTENER}\g<2>",
            new_text,
        )
        if new_text != text:
            strings_file.write_text(new_text, encoding="utf-8")
            changed.append(str(strings_file.relative_to(root)))

    return changed


def check_branding(root: Path) -> list[str]:
    errors: list[str] = []

    gradle_text = (root / "app/build.gradle.kts").read_text(encoding="utf-8")
    if f'applicationId = "{APP_ID}"' not in gradle_text:
        errors.append(f"app/build.gradle.kts missing applicationId = {APP_ID}")
    ver = read_gradle_version(gradle_text)
    expected_code = compute_version_code(ver)
    if f"versionCode = {expected_code}" not in gradle_text:
        errors.append(f"app/build.gradle.kts versionCode does not match {expected_code} for {ver}")

    updates_text = (root / "app/src/foss/kotlin/dev/omalauncher/LauncherUpdates.kt").read_text(encoding="utf-8")
    if f'RELEASES = "{RELEASES_URL}"' not in updates_text:
        errors.append("LauncherUpdates.kt does not point to MikeBrot/projekt-link")

    res_dir = root / "app/src/main/res"
    strings_files = sorted(res_dir.glob("values*/strings.xml"))
    if not strings_files:
        errors.append("no values*/strings.xml files found")
    for strings_file in strings_files:
        text = strings_file.read_text(encoding="utf-8")
        rel = strings_file.relative_to(root)
        if f'<string name="app_name">{APP_NAME}</string>' not in text:
            errors.append(f"{rel} app_name is not '{APP_NAME}'")
        if f'<string name="notification_listener">{NOTIFICATION_LISTENER}</string>' not in text:
            errors.append(f"{rel} notification_listener is not '{NOTIFICATION_LISTENER}'")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", default=None)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--root", default=".")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    if args.check:
        errors = check_branding(root)
        if errors:
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        print("Projekt Link Launcher branding verified.")
        return 0

    changed = apply_branding(root, args.version)
    errors = check_branding(root)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print(f"Applied Projekt Link Launcher branding ({len(changed)} files updated).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
