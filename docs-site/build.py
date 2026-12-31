#!/usr/bin/env python3
"""Build the fdroid-kit docs site (README + docs/*.md) for GitHub Pages.

    python docs-site/build.py [--out _site]

Needs only markdown-it-py (`pip install markdown-it-py`, CommonMark like GitHub). Writes one page per guide with its own
title, meta description, canonical URL, schema.org JSON-LD and og:image social card, plus sitemap.xml, llms.txt, robots.txt and 404.html,
then checks every internal link and anchor. Exit 1 on a broken link.
"""
from __future__ import annotations

import argparse
import html
import json
import posixpath
import re
import shutil
import subprocess
import sys
from pathlib import Path

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
BASE_URL = "https://oxisoft.github.io/fdroid-kit/"
BASE_PATH = "/fdroid-kit/"
GSC_FILE = "googled02e40a1bd3b1d9f.html"
# Bing Webmaster ownership (FK-80): BingSiteAuth.xml plus the msvalidate.01 meta tag on every page.
BING_AUTH = "952CB1F80F7000B244FA9FFDF61224C0"
GITHUB = "https://github.com/oxisoft/fdroid-kit"
# Social card for og:image / twitter:image (same image as the GitHub repo preview).
SOCIAL_CARD = "social-card.png"
SOCIAL_CARD_SIZE = (1280, 640)
SOCIAL_CARD_ALT = "fdroid-kit: self-hosted F-Droid repository for Play-signed APKs"
PUBLISHER = {"@type": "Organization", "name": "OxiSoft", "url": "https://oxisoft.io/"}

# source file, page slug ("" = home), <title>, meta description, nav label
PAGES = [
    ("README.md", "",
     "fdroid-kit: self-hosted F-Droid repository for Play-signed APKs",
     "Run your own F-Droid repository for Android apps that are also on Google Play. fdroidkit "
     "publishes the Play-signed APK with fdroidserver, so users can install from F-Droid or "
     "Obtainium and update from Play.",
     "Overview"),
    ("docs/alternatives.md", "alternatives",
     "Ways to run your own F-Droid repo: fdroidserver, repomaker, templates | fdroid-kit",
     "How to host your own F-Droid repository: fdroidserver by hand, repomaker, GitHub Actions "
     "templates or fdroid-kit. Signing model, hosting, maintenance and who each one fits.",
     "Alternatives"),
    ("docs/own-server.md", "own-server",
     "Host an F-Droid repository on your own server: nginx + rsync | fdroid-kit",
     "Self-host a signed F-Droid repository on your own server: fdroid deploy over rsync/ssh, a "
     "tested nginx config (MIME, no-cache index), file modes, a Gitea/Forgejo release job, doctor.",
     "Own server"),
    ("docs/github-pages.md", "github-pages",
     "F-Droid repository on GitHub Pages, no server | fdroid-kit",
     "Host a signed F-Droid repository on GitHub Pages: a workflow signs the index on a hosted "
     "runner with the key from secrets, Pages serves it. Works with Obtainium and the F-Droid client.",
     "GitHub Pages"),
    ("docs/gitlab.md", "gitlab",
     "F-Droid repository on GitLab CI and GitLab Pages | fdroid-kit",
     "Host a signed F-Droid repository on GitLab Pages: a pipeline signs the index with the key "
     "from masked CI/CD variables, Pages serves it, a scheduled doctor checks it.",
     "GitLab Pages"),
    ("docs/static-hosts.md", "static-hosts",
     "F-Droid repository on Codeberg Pages, Cloudflare, Netlify or S3 | fdroid-kit",
     "Host a signed F-Droid repository on Codeberg Pages, Cloudflare Pages, Netlify or an S3/R2 "
     "bucket: build the tree with fdroidkit, upload it, check it with doctor. Limits per host.",
     "Other static hosts"),
    ("docs/signing-model.md", "signing-model",
     "Signing model of a Play-signed F-Droid repo: app key vs index key | fdroid-kit",
     "An F-Droid repository with Play-signed APKs uses two keys: Google holds the app signing key, "
     "you hold the index key. Where the index key lives, guards, and what losing it means.",
     "Signing model"),
    ("docs/index-key.md", "index-key",
     "Back up and restore an F-Droid repo index key | fdroid-kit",
     "The F-Droid index key is the one secret you cannot get back. Backup rules, a restore drill "
     "with fdroidkit key-check that proves a backup signs the live repo, and what to do after a loss.",
     "Index key backup"),
    ("docs/play-protection.md", "play-protection",
     "Play automatic protection (com.pairip) in F-Droid repos | fdroid-kit",
     "Serving Play-signed APKs in your own F-Droid repo? Play automatic protection (com.pairip) "
     "walls them outside Play: how to check an APK and turn it off.",
     "Play protection"),
    ("docs/setup-traps.md", "setup-traps",
     "fdroidserver setup traps for a self-hosted F-Droid repo | fdroid-kit",
     "Traps met while running a self-hosted F-Droid repository with fdroidserver: passphrases, "
     "icons, nginx, index signing. What goes wrong and how fdroidkit handles each one.",
     "Setup traps"),
    ("docs/migrating.md", "migrating",
     "Migrate a hand-run fdroidserver repo and keep the index key | fdroid-kit",
     "Move an existing fdroidserver repository to fdroidkit without changing the index key: take "
     "secrets out of config.yml, pin signers, refresh, check nothing changed for users.",
     "Migrating"),
    ("docs/retiring-apps.md", "retiring-apps",
     "Remove an app from your F-Droid repository cleanly | fdroid-kit",
     "Retire an app from a self-hosted F-Droid repo: what installed users see, the last release "
     "that points them on, and fdroidkit remove-app, which re-indexes, deploys and checks it is gone.",
     "Retiring an app"),
    ("docs/doctor.md", "doctor",
     "fdroidkit doctor: audit a live F-Droid repository | fdroid-kit",
     "fdroidkit doctor reads a live F-Droid repository and checks the signed index, APK signers, "
     "fingerprint, landing page and storage budget. What each check means and how to fix a failure.",
     "doctor"),
    ("docs/developer-verification.md", "developer-verification",
     "Android developer verification 2027: keep an own F-Droid repo working | fdroid-kit",
     "Android developer verification, enforced in four countries since September 2026 and "
     "globally in 2027: what it requires, what still installs, and how an own F-Droid repo with "
     "Play-signed or self-signed APKs stays installable.",
     "Developer verification"),
]

