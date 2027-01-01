"""fdroidkit key-check: the index key restore drill, against real keytool/jarsigner."""
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from fdroidkit import cli, keycheck
from fdroidkit.keycheck import KeyCheckFailed, KeyCheckOptions, KeyCheckSetupError, check_key

pytestmark = pytest.mark.skipif(not (shutil.which("keytool") and shutil.which("jarsigner")),
                                reason="keytool/jarsigner (JDK) not installed")
SECRET = "Restore-Drill-Secret-7f3a9c"
OTHER = "Another-Secret-55d1e0"


def _genkey(path: Path, alias: str, env: str, cn: str) -> None:
    subprocess.run(["keytool", "-genkeypair", "-keystore", str(path), "-alias", alias, "-keyalg", "RSA",
                    "-keysize", "2048", "-storetype", "pkcs12", "-storepass:env", env, "-keypass:env", env,
                    "-dname", f"CN={cn}", "-validity", "100"], check=True, capture_output=True)


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    """A repo whose repo/entry.jar is signed by keys/index.p12 (alias idx), plus a stranger key."""
    monkeypatch.setenv("FK_PASS", SECRET)
    monkeypatch.setenv("FK_OTHER", OTHER)
    keys = tmp_path / "keys"
    keys.mkdir()
    _genkey(keys / "index.p12", "idx", "FK_PASS", "index")
    _genkey(keys / "stranger.p12", "idx", "FK_OTHER", "stranger")
    r = tmp_path / "fdroid"
    (r / "repo").mkdir(parents=True)
    jar = r / "repo" / "entry.jar"
    with zipfile.ZipFile(jar, "w") as z:
        z.writestr("entry.json", '{"timestamp": 1}')
    subprocess.run(["jarsigner", "-keystore", str(keys / "index.p12"), "-storetype", "pkcs12",
                    "-storepass:env", "FK_PASS", str(jar), "idx"], check=True, capture_output=True)
    (r / "config.yml").write_text(
        f"repo_url: https://f.example.com/fdroid/repo\nkeystore: {keys / 'index.p12'}\nrepo_keyalias: idx\n"
        "keystorepass: {env: FK_PASS}\nkeypass: {env: FK_PASS}\n")
    return r


def _run(capsys, *argv):
    rc = cli.main(list(argv))
    out = capsys.readouterr()
    return rc, out.out + out.err


def test_matching_key_passes_against_local_jar(repo, capsys):
    rc, out = _run(capsys, "key-check", "--repo", str(repo))
    assert rc == 0, out
    assert "key-check OK" in out and "alias 'idx'" in out
    assert SECRET not in out


def test_matching_key_passes_against_live_url(repo, capsys, monkeypatch):
    seen = []

    def fake_live(url, dest):
        seen.append(url)
        shutil.copy(repo / "repo" / "entry.jar", dest)
        return dest

    monkeypatch.setattr(keycheck, "_live_jar", fake_live)
    rc, out = _run(capsys, "--repo", str(repo), "key-check")  # URL from repo_url in config.yml
    assert rc == 0, out
    assert seen == ["https://f.example.com/fdroid/repo"]
    assert "matches https://f.example.com/fdroid/repo/entry.jar" in out


def test_different_key_fails(repo, tmp_path, capsys):
    rc, out = _run(capsys, "key-check", "--repo", str(repo), "--keystore", str(tmp_path / "keys" / "stranger.p12"),
                   "--pass-env", "FK_OTHER")
    assert rc == 1
    assert "different key" in out and "cannot sign the repo your users trust" in out
    assert OTHER not in out and SECRET not in out


def test_wrong_passphrase_fails(repo, capsys, monkeypatch):
    monkeypatch.setenv("FK_WRONG", "not-the-passphrase-123")
    rc, out = _run(capsys, "key-check", "--repo", str(repo), "--pass-env", "FK_WRONG")
    assert rc == 1
    assert "wrong passphrase" in out
    assert "not-the-passphrase-123" not in out and SECRET not in out


