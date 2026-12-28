#!/usr/bin/env python3
"""Build a Kiwix .zim snapshot of AnarWiki (main namespace) via the public MediaWiki API.

    python3 wikiZim.py --out ./zim-output                          # full build
    python3 wikiZim.py --out /tmp/zim --limit 40                          # quick test build

Needs:  pip install libzim requests beautifulsoup4 pillow
Output: <out>/anarwiki_en_all_YYYY-MM-DD.zim  (written to .tmp first, renamed on success)

Design notes
- Read-only: only anonymous GETs against the wiki API, no credentials.
- Each article is rendered with action=parse (so templates, infoboxes, DPL, cite all come out as on the site),
  internal links are rewritten to relative ZIM paths, images are downloaded into the ZIM, scripts are dropped.
- Links to pages outside the main namespace (Category:, Template:, ...) are unwrapped to plain text.
"""
import argparse, concurrent.futures as cf, datetime, hashlib, io, mimetypes, os, re, sys, threading, time
import urllib.parse as up

import requests
from bs4 import BeautifulSoup
from libzim.writer import Creator, Hint, Item, StringProvider, FileProvider  # noqa: F401

API = os.environ.get("ANARWIKI_API", "https://anarwiki.org/w/api.php")
SITE = API.split("/w/api.php")[0]
UA = "AnarWikiZimBot/1.0 (weekly offline backup; https://anarwiki.org)"
FAVICON_PAGE = "File:Anarwiki-icon-black.png"
SKIP_NS = {"category", "file", "image", "special", "template", "help", "user", "talk", "mediawiki", "media",
           "wikipedia", "project", "module", "user talk", "template talk", "category talk", "file talk"}
MAX_IMG_BYTES = 8 * 1024 * 1024

local = threading.local()


def sess():
    if not hasattr(local, "s"):
        local.s = requests.Session()
        local.s.headers["User-Agent"] = UA
    return local.s


def get(url, params=None, tries=5, **kw):
    for i in range(tries):
        try:
            r = sess().get(url, params=params, timeout=60, **kw)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(str(r.status_code))
            r.raise_for_status()
            return r
        except (requests.RequestException, ValueError):
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))


def api(**p):
    p["format"] = "json"; p["formatversion"] = "2"
    return get(API, p).json()


def list_pages():
    pages, redirects, cont = [], [], {}
    for flt, dest in (("nonredirects", pages), ("redirects", redirects)):
        cont = {}
        while True:
            r = api(action="query", list="allpages", apnamespace=0, aplimit=500, apfilterredir=flt, **cont)
            dest += [p["title"] for p in r["query"]["allpages"]]
            if "continue" not in r: break
            cont = r["continue"]
    return pages, redirects


def redirect_targets(titles):
    out = {}
    for i in range(0, len(titles), 50):
        r = api(action="query", titles="|".join(titles[i:i + 50]), redirects=1)["query"]
        for x in r.get("redirects", []):
            if "tofragment" not in x or True: out[x["from"]] = x["to"]
    return out


def path_of(title):
    return title.replace(" ", "_")


def norm_title(t):
    t = up.unquote(t).replace("_", " ").strip()
    return t[:1].upper() + t[1:]


class Page:
    def __init__(self, title):
        self.title = title; self.path = path_of(title)
        self.html = None; self.styles = []; self.display = title


def fetch_page(title):
    r = api(action="parse", page=title, prop="text|modulestyles|displaytitle", disableeditsection=1,
            disablelimitreport=1, redirects=0)
    if "error" in r: raise RuntimeError(r["error"].get("info", "parse error"))
    p = r["parse"]
    return p["text"], p.get("modulestyles", []), re.sub(r"<[^>]+>", "", p.get("displaytitle", title)) or title


