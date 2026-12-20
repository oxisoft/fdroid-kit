"""docs-site/build.py: sitemap <lastmod> per page comes from git history (FK-63)."""
import importlib.util
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

pytest.importorskip("markdown_it")
ROOT = Path(__file__).resolve().parent.parent
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def load_build():
    spec = importlib.util.spec_from_file_location("docs_build", ROOT / "docs-site" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(repo, *args, date=None):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.org",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    if date:
        env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True)


def parse(xml):
    root = ET.fromstring(xml)
    assert root.tag == NS + "urlset"
    return {u.find(NS + "loc").text: (u.find(NS + "lastmod").text
                                     if u.find(NS + "lastmod") is not None else None)
            for u in root.findall(NS + "url")}


@needs_git
def test_lastmod_follows_each_pages_last_commit(tmp_path):
    b = load_build()
    srcs = [src for src, *_ in b.PAGES]
    git(tmp_path, "init", "-q")
    for src in srcs:
        (tmp_path / src).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / src).write_text("# page\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "all", date="2026-01-05T12:00:00+00:00")
    (tmp_path / "docs/gitlab.md").write_text("# changed\n")
    git(tmp_path, "commit", "-qam", "gitlab", date="2026-03-09T12:00:00+00:00")
    (tmp_path / "docs/new-page.md").write_text("# untracked\n")
    pages = b.PAGES + [("docs/new-page.md", "new-page", "t", "d", "New")]
    b.PAGES = pages  # an untracked page gets no date, never today's
    urls = parse(b.sitemap(tmp_path))

    assert len(urls) == len(pages)
    assert urls[b.BASE_URL] == "2026-01-05"
    assert urls[b.BASE_URL + "gitlab/"] == "2026-03-09"
    assert urls[b.BASE_URL + "github-pages/"] == "2026-01-05"
    assert urls[b.BASE_URL + "new-page/"] is None


def test_no_git_history_omits_lastmod(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    b = load_build()
    urls = parse(b.sitemap(tmp_path))  # not a git repo
    assert len(urls) == len(b.PAGES)
    assert all(v is None for v in urls.values())


@needs_git
def test_real_checkout_sitemap_matches_git_log(tmp_path):
    b = load_build()
    if subprocess.run(["git", "rev-parse"], cwd=ROOT, capture_output=True).returncode:
        pytest.skip("not a git checkout")
    b.build(tmp_path / "site")
    urls = parse((tmp_path / "site" / "sitemap.xml").read_text())
    assert len(urls) == len(b.PAGES)
    for loc, day in urls.items():
        assert day and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day), loc
    for src, slug in (("README.md", ""), ("docs/play-protection.md", "play-protection/")):
        want = subprocess.run(["git", "log", "-1", "--format=%cs", "--", src], cwd=ROOT,
                              capture_output=True, text=True, check=True).stdout.strip()
        assert urls[b.BASE_URL + slug] == want
