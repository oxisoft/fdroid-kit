import json
import sys
from pathlib import Path

import pytest

from fdroidkit import cli
from fdroidkit import refresh as rf
from fdroidkit import remove_app as rm
from fdroidkit.publish import PublishError
from fdroidkit.remove_app import RemoveOptions

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import make_fixtures as fx  # noqa: E402
from test_publish import BIN, PKG, webroot  # noqa: E402,F401
from test_refresh import published, ropts  # noqa: E402

OTHER = "com.example.app_pro"  # shares PKG's prefix: must survive


def two_apps(tmp_path, webroot):
    """PKG 13 + OTHER 7 published and deployed; PKG has listings, graphics, an archived APK,
    a fdroidkit.json source entry and a badge; a rendered landing page shows both."""
    repo, root, url = published(tmp_path, webroot)
    (repo / "metadata" / f"{OTHER}.yml").write_text(fx.metadata(fx.PLAY, code=7, name="0.7"))
    fx.make_apk(repo / "repo" / f"{OTHER}_7.apk", "one_key", OTHER, 7, "0.7")
    (repo / "metadata" / PKG / "en-US").mkdir(parents=True)
    (repo / "metadata" / PKG / "en-US" / "summary.txt").write_text("x")
    (repo / "repo" / PKG / "en-US").mkdir(parents=True)
    (repo / "repo" / f"{PKG}_13.apk.asc").write_text("sig")
    (repo / "repo" / "icons-120").mkdir()
    (repo / "repo" / "icons-120" / f"{PKG}.13.png").write_text("png")
    (repo / "repo" / "icons-120" / f"{OTHER}.7.png").write_text("png")
    (repo / "archive").mkdir()
    fx.make_apk(repo / "archive" / f"{PKG}_11.apk", "one_key", PKG, 11, "1.1.0")
    (repo / "fdroidkit.json").write_text(json.dumps({
        "apps": {PKG: {"source": {"repo": "o/a"}}, OTHER: {"source": {"repo": "o/b"}}},
        "site": {"title": "T", "badges": {PKG: {"title_badge": "beta"}, OTHER: {"tags": ["x"]}}}}, indent=2))
    site(repo, [PKG, OTHER])
    (repo / "site" / "appicons").mkdir()
    (repo / "site" / "appicons" / f"{PKG}.png").write_text("png")
    (repo / "site" / "appicons" / f"{OTHER}.png").write_text("png")
    assert rf.refresh(ropts(repo, live_url=url)) == 0
    (repo / "fdroid-calls.log").unlink()
    return repo, root, url


def site(repo, pkgs):
    """Stand-in for `fdroidkit site`: one row per app in the local index (or the given list)."""
    (repo / "site").mkdir(exist_ok=True)
    rows = "".join(f'<li data-app="{p}"><a href="obtainium://add?appId={p}">x</a></li>' for p in pkgs)
    (repo / "site" / "index.html").write_text(f"<ul>{rows}</ul>")


RENDER = ("python3 -c \"import json,pathlib;p=json.load(open('repo/index-v2.json'))['packages'];"
          "pathlib.Path('site').mkdir(exist_ok=True);"
          "pathlib.Path('site/index.html').write_text(''.join('<li data-app=\\\"%s\\\"></li>' % k for k in p))\"")


def rmopts(repo, **kw):
    kw.setdefault("readback_delay", 0)
    return RemoveOptions(repo=repo, package=PKG, fdroid=str(BIN / "fdroid"), **kw)


def test_remove_app_end_to_end(tmp_path, webroot):
    repo, root, url = two_apps(tmp_path, webroot)
    assert rm.remove_app(rmopts(repo, live_url=url, after_update=[RENDER])) == 0
    assert (repo / "fdroid-calls.log").read_text().split() == ["update", "deploy"]
    assert not (repo / "metadata" / f"{PKG}.yml").exists()
    assert not (repo / "metadata" / PKG).exists()
    assert not (repo / "repo" / PKG).exists()
    assert sorted(p.name for p in (repo / "repo").iterdir() if p.suffix in (".apk", ".asc")) == [f"{OTHER}_7.apk"]
    assert not list((repo / "archive").iterdir())
    assert [p.name for p in (repo / "repo" / "icons-120").iterdir()] == [f"{OTHER}.7.png"]
    assert [p.name for p in (repo / "site" / "appicons").iterdir()] == [f"{OTHER}.png"]
    assert (repo / "metadata" / f"{OTHER}.yml").exists()
    cfg = json.loads((repo / "fdroidkit.json").read_text())
    assert list(cfg["apps"]) == [OTHER] and list(cfg["site"]["badges"]) == [OTHER]
    live = json.loads((root / "fdroid" / "repo" / "index-v2.json").read_text())
    assert list(live["packages"]) == [OTHER]
    assert 'data-app="com.example.app"' not in (repo / "site" / "index.html").read_text()


