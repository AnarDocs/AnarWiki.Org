# AnarWiki backups

This repository keeps copies of AnarWiki page content in two formats:

- `XML/` contains dated MediaWiki exports. These are the best files to use if
  you need to import the pages into a MediaWiki site.
- `Markdown/` contains readable Markdown versions of the pages. These are
  convenient for browsing or using outside MediaWiki, but they are converted
  copies, not a complete or lossless backup.

The current daily export is named `XML/anarwiki_backup_YYYYMMDD.xml`. Markdown
pages are written as `.md` files under `Markdown/`. Some pages may be skipped
if the converter cannot read their wikitext; the XML export remains the better
source for restoring page content.

Older copies may also be present in the lowercase `backups/` and `pages/`
directories. The current backup jobs use `XML/` and `Markdown/`.

## What the XML contains

The XML file contains MediaWiki page content and revision data in MediaWiki's
export format. The export is fetched from the wiki's read API.

It is **not a complete backup of the wiki installation**. It does not include
the database, user accounts, uploaded image or document files, extensions,
configuration, or server settings. Keep separate backups of those if you need
to recover the whole site.

## Restoring pages

For a small number of pages, an administrator with the required import
permission can use `Special:Import` in MediaWiki. Large imports can time out in
the browser, so for this export use the maintenance command on the destination
wiki server.

For MediaWiki 1.40 and newer, copy the XML file to the server and run this from
the MediaWiki installation directory:

```sh
php maintenance/run.php importDump /path/to/anarwiki_backup_YYYYMMDD.xml
```

For older MediaWiki installations, run the maintenance script from its
directory:

```sh
cd /path/to/mediawiki/maintenance
php importDump.php --conf ../LocalSettings.php /path/to/anarwiki_backup_YYYYMMDD.xml
```

Replace the example paths with the real paths on the server. Check the
MediaWiki version and the `importDump` help before running the command.

Importing adds the exported pages and revisions to the destination wiki. It
does not remove pages that are absent from the export, and newer revisions
already on the destination may remain current. Test the import on a separate
wiki first if the destination contains important content. For a full-site
rollback, restore a matching database and uploaded-files backup as well.

See the [MediaWiki XML import guide](https://www.mediawiki.org/wiki/Manual:Importing_XML_dumps)
and [importDump documentation](https://www.mediawiki.org/wiki/Manual:ImportDump.php)
for details.
