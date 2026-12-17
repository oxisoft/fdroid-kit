"""examples/gitlab-pages.gitlab-ci.yml: the `pages` job script, run under bash on the fixture repo.

No GitLab and no Android SDK: the stand-in aapt2/apksigner/fdroid in tests/fixtures/bin
play the tools, `fdroidkit` comes from this checkout. It checks what the job promises:
the key lands outside the git tree and is wiped, metadata is bumped and committed, and
public/ holds the landing page at the root and the repo under fdroid/.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "gitlab-pages.gitlab-ci.yml"
BIN = ROOT / "tests" / "fixtures" / "bin"
PKG = "com.example.app"


def load():
    return yaml.safe_load(EXAMPLE.read_text())


def test_pipeline_shape():
    ci = load()
    assert set(ci["stages"]) == {"deploy", "verify"}
    pages = ci["pages"]
    # GitLab serves the artifact of the job named `pages` from public/ (every version).
    assert pages["stage"] == "deploy" and "public" in pages["artifacts"]["paths"]
    assert ci["verify-live"]["needs"] == ["pages"]
    assert any("schedule" in r["if"] for r in ci["doctor"]["rules"])
    assert ci["variables"]["FDROID_SOURCE"]["options"] == ["file", "none", "doctor"]
    # Secrets come from CI/CD variables only, never from the file.
    text = EXAMPLE.read_text()
    for name in ("FDROID_KEYSTORE_B64", "FDROID_KEYSTORE_PASS", "FDROID_PUSH_TOKEN"):
        assert name not in ci["variables"], name
        assert not re.search(rf"^\s*{name}:", text, re.M), name
    # The pinned kit version matches this checkout (bumped with every release).
    from fdroidkit import __version__
    assert f"fdroid-kit@v{__version__}" in ci["variables"]["FDROIDKIT_INSTALL"]
    assert "--budget" in ci["doctor"]["script"][0] and ci["variables"]["FDROIDKIT_DOCTOR_BUDGET"] == "gitlab-pages"


def _with_published_apk(proj: Path) -> None:
    """The APK of the published 1.2.0 (12), as `fdroidkit restore` would bring it back."""
    sys.path.insert(0, str(ROOT / "tests" / "fixtures"))
    import make_fixtures as fx
    fx.make_apk(proj / "fdroid" / "repo" / f"{PKG}_12.apk", "one_key", PKG, 12, "1.2.0")


def _project(tmp_path: Path) -> Path:
    """A GitLab project checkout: the fixture F-Droid tree under fdroid/, in git."""
    proj = tmp_path / "proj"
    proj.mkdir()
    subprocess.run([sys.executable, str(ROOT / "tests/fixtures/action_fixture.py"), str(tmp_path / "fx")],
                   check=True, capture_output=True)
    shutil.copytree(tmp_path / "fx" / "fdroid", proj / "fdroid")
    (proj / "fdroid" / "config.yml").write_text(
        "repo_url: https://demo-abc123.gitlab.io/fdroid/repo\n"
        "repo_name: Demo\n"
        "keystore: {env: FDROID_KEYSTORE}\n"
        "keystorepass: {env: FDROID_KEYSTORE_PASS}\n"
        "keypass: {env: FDROID_KEYSTORE_PASS}\n")
    (proj / ".gitignore").write_text("public/\nfdroid/repo/*.apk\nfdroid/site/\nfdroid/fdroid-calls.log\n")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(proj)]
    subprocess.run(["git", "init", "-q", "-b", "main", str(proj)], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "init"], check=True)
    return proj


def _run_pages(proj: Path, tmp_path: Path, **env_over) -> subprocess.CompletedProcess:
    ci = load()
    script = "\n".join(ci["pages"]["script"])
    env = {k: (v["value"] if isinstance(v, dict) else v) for k, v in ci["variables"].items()}
    venv_bin = Path(sys.executable).parent
    env.update({
        "PATH": f"{BIN}:{venv_bin}:{os.environ['PATH']}",
        "HOME": str(tmp_path / "home"),
        "TMPDIR": str(tmp_path),
        "FDROIDKIT_VENV": str(venv_bin.parent),
        "FDROIDKIT_FDROID": str(BIN / "fdroid"),
        "FDROIDKIT_BUILD_TOOLS": str(BIN),
        "FDROIDKIT_RESTORE": "false",
        "FDROID_KEYSTORE_B64": "Zml4dHVyZS1rZXk=",
        "FDROID_KEYSTORE_PASS": "fixture-pass",
        "CI_PAGES_URL": "https://demo-abc123.gitlab.io",
        "CI_PROJECT_DIR": str(proj),
        "CI_COMMIT_BRANCH": "main",
    })
    env.update(env_over)
    return subprocess.run(["bash", "-c", script], cwd=proj, env=env, capture_output=True, text=True)


def _publish_env(tmp_path: Path) -> dict:
    srv = tmp_path / "fx" / "in.apk"
    return {"FDROID_SOURCE": "file", "FDROID_PACKAGE": PKG, "FDROID_VERSION_CODE": "13",
            "FDROID_VERSION_NAME": "1.3.0", "FDROID_APK_URL": srv.as_uri()}


def test_pages_job_publishes(tmp_path):
    proj = _project(tmp_path)
    r = _run_pages(proj, tmp_path, **_publish_env(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "CurrentVersionCode: 13" in (proj / f"fdroid/metadata/{PKG}.yml").read_text()
    assert (proj / f"public/fdroid/repo/{PKG}_13.apk").is_file()
    assert (proj / "public/index.html").is_file() and (proj / "public/fdroid/repo/index-v2.json").is_file()
    # No `fdroid deploy`: Pages ships the artifact.
    assert (proj / "fdroid/fdroid-calls.log").read_text().split() == ["update"]
    # Metadata committed back (no push token: a warning, no push).
    log = subprocess.run(["git", "-C", str(proj), "log", "-1", "--format=%s"], capture_output=True, text=True).stdout
    assert log.startswith(f"F-Droid: {PKG} 1.3.0 (13)")
    assert "FDROID_PUSH_TOKEN is not set" in r.stdout
    # The key never touched the project and is gone afterwards.
    assert not list(proj.rglob("*.p12"))
    assert not [p for p in tmp_path.glob("tmp.*") if p.is_dir()]
    assert "WARNING: repo_url" not in r.stdout


def test_pages_job_refresh(tmp_path):
    proj = _project(tmp_path)
    _with_published_apk(proj)
    r = _run_pages(proj, tmp_path, FDROID_SOURCE="none")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (proj / "public/fdroid/repo/index-v2.json").is_file()
    assert (proj / f"public/fdroid/repo/{PKG}_12.apk").is_file()
    head = subprocess.run(["git", "-C", str(proj), "log", "-1", "--format=%s"], capture_output=True, text=True).stdout
    assert head.strip() == "init"


def test_pages_job_warns_on_foreign_repo_url(tmp_path):
    proj = _project(tmp_path)
    _with_published_apk(proj)
    r = _run_pages(proj, tmp_path, FDROID_SOURCE="none", CI_PAGES_URL="https://demo-zzz999.gitlab.io")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "WARNING: repo_url" in r.stdout and "demo-zzz999.gitlab.io/fdroid/repo" in r.stdout


def test_pages_job_needs_the_key(tmp_path):
    proj = _project(tmp_path)
    r = _run_pages(proj, tmp_path, FDROID_SOURCE="none", FDROID_KEYSTORE_B64="")
    assert r.returncode != 0 and "FDROID_KEYSTORE_B64 is not set" in r.stdout
    assert not (proj / "public").exists()
