#!/bin/bash
# Weekly Kiwix .zim snapshot of AnarWiki (main namespace).
#
#   wikiZim.sh              build the ZIM only (kept locally)
#   wikiZim.sh --publish    build, then attach it to a GitHub Release on AnarDocs/AnarWiki.Org
#                           (tag zim-YYYY-MM-DD) and prune old zim-* releases
#
# The ZIM is NOT committed to the repo: it is far larger than the Markdown backup, GitHub rejects files over
# 100 MB, and every weekly copy would stay in git history forever. Releases allow 2 GB per file and can be pruned.
#
# One-time setup is automatic: a private Python venv is created in $ZIM_DIR/.venv.
# Requires: python3, gh (logged in, only needed for --publish).
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

BACKUP_ROOT="${BACKUP_ROOT:-$HOME/Shared/Backup}"
ZIM_DIR="${ZIM_DIR:-$BACKUP_ROOT/anarwiki-zim}"   # deliberately outside the git clone in $BACKUP_ROOT/anarwiki
REPO="${ZIM_REPO:-AnarDocs/AnarWiki.Org}"
KEEP="${ZIM_KEEP:-4}"                                     # releases / local files to keep
HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="$ZIM_DIR/.venv"
PUBLISH=false
[[ "$1" == "--publish" ]] && PUBLISH=true

set -u
mkdir -p "$ZIM_DIR"
echo "[$(date '+%F %T')] AnarWiki ZIM build starting"

if [[ ! -x "$VENV/bin/python" ]]; then
    echo "Creating venv in $VENV"
    python3 -m venv "$VENV" || { echo "venv creation failed"; exit 1; }
    "$VENV/bin/pip" install -q "libzim>=4" requests beautifulsoup4 pillow || { echo "pip install failed"; exit 1; }
fi

"$VENV/bin/python" "$HERE/wikiZim.py" --out "$ZIM_DIR" || { echo "ZIM build FAILED - nothing published"; exit 1; }

ZIM="$(ls -t "$ZIM_DIR"/anarwiki_en_all_*.zim 2>/dev/null | head -1)"
[[ -f "$ZIM" ]] || { echo "no ZIM produced"; exit 1; }
SIZE_MB=$(( $(stat -f%z "$ZIM") / 1048576 ))
echo "Built $ZIM (${SIZE_MB} MB)"

if $PUBLISH; then
    # cron has no access to the login keychain where an interactive `gh auth login` keeps its token,
    # so accept a token from the environment or from a private file (see README).
    TOKEN_FILE="${GH_TOKEN_FILE:-$HOME/.config/wikiZim/gh_token}"
    if [[ -z "${GH_TOKEN:-}" && -r "$TOKEN_FILE" ]]; then GH_TOKEN="$(tr -d '[:space:]' < "$TOKEN_FILE")"; export GH_TOKEN; fi
    gh api repos/"$REPO" --jq .permissions.push >/dev/null 2>&1 || { echo "GitHub auth failed for $REPO - set GH_TOKEN or create $TOKEN_FILE (token with Contents: write on $REPO)"; exit 1; }
    if (( SIZE_MB < 5 )); then echo "ZIM suspiciously small (${SIZE_MB} MB) - not publishing"; exit 1; fi
    if (( SIZE_MB > 1900 )); then echo "ZIM over GitHub's 2 GB asset limit - not publishing"; exit 1; fi
    TAG="zim-$(date +%F)"
    NOTES="Offline Kiwix snapshot of https://anarwiki.org (main namespace), built $(date +%F). Open with the Kiwix reader (https://kiwix.org)."
    if gh release view "$TAG" --repo "$REPO" >/dev/null 2>&1; then
        gh release upload "$TAG" "$ZIM" --repo "$REPO" --clobber || { echo "upload failed"; exit 1; }
    else
        gh release create "$TAG" "$ZIM" --repo "$REPO" --title "AnarWiki ZIM $(date +%F)" --notes "$NOTES" || { echo "release failed"; exit 1; }
    fi
    # prune: keep the newest $KEEP zim-* releases (only tags this script creates)
    gh release list --repo "$REPO" --limit 100 --json tagName --jq '.[].tagName' \
        | grep -E '^zim-[0-9]{4}-[0-9]{2}-[0-9]{2}$' | sort -r | tail -n +$((KEEP + 1)) \
        | while read -r old; do echo "Deleting old release $old"; gh release delete "$old" --repo "$REPO" --cleanup-tag --yes; done
fi

# prune local copies
ls -t "$ZIM_DIR"/anarwiki_en_all_*.zim 2>/dev/null | tail -n +$((KEEP + 1)) | while read -r f; do rm -f "$f"; done
echo "[$(date '+%F %T')] done"
