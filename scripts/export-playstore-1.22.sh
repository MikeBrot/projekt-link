#!/usr/bin/env bash
set -euo pipefail

OUT="${1:-/sdcard/Download/omalauncher-1.22-backup-$(date +%Y%m%d-%H%M).tar.gz}"
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT

mkdir -p "$STAGE/files/widgets" "$STAGE/files/style" "$STAGE/files/home" "$STAGE/files/themes" "$STAGE/files/backgrounds" "$STAGE/files/arch/root"

[ -d "$HOME/.config/omalauncher/widgets" ] && cp -a "$HOME/.config/omalauncher/widgets/." "$STAGE/files/widgets/" 2>/dev/null || true
[ -d "$HOME/.config/omalauncher/style" ] && cp -a "$HOME/.config/omalauncher/style/." "$STAGE/files/style/" 2>/dev/null || true
[ -d "$HOME/.config/omalauncher/home" ] && cp -a "$HOME/.config/omalauncher/home/." "$STAGE/files/home/" 2>/dev/null || true
[ -d "$HOME/.config/omarchy/themes" ] && cp -a "$HOME/.config/omarchy/themes/." "$STAGE/files/themes/" 2>/dev/null || true
[ -d "$HOME/.config/omarchy/backgrounds" ] && cp -a "$HOME/.config/omarchy/backgrounds/." "$STAGE/files/backgrounds/" 2>/dev/null || true

rm -rf "$STAGE/files/widgets/.errors" "$STAGE/files/widgets/.check" "$STAGE/files/widgets/.inbox" "$STAGE/files/widgets/.preview" "$STAGE/files/widgets/.review" "$STAGE/files/widgets/.removed"

if command -v pacman >/dev/null 2>&1; then
  pacman -Qeq 2>/dev/null | python3 -c 'import json,sys; pkgs=[l.strip() for l in sys.stdin if l.strip()]; print(json.dumps({"v":1,"data":pkgs}))' > "$STAGE/files/linux-apps.json" || true
fi

if [ "${INCLUDE_WORKSPACE:-1}" = "1" ]; then
  python3 - "$HOME" "$STAGE/files/arch/root" <<'PY'
import os, shutil, sys

src, dst = sys.argv[1], sys.argv[2]
skip_dirs = {
    ".cache", "node_modules", ".gradle", ".npm", ".cargo", ".ollama",
    "__pycache__", ".venv", "venv", "target", ".Trash", ".config", ".local",
}
max_bytes = 64 * 1024 * 1024
for root, dirs, files in os.walk(src):
    dirs[:] = [d for d in dirs if d not in skip_dirs and not os.path.islink(os.path.join(root, d))]
    rel = os.path.relpath(root, src)
    out_dir = dst if rel == "." else os.path.join(dst, rel)
    os.makedirs(out_dir, exist_ok=True)
    for fn in files:
        if fn.endswith((".tmp", ".part", ".tar.gz", ".apk")):
            continue
        sp = os.path.join(root, fn)
        if os.path.islink(sp):
            continue
        try:
            if os.path.getsize(sp) > max_bytes:
                continue
            shutil.copy2(sp, os.path.join(out_dir, fn))
        except Exception:
            pass
PY
fi

mkdir -p "$(dirname "$OUT")"
tar -C "$STAGE" -czf "$OUT" files
echo "Omalauncher 1.22 Backup erstellt: $OUT"
echo "Oeffne jetzt Projekt-Link Launcher -> Einstellungen -> Sicherung -> Backup importieren."
