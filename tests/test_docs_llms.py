"""docs-site/build.py: /llms.txt lists every sitemap page (FK-73)."""
import importlib.util
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

pytest.importorskip("markdown_it")
ROOT = Path(__file__).resolve().parent.parent
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def load_build():
    spec = importlib.util.spec_from_file_location("docs_build", ROOT / "docs-site" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_llms_txt_lists_every_sitemap_page(tmp_path):
    b = load_build()
    b.build(tmp_path / "site")
    site = tmp_path / "site"
    locs = {u.find(NS + "loc").text
            for u in ET.fromstring((site / "sitemap.xml").read_text()).findall(NS + "url")}
    text = (site / "llms.txt").read_text(encoding="utf-8")
    links = re.findall(r"^- \[[^\]]+\]\((https://[^)]+)\): \S", text, flags=re.M)
    assert set(links) == locs
    assert len(links) == len(b.PAGES)
    assert b.BASE_URL + "alternatives/" in links


def test_llms_txt_follows_llmstxt_format():
    b = load_build()
    text = b.llms_txt()
    lines = text.splitlines()
    assert lines[0] == "# fdroid-kit"
    assert lines[2].startswith("> ")
    assert "## Docs" in lines
    assert "\u2014" not in text  # no em dashes in published text
    assert " | fdroid-kit" not in text  # page names without the title suffix
