"""Secret guards: publish/refresh refuse keys in a git tree; secrets-scan finds them in history."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from fdroidkit import cli, keyguard
from fdroidkit import publish as pub
from fdroidkit import refresh as rf
from fdroidkit.keyguard import SecretsError

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import make_fixtures as fx  # noqa: E402
from test_publish import BIN, PKG, make_repo, opts  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="needs git")

# A PKCS#12 header (SEQUENCE, INTEGER 3, SEQUENCE) and a JKS magic, padded: enough for
# the content check, no real key material in the test suite.
P12 = b"\x30\x82\x0a\x1c\x02\x01\x03\x30\x82\x09\xd6" + b"\x00" * 64
JKS = b"\xfe\xed\xfe\xed\x00\x00\x00\x02" + b"\x00" * 64


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                   cwd=cwd, check=True, capture_output=True)


def git_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q", "-b", "main")
    return path


def config(repo: Path, keystore: str, literal: bool = False) -> None:
    pw = "keystorepass: hunter2hunter2\n" if literal else "keystorepass: {env: FDROID_KEYSTORE_PASS}\n"
    (repo / "config.yml").write_text(f"repo_url: https://example.com/fdroid/repo\nkeystore: {keystore}\n{pw}")


# ---- magic and names ---------------------------------------------------------

def test_key_magic_and_names():
    assert keyguard.key_magic(P12) == "PKCS12"
    assert keyguard.key_magic(JKS) == "JKS"
    assert keyguard.key_magic(b"\xce\xce\xce\xce1234") == "JCEKS"
    assert keyguard.key_magic(b"PK\x03\x04 an apk") is None
    assert keyguard.key_magic(b"\x30\x82\x01\x00\x02\x01\x01\x30") is None  # DER, not PFX v3
    assert keyguard.is_secret_name("a/b/Index.P12") and keyguard.is_secret_name("repo-keystore.pass")
    assert not keyguard.is_secret_name("docs/keystore.md")
    assert keyguard.literal_passes("keystorepass: abc\nkeypass: {env: X}\n") == ["keystorepass"]


@pytest.mark.skipif(not shutil.which("keytool"), reason="needs keytool")
def test_real_pkcs12_is_recognised(tmp_path):
    ks = tmp_path / "k.p12"
    subprocess.run(["keytool", "-genkeypair", "-keystore", str(ks), "-alias", "a", "-keyalg", "RSA",
                    "-keysize", "2048", "-validity", "1", "-dname", "CN=t", "-storetype", "pkcs12",
                    "-storepass", "secret123", "-keypass", "secret123"], check=True, capture_output=True)
    assert keyguard.key_magic(ks.read_bytes()) == "PKCS12"


# ---- guard -------------------------------------------------------------------

def test_clean_repo_passes(tmp_path, monkeypatch):
    repo = git_repo(tmp_path / "site")
    outside = tmp_path / "keys" / "index.p12"
    outside.parent.mkdir()
    outside.write_bytes(P12)
    config(repo, str(outside))
    git(repo, "add", "config.yml")
    git(repo, "commit", "-qm", "init")
    keyguard.guard(repo)
    assert keyguard.check_tree(repo) == []


def test_not_a_git_tree_passes(tmp_path):
    repo = tmp_path / "plain"
    repo.mkdir()
    (repo / "keystore.p12").write_bytes(P12)
    config(repo, str(repo / "keystore.p12"), literal=True)
    if keyguard.work_tree(repo) is None:  # tmp is not inside some git checkout
        keyguard.guard(repo)


def test_tracked_keystore_is_refused_always(tmp_path):
    repo = git_repo(tmp_path / "site")
    (repo / "index.p12").write_bytes(P12)
    config(repo, "index.p12")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "oops")
    (repo / ".gitignore").write_text("*.p12\n")  # ignoring it later does not untrack it
    with pytest.raises(SecretsError, match="tracked by git"):
        keyguard.guard(repo, allow_in_tree=True)


def test_unignored_key_in_tree_is_refused_always(tmp_path):
    repo = git_repo(tmp_path / "site")
    ks = tmp_path / "keys" / "index.p12"
    ks.parent.mkdir()
    ks.write_bytes(P12)
    config(repo, str(ks))
    (repo / "repo-keystore.pass").write_text("hunter2\n")
    with pytest.raises(SecretsError, match="not ignored"):
        keyguard.guard(repo, allow_in_tree=True)


def test_ignored_key_in_tree_needs_the_unsafe_flag(tmp_path):
    repo = git_repo(tmp_path / "site")
    (repo / ".gitignore").write_text("*.p12\n")
    (repo / "keystore.p12").write_bytes(P12)
    config(repo, "keystore.p12")
    with pytest.raises(SecretsError, match="ignored, but"):
        keyguard.guard(repo)
    keyguard.guard(repo, allow_in_tree=True)


def test_keystore_from_env_is_resolved(tmp_path, monkeypatch):
    repo = git_repo(tmp_path / "site")
    (repo / ".gitignore").write_text("secret-dir/\n")
    (repo / "secret-dir").mkdir()
    ks = repo / "secret-dir" / "idx"  # no key-like name: only the config points at it
    ks.write_bytes(P12)
    config(repo, "{env: FDROID_KEYSTORE}")
    monkeypatch.delenv("FDROID_KEYSTORE", raising=False)
    keyguard.guard(repo)  # unset env: nothing to check
    monkeypatch.setenv("FDROID_KEYSTORE", str(ks))
    with pytest.raises(SecretsError, match="idx"):
        keyguard.guard(repo)


def test_tracked_config_with_literal_passphrase_is_refused(tmp_path):
    repo = git_repo(tmp_path / "site")
    config(repo, "/nonexistent/index.p12", literal=True)
    git(repo, "add", "config.yml")
    git(repo, "commit", "-qm", "cfg")
    with pytest.raises(SecretsError, match="literal keystorepass"):
        keyguard.guard(repo, allow_in_tree=True)


def test_repo_in_a_subdir_of_a_bigger_checkout(tmp_path):
    top = git_repo(tmp_path / "app")
    repo = top / "fdroid"
    repo.mkdir()
    (top / "upload.jks").write_bytes(JKS)  # outside the F-Droid dir: not this command's business
    config(repo, str(top / "fdroid" / "keystore.p12"))
    (repo / "keystore.p12").write_bytes(P12)
    with pytest.raises(SecretsError) as e:
        keyguard.guard(repo)
    assert "keystore.p12" in str(e.value) and "upload.jks" not in str(e.value)


# ---- publish / refresh refuse before doing anything --------------------------

def test_publish_and_refresh_refuse_a_key_in_the_tree(tmp_path, capsys):
    repo = make_repo(tmp_path, fx.metadata(fx.PLAY))
    git_repo(repo)
    (repo / "index.p12").write_bytes(P12)
    apk = fx.make_apk(tmp_path / "in.apk", "one_key", PKG, 13, "1.3.0")
    with pytest.raises(SecretsError):
        pub.publish(opts(repo, apk, dry_run=True))
    with pytest.raises(SecretsError):
        rf.refresh(rf.RefreshOptions(repo=repo, fdroid=str(BIN / "fdroid"), dry_run=True))
    assert not (repo / "repo" / f"{PKG}_13.apk").exists()
    rc = cli.main(["--repo", str(repo), "refresh", "--dry-run", "--allow-key-in-tree"])
    assert rc == 1 and "not ignored" in capsys.readouterr().err


# ---- history scan ------------------------------------------------------------

def test_scan_clean_repo(tmp_path, capsys):
    repo = git_repo(tmp_path / "site")
    (repo / "README.md").write_text("hi\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "c")
    assert keyguard.scan(repo) == []
    assert cli.main(["--repo", str(repo), "secrets-scan"]) == 0


def test_scan_finds_removed_keys_by_name_and_content(tmp_path, capsys):
    repo = git_repo(tmp_path / "site")
    (repo / "index.p12").write_bytes(P12)
    (repo / "blob.bin").write_bytes(JKS)  # renamed keystore: found by content
    (repo / "repo-keystore.pass").write_text("hunter2\n")
    config(repo, "index.p12", literal=True)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "oops")
    git(repo, "rm", "-q", "--cached", "index.p12", "blob.bin", "repo-keystore.pass", "config.yml")
    git(repo, "commit", "-qm", "remove")
    hits = {h.path: h for h in keyguard.scan(repo)}
    assert set(hits) == {"index.p12", "blob.bin", "repo-keystore.pass", "config.yml"}
    assert "PKCS12" in hits["index.p12"].why and "file name" in hits["index.p12"].why
    assert hits["blob.bin"].why == "JKS keystore content"
    assert "literal keystorepass" in hits["config.yml"].why
    assert all(len(h.commits) == 2 for h in hits.values())  # the commits that added and removed them
    assert cli.main(["--repo", str(repo), "secrets-scan"]) == 1
    assert "rotate it" in capsys.readouterr().out


def test_scan_reads_other_branches(tmp_path):
    repo = git_repo(tmp_path / "site")
    (repo / "a.txt").write_text("a\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "a")
    git(repo, "checkout", "-q", "-b", "side")
    (repo / "k.jks").write_bytes(JKS)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "k")
    git(repo, "checkout", "-q", "main")
    assert [h.path for h in keyguard.scan(repo)] == ["k.jks"]


def test_scan_outside_git_is_a_setup_error(tmp_path, capsys):
    d = tmp_path / "plain"
    d.mkdir()
    if keyguard.work_tree(d) is None:
        assert cli.main(["--repo", str(d), "secrets-scan"]) == 3
