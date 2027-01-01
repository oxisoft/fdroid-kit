"""doctor --upstream: the live repo against GitHub Releases and a Play track (fakes only)."""
import json

import pytest

from fdroidkit import cli, doctor as dr
from fdroidkit.sources import github, play
from test_doctor import SIGNER, live_repo, run, version


class FakeUpstream(dr.Upstream):
    def __init__(self, releases=None, play=None, sa="sa.json", track="production"):
        super().__init__(sa, track)
        self.releases, self.play, self.calls = releases or {}, play or {}, []
        self.setup_error = None

    def github_release(self, gh_repo, tag, token):
        self.calls.append(("github", gh_repo, tag))
        r = self.releases.get(gh_repo)
        if isinstance(r, Exception):
            raise r
        if r is None:
            raise github.GitHubError(f"{gh_repo} has no published (non-prerelease) release")
        return r

    def play_setup(self):
        return self.setup_error

    def play_code(self, package):
        self.calls.append(("play", package))
        r = self.play.get(package)
        if isinstance(r, Exception):
            raise r
        return r


def named(code, name, pkg="com.example.app"):
    v = version(code, [SIGNER], pkg=pkg)
    v["manifest"]["versionName"] = name
    return v


def kit_repo(tmp_path, apps):
    (tmp_path / "fdroidkit.json").write_text(json.dumps({"apps": {
        p: {"source": {"type": "github-release", "repo": r}} for p, r in apps.items()}}))
    return tmp_path


def rows(rep, subject=None):
    return [c for c in rep.checks if c.name == "upstream" and (subject is None or c.subject == subject)]


def one(rep, subject):
    hits = rows(rep, subject)
    assert len(hits) == 1, [(c.subject, c.status, c.detail) for c in rows(rep)]
    return hits[0]


LIVE = {"com.example.app": [named(5, "1.2.0"), named(4, "1.1.0")]}


def test_not_run_without_the_flag():
    assert rows(run(live_repo(LIVE))) == []


# ---- GitHub Releases -------------------------------------------------------------

@pytest.mark.parametrize("tag,status", [("v1.3.0+6", "warn"), ("v1.2.0+5", "ok"), ("v1.1.0+4", "ok")])
def test_github_tag_build_suffix(tmp_path, tag, status):
    up = FakeUpstream({"me/app": {"tag_name": tag, "assets": [{"name": "app.apk"}]}}, sa=None)
    rep = run(live_repo(LIVE), repo=kit_repo(tmp_path, {"com.example.app": "me/app"}), upstream=up)
    c = one(rep, "com.example.app")
    assert c.status == status, c.detail
    if status == "warn":
        assert "behind upstream: live 5, github me/app 6" in c.detail
        assert "fdroidkit publish com.example.app --source github-release" in c.detail
    assert not [c for c in rows(rep) if c.status == "fail"]  # a lag is a warning, never a failure


def test_github_code_from_asset_name(tmp_path):
    rel = {"tag_name": "v2", "assets": [{"name": "app_7.apk"}, {"name": "notes.txt"}]}
    rep = run(live_repo(LIVE), repo=kit_repo(tmp_path, {"com.example.app": "me/app"}),
              upstream=FakeUpstream({"me/app": rel}, sa=None))
    assert one(rep, "com.example.app").status == "warn"


@pytest.mark.parametrize("tag,status", [("v1.3.0", "warn"), ("v1.2.0", "ok"), ("1.0.9", "ok"), ("nightly", "skip")])
def test_github_falls_back_to_version_name(tmp_path, tag, status):
    rel = {"tag_name": tag, "assets": [{"name": "app-release.apk"}]}
    rep = run(live_repo(LIVE), repo=kit_repo(tmp_path, {"com.example.app": "me/app"}),
              upstream=FakeUpstream({"me/app": rel}, sa=None))
    assert one(rep, "com.example.app").status == status


def test_github_api_error_is_a_skip(tmp_path):
    up = FakeUpstream({"me/app": github.GitHubError("GitHub API 403: rate limited? set GITHUB_TOKEN")}, sa=None)
    rep = run(live_repo(LIVE), repo=kit_repo(tmp_path, {"com.example.app": "me/app"}), upstream=up)
    c = one(rep, "com.example.app")
    assert c.status == "skip" and "rate limited" in c.detail


def test_github_network_error_is_a_skip(tmp_path):
    up = FakeUpstream({"me/app": OSError("timed out")}, sa=None)
    rep = run(live_repo(LIVE), repo=kit_repo(tmp_path, {"com.example.app": "me/app"}), upstream=up)
    assert one(rep, "com.example.app").status == "skip"


def test_github_source_not_served_warns(tmp_path):
    up = FakeUpstream({"me/new": {"tag_name": "v1.0.0+1", "assets": []}}, sa=None)
    rep = run(live_repo(LIVE), repo=kit_repo(tmp_path, {"com.example.new": "me/new"}), upstream=up)
    c = one(rep, "com.example.new")
    assert c.status == "warn" and "not served" in c.detail