class Rewriter:
    def __init__(self, known):
        self.known = known            # normalized title -> ZIM path (articles AND redirects)
        self.images = {}              # abs url -> zim path
        self.lock = threading.Lock()

    def rel(self, from_path, to_path):
        depth = from_path.count("/")
        return "../" * depth + up.quote(to_path, safe="/")

    def image_path(self, url):
        ext = os.path.splitext(up.urlparse(url).path)[1].lower()[:6] or ".bin"
        with self.lock:
            if url not in self.images:
                self.images[url] = "_assets/img/%s%s" % (hashlib.sha1(url.encode()).hexdigest()[:20], ext)
            return self.images[url]

    def process(self, page):
        soup = BeautifulSoup(page.html, "html.parser")
        for sel in (".mw-editsection", "script", "noscript", ".noprint", ".mw-empty-elt:empty", "style[data-mw-deduplicate]"):
            for el in soup.select(sel): el.decompose()
        for a in soup.find_all("a"):
            href = a.get("href")
            if href is None: continue
            if href.startswith("#") or href.startswith("mailto:"): continue
            if re.search(r"\.(jpe?g|png|gif|svg|webp|tiff?)(\?.*)?$", up.urlparse(href).path, re.I):
                a.unwrap(); continue          # link to a full-size image file: not available offline, keep the <img> only
            if re.match(r"^(https?:)?//", href):
                if href.startswith(SITE) or href.startswith("//" + SITE.split("//")[1]):
                    href = href[href.index("//") + 2:]; href = href[href.index("/"):] if "/" in href else "/"
                else:
                    continue
            u = up.urlparse(href); target = None
            if u.path.startswith("/wiki/"):
                target = up.unquote(u.path[6:])
            elif u.path.endswith("/index.php"):
                q = up.parse_qs(u.query)
                if "redlink" not in q and "title" in q and "action" not in q: target = q["title"][0]
            if target is not None:
                nt = norm_title(target)
                ns = nt.split(":", 1)[0].lower() if ":" in nt else ""
                zp = self.known.get(nt)
                if zp and ns not in SKIP_NS:
                    a["href"] = self.rel(page.path, zp) + (("#" + u.fragment) if u.fragment else "")
                    for k in ("title", "class"):
                        if k in a.attrs and k == "class":
                            a["class"] = [c for c in a["class"] if c not in ("new",)]
                    continue
            a.unwrap()
        for img in soup.find_all("img"):
            src = img.get("src")
            if not src:
                img.decompose(); continue
            url = up.urljoin(SITE + "/", src)
            img["src"] = self.rel(page.path, self.image_path(url))
            for k in ("srcset", "decoding", "loading", "data-file-width", "data-file-height"):
                img.attrs.pop(k, None)
        for tag in soup.find_all(True):
            tag.attrs.pop("onclick", None)
        return str(soup)


