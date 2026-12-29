"""docs-site/build.py: one JSON-LD block per page + og:image social card (FK-74)."""
import importlib.util
import json
import re
import struct
from pathlib import Path

import pytest

pytest.importorskip("markdown_it")
ROOT = Path(__file__).resolve().parent.parent
LD = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
META = re.compile(r'<meta (?:property|name)="([^"]+)" content="([^"]*)">')


def load_build():
    spec = importlib.util.spec_from_file_location("docs_build", ROOT / "docs-site" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    b = load_build()
    out = tmp_path_factory.mktemp("site")
    pages = b.build(out)
    return b, out, pages


def types(data):
    nodes = data.get("@graph", [data])
    return sorted(n["@type"] for n in nodes)


def test_every_page_has_one_parseable_json_ld_block(site):
    b, _, pages = site
    assert len(pages) == len(b.PAGES)
    for url, doc in pages.items():
        blocks = LD.findall(doc)
        assert len(blocks) == 1, url
        data = json.loads(blocks[0])
        assert data["@context"] == "https://schema.org", url
        if url == b.BASE_PATH:
            assert types(data) == ["SoftwareSourceCode"]
            assert data["codeRepository"] == b.GITHUB
            assert data["programmingLanguage"] == "Python"
            assert data["version"] == b.version()
        else:
            assert types(data) == ["BreadcrumbList", "TechArticle"], url
            art = next(n for n in data["@graph"] if n["@type"] == "TechArticle")
            crumbs = next(n for n in data["@graph"] if n["@type"] == "BreadcrumbList")
            canonical = b.BASE_URL + url.removeprefix(b.BASE_PATH)
            assert art["url"] == canonical
            assert len(art["headline"]) <= 110
            assert [i["position"] for i in crumbs["itemListElement"]] == [1, 2]
            assert crumbs["itemListElement"][0]["item"] == b.BASE_URL
            assert crumbs["itemListElement"][-1]["item"] == canonical


def test_tech_article_date_matches_sitemap_lastmod(site):
    b, out, pages = site
    sitemap = (out / "sitemap.xml").read_text()
    for src, slug, *_ in b.PAGES:
        if not slug:
            continue
        data = json.loads(LD.findall(pages[b.page_url(slug)])[0])
        art = next(n for n in data["@graph"] if n["@type"] == "TechArticle")
        day = b.lastmod(src)
        if day:
            assert art["dateModified"] == day
            assert f"<loc>{b.BASE_URL}{slug}/</loc><lastmod>{day}</lastmod>" in sitemap
        else:
            assert "dateModified" not in art


def test_og_image_resolves_to_a_file_in_the_build(site):
    b, out, pages = site
    for url, doc in pages.items():
        meta = dict(META.findall(doc))
        img = meta["og:image"]
        assert img.startswith(b.BASE_URL), url
        f = out / img.removeprefix(b.BASE_URL)
        assert f.is_file(), url
        assert meta["twitter:card"] == "summary_large_image"
        assert meta["twitter:image"] == img
        assert meta["og:image:alt"]
        w, h = struct.unpack(">II", f.read_bytes()[16:24])  # PNG IHDR
        assert (int(meta["og:image:width"]), int(meta["og:image:height"])) == (w, h)


def test_json_ld_cannot_close_the_script_element():
    b = load_build()
    out = b.ld_script({"name": "x</script><b>"})
    assert out.count("</script>") == 1
    assert json.loads(LD.findall(out)[0])["name"] == "x</script><b>"
