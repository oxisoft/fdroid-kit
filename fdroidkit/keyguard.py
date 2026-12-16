"""Secret guards: keep the index key and its passphrase out of git.

Two checks (docs/signing-model.md, "Guards"):

* `guard(repo)`, run by `publish` and `refresh` before anything else: refuses when the
  keystore named in config.yml, or any key/passphrase file in the repo, sits inside a git
  work tree. Tracked or not ignored is always refused (the next `git add .` or the last
  commit already publishes it). Inside the tree but ignored is refused too unless the caller
  passes `allow_in_tree` (unsafe: one wrong artifact upload or `git add -f` leaks it). A
  tracked config.yml holding a literal passphrase is refused as well.
* `scan(repo)`, the `secrets-scan` command: walks every blob reachable from any ref
  (`git rev-list --objects --all`) and reports keystores by file name and by content
  (PKCS12, JKS, JCEKS magic), `*.pass` files and config.yml versions with a literal
  passphrase. Run it before the first push: a key that ever reached a commit stays in
  history after `git rm`.

Plain git and the standard library, no new dependency. No git, or not a git tree: the
guard has nothing to protect and passes.
"""
from __future__ import annotations

import fnmatch
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

# File names that hold a key or a passphrase. Matched on the basename, case-insensitive.
SECRET_GLOBS = ("*.p12", "*.pfx", "*.jks", "*.keystore", "*.bks", "*.pass")
# Blobs larger than this are not read for magic bytes: index keystores are a few KB,
# and the history of a repo can hold hundreds of MB of APKs.
MAX_KEY_BYTES = 256 * 1024

_KEYSTORE_RE = re.compile(r"^keystore:\s*(.+?)\s*$", re.M)
_ENV_RE = re.compile(r"^\{\s*env:\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}$")
# keystorepass / keypass written as a value, not as {env: NAME}
_LITERAL_PASS_RE = re.compile(r"^\s*(keystorepass|keypass)\s*:\s*(?!\{\s*env:)['\"]?(\S+)", re.M)


class SecretsError(Exception):
    """A key or passphrase is (or would end up) in git."""


def is_secret_name(path: str) -> bool:
    name = Path(path).name.lower()
    return any(fnmatch.fnmatch(name, g) for g in SECRET_GLOBS)


def key_magic(data: bytes) -> str | None:
    """'JKS' / 'JCEKS' / 'PKCS12' when the bytes start like such a keystore, else None."""
    if data[:4] == b"\xfe\xed\xfe\xed":
        return "JKS"
    if data[:4] == b"\xce\xce\xce\xce":
        return "JCEKS"
    # PKCS#12 PFX: SEQUENCE { INTEGER 3, ContentInfo SEQUENCE ... } in DER (or BER, 0x80).
    if len(data) >= 8 and data[0] == 0x30:
        lb = data[1]
        hdr = 2 if lb < 0x80 else (2 if lb == 0x80 else 2 + (lb & 0x7F))
        if data[hdr:hdr + 4] == b"\x02\x01\x03\x30":
            return "PKCS12"
    return None


def literal_passes(config_text: str) -> list[str]:
    """Keys of config.yml that carry a passphrase as a literal value."""
    return [m.group(1) for m in _LITERAL_PASS_RE.finditer(config_text)]


# ---- git helpers -------------------------------------------------------------

def _git(args: list[str], cwd: Path, input: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, input=input, capture_output=True)


def work_tree(path: Path) -> Path | None:
    """Top of the git work tree holding `path` (a file or a dir), or None."""
    if not shutil.which("git"):
        return None
    d = path if path.is_dir() else path.parent
    while not d.exists() and d != d.parent:
        d = d.parent
    r = _git(["rev-parse", "--show-toplevel"], d)
    if r.returncode != 0:
        return None
    return Path(r.stdout.decode().strip()).resolve()


def _tracked(top: Path, rel: str) -> bool:
    return _git(["ls-files", "--error-unmatch", "--", rel], top).returncode == 0


def _ignored(top: Path, rel: str) -> bool:
    return _git(["check-ignore", "-q", "--no-index", "--", rel], top).returncode == 0


# ---- guard -------------------------------------------------------------------

def keystore_path(repo: Path) -> Path | None:
    """The keystore config.yml names ({env: NAME} resolved; relative = to the repo)."""
    cfg = repo / "config.yml"
    if not cfg.exists():
        return None
    m = _KEYSTORE_RE.search(cfg.read_text())
    if not m:
        return None
    val = m.group(1).strip().strip("'\"")
    env = _ENV_RE.match(val)
    if env:
        val = os.environ.get(env.group(1), "")
        if not val:
            return None
    p = Path(val).expanduser()
    return (p if p.is_absolute() else repo / p).absolute()


@dataclass
class Finding:
    path: str
    why: str
    always: bool  # refused even with allow_in_tree


