# Signing model: two keys

An F-Droid repo that serves Play-signed APKs involves two unrelated keys.

**1. The app signing key** signs the APK. With Play App Signing, Google holds it. fdroidkit never
sees, needs or stores it: it only checks that the APK's signer digests match the pins in
`AllowedAPKSigningKeys`. This is what makes F-Droid and Play installs update each other, and it is
the key Google's [Android developer verification](developer-verification.md) registers for the
package, so the APK from your repo installs like the one from Play. One
catch: if the app has Play automatic protection on, the APK Play signs for you carries a
`com.pairip` licence check that walls every install from your repo; fdroidkit refuses such an APK,
see [Play automatic protection](play-protection.md).

**2. The index key** signs your repo's index (`entry.jar`, `index-v2.json`). F-Droid clients pin
its fingerprint when a user adds the repo. It is the only secret the kit touches.

## Where the index key lives

Pick one:

- **Self-hosted runner**: the `.p12` sits on the runner host, mode 0600, outside the CI workspace,
  covered by your backups (prove a backup with `fdroidkit key-check`, see
  [The index key](index-key.md)). CI never handles it as a secret.
- **Hosted CI**: store it as `FDROID_KEYSTORE_B64` and `FDROID_KEYSTORE_PASS` repo secrets. The
  action writes it to `$RUNNER_TEMP` under umask 077 and wipes it in an `if: always()` step.

Either way `config.yml` reads the passphrases through fdroidserver's `{env: NAME}` form, so the
config holds no secret and can be committed.

## Guards

- `init` creates the key outside the tree and writes a `.gitignore` for keystores and `*.pass`
  files, so `git add .` cannot pick them up.
- `publish` and `refresh` refuse to start when the keystore named in `config.yml` (an
  `{env: NAME}` path is resolved), or any `*.p12`, `*.pfx`, `*.jks`, `*.keystore`, `*.bks` or
  `*.pass` file in the repo, sits inside a git work tree. Tracked or not ignored is always refused
  (the fix is printed: move it out, `git rm --cached`). Ignored but inside the tree is refused
  too, because one `git add -f` or a Pages artifact of the wrong folder leaks it;
  `--allow-key-in-tree` accepts that case and is unsafe. A tracked `config.yml` with a literal
  `keystorepass`/`keypass` (what `fdroid init` writes) is refused the same way. A repo that is
  not in git at all passes: there is nothing to commit it to.
- `fdroidkit --repo <dir> secrets-scan` reads every blob reachable from any branch or tag of the
  git repo around `<dir>` and lists keystores (by file name and by PKCS12 / JKS / JCEKS content,
  so a renamed key is found too), `*.pass` files and `config.yml` versions with a literal
  passphrase, with the commits that added or removed them. Exit 1 when it finds one. Run it
  before the first push: `git rm` does not take a key out of history. If one was pushed, treat
  it as public: make a new index key (users re-add the repo) and rewrite history with
  `git filter-repo` before pushing again.
- Public files are written under umask 022 (see setup-traps.md, the entry.jar 403).

## Losing the index key

Costs every user a re-add of the repo under a new fingerprint. It never costs an app: the APKs keep
their Play signature. `init` prints a backup reminder for this reason. Backup rules, the
`key-check` restore drill and what to do after a loss or a leak: [The index key](index-key.md).

## Play service account

`publish --source play` needs a service account JSON (`PLAY_SA_JSON`) with the narrowest Play role
that can read generated APKs. Same temp-file and wipe pattern as the hosted-CI index key.