PAGE_TMPL = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><link rel="stylesheet" href="{prefix}_assets/style.css"></head>
<body class="mw-body"><h1 class="firstHeading">{title}</h1><div id="mw-content-text" class="mw-body-content">{body}</div></body></html>"""

BASE_CSS = """
body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;line-height:1.6;max-width:62rem;margin:0 auto;padding:1rem 1.2rem;color:#202122;background:#fff}
h1.firstHeading{font-family:Georgia,serif;font-weight:normal;border-bottom:1px solid #a2a9b1;margin:.2em 0 .6em}
h1,h2,h3,h4{font-family:Georgia,serif;font-weight:normal} h2{border-bottom:1px solid #a2a9b1}
a{color:#0645ad;text-decoration:none} a:hover{text-decoration:underline} a.external{color:#36c}
img{max-width:100%;height:auto} .thumb,.mw-file-description{display:block}
figure[typeof~="mw:File/Thumb"],.thumb.tright{float:right;clear:right;margin:.3em 0 1em 1.4em;max-width:300px;border:1px solid #c8ccd1;background:#f8f9fa;padding:3px;font-size:.85em}
figure[typeof~="mw:File/Thumb"] figcaption{padding:3px}
.toc,#toc{display:table;background:#f8f9fa;border:1px solid #a2a9b1;padding:.5em 1em;font-size:.9em;margin:1em 0}
.toc ul{list-style:none;margin:.2em 0;padding-left:1.1em} .toctitle{font-weight:bold}
table{border-collapse:collapse} .wikitable,table.wikitable{border:1px solid #a2a9b1} .wikitable td,.wikitable th{border:1px solid #a2a9b1;padding:.3em .5em}
blockquote{border-left:4px solid #c8ccd1;margin:1em 0;padding:.2em 1em;color:#54595d}
sup.reference{font-size:.8em} .references{font-size:.9em} .mw-ext-cite-error,.error{color:#d33}
.portable-infobox{float:right;clear:right;width:270px;margin:0 0 1em 1.4em;border:1px solid var(--pi-border-color,#a2a9b1);background:var(--pi-background,#f8f9fa);font-size:.88em}
@media(max-width:700px){.portable-infobox,figure[typeof~="mw:File/Thumb"]{float:none;width:auto;max-width:100%;margin:1em 0}}
"""


class Static(Item):
    def __init__(self, path, title, mimetype, content, front=False, compress=True):
        super().__init__()
        self._p, self._t, self._m, self._c, self._f, self._z = path, title, mimetype, content, front, compress

    def get_path(self): return self._p
    def get_title(self): return self._t
    def get_mimetype(self): return self._m
    def get_contentprovider(self): return StringProvider(self._c if isinstance(self._c, bytes) else self._c.encode("utf8"))
    def get_hints(self): return {Hint.FRONT_ARTICLE: self._f, Hint.COMPRESS: self._z}


def fetch_image(url):
    r = get(url, tries=4, stream=True)
    ct = r.headers.get("Content-Type", "").split(";")[0].strip() or mimetypes.guess_type(url)[0] or "application/octet-stream"
    if not ct.startswith("image/"): raise ValueError("not an image: " + ct)
    data = r.raw.read(MAX_IMG_BYTES + 1, decode_content=True)
    if len(data) > MAX_IMG_BYTES: raise ValueError("too large")
    return data, ct


def illustration():
    from PIL import Image
    r = api(action="query", titles=FAVICON_PAGE, prop="imageinfo", iiprop="url")["query"]["pages"][0]
    url = r["imageinfo"][0]["url"]
    im = Image.open(io.BytesIO(get(url).content)).convert("RGBA")
    im.thumbnail((48, 48)); bg = Image.new("RGBA", (48, 48), (255, 255, 255, 255))
    bg.paste(im, ((48 - im.width) // 2, (48 - im.height) // 2), im)
    out = io.BytesIO(); bg.convert("RGB").save(out, "PNG"); return out.getvalue()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True); ap.add_argument("--limit", type=int, default=0, help="only first N articles (testing)")
    ap.add_argument("--workers", type=int, default=5); ap.add_argument("--max-fail-pct", type=float, default=2.0)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    today = datetime.date.today().isoformat()
    final = os.path.join(a.out, "anarwiki_en_all_%s.zim" % today); tmp = final + ".tmp"
    if os.path.exists(tmp): os.remove(tmp)

    print("listing pages...", flush=True)
    pages, redirects = list_pages()
    if a.limit:
        pages = sorted(set(pages[:a.limit]) | {"Main Page"} & set(pages))
    targets = redirect_targets(redirects)
    known = {t: path_of(t) for t in pages}
    redirs = {f: t for f, t in targets.items() if t in known and f not in known}
    for f in redirs: known[f] = path_of(f)
    print(f"{len(pages)} articles, {len(redirs)} redirects", flush=True)

    rw = Rewriter(known); done = {}; failed = []; styles = set()
    def work(t):
        pg = Page(t)
        try:
            html, sty, disp = fetch_page(t)
            pg.html, pg.styles, pg.display = html, sty, disp
        except Exception as e:
            return pg, str(e)
        return pg, None
    t0 = time.time()
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for n, (pg, err) in enumerate(ex.map(work, pages), 1):
            if err: failed.append((pg.title, err)); print("  FAIL", pg.title, err, flush=True)
            else:
                pg.body = rw.process(pg); styles.update(pg.styles); done[pg.title] = pg
            if n % 200 == 0: print(f"  parsed {n}/{len(pages)} ({time.time() - t0:.0f}s)", flush=True)
    if failed and len(failed) * 100.0 / len(pages) > a.max_fail_pct:
        sys.exit(f"too many failed pages ({len(failed)}/{len(pages)}); not writing a ZIM")

    css = BASE_CSS
    if styles:
        try:
            css += "\n" + get(SITE + "/w/load.php", {"modules": "|".join(sorted(styles | {"ext.PortableInfobox.styles"})),
                                                      "only": "styles", "skin": "vector"}).text
        except Exception as e:
            print("  (could not fetch extension CSS:", e, ")")
    else:
        try: css += "\n" + get(SITE + "/w/load.php", {"modules": "ext.PortableInfobox.styles", "only": "styles", "skin": "vector"}).text
        except Exception: pass
    css = re.sub(r"@import[^;]+;", "", css)

    print(f"downloading {len(rw.images)} images...", flush=True)
    imgdata = {}
    def getimg(item):
        url, zp = item
        try: return zp, fetch_image(url), None
        except Exception as e: return zp, None, str(e)
    imgfail = 0
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for zp, res, err in ex.map(getimg, list(rw.images.items())):
            if res: imgdata[zp] = res
            else: imgfail += 1; print("  img FAIL", zp, err, flush=True)
    print(f"  {len(imgdata)} images ok, {imgfail} failed", flush=True)

    print("writing ZIM...", flush=True)
    main_path = known.get("Main Page")
    with Creator(tmp).config_indexing(True, "eng").config_clustersize(2 * 1024 * 1024).set_mainpath(main_path or next(iter(done.values())).path) as c:
        c.add_item(Static("_assets/style.css", "style", "text/css", css))
        for zp, (data, ct) in imgdata.items():
            c.add_item(Static(zp, zp, ct, data, compress=not ct.startswith(("image/jpeg", "image/png", "image/webp", "image/gif"))))
        for t, pg in sorted(done.items()):
            body = pg.body
            # drop <img> whose download failed
            if imgfail: body = re.sub(r'<img[^>]*src="(?:\.\./)*(_assets/img/[^"]+)"[^>]*/?>',
                                       lambda m: m.group(0) if m.group(1) in imgdata else "", body)
            html = PAGE_TMPL.format(title=pg.display, prefix="../" * pg.path.count("/"), body=body)
            c.add_item(Static(pg.path, pg.display, "text/html", html, front=True))
        for f, t in redirs.items():
            if t in done: c.add_redirection(path_of(f), f, path_of(t), {Hint.FRONT_ARTICLE: True})
        try:
            ill = illustration()
        except Exception as e:
            ill = None; print("  (no illustration - could not fetch favicon:", e, ")", flush=True)
        if ill:
            try: c.add_illustration(ill, 48, 48)      # libzim >= 4
            except TypeError: c.add_illustration(48, ill)   # libzim 3.x
        md = {"Name": "anarwiki_en_all", "Title": "AnarWiki", "Description": "AnarWiki - anarchist concepts, history, literature and people",
              "LongDescription": "Offline snapshot of anarwiki.org (main namespace), built %s." % today,
              "Creator": "AnarWiki contributors", "Publisher": "AnarDocs", "Language": "eng", "Date": today,
              "Tags": "anarchism;_category:other;_pictures:yes;_videos:no;_details:yes;_ftindex:yes",
              "Flavour": "maxi", "Source": SITE}
        for k, v in md.items(): c.add_metadata(k, v)
    os.replace(tmp, final)

    # verify by reading it back
    from libzim.reader import Archive
    from libzim.search import Query, Searcher
    z = Archive(final)
    print(f"VERIFY: {z.entry_count} entries, {z.article_count} articles, main={z.main_entry.get_item().path if z.has_main_entry else None}")
    s = Searcher(z).search(Query().set_query("anarchism"))
    print(f"VERIFY: search 'anarchism' -> {(s.getEstimatedMatches() if hasattr(s, 'getEstimatedMatches') else s.get_estimated_matches())} matches")
    assert z.article_count >= len(done) * 0.98, "article count lower than expected"
    print(f"DONE {final}  {os.path.getsize(final) / 1e6:.1f} MB  failed pages: {len(failed)}  failed images: {imgfail}")
    for t, e in failed: print("  failed:", t, e)


if __name__ == "__main__":
    main()
