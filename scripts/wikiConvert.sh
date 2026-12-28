#!/bin/bash
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

SCRIPT_DIR="$(cd -- "$(dirname -- "$0")" && pwd)"
BACKUP_ROOT="${BACKUP_ROOT:-$HOME/Shared/Backup}"
CONVERTER="${WIKI_CONVERTER:-$SCRIPT_DIR/mediawiki-to-gfm/convert.php}"
BACKUP_DIR="${WIKI_BACKUP_DIR:-$BACKUP_ROOT/anarwiki/backups}"
OUTPUT_DIR="${WIKI_OUTPUT_DIR:-$BACKUP_ROOT/anarwiki/pages}"
CLEAN_OUTPUT="${WIKI_CLEAN_OUTPUT:-false}"
SUCCESS_MARKER="$OUTPUT_DIR/.conversion-success"
TODAY=$(date +%Y%m%d)

mkdir -p "$OUTPUT_DIR"
rm -f "$SUCCESS_MARKER"

if ! command -v php >/dev/null 2>&1; then
    printf '[ERROR] PHP is required to convert the wiki export\n' >&2
    exit 1
fi
if [[ ! -f "$CONVERTER" ]]; then
    printf '[ERROR] Wiki converter not found: %s\n  Clone https://github.com/outofcontrol/mediawiki-to-gfm (run composer install) and point WIKI_CONVERTER at its convert.php\n' "$CONVERTER" >&2
    exit 1
fi

if [[ ! -f "$BACKUP_DIR/.export-success" ]] || ! grep -Fxq "$TODAY" "$BACKUP_DIR/.export-success"; then
    printf '[ERROR] No successful XML export for today in %s\n' "$BACKUP_DIR" >&2
    exit 1
fi

today_backup="$BACKUP_DIR/anarwiki_backup_${TODAY}.xml"
if [[ ! -s "$today_backup" ]]; then
    printf '[ERROR] XML export for today is missing or empty: %s\n' "$today_backup" >&2
    exit 1
fi

case "$CLEAN_OUTPUT" in
    true)
        if [[ -L "$OUTPUT_DIR" ]]; then
            printf '[ERROR] Refusing to clean symlinked Markdown output directory: %s\n' "$OUTPUT_DIR" >&2
            exit 1
        fi
        find "$OUTPUT_DIR" -mindepth 1 -maxdepth 1 -type f -name '*.md' -delete
        ;;
    false) ;;
    *)
        printf '[ERROR] WIKI_CLEAN_OUTPUT must be true or false\n' >&2
        exit 1
        ;;
esac

php "$CONVERTER" \
    --filename="$today_backup" \
    --output="$OUTPUT_DIR" \
    --flatten \
    --skiperrors
date +%Y%m%d > "$SUCCESS_MARKER"