def check_tree(repo: Path) -> list[Finding]:
    """Keys and passphrases that sit in the git work tree around `repo`."""
    repo = repo.resolve()
    top = work_tree(repo)
    out: list[Finding] = []
    candidates: list[Path] = []
    ks = keystore_path(repo)
    if ks is not None:
        candidates.append(ks)
    if top is not None:
        # every file under the repo dir: tracked, untracked and ignored ones
        r = _git(["ls-files", "-z", "--cached", "--others", "--", "."], repo)
        for rel in r.stdout.decode(errors="replace").split("\0"):
            if rel and is_secret_name(rel):
                candidates.append(repo / rel)
    seen: set[Path] = set()
    for c in candidates:
        rc = c.resolve() if c.exists() else c
        if rc in seen:
            continue
        seen.add(rc)
        t = work_tree(rc)
        if t is None:
            continue
        rel = os.path.relpath(rc, t)
        if rel.startswith(".."):
            continue
        label = str(rc)
        if _tracked(t, rel):
            out.append(Finding(label, f"tracked by git in {t} (git rm --cached '{rel}', then move it out "
                                      "and rotate it if it was ever pushed)", True))
        elif not _ignored(t, rel):
            out.append(Finding(label, f"inside the git work tree {t} and not ignored: the next `git add` "
                                      "commits it (move it out of the tree)", True))
        else:
            out.append(Finding(label, f"inside the git work tree {t} (ignored, but one `git add -f` or "
                                      "artifact upload leaks it: move it out of the tree)", False))
    if top is not None:
        cfg = repo / "config.yml"
        rel = os.path.relpath(cfg.resolve(), top)
        if cfg.exists() and _tracked(top, rel):
            lit = literal_passes(cfg.read_text())
            if lit:
                out.append(Finding(str(cfg), "tracked by git and holds a literal " + ", ".join(lit)
                                   + " (use {env: NAME}, see `fdroidkit init`)", True))
    return out


def guard(repo: Path, allow_in_tree: bool = False) -> None:
    """Raise SecretsError if a key or passphrase is (or could easily get) into git."""
    found = [f for f in check_tree(repo) if f.always or not allow_in_tree]
    if found:
        raise SecretsError("refusing: index key or passphrase in a git tree:\n"
                           + "\n".join(f"  {f.path}: {f.why}" for f in found)
                           + "\n(docs/signing-model.md, Guards)")


# ---- history scan ------------------------------------------------------------

@dataclass
class ScanHit:
    blob: str
    path: str
    why: str
    commits: list[str] = field(default_factory=list)


def scan(repo: Path) -> list[ScanHit]:
    """Every key-like blob reachable from any ref of the git repo holding `repo`."""
    top = work_tree(repo.resolve())
    if top is None:
        raise SecretsError(f"{repo} is not inside a git repository (or git is missing)")
    r = _git(["rev-list", "--objects", "--all"], top)
    if r.returncode != 0:
        raise SecretsError("git rev-list failed: " + r.stderr.decode(errors="replace").strip())
    paths: dict[str, str] = {}
    for line in r.stdout.decode(errors="replace").splitlines():
        sha, _, path = line.partition(" ")
        if path and sha not in paths:
            paths[sha] = path
    if not paths:
        return []
    shas = list(paths)
    r = _git(["cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)"], top,
             input=("\n".join(shas) + "\n").encode())
    blobs: list[tuple[str, int]] = []
    for line in r.stdout.decode().splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] == "blob":
            blobs.append((parts[0], int(parts[2])))
    hits: list[ScanHit] = []
    small = [s for s, size in blobs if size <= MAX_KEY_BYTES]
    contents = _read_blobs(top, small)
    for sha, size in blobs:
        path = paths[sha]
        why = []
        if is_secret_name(path):
            why.append("key/passphrase file name")
        data = contents.get(sha)
        if data is not None:
            magic = key_magic(data)
            if magic:
                why.append(f"{magic} keystore content")
            if Path(path).name == "config.yml":
                lit = literal_passes(data.decode(errors="replace"))
                if lit:
                    why.append("config.yml with a literal " + ", ".join(lit))
        if why:
            hits.append(ScanHit(sha, path, "; ".join(why)))
    for h in hits:
        lg = _git(["log", "--all", "--format=%h", f"--find-object={h.blob}"], top)
        h.commits = lg.stdout.decode().split()
    return hits


def _read_blobs(top: Path, shas: list[str]) -> dict[str, bytes]:
    if not shas:
        return {}
    r = _git(["cat-file", "--batch"], top, input=("\n".join(shas) + "\n").encode())
    out: dict[str, bytes] = {}
    buf, i = r.stdout, 0
    while i < len(buf):
        nl = buf.index(b"\n", i)
        head = buf[i:nl].split()
        i = nl + 1
        if len(head) != 3:
            continue
        size = int(head[2])
        out[head[0].decode()] = buf[i:i + size]
        i += size + 1  # content + trailing newline
    return out
