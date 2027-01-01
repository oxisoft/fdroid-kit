"""`fdroidkit key-check`: prove that an index key file can sign the repo users already trust.

The index key is the one thing a repo owner cannot get back: lose it and every user has to
remove the repo and add it again under a new fingerprint. A backup is only worth something
if it opens and is the right key, so this is the restore drill:

  1. the keystore file exists and is readable
  2. the passphrase opens it (taken from the environment or config.yml, never from argv)
  3. the alias exists and holds a private key that the key passphrase unlocks
     (keytool -certreq signs a request with it: the same operation `fdroid update` needs)
  4. the SHA-256 of its certificate equals the signer of the live entry.jar (or the local
     repo/entry.jar): the fingerprint every client pinned

Each failure has its own message and the passphrase never appears in any output: keytool
gets it through `-storepass:env`, and its error text is scrubbed anyway.
Exit codes: 0 the key matches, 1 a check failed, 3 setup error (no keytool, no URL).
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .site import keys
from .site.verify import _live_jar

DEFAULT_PASS_ENV = "FDROID_KEYSTORE_PASS"
# Private variable names for the child keytool: the caller's value is copied here so a
# passphrase that came from config.yml never has to be put on a command line.
_STORE_VAR = "FDROIDKIT_KEYCHECK_STOREPASS"
_KEY_VAR = "FDROIDKIT_KEYCHECK_KEYPASS"


class KeyCheckFailed(RuntimeError):
    """The key file is not a working copy of the repo's index key (exit 1)."""


class KeyCheckSetupError(RuntimeError):
    """The check could not run (exit 3)."""


@dataclass
class KeyCheckOptions:
    keystore: Path | None = None
    alias: str | None = None
    pass_env: str | None = None
    key_pass_env: str | None = None
    url: str | None = None
    repo: Path | None = None
    config: Path | None = None
    keytool: str | None = None


@dataclass
class KeyCheckResult:
    keystore: Path
    alias: str
    key_fingerprint: str
    repo_fingerprint: str
    source: str
    cert: keys.CertFacts | None = None  # validity end, key size, signature algorithm (None: unreadable)


def _config_values(cfg: Path) -> dict:
    """keystore, repo_keyalias, repo_url and the two passphrase entries of a config.yml.

    A passphrase entry is either `{env: NAME}` (kept as ("env", NAME)) or a literal string
    (kept as ("value", text)). No YAML dependency, same as publish.read_config."""
    out: dict = {}
    if not cfg.exists():
        return out
    text = cfg.read_text()
    for k in ("keystore", "repo_keyalias", "repo_url"):
        m = re.search(rf"^{k}:\s*(['\"]?)(.+?)\1\s*(?:#.*)?$", text, re.M)
        if m:
            out[k] = m.group(2).strip()
    for k in ("keystorepass", "keypass"):
        m = re.search(rf"^{k}:\s*\{{\s*env:\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}}", text, re.M)
        if m:
            out[k] = ("env", m.group(1))
            continue
        m = re.search(rf"^{k}:\s*(['\"]?)(.+?)\1\s*$", text, re.M)
        if m:
            out[k] = ("value", m.group(2))
    return out


def _secret(explicit_env: str | None, cfg_entry, fallback_env: str | None, what: str) -> str:
    if explicit_env:
        v = os.environ.get(explicit_env, "")
        if not v:
            raise KeyCheckFailed(f"{what}: ${explicit_env} is not set (export the passphrase first)")
        return v
    if cfg_entry:
        kind, val = cfg_entry
        if kind == "value":
            return val
        v = os.environ.get(val, "")
        if not v:
            raise KeyCheckFailed(f"{what}: config.yml reads it from ${val}, which is not set")
        return v
    if fallback_env:
        v = os.environ.get(fallback_env, "")
        if v:
            return v
    raise KeyCheckFailed(f"{what}: no passphrase (set ${fallback_env or DEFAULT_PASS_ENV} or --pass-env NAME)")


def _find_keytool(explicit: str | None) -> str:
    for c in filter(None, [explicit, shutil.which("keytool"),
                           os.environ.get("JAVA_HOME") and str(Path(os.environ["JAVA_HOME"]) / "bin" / "keytool")]):
        if Path(c).exists() or shutil.which(c):
            return c
    raise KeyCheckSetupError("keytool not found: install a JDK (fdroidserver needs one anyway)")


def _scrub(text: str, secrets: list[str]) -> str:
    for s in secrets:
        if s:
            text = text.replace(s, "***")
    return text.strip()[-400:]


