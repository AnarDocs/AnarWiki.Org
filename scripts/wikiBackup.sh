#!/bin/bash
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

WIKI_API="${WIKI_API:-https://anarwiki.org/w/api.php}"
BACKUP_ROOT="${BACKUP_ROOT:-$HOME/Shared/Backup}"
OUTPUT_DIR="${WIKI_BACKUP_DIR:-$BACKUP_ROOT/anarwiki/backups}"
OUTPUT_FILE="$OUTPUT_DIR/anarwiki_backup_$(date +%Y%m%d).xml"
SUCCESS_MARKER="$OUTPUT_DIR/.export-success"
BATCH_SIZE=50

mkdir -p "$OUTPUT_DIR"
rm -f "$SUCCESS_MARKER"

for command in curl jq; do
    if ! command -v "$command" >/dev/null 2>&1; then
        printf '[ERROR] Required command not found: %s\n' "$command" >&2
        exit 1
    fi
done

TEMP_PAGES=$(mktemp)
TEMP_OUTPUT=$(mktemp "${OUTPUT_FILE}.XXXXXX")
cleanup() {
    rm -f "$TEMP_PAGES" "$TEMP_OUTPUT"
}
trap cleanup EXIT

echo "Starting backup of AnarWiki..."
BATCH=1
CONTINUE=""
HEADER_SAVED=false

while true; do
    echo "Fetching batch $BATCH..."
    URL="${WIKI_API}?action=query&format=json&generator=allpages&gaplimit=${BATCH_SIZE}&export=1&formatversion=2"
    if [[ -n "$CONTINUE" ]]; then
        ENCODED=$(jq -rn --arg value "$CONTINUE" '$value | @uri')
        URL="${URL}&gapcontinue=${ENCODED}"
    fi

    if ! RESPONSE=$(curl --fail --silent --show-error "$URL"); then
        printf '[ERROR] Failed to fetch batch %s\n' "$BATCH" >&2
        exit 1
    fi
    if ! XML=$(jq -er '.query.export | select(type == "string" and length > 0)' <<< "$RESPONSE"); then
        printf '[ERROR] API response did not contain exported XML (batch %s)\n' "$BATCH" >&2
        exit 1
    fi

    if [[ "$HEADER_SAVED" == false ]]; then
        if ! grep -q '</siteinfo>' <<< "$XML"; then
            printf '[ERROR] Export header missing from first batch\n' >&2
            exit 1
        fi
        sed -n '1,/<\/siteinfo>/p' <<< "$XML" > "$TEMP_OUTPUT"
        HEADER_SAVED=true
    fi

    sed -n '/<page>/,/<\/page>/p' <<< "$XML" >> "$TEMP_PAGES"
    CONTINUE=$(jq -r '.continue.gapcontinue // empty' <<< "$RESPONSE")
    if [[ -z "$CONTINUE" ]]; then
        echo "No more pages."
        break
    fi

    BATCH=$((BATCH + 1))
    sleep 1
done

cat "$TEMP_PAGES" >> "$TEMP_OUTPUT"
echo '</mediawiki>' >> "$TEMP_OUTPUT"
mv "$TEMP_OUTPUT" "$OUTPUT_FILE"

echo "Backup complete: $OUTPUT_FILE"
echo "File size: $(du -h "$OUTPUT_FILE" | cut -f1)"
echo "Page count: $(grep -c '<page>' "$OUTPUT_FILE" || true)"
date +%Y%m%d > "$SUCCESS_MARKER"
