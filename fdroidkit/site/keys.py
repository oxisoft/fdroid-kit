"""The repo signing fingerprint, read from what was actually published.

F-Droid clients pin the SHA-256 of the certificate that signs entry.jar (index-v1.jar on
old repos). Reading it from the signed jar, not from the keystore or a config value, means the
landing page can only show the key users will really see, and no keystore password is needed.
"""
from __future__ import annotations

import datetime
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


class KeyReadError(RuntimeError):
    pass


def _keytool(cmd: list) -> str:
    if not shutil.which(cmd[0]):
        raise KeyReadError("keytool not found: install a JDK (fdroidserver needs one anyway)")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise KeyReadError(f"keytool exited {r.returncode}: {(r.stderr or r.stdout).strip()[-500:]}")
    return r.stdout


def parse_sha256(text: str) -> str:
    """Every distinct SHA256 line in keytool output, as one 64-char upper hex string."""
    found = {m.replace(":", "").upper() for m in re.findall(r"SHA-?256:\s*([0-9A-Fa-f:]{95})", text)}
    if not found:
        raise KeyReadError("no SHA-256 certificate fingerprint in keytool output")
    if len(found) > 1:
        raise KeyReadError(f"the jar has {len(found)} signers, an F-Droid index has exactly one")
    return found.pop()


def jar_fingerprint(jar: Path, runner: Callable | None = None) -> str:
    """SHA-256 of the certificate that signed `jar`, e.g. repo/entry.jar."""
    jar = Path(jar)
    if not jar.exists():
        alt = jar.with_name("index-v1.jar")
        if not alt.exists():
            raise KeyReadError(f"no {jar}: run `fdroid update` with a repo key first")
        jar = alt
    # English labels whatever the host locale is.
    cmd = ["keytool", "-J-Duser.language=en", "-printcert", "-jarfile", str(jar)]
    return parse_sha256((runner or _keytool)(cmd))


# ---- the index signing certificate itself (doctor index-cert, key-check) -------------

CERT_WARN_DAYS = 365
_MONTHS = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


@dataclass
class CertFacts:
    """What keytool prints about one certificate (English labels: -J-Duser.language=en)."""
    not_after: datetime.datetime | None = None  # UTC; keytool's zone name is ignored (hours, not days)
    key_alg: str = ""                            # RSA, EC, DSA, Ed25519 ...
    key_bits: int | None = None
    sig_alg: str = ""                            # e.g. SHA256withRSA


def parse_cert_facts(text: str) -> CertFacts:
    """Validity end, public key and signature algorithm of the FIRST certificate in the text
    (keytool -printcert or -list -v). Missing lines stay empty, nothing raises."""
    f = CertFacts()
    m = re.search(r"until:\s*\w{3}\s+(\w{3})\s+(\d{1,2})\s+(\d{2}):(\d{2}):(\d{2})\s+\S+\s+(\d{4})", text)
    if m and m.group(1) in _MONTHS:
        f.not_after = datetime.datetime(int(m.group(6)), _MONTHS[m.group(1)], int(m.group(2)), int(m.group(3)),
                                        int(m.group(4)), int(m.group(5)), tzinfo=datetime.timezone.utc)
    m = re.search(r"Signature algorithm name:\s*(\S+)", text)
    if m:
        f.sig_alg = m.group(1)
    m = re.search(r"Subject Public Key Algorithm:\s*(?:(\d+)-bit\s+)?(\S+)", text)
    if m:
        f.key_bits = int(m.group(1)) if m.group(1) else None
        f.key_alg = m.group(2)
    return f


def assess_cert(f: CertFacts, now: datetime.datetime | None = None) -> list[tuple[str, str, str]]:
    """(subject, ok|warn|fail, detail) rows: validity, key, signature."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    rows = []
    if f.not_after is None:
        rows.append(("validity", "warn", "keytool printed no validity end"))
    else:
        days = (f.not_after - now).total_seconds() / 86400
        end = f.not_after.strftime("%Y-%m-%d")
        if days <= 0:
            rows.append(("validity", "fail", f"expired {end}: clients may refuse the index; plan a new repo "
                                             "(docs/index-key.md)"))
        elif days < CERT_WARN_DAYS:
            rows.append(("validity", "warn", f"ends {end}, in {days:.0f} day(s): an index key cannot be "
                                             "renewed, plan a new repo (docs/index-key.md)"))
        else:
            rows.append(("validity", "ok", f"valid until {end} ({days / 365.25:.0f} more year(s))"))
    alg = f.key_alg.upper()
    if not alg:
        rows.append(("key", "warn", "keytool printed no public key algorithm"))
    else:
        what = f"{f.key_bits}-bit {f.key_alg}" if f.key_bits else f.key_alg
        weak = (alg in ("RSA", "DSA") and f.key_bits is not None and f.key_bits < 2048) or \
               (alg == "EC" and f.key_bits is not None and f.key_bits < 256)
        rows.append(("key", "warn" if weak else "ok",
                     f"{what}: weak, plan a new repo with a stronger key" if weak else what))
    sig = f.sig_alg.upper()
    if not sig:
        rows.append(("signature", "warn", "keytool printed no signature algorithm"))
    elif sig.startswith(("SHA1", "MD5", "MD2")):
        rows.append(("signature", "warn", f"{f.sig_alg}: a broken hash, plan a new repo with a SHA-256 key"))
    else:
        rows.append(("signature", "ok", f.sig_alg))
    return rows


def jar_cert(jar: Path, runner: Callable | None = None) -> tuple[str, CertFacts]:
    """(SHA-256, certificate facts) of the jar's signer, from ONE keytool call."""
    jar = Path(jar)
    if not jar.exists():
        alt = jar.with_name("index-v1.jar")
        if not alt.exists():
            raise KeyReadError(f"no {jar}: run `fdroid update` with a repo key first")
        jar = alt
    out = (runner or _keytool)(["keytool", "-J-Duser.language=en", "-printcert", "-jarfile", str(jar)])
    return parse_sha256(out), parse_cert_facts(out)
