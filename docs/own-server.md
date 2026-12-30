# F-Droid repo on your own server (nginx + rsync)

The kit's original target, and the way [fdroid.oxisoft.io](https://fdroid.oxisoft.io) runs: a
work tree with the index key on a CI runner or a build box, `fdroid deploy` pushing the signed
repo over rsync/ssh to a web server, nginx serving it, and a Gitea or Forgejo release job calling
the kit's action after each Play upload. No site size cap, no bandwidth quota, any APK size.
No server? See [GitHub Pages](github-pages.md), [GitLab Pages](gitlab.md) or
[other static hosts](static-hosts.md); still choosing a tool:
[Ways to run your own F-Droid repo](alternatives.md).

**Facts checked: 30 December 2026** against the kit's code (`init.py`, `publish.py`,
`refresh.py`, `actions/gitea/action.yml`), fdroidserver 2.4.5 (`deploy.py`) and nginx 1.30.9:
[examples/nginx-fdroid.conf](../examples/nginx-fdroid.conf) was served from the official
`nginx:stable-alpine` image and every header below was read back with curl.

## Layout

Two places, which may be the same machine or two:

- **Work tree** (runner or build box), e.g. `/srv/fdroid`: `config.yml`, `metadata/`, `repo/`,
  `archive/`, `site/`. The index key sits outside it, `~/.config/fdroidkit/<host>.p12` by default
  (mode 0600). The work tree holds every APK the index lists, so keep it on a disk that is backed
  up, or let `refresh --restore` bring APKs back from the live site.
- **Web root** (web server), e.g. `/var/www/fdroid.example.com`: the landing page at the top, the
  repo under `fdroid/repo/` and `fdroid/archive/`. Serve the repo at `/fdroid/repo`: that path is
  what makes "add repo" links open the F-Droid client.

```
/srv/fdroid/                          work tree (never served)
  config.yml  metadata/  repo/  archive/  site/
/var/www/fdroid.example.com/          web root
  index.html  site.css  qr.svg  ...   landing page   <- fdroidkit site + --rsync-site
  fdroid/repo/  fdroid/archive/       signed repo    <- fdroid deploy (serverwebroot)
```

## 1. Create the repo

