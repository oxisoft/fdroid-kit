"""docs-site/build.py: the IndexNow key file is published at the site root (FK-70)."""
import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("markdown_it")
ROOT = Path(__file__).resolve().parent.parent


def load_build():
    spec = importlib.util.spec_from_file_location("docs_build", ROOT / "docs-site" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_stored_key_is_a_valid_indexnow_key():
    key = (ROOT / "docs-site" / "indexnow-key").read_text(encoding="utf-8").strip()
    assert re.fullmatch(r"[a-zA-Z0-9-]{8,128}", key)


def test_key_file_in_site_root_matches_stored_key(tmp_path):
    b = load_build()
    b.build(tmp_path / "site")
    key = (ROOT / "docs-site" / "indexnow-key").read_text(encoding="utf-8").strip()
    assert (tmp_path / "site" / f"{key}.txt").read_text(encoding="utf-8") == key
    # The GSC verification file stays next to it.
    assert (tmp_path / "site" / b.GSC_FILE).exists()


def test_bing_site_auth_file_and_meta(tmp_path):
    """FK-80: Bing Webmaster ownership (file + msvalidate.01 meta) must stay published."""
    b = load_build()
    b.build(tmp_path / "site")
    xml = (tmp_path / "site" / "BingSiteAuth.xml").read_text(encoding="utf-8")
    assert f"<user>{b.BING_AUTH}</user>" in xml
    index = (tmp_path / "site" / "index.html").read_text(encoding="utf-8")
    assert f'<meta name="msvalidate.01" content="{b.BING_AUTH}">' in index
