#!/bin/bash
# Mac version of build_launcher.ps1: makes "Retail Management.app" and its
# settings file (launcher/dist/rms_launcher.json).
#
#   ./scripts/mac/make_app.sh [--pg-bin DIR] [--pg-data DIR] [--backup-dir DIR] [--desktop]
#
# The app only starts things; Django runs from this project's .venv, so the app
# keeps working only while this folder stays where it is (run this again after
# moving it). PostgreSQL defaults to the Homebrew install. --desktop also puts
# the app on the Desktop; otherwise it goes in ~/Applications (Launchpad, Spotlight).

set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
python="$root/.venv/bin/python"
dist="$root/launcher/dist"
pg_bin="" pg_data="" backup_dir="$HOME/rms-backups" desktop=0

while [ $# -gt 0 ]; do
    case "$1" in
        --pg-bin) pg_bin="$2"; shift 2 ;;
        --pg-data) pg_data="$2"; shift 2 ;;
        --backup-dir) backup_dir="$2"; shift 2 ;;
        --desktop) desktop=1; shift ;;
        *) echo "Unknown option: $1" >&2; exit 1 ;;
    esac
done

[ -x "$python" ] || { echo "No virtual environment at $root/.venv (see README: Setup)." >&2; exit 1; }

brew_prefix="$(brew --prefix 2> /dev/null || true)"
if [ -z "$pg_bin" ]; then
    if [ -n "$brew_prefix" ]; then  # the newest Homebrew PostgreSQL
        pg_bin="$(ls -d "$brew_prefix"/opt/postgresql@*/bin 2> /dev/null | sort -V | tail -1)"
    fi
    if [ -z "$pg_bin" ] && command -v pg_config > /dev/null; then
        pg_bin="$(pg_config --bindir)"
    fi
fi
[ -x "$pg_bin/pg_dump" ] || { echo "PostgreSQL tools not found; pass --pg-bin (the folder with pg_dump)." >&2; exit 1; }
if [ -z "$pg_data" ]; then
    # Ask the running server (works for the Homebrew superuser); else Homebrew's usual place.
    pg_data="$("$pg_bin/psql" -h localhost -d postgres -Atc "SHOW data_directory" 2> /dev/null || true)"
    if [ -z "$pg_data" ] && [ -n "$brew_prefix" ]; then
        pg_data="$brew_prefix/var/$(basename "$(dirname "$pg_bin")")"
    fi
fi
[ -d "$pg_data" ] || echo "Note: database folder $pg_data not found; set postgres_data in $dist/rms_launcher.json." >&2

mkdir -p "$dist"
config="$dist/rms_launcher.json"
if [ ! -f "$config" ]; then
    "$python" - "$root/launcher/rms_launcher.example.json" "$config" "$pg_bin" "$pg_data" "$backup_dir" <<'EOF'
import json, sys
example, config, pg_bin, pg_data, backup_dir = sys.argv[1:]
settings = json.load(open(example, encoding="utf-8"))
settings.update(
    project_dir="../..", postgres_bin=pg_bin, postgres_data=pg_data, backup_dir=backup_dir,
    extra_backup_dirs=[],  # a USB drive on a Mac: "/Volumes/<drive name>/RMS-backups"
)
open(config, "w", encoding="utf-8").write(json.dumps(settings, indent=4) + "\n")
EOF
    echo "Wrote $config"
else
    echo "Kept existing $config"
fi

if [ "$desktop" = 1 ]; then apps="$HOME/Desktop"; else apps="$HOME/Applications"; fi
app="$apps/Retail Management.app"
mkdir -p "$apps"
rm -rf "$app"
mkdir -p "$app/Contents/MacOS"

cat > "$app/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>Retail Management</string>
    <key>CFBundleDisplayName</key><string>Retail Management</string>
    <key>CFBundleIdentifier</key><string>local.retail-management.launcher</string>
    <key>CFBundleExecutable</key><string>RetailManagement</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>1.0</string>
    <!-- No Dock icon of its own: the shop system shows as its Chrome window. -->
    <key>LSUIElement</key><true/>
</dict>
</plist>
EOF

{
    echo '#!/bin/bash'
    echo "# Made by scripts/mac/make_app.sh"
    printf 'export RMS_LAUNCHER_DIR=%q\n' "$dist"
    printf 'exec %q %q\n' "$python" "$root/launcher/rms_launcher.py"
} > "$app/Contents/MacOS/RetailManagement"
chmod +x "$app/Contents/MacOS/RetailManagement"

echo "Built $app"