On the machine that will hold the work tree (Python 3.10+, a JDK for `keytool`, the Android
build-tools and [fdroidserver](https://f-droid.org/docs/Installing_the_Server_and_Repo_Tools/)):

```sh
pip install "fdroidkit[site] @ git+https://github.com/oxisoft/fdroid-kit@v0.1.16"
export FDROID_KEYSTORE_PASS="$(head -c 32 /dev/urandom | base64)"   # into your password manager
fdroidkit --repo /srv/fdroid init --name "Example Apps" --url https://fdroid.example.com/fdroid/repo
fdroidkit --repo /srv/fdroid add-app com.example.app --discover-signer universal.apk
```

`init` writes `config.yml` with the passphrase as `{env: FDROID_KEYSTORE_PASS}` (no secret in the
file) and prints the fingerprint. Back up the key and the passphrase now and prove the backup
works: [The index key](index-key.md).

## 2. Point `serverwebroot` at the web server

`init` leaves a commented example at the end of `config.yml`. Fill it in:

```yaml
serverwebroot:
  - url: fdroidweb:/var/www/fdroid.example.com/fdroid
```

- **The path must end in `fdroid`.** fdroidserver refuses any other last component
  ("serverwebroot: path does not end with \"fdroid\"") and rsyncs `repo/` and `archive/` into it.
  `archive/` is deployed whenever `archive_older` is not 0.
- **Use an ssh config alias** (`fdroidweb` above), not `user@host:port`: fdroidserver splits the
  value on `:`, so a port in it is a malformed line. The alias carries user, port and key:

  ```
  # ~/.ssh/config of the user that runs fdroid deploy
  Host fdroidweb
      HostName web.example.com
      Port 2222
      User fdroid
      IdentityFile ~/.ssh/fdroid_deploy
      IdentitiesOnly yes
  ```

  Alternatively `identity_file: /path/to/key` in `config.yml` makes fdroidserver pass
  `-oBatchMode=yes -oIdentitiesOnly=yes -i <key>` to ssh.
- **Same machine?** A plain local path works too (`url: /var/www/fdroid.example.com/fdroid`).
- Give the deploy user write access to the web root only. rsync ships a contrib script,
  `rrsync`, that pins an `authorized_keys` entry to one directory.

How the deploy runs (fdroidserver `update_serverwebroot`): rsync `--archive --delete-after
--safe-links --checksum`, first without the index files, then again with them. The new APKs are
on the server before the new index points at them, and old files go only at the end, so clients
never see an index that names a missing APK.

## 3. nginx

Copy [examples/nginx-fdroid.conf](../examples/nginx-fdroid.conf), replace the host name and path,
get a certificate (`certbot --nginx -d fdroid.example.com` adds the `ssl_certificate` lines), and
reload. What it does, as read back from nginx 1.30.9:

- `index-v2.json`, `entry.jar`, `index-v1.jar` and the rest of `(index|entry)*` under
  `/fdroid/repo/` and `/fdroid/archive/` get `Cache-Control: no-cache`. Without it clients and
  proxies keep the old index and see a new version hours late.
- `.apk` goes out as `application/vnd.android.package-archive` with
  `Content-Disposition: attachment`. nginx's stock `mime.types` has no `.apk` entry, so the
  example sets it with `default_type` in the `.apk` location. Do not put a `types { }` block in a
  location for this: it replaces the whole map there, and `index-v2.json` and `entry.jar` then go
  out as `application/octet-stream` (that is what the kit's own example did until this guide).
- Byte ranges work out of the box (`Accept-Ranges: bytes`). `doctor` uses them to read only the
  dex entries of each APK when it scans for Play automatic protection.
- Port 80 answers 301 to https.

No CORS header is needed: the F-Droid client and Obtainium fetch the index directly, not from a
web page. Add one only if your own page script reads `index-v2.json` from another origin.

## 4. File modes: the 403 trap

CI runners often run under umask 077 so that key files stay private. A repo written under it has
`entry.jar` at mode 0600, rsync `--archive` carries that mode to the web root, nginx cannot read
the file and every client gets 403. `init`, `publish`, `refresh` and `remove-app` switch to umask
022 before they write anything that is served (the keystore itself is created under 077, mode
0600). If you run plain `fdroid update` yourself in such a job, set `umask 022` first. The
read-back after `publish` catches it either way: it requires `entry.jar` and the new APK to
answer 200.

## 5. Publish, refresh, retire

```sh
fdroidkit --repo /srv/fdroid publish com.example.app 42 1.4.0 --source file --apk universal.apk \
    --after-update "fdroidkit site" --rsync-site fdroidweb:/var/www/fdroid.example.com/
fdroidkit --repo /srv/fdroid refresh --after-update "fdroidkit site" --rsync-site fdroidweb:/var/www/fdroid.example.com/
fdroidkit --repo /srv/fdroid remove-app com.example.old --after-update "fdroidkit site" --rsync-site fdroidweb:/var/www/fdroid.example.com/
```

Order inside each: checks, `fdroid update`, the `--after-update` hooks (here the landing page is
rebuilt from the new signed index), `fdroid deploy`, then `--rsync-site`, which runs
`rsync -a --exclude fdroid <repo>/site/ <dest>`: it never touches the repo under `fdroid/` and
deletes nothing. Last comes the read-back from `repo_url` (`--live-url` to override): up to 6
tries 5 s apart until the live `index-v2.json` lists the new versionCode and `entry.jar` and the
APK answer 200. Exit 1 if not.

`refresh` is for metadata-only changes (no new APK, see the [README](../README.md#refresh));
`remove-app` is explained in [Retiring an app](retiring-apps.md).

## 6. From a Gitea or Forgejo release job

The runner that holds the work tree runs the composite action after the Play upload. Secrets come
only as environment variables: the Play service account and the passphrase names `config.yml`
reads with `{env: NAME}`.

```yaml
- uses: https://github.com/oxisoft/fdroid-kit/actions/gitea@v0.1.16
  env:
    PLAY_SA_JSON: ${{ secrets.PLAY_SA_JSON }}
    FDROID_KEYSTORE_PASS: ${{ secrets.FDROID_KEYSTORE_PASS }}
  with:
    package: com.example.app
    version-code: "42"
    version-name: "1.4.0"
    repo-path: /srv/fdroid
    after-update: fdroidkit site
    rsync-site: fdroidweb:/var/www/fdroid.example.com/
```

The action builds a throwaway venv from its own checkout, so the runner needs Python 3.10+, the
Android build-tools, fdroidserver, rsync and the ssh alias above for the runner's user. A full
Flutter release job: [examples/flutter-release-gitea.yml](../examples/flutter-release-gitea.yml).
`source: none` rebuilds and redeploys the index without a new APK.

Run one release job at a time per work tree (a concurrency group or a single runner): two
parallel runs would rewrite and sign the same index files in the same directory.

## 7. Watch it

`doctor` audits what users reach: TLS certificate days left, the `entry.jar` signature, the served
index against the signed one, fingerprints on the landing page, signers per app, Play automatic
protection, and whether the live index lags the work tree. Run it weekly from the same runner:

```yaml
on:
  schedule: [{ cron: "17 6 * * 1" }]
  workflow_dispatch:
jobs:
  doctor:
    runs-on: self-hosted
    steps:
      - uses: https://github.com/oxisoft/fdroid-kit/actions/doctor@v0.1.16
        with: { url: https://fdroid.example.com/fdroid/repo, repo-path: /srv/fdroid }
```

`repo-path` adds the pin and version-lag checks. What each check means: [doctor](doctor.md).

## TLS

Serve the repo over https only (the example redirects port 80): the repo URL with its
fingerprint is what users add once, so give it a host name you will keep. `doctor` fails a
certificate with 14 days or less left. With certbot the renewal timer handles it; the weekly doctor run is the check
that it really did.