def test_dry_run_lists_every_path_and_changes_nothing(tmp_path, webroot, capsys):
    repo, _, url = two_apps(tmp_path, webroot)
    before = sorted(str(p) for p in repo.rglob("*"))
    assert rm.remove_app(rmopts(repo, live_url=url, dry_run=True)) == 0
    out = capsys.readouterr().out
    for want in [f"metadata/{PKG}.yml", f"metadata/{PKG}/", f"repo/{PKG}_13.apk", f"repo/{PKG}_13.apk.asc",
                 f"repo/{PKG}/", f"repo/icons-120/{PKG}.13.png", f"archive/{PKG}_11.apk", f"fdroidkit.json: apps.{PKG}",
                 f"fdroidkit.json: site.badges.{PKG}"]:
        assert f"would delete {want}" in out or f"would edit {want}" in out, want
    assert OTHER not in out
    assert sorted(str(p) for p in repo.rglob("*")) == before
    assert not (repo / "fdroid-calls.log").exists()


def test_unknown_package_is_refused(tmp_path, webroot):
    repo, _, url = two_apps(tmp_path, webroot)
    with pytest.raises(PublishError, match="unknown package com.example.gone"):
        rm.remove_app(RemoveOptions(repo=repo, package="com.example.gone", live_url=url))
    with pytest.raises(PublishError, match="not an application id"):
        rm.remove_app(RemoveOptions(repo=repo, package="../etc", live_url=url))


def test_keep_archive_leaves_archive_alone(tmp_path, webroot):
    repo, root, url = two_apps(tmp_path, webroot)
    assert rm.remove_app(rmopts(repo, live_url=url, keep_archive=True, after_update=[RENDER])) == 0
    assert (repo / "archive" / f"{PKG}_11.apk").exists()
    assert not (repo / "metadata" / f"{PKG}.yml").exists()
    assert PKG not in json.loads((root / "fdroid" / "repo" / "index-v2.json").read_text())["packages"]


def test_readback_fails_when_live_index_still_lists_the_app(tmp_path, webroot):
    repo, root, url = two_apps(tmp_path, webroot)
    # the deploy never lands: the live index keeps PKG (with a timestamp newer than any local one)
    live = root / "fdroid" / "repo" / "index-v2.json"
    data = json.loads(live.read_text())
    data["repo"]["timestamp"] = 10 ** 15
    live.write_text(json.dumps(data))
    with pytest.raises(PublishError, match=f"live index still lists {PKG}"):
        rm.remove_app(rmopts(repo, live_url=url, deploy=False, after_update=[RENDER]))


def test_stale_landing_page_is_caught(tmp_path, webroot):
    repo, _, url = two_apps(tmp_path, webroot)
    # no re-render hook: site/ still shows the removed app
    with pytest.raises(PublishError, match="landing page still shows"):
        rm.remove_app(rmopts(repo, live_url=url))


def test_live_landing_page_still_showing_the_app_fails(tmp_path, webroot):
    repo, root, url = two_apps(tmp_path, webroot)
    (root / "index.html").write_text(f'<li data-app="{PKG}"></li>')
    cfg = json.loads((repo / "fdroidkit.json").read_text())
    cfg["site"]["site_url"] = url.rsplit("/fdroid/repo", 1)[0]
    (repo / "fdroidkit.json").write_text(json.dumps(cfg))
    with pytest.raises(PublishError, match="landing page .* still shows"):
        rm.remove_app(rmopts(repo, live_url=url, after_update=[RENDER]))


def test_refuses_when_another_app_lost_its_apk(tmp_path, webroot):
    repo, _, url = two_apps(tmp_path, webroot)
    (repo / "repo" / f"{OTHER}_7.apk").unlink()
    with pytest.raises(PublishError, match=f"refusing to remove.*{OTHER}"):
        rm.remove_app(rmopts(repo, live_url=url))
    assert (repo / "metadata" / f"{PKG}.yml").exists()  # nothing deleted


def test_badges_file_entry_is_removed(tmp_path, webroot):
    repo, _, url = two_apps(tmp_path, webroot)
    cfg = json.loads((repo / "fdroidkit.json").read_text())
    cfg["site"]["badges"] = "badges.json"
    (repo / "fdroidkit.json").write_text(json.dumps(cfg))
    (repo / "badges.json").write_text(json.dumps({PKG: {"tags": ["a"]}, OTHER: {"tags": ["b"]}}))
    assert rm.remove_app(rmopts(repo, live_url=url, after_update=[RENDER])) == 0
    assert list(json.loads((repo / "badges.json").read_text())) == [OTHER]


def test_cli_remove_app(tmp_path, webroot, capsys):
    repo, _, url = two_apps(tmp_path, webroot)
    base = ["--repo", str(repo), "remove-app"]
    assert cli.main(base + [PKG, "--dry-run"]) == 0
    assert cli.main(base + ["com.example.gone", "--dry-run"]) == 3
    assert "unknown package" in capsys.readouterr().err
    assert cli.main(base + [PKG, "--fdroid", str(BIN / "fdroid"), "--live-url", url,
                            "--after-update", RENDER]) == 0
    assert not (repo / "metadata" / f"{PKG}.yml").exists()
