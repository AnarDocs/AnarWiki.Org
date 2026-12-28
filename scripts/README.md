# AnarWiki backup scripts

The scripts that produce the contents of this repository, so anyone can make their own copy of
AnarWiki (or point them at another MediaWiki by changing `WIKI_API`). Nothing here needs a login:
the wiki is read through its public API. Nothing is written to the wiki.

| Script | What it does |
|---|---|
| `wikiBackup.sh` | Exports every page (all revisions) to one dated MediaWiki XML file via the API. |
| `wikiConvert.sh` | Converts that XML to Markdown with [mediawiki-to-gfm](https://github.com/outofcontrol/mediawiki-to-gfm). |
| `wikiZim.sh`, `wikiZim.py` | Builds an offline [Kiwix](https://kiwix.org) `.zim` of the wiki (articles, images, search). `--publish` attaches it to a GitHub Release. |
| `publishAnarWiki.sh` | The maintainer's script that mirrors the XML and Markdown into this repo's `XML/` and `Markdown/` and pushes. Only useful if you keep your own copy of a repo like this one. |

## Quick start

```bash
cd scripts
./wikiBackup.sh        # -> $BACKUP_ROOT/anarwiki/backups/anarwiki_backup_YYYYMMDD.xml
./wikiConvert.sh       # -> $BACKUP_ROOT/anarwiki/pages/*.md   (needs the converter, below)
./wikiZim.sh           # -> $BACKUP_ROOT/anarwiki-zim/anarwiki_en_all_YYYY-MM-DD.zim
```

## Requirements

- `wikiBackup.sh`: Bash, `curl`, `jq`.
- `wikiConvert.sh`: PHP 8.4+, Pandoc 3.9+, and a checkout of
  [mediawiki-to-gfm](https://github.com/outofcontrol/mediawiki-to-gfm) with `composer install` run.
  Put it at `scripts/mediawiki-to-gfm/` or set `WIKI_CONVERTER` to its `convert.php`.
- `wikiZim.sh`: Python 3 (it makes its own virtualenv and installs `libzim`, `requests`,
  `beautifulsoup4` and `pillow`). `gh` is only needed for `--publish`.

## Settings (environment variables)

| Variable | Default | Used by |
|---|---|---|
| `WIKI_API` | `https://anarwiki.org/w/api.php` | `wikiBackup.sh` |
| `ANARWIKI_API` | `https://anarwiki.org/w/api.php` | `wikiZim.py` |
| `BACKUP_ROOT` | `$HOME/Shared/Backup` | all |
| `WIKI_BACKUP_DIR` | `$BACKUP_ROOT/anarwiki/backups` | export and convert |
| `WIKI_OUTPUT_DIR` | `$BACKUP_ROOT/anarwiki/pages` | convert |
| `WIKI_CLEAN_OUTPUT` | `false` | convert (`true` deletes old `.md` files first) |
| `WIKI_CONVERTER` | `scripts/mediawiki-to-gfm/convert.php` | convert |
| `ZIM_DIR` | `$BACKUP_ROOT/anarwiki-zim` | ZIM |
| `ZIM_REPO` | `AnarDocs/AnarWiki.Org` | ZIM `--publish` |
| `GH_TOKEN` or `~/.config/wikiZim/gh_token` | none | ZIM `--publish` (see below) |

## Scheduling the ZIM

Example cron line, weekly on Sunday at 06:30:

```
30 6 * * 0 /path/to/scripts/wikiZim.sh --publish >> $HOME/Shared/Backup/Logs/WikiZim.log 2>&1
```

Publishing makes a `zim-YYYY-MM-DD` GitHub Release and keeps the newest 4. Under cron `gh` can't read
the macOS login keychain, so give it a token: a fine-grained personal access token limited to the target
repo with *Contents: read and write*, saved in `~/.config/wikiZim/gh_token` (`chmod 600`) or exported as
`GH_TOKEN`. A deploy key will not work: it only covers git, not the releases API.

## Notes

- The XML export is the faithful copy. Markdown is a convenience conversion, and some pages may be skipped.
- The ZIM contains the main namespace only, with images. It is read-only and has no talk pages or history.
- `wikiBackup.sh`, `wikiConvert.sh` and `publishAnarWiki.sh` write marker files (`.export-success`,
  `.conversion-success`) so a later step refuses to run on a failed or stale earlier step.
