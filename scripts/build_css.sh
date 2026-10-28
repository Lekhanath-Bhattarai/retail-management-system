#!/bin/bash
# Mac version of build_css.ps1: builds static/css/app.css from the templates
# with the Tailwind standalone CLI (no Node.js). Run after adding or changing
# CSS classes in templates/forms.
#
#   ./scripts/build_css.sh
#
# The CLI is downloaded once into tools/ and verified against the official
# SHA-256 published with the release.

set -euo pipefail
version="3.4.17"
case "$(uname -m)" in
    arm64) platform="macos-arm64"; sha256="a1d0c7985759accca0bf12e51ac1dcbf0f6cf2fffb62e6e0f62d091c477a10a3" ;;
    x86_64) platform="macos-x64"; sha256="6cbdad74be776c087ffa5e9a057512c54898f9fe8828d3362212dfe32fc933a3" ;;
    *) echo "Unsupported Mac processor: $(uname -m)" >&2; exit 1 ;;
esac

root="$(cd "$(dirname "$0")/.." && pwd)"
tools="$root/tools"
cli="$tools/tailwindcss-$version-$platform"

if [ ! -x "$cli" ]; then
    mkdir -p "$tools"
    echo "Downloading Tailwind CLI $version ..."
    curl -fsSL "https://github.com/tailwindlabs/tailwindcss/releases/download/v$version/tailwindcss-$platform" -o "$cli.partial"
    actual="$(shasum -a 256 "$cli.partial" | cut -d' ' -f1)"
    if [ "$actual" != "$sha256" ]; then
        rm -f "$cli.partial"
        echo "Checksum mismatch for Tailwind CLI (got $actual). Not using it." >&2
        exit 1
    fi
    chmod +x "$cli.partial"
    mv "$cli.partial" "$cli"
fi

cd "$root"
"$cli" --config tailwind.config.js --input static/src/app.css --output static/css/app.css --minify
echo "Built static/css/app.css ($(wc -c < static/css/app.css | tr -d ' ') bytes)"
