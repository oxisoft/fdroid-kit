"""Index signing certificate facts: parsed from keytool text, judged, shown by doctor and key-check."""
import datetime

from fdroidkit.site import keys

NOW = datetime.datetime(2027, 1, 1, tzinfo=datetime.timezone.utc)
FPLINE = "\t SHA256: " + ":".join(["D1"] * 32) + "\n"

# real `keytool -J-Duser.language=en -printcert -jarfile` of fdroid.oxisoft.io (2027-01-01)
HEALTHY = ("Signer #1:\n\nCertificate #1:\nOwner: CN=oxisoft, OU=F-Droid\nIssuer: CN=oxisoft, OU=F-Droid\n"
           "Serial number: 33230351e64aceaa\n"
           "Valid from: Sat Sep 19 13:16:39 CEST 2026 until: Wed Feb 04 12:16:39 CET 2054\n"
           "Certificate fingerprints:\n\t SHA1: B1:02:C5\n" + FPLINE +
           "Signature algorithm name: SHA256withRSA\nSubject Public Key Algorithm: 4096-bit RSA key\nVersion: 3\n")
WEAK = ("Signer #1:\n\nCertificate #1:\nOwner: CN=old\n"
        "Valid from: Mon Mar 01 10:00:00 UTC 2010 until: Sat Jul 17 10:00:00 UTC 2037\n" + FPLINE +
        "Signature algorithm name: SHA1withRSA\nSubject Public Key Algorithm: 1024-bit RSA key\n")
EXPIRED = ("Certificate #1:\nValid from: Tue Jan 01 00:00:00 GMT 2019 until: Sat Dec 05 08:30:00 GMT 2026\n" + FPLINE +
           "Signature algorithm name: SHA256withRSA\nSubject Public Key Algorithm: 2048-bit RSA key\n")
SOON = ("Valid from: Tue Jan 01 00:00:00 GMT 2019 until: Sun Jun 06 00:00:00 GMT 2027\n"
        "Signature algorithm name: SHA256withECDSA\nSubject Public Key Algorithm: 256-bit EC (secp256r1) key\n")


def rows(text):
    return {s: (st, d) for s, st, d in keys.assess_cert(keys.parse_cert_facts(text), now=NOW)}


def test_parse_healthy():
    f = keys.parse_cert_facts(HEALTHY)
    assert f.not_after == datetime.datetime(2054, 2, 4, 12, 16, 39, tzinfo=datetime.timezone.utc)
    assert (f.key_alg, f.key_bits, f.sig_alg) == ("RSA", 4096, "SHA256withRSA")
    r = rows(HEALTHY)
    assert {s: st for s, (st, _) in r.items()} == {"validity": "ok", "key": "ok", "signature": "ok"}
    assert "2054-02-04" in r["validity"][1] and r["key"][1] == "4096-bit RSA"


def test_weak_key_and_sha1_warn():
    r = rows(WEAK)
    assert r["validity"][0] == "ok"
    assert r["key"][0] == "warn" and "1024-bit RSA" in r["key"][1]
    assert r["signature"][0] == "warn" and "SHA1withRSA" in r["signature"][1]


def test_expired_fails():
    r = rows(EXPIRED)
    assert r["validity"][0] == "fail" and "expired 2026-12-05" in r["validity"][1]


def test_under_a_year_warns_and_ec_is_fine():
    r = rows(SOON)
    assert r["validity"][0] == "warn" and "2027-06-06" in r["validity"][1]
    assert r["key"] == ("ok", "256-bit EC")
    assert r["signature"] == ("ok", "SHA256withECDSA")


def test_missing_lines_warn_not_crash():
    r = rows(FPLINE)
    assert all(st == "warn" for st, _ in r.values())


def test_jar_cert_one_call(tmp_path):
    jar = tmp_path / "entry.jar"
    jar.write_bytes(b"x")
    calls = []

    def runner(cmd):
        calls.append(cmd)
        return HEALTHY

    fp, facts = keys.jar_cert(jar, runner=runner)
    assert fp == "D1" * 32 and facts.key_bits == 4096 and len(calls) == 1


def test_doctor_rows():
    from test_doctor import live_repo, run, status
    rep = run(live_repo())
    for subject in ("validity", "key", "signature"):
        assert status(rep, "index-cert", subject) == "ok"
    assert any("2054-02-04" in c.detail for c in rep.checks if c.name == "index-cert")