def test_stored_tag_and_asset_are_used(tmp_path):
    (tmp_path / "fdroidkit.json").write_text(json.dumps({"apps": {"com.example.app": {"source": {
        "repo": "me/app", "tag": "v1.2.0", "asset": "*-universal.apk"}}}}))
    rel = {"tag_name": "v1.2.0", "assets": [{"name": "app-9.apk"}, {"name": "app-universal.apk"}]}
    up = FakeUpstream({"me/app": rel}, sa=None)
    rep = run(live_repo(LIVE), repo=tmp_path, upstream=up)
    assert ("github", "me/app", "v1.2.0") in up.calls
    assert one(rep, "com.example.app").status == "ok"  # app-9.apk does not match the stored glob


def test_no_repo_skips_github_once():
    rep = run(live_repo(LIVE), upstream=FakeUpstream(sa=None))
    assert one(rep, "github").status == "skip"


# ---- Play -----------------------------------------------------------------------------

@pytest.mark.parametrize("code,status", [(6, "warn"), (5, "ok"), (3, "ok"), (None, "skip")])
def test_play_track(code, status):
    rep = run(live_repo(LIVE), upstream=FakeUpstream(play={"com.example.app": code}))
    c = one(rep, "com.example.app")
    assert c.status == status, c.detail
    if status == "warn":
        assert "live 5, play production 6" in c.detail and "--source play" in c.detail


def test_play_error_is_a_skip_not_a_failure():
    rep = run(live_repo(LIVE), upstream=FakeUpstream(play={"com.example.app": RuntimeError("HttpError 404 not found")}))
    c = one(rep, "com.example.app")
    assert c.status == "skip" and "404" in c.detail
    assert rep.ok


def test_no_sa_file_is_one_skip_row():
    up = FakeUpstream(play={"com.example.app": 9}, sa=None)
    rep = run(live_repo(LIVE), upstream=up)
    assert one(rep, "play").status == "skip"
    assert not [c for c in up.calls if c[0] == "play"]


def test_play_setup_error_is_one_skip_row():
    up = FakeUpstream(play={"com.example.app": 9, "com.example.b": 3})
    up.setup_error = "--source play needs the 'play' extra"
    rep = run(live_repo({**LIVE, "com.example.b": [named(1, "1.0", pkg="com.example.b")]}), upstream=up)
    assert [(c.subject, c.status) for c in rows(rep)] == [("github", "skip"), ("play", "skip")]
    assert "play' extra" in one(rep, "play").detail and not [c for c in up.calls if c[0] == "play"]


def test_real_play_setup_reports_a_missing_key_file(tmp_path):
    why = dr.Upstream(str(tmp_path / "nope.json")).play_setup()
    assert why  # missing extra or missing file: either way a reason, no exception


def test_github_source_apps_are_not_asked_on_play(tmp_path):
    up = FakeUpstream({"me/app": {"tag_name": "v1.2.0+5"}}, play={"com.example.app": 99})
    run(live_repo(LIVE), repo=kit_repo(tmp_path, {"com.example.app": "me/app"}), upstream=up)
    assert ("play", "com.example.app") not in up.calls


def test_json_carries_the_rows():
    rep = run(live_repo(LIVE), upstream=FakeUpstream(play={"com.example.app": 6}))
    out = json.loads(rep.to_json())
    assert {"name": "upstream", "subject": "com.example.app", "status": "warn"}.items() <= \
        [c for c in out["checks"] if c["name"] == "upstream" and c["subject"] == "com.example.app"][0].items()


# ---- play.track_code ---------------------------------------------------------------------

class _Exec:
    def __init__(self, value):
        self.value = value

    def execute(self):
        if isinstance(self.value, Exception):
            raise self.value
        return self.value


class FakePlayApi:
    def __init__(self, releases, delete_error=None):
        self.releases, self.deleted, self.delete_error = releases, [], delete_error

    def edits(self):
        return self

    def insert(self, packageName, body):
        return _Exec({"id": "e1"})

    def tracks(self):
        return self

    def get(self, packageName, editId, track):
        return _Exec({"track": track, "releases": self.releases})

    def delete(self, packageName, editId):
        self.deleted.append(editId)
        return _Exec(self.delete_error or {})


def test_track_code_takes_live_releases_and_deletes_the_edit():
    api = FakePlayApi([{"status": "completed", "versionCodes": ["40"]},
                       {"status": "inProgress", "versionCodes": ["42"]},
                       {"status": "draft", "versionCodes": ["50"]},
                       {"status": "halted", "versionCodes": ["45"]}])
    assert play.track_code(api, "com.example.app") == 42
    assert api.deleted == ["e1"]


def test_track_code_empty_track_and_failed_delete():
    assert play.track_code(FakePlayApi([], delete_error=RuntimeError("gone")), "x") is None


# ---- CLI -----------------------------------------------------------------------------

def test_cli_passes_sa_file_and_track(monkeypatch, capsys):
    seen = {}

    def fake(url, **kw):
        seen.update(kw)
        rep = dr.Report(url=url, site="https://s")
        rep.add("upstream", "play", "skip", "x")
        return rep

    monkeypatch.setattr(dr, "doctor", fake)
    monkeypatch.setenv("PLAY_SA_FILE", "/env/sa.json")
    assert cli.main(["doctor", "--url", "https://h/fdroid/repo", "--upstream", "--play-track", "internal"]) == 0
    assert seen["upstream"].play_sa_file == "/env/sa.json" and seen["upstream"].play_track == "internal"
    assert cli.main(["doctor", "--url", "https://h/fdroid/repo"]) == 0
    assert seen["upstream"] is None
