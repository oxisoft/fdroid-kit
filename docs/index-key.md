# The index key: backup, restore drill, loss

Your repo has one secret that nobody can give back to you: the **index key**. It signs
`entry.jar` and `index-v2.json`, and every F-Droid client (and Obtainium) pins its SHA-256
fingerprint when a user adds the repo. Lose it and you can never publish an index those clients
accept again: every user has to remove the repo and add it under a new fingerprint.

## Index key vs app signing key

- **The app signing key** signs the APKs. For Play-signed apps Google holds it (Play App Signing);
  for self-signed apps you do, in your app's own build setup. fdroidkit never touches it.
- **The index key** signs only the repo index. It is created by `fdroidkit init` (or
  `fdroid init`) and lives in the keystore named in `config.yml`.

Losing the index key costs no app. Installed apps keep updating from Google Play, and the APKs
in a new repo carry the same app signature, so phones accept them as updates of what they have.
What breaks is the repo itself: clients refuse an index signed by another key.

More on the split: [Signing model](signing-model.md). The index key also plays no part in Google's
[Android developer verification](developer-verification.md): Google registers the app signing key
per package, so a new index key never changes whether an app installs.

## Back it up

A working backup is three things: the keystore file, its passphrase, and the alias (in
`config.yml` as `repo_keyalias`). Rules that hold up:

- **Two copies of the keystore, in two places**, and at least one offline: an encrypted USB
  stick, a printed base64 dump in a safe, a password-manager attachment. Your CI secret
  (`FDROID_KEYSTORE_B64`) counts as one copy only if you can still read it, and most CI secret
  stores are write-only: they do not count.
- **The passphrase is stored apart from the file**: in your password manager, not next to the
  `.p12`. One stolen laptop or leaked bucket must not hold both.
- **Never in git**, not even in a private repo: `publish` and `refresh` refuse a key in the work
  tree, and `fdroidkit secrets-scan` finds one in the history. See [Signing model](signing-model.md),
  Guards.
- **Write down the fingerprint** that `init` printed (it is also on your landing page). It is
  public, and it tells you which key a backup has to match.

## Restore drill: `fdroidkit key-check`

A backup you never opened is a hope. `key-check` proves that a keystore file can sign the repo
your users already trust:

```
export FDROID_KEYSTORE_PASS='...'        # from your password manager, never on the command line
fdroidkit key-check --keystore /media/usb/index.p12 --alias fdroid.example.com \
    --url https://fdroid.example.com/fdroid/repo
```

It checks, in order, and stops at the first failure with its own message:

1. the file exists and is readable (`does not exist`, `not a readable file`)
2. it is a keystore and the passphrase opens it (`not a keystore`, `wrong passphrase`)
3. the alias is in it (`wrong alias`, with the aliases it does hold)
4. the alias holds a private key that unlocks and signs: keytool signs a certificate request with
   it, the same operation `fdroid update` needs (`no private key`, `wrong key passphrase`)
5. the SHA-256 of its certificate equals the signer of the live `entry.jar` (`different key`)

Exit 0 means this exact file can replace your current key. Exit 1 is any failed check; exit 3
means the check could not run (no JDK, nothing to compare with).

With a repo working tree, `key-check` reads the keystore path, alias, passphrases (`{env: NAME}`
or a literal) and `repo_url` from `config.yml`:

```
fdroidkit --repo /srv/fdroid key-check                     # the key config.yml uses, vs the live repo
fdroidkit --repo /srv/fdroid key-check --keystore backup.p12   # a backup, same alias and passphrase
fdroidkit key-check --repo /srv/fdroid                     # vs the local repo/entry.jar, offline
```

`--pass-env NAME` takes the passphrase from another variable; `--key-pass-env NAME` sets a separate
key passphrase (JKS keystores; PKCS12 uses the store passphrase for both). The passphrase is passed
to keytool through the environment, never on a command line, and never printed.

After an OK it prints the certificate's facts, the same rows `fdroidkit doctor` shows as
`index-cert`: validity end, key size, signature algorithm. A key made by `fdroid init` is valid for
10000 days with RSA 4096 and SHA-256: nothing to do. A WARN (under a year left, RSA under 2048 bits,
SHA1) does not fail the drill, but it is the signal to plan a new repo while the old key still
signs, with the steps of [After a loss or a leak](#after-a-loss-or-a-leak): the certificate cannot be extended without a new fingerprint.

Run the drill when you make a backup, after you move or re-encrypt one, and once a year. It needs
no network write and changes nothing. A good habit is to run it against the backup copy, not the
working key: the working key is proven by every publish anyway.

## After a loss or a leak

**Lost** (no copy opens, or none matches): there is no recovery. **Leaked** (pushed to git,
copied off a CI log, a stolen disk): treat it as public, because anyone holding it can sign an
index your users accept, for example one that points at a different APK. Either way:

1. Make a new key: move the old keystore aside and run `fdroidkit init` in a fresh directory
   (or `keytool -genkeypair` with the same parameters) and point `config.yml` at it. Back it up
   now and run `key-check` on the backup.
2. Re-index and deploy with the new key: `fdroidkit refresh` (or the next `publish`). The live
   `entry.jar` is now signed by the new key, and old clients refuse it.
3. Update the landing page: `fdroidkit site` renders the new fingerprint and add-repo QR from the
   signed index, `fdroidkit verify` checks every fingerprint on the page, `fdroidkit doctor`
   checks the live repo end to end.
4. Tell users: they remove the repo in F-Droid or Obtainium and add it again from the landing
   page. Installed apps stay installed and keep their data; Play-signed apps keep updating from
   Play meanwhile. Say it wherever your users read (release notes, the landing page, your site).
5. A leaked key: also rewrite the git history it is in (`git filter-repo`) before pushing again,
   and check `fdroidkit secrets-scan` is clean.

Moving a repo to the kit without changing the key: [Migrating](migrating.md).