LINKS_OUT = [
    ("GitHub", GITHUB),
    ("Live repo: fdroid.oxisoft.io", "https://fdroid.oxisoft.io"),
    ("GitHub Pages example", "https://oxisoft.github.io/fdroid-kit-example/"),
]

HREF = re.compile(r'(href|src)="([^"]*)"')
ID = re.compile(r'\sid="([^"]+)"')


def page_url(slug: str) -> str:
    return BASE_PATH + (slug + "/" if slug else "")


def rewrite(src: str, href: str, by_src: dict[str, str]) -> str:
    """Map a link as written on GitHub to its place on the docs site."""
    if re.match(r"^[a-z][a-z0-9+.-]*:|^//", href):
        return href
    path, _, frag = href.partition("#")
    frag = "#" + frag if frag else ""
    if not path:  # same-page anchor
        return href
    target = posixpath.normpath(posixpath.join(posixpath.dirname(src), path))
    if target in by_src:
        return page_url(by_src[target]) + frag
    kind = "tree" if (ROOT / target).is_dir() else "blob"
    return f"{GITHUB}/{kind}/main/{target}{frag}"


def slugify(text: str) -> str:
    """GitHub's heading anchor: lower case, drop punctuation, spaces to hyphens."""
    return re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")


def render(src: str, by_src: dict[str, str]) -> str:
    text = (ROOT / src).read_text(encoding="utf-8")
    md = MarkdownIt("commonmark").enable(["table", "strikethrough"])
    tokens = md.parse(text)
    seen: dict[str, int] = {}
    for i, tok in enumerate(tokens):
        if tok.type == "heading_open":
            inline = tokens[i + 1]
            plain = "".join(c.content for c in (inline.children or [])
                            if c.type in ("text", "code_inline"))
            slug = slugify(plain)
            n = seen.get(slug, 0)
            seen[slug] = n + 1
            tok.attrSet("id", slug if n == 0 else f"{slug}-{n}")
    body = md.renderer.render(tokens, md.options, {})
    return HREF.sub(lambda m: f'{m.group(1)}="{html.escape(rewrite(src, html.unescape(m.group(2)), by_src), quote=True)}"', body)


def version(root: Path = ROOT) -> str | None:
    """Released version from pyproject.toml (bumped together with each tag)."""
    m = re.search(r'^version\s*=\s*"([^"]+)"', (root / "pyproject.toml").read_text(encoding="utf-8"),
                  re.M)
    return m.group(1) if m else None


