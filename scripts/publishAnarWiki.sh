#!/bin/bash
set -euo pipefail

REPO_DIR="${ANARWIKI_REPO_DIR:-$HOME/Shared/Backup/Repos/AnarWiki.Org}"
XML_SOURCE="${WIKI_BACKUP_DIR:-$HOME/Shared/Backup/Wikis/AnarWiki/XML}"
MARKDOWN_SOURCE="${WIKI_OUTPUT_DIR:-$HOME/Shared/Backup/Wikis/AnarWiki/Markdown}"
EXPECTED_REMOTE="git@github.com:AnarDocs/AnarWiki.Org.git"
TODAY=$(date +%Y%m%d)

if [[ ! -d "$REPO_DIR/.git" ]]; then
    printf '[ERROR] AnarWiki.Org checkout not found: %s\n' "$REPO_DIR" >&2
    exit 1
fi

if [[ "$(git -C "$REPO_DIR" remote get-url origin)" != "$EXPECTED_REMOTE" ]]; then
    printf '[ERROR] Unexpected origin for %s\n' "$REPO_DIR" >&2
    exit 1
fi

if [[ "$(git -C "$REPO_DIR" branch --show-current)" != "main" ]]; then
    printf '[ERROR] Expected main branch in %s\n' "$REPO_DIR" >&2
    exit 1
fi

if [[ -n "$(git -C "$REPO_DIR" status --porcelain)" ]]; then
    printf '[ERROR] Checkout has local changes; refusing to overwrite: %s\n' "$REPO_DIR" >&2
    exit 1
fi

if [[ ! -f "$XML_SOURCE/.export-success" ]] || ! grep -Fxq "$TODAY" "$XML_SOURCE/.export-success"; then
    printf '[ERROR] No successful XML export for today in %s\n' "$XML_SOURCE" >&2
    exit 1
fi

if [[ ! -f "$MARKDOWN_SOURCE/.conversion-success" ]] || ! grep -Fxq "$TODAY" "$MARKDOWN_SOURCE/.conversion-success"; then
    printf '[ERROR] No successful Markdown conversion for today in %s\n' "$MARKDOWN_SOURCE" >&2
    exit 1
fi

if ! find "$XML_SOURCE" -maxdepth 1 -type f -name '*.xml' -print -quit | grep -q .; then
    printf '[ERROR] No XML exports found in %s\n' "$XML_SOURCE" >&2
    exit 1
fi

if ! find "$MARKDOWN_SOURCE" -maxdepth 1 -type f -name '*.md' -print -quit | grep -q .; then
    printf '[ERROR] No Markdown pages found in %s\n' "$MARKDOWN_SOURCE" >&2
    exit 1
fi

git -C "$REPO_DIR" pull --ff-only origin main
mkdir -p "$REPO_DIR/XML" "$REPO_DIR/Markdown"
rsync -a --delete --delete-excluded --exclude='.DS_Store' --exclude='._*' --exclude='.export-success' "$XML_SOURCE/" "$REPO_DIR/XML/"
rsync -a --delete --delete-excluded --exclude='.DS_Store' --exclude='._*' --exclude='.conversion-success' "$MARKDOWN_SOURCE/" "$REPO_DIR/Markdown/"

git -C "$REPO_DIR" add -A -- XML Markdown
if git -C "$REPO_DIR" diff --cached --quiet; then
    printf '[INFO] XML and Markdown exports are already up to date\n'
    exit 0
fi

git -C "$REPO_DIR" commit -m "Update AnarWiki exports $(date '+%Y-%m-%d')"
git -C "$REPO_DIR" push origin main