def check_key(o: KeyCheckOptions, runner: Callable | None = None, jar_runner: Callable | None = None) -> KeyCheckResult:
    """Run the drill; raise KeyCheckFailed / KeyCheckSetupError, or return the matching result.

    `runner(cmd, env) -> CompletedProcess(bytes)` replaces subprocess for keytool (tests);
    `jar_runner` is passed to keys.jar_fingerprint."""
    cfg_path = o.config or (o.repo / "config.yml" if o.repo else None)
    cfg = _config_values(cfg_path) if cfg_path else {}

    ks = o.keystore or (Path(cfg["keystore"]) if cfg.get("keystore") else None)
    if ks is None:
        raise KeyCheckSetupError("no keystore: give --keystore, or --config / --repo with keystore: in config.yml")
    ks = Path(ks).expanduser()
    if not ks.exists():
        raise KeyCheckFailed(f"keystore {ks} does not exist")
    if not ks.is_file() or not os.access(ks, os.R_OK):
        raise KeyCheckFailed(f"keystore {ks} is not a readable file")
    alias = o.alias or cfg.get("repo_keyalias")
    if not alias:
        raise KeyCheckSetupError("no alias: give --alias, or a config.yml with repo_keyalias")

    store_pw = _secret(o.pass_env, cfg.get("keystorepass"), DEFAULT_PASS_ENV, "keystore passphrase")
    key_pw = (_secret(o.key_pass_env, None, None, "key passphrase") if o.key_pass_env
              else _secret(None, cfg.get("keypass"), None, "key passphrase") if cfg.get("keypass")
              else store_pw)
    secrets = [store_pw, key_pw]

    url = o.url or (None if o.repo else cfg.get("repo_url"))
    if not url and not o.repo:
        raise KeyCheckSetupError("nothing to compare with: give --url <repo url> or --repo <dir>")

    kt = _find_keytool(o.keytool) if runner is None else (o.keytool or "keytool")
    env = {**os.environ, _STORE_VAR: store_pw, _KEY_VAR: key_pw, "LC_ALL": "C.UTF-8"}

    def run(cmd: list) -> subprocess.CompletedProcess:
        if runner is not None:
            return runner(cmd, env)
        return subprocess.run(cmd, capture_output=True, env=env)

    base = [kt, "-J-Duser.language=en", "-keystore", str(ks), "-storepass:env", _STORE_VAR]
    # 1. does the passphrase open the store, and which aliases are inside?
    r = run(base + ["-list"])
    err = (r.stderr or b"").decode(errors="replace") + (r.stdout or b"").decode(errors="replace")
    if r.returncode != 0:
        low = err.lower()
        if "password was incorrect" in low or "keystore password" in low or "mac" in low and "verify" in low:
            raise KeyCheckFailed(f"wrong passphrase: it does not open {ks}")
        if "not a keystore" in low or "invalid keystore format" in low or "unrecognized keystore" in low \
                or "toolkit" in low or "derinput" in low:
            raise KeyCheckFailed(f"{ks} is not a keystore keytool can read: {_scrub(err, secrets)}")
        raise KeyCheckFailed(f"keytool cannot open {ks}: {_scrub(err, secrets)}")
    # "<alias>, <date with commas>, PrivateKeyEntry," (keytool -list, English labels)
    aliases = [m.strip() for m in re.findall(r"^(.*?), .*, \w+Entry,?\s*$", err, re.M)]
    if aliases and alias.lower() not in (a.lower() for a in aliases):
        raise KeyCheckFailed(f"wrong alias: {alias!r} is not in {ks} (it holds: {', '.join(aliases)})")

    # 2. the certificate of the alias
    r = run(base + ["-exportcert", "-alias", alias])
    if r.returncode != 0 or len(r.stdout or b"") < 20:
        e = _scrub((r.stderr or b"").decode(errors="replace") + (r.stdout or b"").decode(errors="replace"), secrets)
        if "does not exist" in e.lower():
            raise KeyCheckFailed(f"wrong alias: {alias!r} is not in {ks}")
        raise KeyCheckFailed(f"cannot read the certificate of {alias!r}: {e}")
    key_fp = hashlib.sha256(r.stdout).hexdigest().upper()
    # the certificate's own facts (same parser as doctor's index-cert rows); never fatal
    r = run(base + ["-list", "-v", "-alias", alias])
    cert = keys.parse_cert_facts((r.stdout or b"").decode(errors="replace")) if r.returncode == 0 else None

    # 3. the private key behind it unlocks and signs (a CSR is signed with it; output discarded)
    r = run(base + ["-certreq", "-alias", alias, "-keypass:env", _KEY_VAR])
    if r.returncode != 0:
        e = _scrub((r.stderr or b"").decode(errors="replace") + (r.stdout or b"").decode(errors="replace"), secrets)
        low = e.lower()
        if "password" in low or "recover key" in low:
            raise KeyCheckFailed(f"wrong key passphrase: the private key of {alias!r} does not unlock")
        if "private key" in low or "no key" in low or "trustedcert" in low:
            raise KeyCheckFailed(f"{alias!r} holds only a certificate, no private key: it cannot sign the index")
        raise KeyCheckFailed(f"the private key of {alias!r} cannot sign: {e}")

    # 4. compare with what users pinned
    if url:
        with tempfile.TemporaryDirectory() as td:
            repo_fp = keys.jar_fingerprint(_live_jar(url, Path(td) / "entry.jar"), runner=jar_runner)
        source = url.rstrip("/") + "/entry.jar"
    else:
        repo_fp = keys.jar_fingerprint(Path(o.repo) / "repo" / "entry.jar", runner=jar_runner)
        source = str(Path(o.repo) / "repo" / "entry.jar")
    if repo_fp.upper() != key_fp:
        raise KeyCheckFailed(
            f"different key: {ks} alias {alias!r} has fingerprint {key_fp}, but {source} is signed by "
            f"{repo_fp.upper()}. This file cannot sign the repo your users trust.")
    return KeyCheckResult(ks, alias, key_fp, repo_fp.upper(), source, cert)