def json_ld(slug: str, title: str, desc: str, canonical: str, src: str,
            root: Path = ROOT) -> dict:
    """schema.org data for one page: SoftwareSourceCode on the home page, TechArticle +
    BreadcrumbList on each guide. Facts only from the repo (no invented ratings or dates)."""
    image = BASE_URL + SOCIAL_CARD
    if not slug:
        node = {
            "@context": "https://schema.org",
            "@type": "SoftwareSourceCode",
            "name": "fdroid-kit",
            "alternateName": "fdroidkit",
            "description": desc,
            "url": canonical,
            "codeRepository": GITHUB,
            "license": "https://opensource.org/licenses/MIT",
            "programmingLanguage": "Python",
            "runtimePlatform": "Python 3",
            "image": image,
            "author": PUBLISHER,
            "publisher": PUBLISHER,
        }
        ver = version(root)
        if ver:
            node["version"] = ver
        return node
    name = title.removesuffix(" | fdroid-kit")
    article = {
        "@type": "TechArticle",
        "headline": name[:110],
        "description": desc,
        "url": canonical,
        "mainEntityOfPage": canonical,
        "image": image,
        "inLanguage": "en",
        "author": PUBLISHER,
        "publisher": PUBLISHER,
        "isPartOf": {"@type": "WebSite", "name": "fdroid-kit docs", "url": BASE_URL},
    }
    day = lastmod(src, root)
    if day:
        article["dateModified"] = day
    crumbs = {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Docs", "item": BASE_URL},
            {"@type": "ListItem", "position": 2, "name": name, "item": canonical},
        ],
    }
    return {"@context": "https://schema.org", "@graph": [article, crumbs]}


def ld_script(data: dict) -> str:
    # `</` escaped so no text value can close the script element early.
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f'<script type="application/ld+json">{text}</script>\n'