def test_wrong_alias_fails(repo, capsys):
    rc, out = _run(capsys, "key-check", "--repo", str(repo), "--alias", "nope")
    assert rc == 1
    assert "wrong alias: 'nope'" in out and "idx" in out
    assert SECRET not in out


def test_missing_file_fails(repo, tmp_path, capsys):
    rc, out = _run(capsys, "key-check", "--repo", str(repo), "--keystore", str(tmp_path / "gone.p12"))
    assert rc == 1
    assert "does not exist" in out


def test_not_a_keystore_fails(repo, tmp_path, capsys):
    junk = tmp_path / "junk.p12"
    junk.write_bytes(b"this is not a keystore at all")
    rc, out = _run(capsys, "key-check", "--repo", str(repo), "--keystore", str(junk))
    assert rc == 1
    assert "not a keystore" in out
    assert SECRET not in out


def test_certificate_only_alias_fails(repo, tmp_path, capsys):
    ks = tmp_path / "keys" / "index.p12"
    pem = tmp_path / "idx.pem"
    subprocess.run(["keytool", "-exportcert", "-rfc", "-keystore", str(ks), "-alias", "idx", "-storetype",
                    "pkcs12", "-storepass:env", "FK_PASS", "-file", str(pem)], check=True, capture_output=True)
    pub = tmp_path / "public-only.p12"
    subprocess.run(["keytool", "-importcert", "-noprompt", "-keystore", str(pub), "-alias", "idx", "-storetype",
                    "pkcs12", "-storepass:env", "FK_PASS", "-file", str(pem)], check=True, capture_output=True)
    rc, out = _run(capsys, "key-check", "--repo", str(repo), "--keystore", str(pub))
    assert rc == 1
    assert "no private key" in out


def test_unset_passphrase_env_fails_with_its_name(repo, capsys, monkeypatch):
    monkeypatch.delenv("FK_PASS")
    rc, out = _run(capsys, "key-check", "--repo", str(repo))
    assert rc == 1
    assert "$FK_PASS" in out and "not set" in out


def test_literal_passphrase_in_config_is_used_and_never_printed(repo, tmp_path, capsys):
    cfg = repo / "config.yml"
    cfg.write_text(cfg.read_text().replace("{env: FK_PASS}", SECRET))
    rc, out = _run(capsys, "key-check", "--repo", str(repo))
    assert rc == 0, out
    assert SECRET not in out


def test_passphrase_is_never_on_the_command_line(repo, monkeypatch):
    calls = []
    real = subprocess.run

    def spy(cmd, env):
        calls.append(cmd)
        return real(cmd, capture_output=True, env=env)

    check_key(KeyCheckOptions(repo=repo), runner=spy)
    assert calls and all(SECRET not in " ".join(c) for c in calls)
    assert any("-certreq" in c for c in calls)  # the private key really signed something


def test_nothing_to_compare_is_a_setup_error(tmp_path, monkeypatch):
    monkeypatch.setenv("FK_PASS", SECRET)
    _genkey(tmp_path / "k.p12", "a", "FK_PASS", "a")
    with pytest.raises(KeyCheckSetupError, match="nothing to compare"):
        check_key(KeyCheckOptions(keystore=tmp_path / "k.p12", alias="a", pass_env="FK_PASS"))


def test_secret_is_scrubbed_from_keytool_errors():
    assert keycheck._scrub(f"error near {SECRET} here", [SECRET]) == "error near *** here"
    with pytest.raises(KeyCheckFailed):
        raise KeyCheckFailed("x")


def test_ok_prints_certificate_facts(repo, capsys):
    rc, out = _run(capsys, "key-check", "--repo", str(repo))
    assert rc == 0, out
    # the fixture key: RSA 2048, 100 days, SHA256withRSA (keytool's default for RSA)
    assert "certificate key        ok    2048-bit RSA" in out
    assert "certificate validity   WARN" in out and "plan a new repo" in out
    assert "certificate signature  ok" in out