def shell(title: str, desc: str, canonical: str, body: str, current: str, src: str | None,
          ld: dict | None = None) -> str:
    cur = ' aria-current="page"'
    nav = "\n".join(
        f'<li><a href="{page_url(slug)}"{cur if slug == current else ""}>{html.escape(label)}</a></li>'
        for _, slug, _, _, label in PAGES)
    out = "\n".join(f'<li><a href="{u}">{html.escape(t)}</a></li>' for t, u in LINKS_OUT)
    edit = (f'<p class="edit"><a href="{GITHUB}/blob/main/{src}">Source of this page on GitHub</a></p>'
            if src else "")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="msvalidate.01" content="{BING_AUTH}">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc, quote=True)}">
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="website">
<meta property="og:title" content="{html.escape(title, quote=True)}">
<meta property="og:description" content="{html.escape(desc, quote=True)}">
<meta property="og:url" content="{canonical}">
<meta property="og:site_name" content="fdroid-kit">
<meta property="og:image" content="{BASE_URL}{SOCIAL_CARD}">
<meta property="og:image:type" content="image/png">
<meta property="og:image:width" content="{SOCIAL_CARD_SIZE[0]}">
<meta property="og:image:height" content="{SOCIAL_CARD_SIZE[1]}">
<meta property="og:image:alt" content="{html.escape(SOCIAL_CARD_ALT, quote=True)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{BASE_URL}{SOCIAL_CARD}">
<meta name="twitter:image:alt" content="{html.escape(SOCIAL_CARD_ALT, quote=True)}">
<link rel="stylesheet" href="{BASE_PATH}style.css">
{ld_script(ld) if ld else ""}</head>
<body>
<header><a class="brand" href="{BASE_PATH}">fdroid-kit</a> <span>docs</span></header>
<div class="wrap">
<nav aria-label="Guides"><ul>
{nav}
</ul><ul class="out">
{out}
</ul></nav>
<main>
{body}
{edit}
</main>
</div>
<footer>fdroid-kit, MIT licence. <a href="{GITHUB}">github.com/oxisoft/fdroid-kit</a> · Also for app publishers: <a href="https://oxilytics.com/">OxiLytics</a></footer>
</body>
</html>
"""


def lastmod(src: str, root: Path = ROOT) -> str | None:
    """Date (YYYY-MM-DD) of the last commit touching src, or None without git history.

    Never falls back to today's date: a made-up lastmod teaches crawlers to ignore it.
    CI needs a full clone (fetch-depth: 0), else every page gets the shallow tip's date.
    """
    try:
        res = subprocess.run(["git", "log", "-1", "--format=%cs", "--", src], cwd=root,
                             capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    day = res.stdout.strip()
    return day if res.returncode == 0 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None


def sitemap(root: Path = ROOT) -> str:
    rows = []
    for src, slug, *_ in PAGES:
        day = lastmod(src, root)
        mod = f"<lastmod>{day}</lastmod>" if day else ""
        rows.append(f"  <url><loc>{BASE_URL}{slug + '/' if slug else ''}</loc>{mod}</url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(rows) + "\n</urlset>\n")


LLMS_SUMMARY = (
    "fdroid-kit (CLI: fdroidkit) runs your own F-Droid repository with CI: it publishes the "
    "Play-signed APK (or a self-signed GitHub Release APK) with fdroidserver, signs the index, "
    "deploys it and checks the live repo. MIT licence.")


def llms_txt() -> str:
    """/llms.txt (llmstxt.org): H1, summary blockquote, one link line per docs page."""
    lines = ["# fdroid-kit", "", f"> {LLMS_SUMMARY}", "",
             f"Source code: {GITHUB}. Live production repo: https://fdroid.oxisoft.io.", "",
             "## Docs", ""]
    for _, slug, title, desc, _ in PAGES:
        name = title.removesuffix(" | fdroid-kit")
        lines.append(f"- [{name}]({BASE_URL}{slug + '/' if slug else ''}): {desc}")
    return "\n".join(lines) + "\n"


def build(out: Path) -> dict[str, str]:
    by_src = {src: slug for src, slug, *_ in PAGES}
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    pages: dict[str, str] = {}
    for src, slug, title, desc, _ in PAGES:
        canonical = BASE_URL + (slug + "/" if slug else "")
        doc = shell(title, desc, canonical, render(src, by_src), slug, src,
                    json_ld(slug, title, desc, canonical, src))
        dest = out / slug / "index.html" if slug else out / "index.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(doc, encoding="utf-8")
        pages[page_url(slug)] = doc
    (out / "404.html").write_text(shell(
        "Page not found | fdroid-kit", "This page does not exist.", BASE_URL,
        f'<h1>Page not found</h1><p><a href="{BASE_PATH}">Back to the fdroid-kit docs</a></p>',
        "-", None), encoding="utf-8")
    shutil.copy(HERE / "style.css", out / "style.css")
    shutil.copy(HERE / SOCIAL_CARD, out / SOCIAL_CARD)
    (out / "sitemap.xml").write_text(sitemap(), encoding="utf-8")
    (out / "llms.txt").write_text(llms_txt(), encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {BASE_URL}sitemap.xml\n",
                                    encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    # Google Search Console ownership file (URL-prefix property, oximancer@oxisoft.io).
    (out / GSC_FILE).write_text(f"google-site-verification: {GSC_FILE}", encoding="utf-8")
    # Bing Webmaster ownership file (site https://oxisoft.github.io/fdroid-kit/).
    (out / "BingSiteAuth.xml").write_text(
        f'<?xml version="1.0"?>\n<users>\n\t<user>{BING_AUTH}</user>\n</users>\n', encoding="utf-8")
    # IndexNow key file (Bing, Yandex, Seznam, Naver; Bing feeds DuckDuckGo and ChatGPT search).
    # Public by design and fixed in docs-site/indexnow-key; never remove it. docs.yml pings
    # api.indexnow.org with it after each deploy.
    key = indexnow_key()
    (out / f"{key}.txt").write_text(key, encoding="utf-8")
    return pages


def indexnow_key() -> str:
    key = (HERE / "indexnow-key").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[a-zA-Z0-9-]{8,128}", key):
        raise SystemExit(f"docs-site/indexnow-key: not a valid IndexNow key: {key!r}")
    return key


def check(pages: dict[str, str]) -> list[str]:
    ids = {url: set(ID.findall(doc)) for url, doc in pages.items()}
    errors = []
    for url, doc in pages.items():
        for _, href in HREF.findall(doc):
            href = html.unescape(href)
            if href.startswith(BASE_PATH):
                path, _, frag = href.partition("#")
                if path.endswith((".css", ".xml", ".txt")):
                    continue
                if path not in pages:
                    errors.append(f"{url}: broken link {href}")
                elif frag and frag not in ids[path]:
                    errors.append(f"{url}: missing anchor {href}")
            elif href.startswith("#"):
                if len(href) > 1 and href[1:] not in ids[url]:
                    errors.append(f"{url}: missing anchor {href}")
            elif href.startswith(GITHUB + "/") and "/main/" in href:
                target = href.split("/main/", 1)[1].split("#")[0]
                if not (ROOT / target).exists():
                    errors.append(f"{url}: link to missing repo file {target}")
            elif not re.match(r"^(https?|mailto):", href):
                errors.append(f"{url}: unexpected relative link {href}")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the fdroid-kit docs site.")
    ap.add_argument("--out", default=str(ROOT / "_site"))
    args = ap.parse_args()
    pages = build(Path(args.out))
    errors = check(pages)
    for e in errors:
        print(e, file=sys.stderr)
    print(f"built {len(pages)} pages in {args.out}, {len(errors)} link error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
