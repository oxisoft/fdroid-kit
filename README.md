# fdroid-kit

Run your own F-Droid repository for apps that are also on Google Play.

`fdroidkit` takes the APK that Play App Signing already produced for a release, checks it hard,
adds it to your F-Droid repo, deploys it and reads it back from the live index. Users can then
install from F-Droid and update from Play, or the other way round, because both channels ship the
same Google-signed APK.

> Status: **v0.1.19**. Eleven commands (with `doctor`, `refresh`, `restore`, `secrets-scan`, `remove-app`, `key-check`), two publish actions, a doctor action and a GitLab CI pipeline, tested on real Play-signed
> and self-signed (GitHub Release) APKs. See the [CHANGELOG](CHANGELOG.md).

**Live examples:** [fdroid.oxisoft.io](https://fdroid.oxisoft.io) (self-hosted, Play-signed apps,
Gitea Actions) and [oxisoft.github.io/fdroid-kit-example](https://oxisoft.github.io/fdroid-kit-example/)
(GitHub Pages, no server, [source](https://github.com/oxisoft/fdroid-kit-example)).

**Docs:** [oxisoft.github.io/fdroid-kit](https://oxisoft.github.io/fdroid-kit/) (this README and the
guides below as a website).

## Quickstart

On your own server (Gitea / Forgejo runner, nginx serving the repo). Needs Python 3.10+, a JDK
(`keytool`), the Android build-tools and [fdroidserver](https://f-droid.org/docs/Installing_the_Server_and_Repo_Tools/).

```
pip install "fdroidkit[site] @ git+https://github.com/oxisoft/fdroid-kit@v0.1.19"
export FDROID_KEYSTORE_PASS="$(head -c 32 /dev/urandom | base64)"   # store it in your password manager
fdroidkit --repo fdroid init --name "Example Apps" --url https://fdroid.example.com/fdroid/repo
fdroidkit --repo fdroid add-app com.example.app --discover-signer universal.apk
fdroidkit --repo fdroid publish com.example.app 42 1.4.0 --source file --apk universal.apk --dry-run
fdroidkit --repo fdroid publish com.example.app 42 1.4.0 --source file --apk universal.apk
fdroidkit --repo fdroid site
```

`universal.apk` is the Play-signed universal APK from Play Console (App bundle explorer). What you
should see, in short:

```
init      fingerprint 2c3374e1...   BACK UP the keystore and the passphrase now
add-app   signer found: b3afc17d...  wrote metadata/com.example.app.yml with 1 pinned signer(s)
publish   signer pinned OK (1 signer) / no pairip licence check / dry run: all checks passed
publish   + fdroid update ... published com.example.app 1.4.0 (42)
site      qr.svg: ok / verdict: all match
```

Set `serverwebroot` in `fdroid/config.yml` so `publish` deploys and reads the live index back
(without it, add `--no-deploy --no-readback` for a local try). Then automate it with the
[Gitea / Forgejo action](#in-ci). Step by step, with a tested nginx config:
[docs/own-server.md](docs/own-server.md).

On GitHub with no server: copy [examples/github-pages.yml](examples/github-pages.yml) into a new
repo, run `init` once locally, put the key into the `FDROID_KEYSTORE_B64` and `FDROID_KEYSTORE_PASS`
secrets, commit `config.yml` and `metadata/`, enable Pages (source: GitHub Actions) and run the
workflow. Step by step: [docs/github-pages.md](docs/github-pages.md); working demo:
[oxisoft/fdroid-kit-example](https://github.com/oxisoft/fdroid-kit-example).
Codeberg Pages, Cloudflare Pages, Netlify or an S3/R2 bucket work the same way with a different
upload step: [docs/static-hosts.md](docs/static-hosts.md).

## Why another F-Droid tool

Existing templates assume you sign the APK yourself. If your app is on Play with Play App Signing,
a self-signed F-Droid build strands users: Android refuses to update across signing keys. fdroidkit
is built around the Play-signed universal APK and the traps that come with it:

- **Signer pins**: every signer in the APK must be pinned in the metadata, including rotated keys.
- **Play automatic protection guard**: Play can inject a licence wall (`com.pairip`) that breaks
  every install not made by Play. A test launch proves nothing, so fdroidkit reads the dex files.
- **Monotonic versionCode** and a **live read-back** of `index-v2.json` after every deploy.
- **Gitea / Forgejo Actions** as well as GitHub Actions and GitLab CI.

It wraps [fdroidserver](https://gitlab.com/fdroid/fdroidserver), it does not replace it.

### Why not repomaker or a GitHub F-Droid template?

- **[repomaker](https://gitlab.com/fdroid/repomaker)** is a Django web UI for hand-curated repos:
  a server to run and click through, no CI path, no Play intake. fdroidkit is a CLI plus actions
  that run inside your existing release job.
- **GitHub Actions templates** (the "auto-updating F-Droid repo" kind) pull APKs you signed
  yourself from GitHub Releases. That works until the same app is on Play with Play App Signing:
  then your users hold two incompatible signatures. fdroidkit publishes the Play-signed universal
  APK instead, and still supports self-signed GitHub Release APKs with pinned signers.
- **Checks nobody else runs**: signer pins (rotated keys included), the `com.pairip` licence wall
  in the dex files, monotonic versionCode, and a read-back of the live index after deploy.
- **`doctor`** audits a live repo (certificate, pins, fingerprints on the page, storage budget) and
  runs as a scheduled action, so a broken repo shows up before a user reports it.

The full comparison, with sources and the cases where another tool fits better, is in
[Ways to run your own F-Droid repo](docs/alternatives.md).

## Commands (v0.1)

```
fdroidkit init --name "Example Apps" --url https://fdroid.example.com/fdroid/repo
fdroidkit add-app com.example.app --discover-signer app.apk
fdroidkit publish com.example.app 42 1.4.0 --source play [--dry-run]
fdroidkit publish com.example.app --source github-release --github-repo owner/name [--dry-run]
fdroidkit refresh [--restore]   # re-index + deploy after a metadata edit, no new APK
fdroidkit remove-app com.example.old [--dry-run]   # retire an app, read back that it is gone
fdroidkit site          # landing page with fingerprint and add-repo QR, from the signed index
fdroidkit verify        # every fingerprint on the page matches the index key
fdroidkit doctor --url https://fdroid.example.com/fdroid/repo   # audit the live repo
fdroidkit secrets-scan  # no index key or passphrase anywhere in git history (before the first push)
fdroidkit key-check --keystore backup.p12   # restore drill: this file can sign the live repo
```

### init

```
export FDROID_KEYSTORE_PASS="$(head -c 32 /dev/urandom | base64)"   # keep it in your password manager / CI secrets
fdroidkit --repo /srv/fdroid init --name "Example Apps" --url https://fdroid.example.com/fdroid/repo
```

Creates the index key (RSA 4096, PKCS12, `~/.config/fdroidkit/<host>.p12` by default, outside
the repo, mode 0600) and a `config.yml` that reads the passphrase as `keystorepass: {env:
FDROID_KEYSTORE_PASS}`, so the config holds no secret and can be committed. Also writes the repo
and archive icon where fdroidserver looks for them (a missing one is silently replaced by its
placeholder), a `.gitignore` for keys and passphrase files, and prints the fingerprint. It never
re-inits a repo or overwrites a key. `--pass-env NAME` picks another variable.

### add-app

```
fdroidkit add-app com.example.app --discover-signer universal.apk
fdroidkit add-app com.example.app --pin <sha256>          # add a pin, e.g. after a key rotation
```

`--discover-signer` reads the signer from a real APK and pins it in `AllowedAPKSigningKeys`, after
checking that the APK is that package, that every signer is Play App Signing (`O=Google Inc.` in
the certificate DN; pinning your upload key by mistake would refuse every Play-signed APK) and
that it has no Play automatic protection. Take the universal APK from Play Console (App bundle
explorer). `--not-play` skips the DN check if you sign APKs yourself. On an existing app it only
adds missing pins and leaves every other field alone.

```
fdroidkit add-app io.oxisoft.oxitalk --from-github oxisoft/oxitalk --asset '*-android.apk'
```

`--from-github` is the same for apps you sign yourself and attach to GitHub Releases
(IzzyOnDroid style): it downloads the APK of the latest release (or `--tag`), pins its signer
without the Play DN check, and saves the source in `fdroidkit.json`:

```json
{"apps": {"io.oxisoft.oxitalk": {"source": {"type": "github-release", "repo": "oxisoft/oxitalk",
                                            "asset": "*-android.apk"}}}}
```

Optional `"token": {"env": "NAME"}` names the variable holding a GitHub token (default
`$GITHUB_TOKEN`, only sent when set): public repos need none, a token lifts the anonymous rate
limit and reads private repos. A literal token in the file is refused.

`--locale pl` (repeatable) also scaffolds `metadata/<package>/pl/` next to `en-US/` for a
translated listing. On an app that is already set up, `--locale` alone only adds the folder.

### publish

Every step is a hard stop:
versionCode higher than the published one, identity (aapt2), every signer pinned
(apksigner, rotation aware, Source Stamp ignored), no `com.pairip` in any dex; then copy in,
bump the metadata, `fdroid update`, `fdroid deploy`, and read the versionCode back from the
live `index-v2.json`. `--dry-run` stops after the checks.

`--source github-release` takes the release asset matching `--asset` (default `*.apk`, exactly
one must match) from the latest non-prerelease release or `--tag`; repo and asset default to
`fdroidkit.json`. The version comes from the APK itself, so versionCode and versionName are
optional; the no-downgrade, no-duplicate check runs after the download. The pinned signer is
what makes this safe: a release asset proves nothing about who built it. The repo flag is
`--github-repo`, because `--repo` already names the F-Droid working tree.

```
fdroidkit --repo /srv/fdroid publish com.example.app 42 1.4.0 --source play --play-sa-file sa.json
fdroidkit --repo /srv/fdroid publish com.example.app 42 1.4.0 --source file --apk app.apk \
    --after-update "fdroidkit site" --rsync-site host:/var/www/fdroid/
```

Tools are found on their own: build-tools from `--build-tools`, `$ANDROID_HOME`, `sdk_path` in
config.yml or `~/android`; `fdroid` on PATH; the live URL from `repo_url`. Exit codes: 0 ok,
1 the APK was refused, 3 setup error. `--source play` needs the `play` extra:
`pip install "fdroidkit[play] @ git+https://github.com/oxisoft/fdroid-kit@v0.1.19"`.

### refresh

`publish` refuses a versionCode that is already out, so a metadata-only change (a new
translation, an edited description, new screenshots, a `Name:` fix) needs `refresh`: no APK is
added and no version moves. It runs `fdroid update`, the `--after-update` hooks, `fdroid deploy`
and `--rsync-site` like `publish`, then waits until the live `index-v2.json` carries the new
index timestamp. `--restore` first downloads every APK the live index lists that is missing in
`repo/` (`fdroidkit restore` does only that step). Before anything runs it refuses when an app
whose metadata says it is published has no APK in `repo/` or `archive/`: `fdroid update` would
silently drop that app from the index and the deploy would remove it for every user.

```
fdroidkit --repo /srv/fdroid refresh --after-update "fdroidkit site" --rsync-site host:/var/www/fdroid/
fdroidkit --repo fdroid refresh --restore --no-deploy --no-readback   # Pages: ship repo/ as the artifact
```

### remove-app

Retires an app (discontinued, moved to F-Droid main, renamed package): deletes its metadata and
signer pins, its listings, its APKs in `repo/` (and `archive/` unless `--keep-archive`), the
graphics `fdroid update` wrote, and its `fdroidkit.json` entries (`apps.<pkg>`, `site.badges`).
Then it re-indexes and deploys like `refresh` and reads back that the live index and the
landing page no longer list it. `--dry-run` lists every path first; an unknown package is
refused, and so is a tree where another app lost its APK. Installed copies stay on phones but get
no more updates, so ship a last release that points users on first:
[Retiring an app](docs/retiring-apps.md).

```
fdroidkit --repo /srv/fdroid remove-app com.example.old --dry-run
fdroidkit --repo /srv/fdroid remove-app com.example.old --after-update "fdroidkit site" --rsync-site host:/var/www/fdroid/
```

### site and verify

```
fdroidkit --repo /srv/fdroid site            # writes /srv/fdroid/site/
fdroidkit --repo /srv/fdroid verify --live   # key from the live entry.jar
```

`site` renders a static landing page (index.html, site.css, qr.svg, app icons, llms.txt,
sitemap.xml, robots.txt) from `repo/index-v2.json`, and only after checking its SHA-256 against
the signed `entry.json`: the page cannot list an app the repo does not serve. The fingerprint and
the add-repo QR come from the certificate that signed `entry.jar` (read with `keytool`), never from
a config value, so no keystore password is needed. The page passes a strict CSP (no inline script
or style). `site` ends with a `verify`.

`verify` finds every SHA-256 fingerprint on the page and in llms.txt, compares each with the key
(local `repo/entry.jar`, or `--live [URL]` for the deployed one) and regenerates the QR from the
page's add-repo link to compare it with qr.svg. Exit 1 on any mismatch: run it before every deploy.

Branding is optional, in `<repo>/fdroidkit.json` under `site` (title, description, site_url,
accent, org_name, org_url, footer_links, per-app badges, a custom `template`): see
[examples/fdroidkit.json](examples/fdroidkit.json). The QR needs the `site` extra, as in the Quickstart install
(qrcode; Pillow also downscales the icons).

**Badges.** `site.badges` maps an applicationId to a display `category` (falls back to the
index's F-Droid category), small `tags` (also written to the app's JSON-LD `keywords`) and an
optional `title_badge` right after the app name, e.g. `{"text": "BETA", "color": "#FF6A00"}` or
just `"BETA"`. The colour must be `#RGB` or `#RRGGBB` (default: `accent`); the text turns dark or
light, whichever contrasts more. Each colour becomes a class in site.css, so the page keeps its
strict CSP. `badges` may also be a path to a JSON file of the same shape, relative to the repo
(`"badges": "app_tags.json"`); keys starting with `_` are comments.

Each app also gets an **Add to Obtainium** link, for people who use
[Obtainium](https://obtainium.imranr.dev/) instead of an F-Droid client. It imports the app with
Obtainium's F-Droid third-party repo source, so updates come from your signed index. Set
`"obtainium": "redirect"` to send visitors without Obtainium to its install prompt (Obtainium's own
redirect page, a third party), or `false` to hide the link.

**Translated listings.** The index carries a name, summary and description per language
(`metadata/<package>/<locale>/`). List the languages in `site.locales`, first one on the root page:

```json
{"site": {"locales": ["en-US", "pl", "ru"]}}
```

Every other locale gets its own page (`/pl/`, `/ru/`, lower case) with `<html lang>`, a canonical
URL, `hreflang` alternates (plus `x-default`), a plain-link language switcher (no script, CSP
safe) and an entry in sitemap.xml. A field a language lacks falls back to the same language in
another region (`pl-PL` for `pl`), then to en-US. A locale the index has no text in at all still
renders, in en-US, with a warning. The page's own words (headings, steps) stay English; only the
listings are translated. Icons, APKs and the QR stay at the root, linked relative from each page.
A custom `template` should use `$lang`, `${base}` before root asset paths, `$alternates` in the
head and `$lang_switch` in the body. Default: en-US only, one page, as before.

**App details in a custom template.** Every app row carries `data-app="<applicationId>"`, and
`$appdata` expands to one JSON object keyed by applicationId (name, summary, description
paragraphs, icon, apk, website, screenshots, category, tags, title badge with its CSS class,
Obtainium link; paths relative to the page). Put it in
`<script id="appdata" type="application/json">$appdata</script>` and read it from your own
same-origin script, for example to open a details dialog on a row click. `<` is written as
`\u003c`, so an app name cannot close the element, and the page still passes the strict CSP.

**Your own theme.** With `"base_css": false` under `site`, the generated site.css holds only the
title badge rules (the `.tbadge` base plus one class per colour), so a custom template can link
site.css first and its own stylesheet after it without the kit's layout, fonts and spacing
leaking in. Default `true`: the kit's full stylesheet, as before.

### doctor

```
fdroidkit doctor --url https://fdroid.example.com/fdroid/repo [--repo /srv/fdroid] [--json] [--upstream]
```

Audits the repo your users actually reach, not your working tree: the TLS certificate (more than
14 days left), the `entry.jar` signature, the served index-v2.json against the signed entry.json,
the index-v1.jar signer, the index age, every fingerprint on the landing page, the add-repo link
and qr.svg, each app's signers (pinned in `--repo` metadata, same across versions), Play automatic
protection in the newest APK of each app (only the dex entries are fetched, by HTTP Range), and
whether the live versionCode lags the local metadata or index. With `--upstream` it also warns
when a GitHub Release or the Play track already has a newer build than the live repo (a publish
that failed or never ran). Exit 0 healthy (warnings allowed),
1 any failure, 3 the repo could not be read. Details: [docs/doctor.md](docs/doctor.md).

### key-check

```
fdroidkit --repo /srv/fdroid key-check [--keystore backup.p12] [--url URL | --repo DIR]
```

The restore drill for the index key, the one secret you cannot get back. It opens the keystore
with the passphrase from the environment (or `config.yml`), checks the alias holds a private key
that can sign, and compares its certificate SHA-256 with the signer of the live `entry.jar` (or a
local `repo/entry.jar`). Exit 0 = this file can sign the repo your users already trust; 1 with
its own reason for a missing file, wrong passphrase, wrong alias or a different key. The
passphrase is never on a command line or in the output. Backup rules and what to do after a
loss: [docs/index-key.md](docs/index-key.md).

## In CI

Gitea / Forgejo:

```yaml
- uses: https://github.com/oxisoft/fdroid-kit/actions/gitea@v0.1.19
  env: { PLAY_SA_JSON: "${{ secrets.PLAY_SA_JSON }}" }
  with: { package: com.example.app, version-code: "42", version-name: "1.4.0", repo-path: /srv/fdroid }
```

Inputs: `source` (play | file | github-release | none), `apk`, `live-url`, `after-update` (one command per line),
`rsync-site`, `readback`, `dry-run`, `build-tools`, `fdroid`, `python`. Secrets only as
environment variables: `PLAY_SA_JSON` (or `PLAY_SA_FILE`) and the passphrase names your
`config.yml` reads with `{env: NAME}`. The action installs fdroidkit from its own checkout into a
throwaway venv, so the runner needs only Python 3.10+, the Android build-tools and fdroidserver.
Server side (serverwebroot, nginx, file modes): [docs/own-server.md](docs/own-server.md).

GitHub Actions + GitHub Pages (no server at all):

```yaml
- uses: oxisoft/fdroid-kit/.github/actions/publish@v0.1.19
  env:
    FDROID_KEYSTORE_B64: ${{ secrets.FDROID_KEYSTORE_B64 }}
    FDROID_KEYSTORE_PASS: ${{ secrets.FDROID_KEYSTORE_PASS }}
  with: { package: com.example.app, version-code: "42", version-name: "1.4.0", source: file, apk: app-release.apk }
```

The index key exists only under `$RUNNER_TEMP` (umask 077) for the job and is shredded in an
`if: always()` step; APKs are restored from the live site, so they never go into git. Then
`actions/deploy-pages`. Both actions take `source: none` to refresh the index after a
metadata edit without a new APK (`package` may stay empty). Setup and limits: [docs/github-pages.md](docs/github-pages.md); a live
demo: [oxisoft/fdroid-kit-example](https://github.com/oxisoft/fdroid-kit-example).
GitLab CI + GitLab Pages: copy [`examples/gitlab-pages.gitlab-ci.yml`](examples/gitlab-pages.gitlab-ci.yml)
to `.gitlab-ci.yml`; the key comes from masked CI/CD variables, the `pages` job publishes, a
pipeline schedule runs doctor ([docs/gitlab.md](docs/gitlab.md)).
Codeberg Pages, Cloudflare Pages, Netlify or an S3/R2 bucket instead: the action leaves the finished
tree in `$FDROIDKIT_PAGES`, upload it from the next step ([docs/static-hosts.md](docs/static-hosts.md)).

### Scheduled health check of your own repo

The `doctor` action runs the audit on a schedule; a failed check turns the run red, and GitHub
or Gitea mails you before your users notice a broken certificate, a stale CDN index or a
missing pin. Read only, no secrets, no checkout needed.

```yaml
on:
  schedule: [{ cron: "17 6 * * 1" }]
  workflow_dispatch:
jobs:
  doctor:
    runs-on: ubuntu-latest
    steps:
      - uses: oxisoft/fdroid-kit/.github/actions/doctor@v0.1.19
        with: { url: https://fdroid.example.com/fdroid/repo }
```

Gitea / Forgejo: `uses: https://github.com/oxisoft/fdroid-kit/actions/doctor@v0.1.19` on any runner
with Python 3.10+. Inputs: `url`, `repo-path` (adds the pin and version checks), `site-url`,
`all-versions`, `apk-scan`, `upstream` (with `play-sa-file`, `play-track`), `fail-on-warn`; outputs `report` (JSON path) and `ok`. The GitHub
action also writes a job summary and uploads the JSON as an artifact.
Full workflow: [examples/doctor-weekly.yml](examples/doctor-weekly.yml).

The kit itself runs the same check weekly ([canary.yml](.github/workflows/canary.yml)) against
its live users, plus its test suite, a real aapt2 + apksigner parse (one key and a rotated key)
and an end to end publish with the newest fdroidserver and Android build-tools, so an upstream
format change breaks the canary, not your release.

Full examples in [examples/](examples/).

## Docs

Also online at [oxisoft.github.io/fdroid-kit](https://oxisoft.github.io/fdroid-kit/).

- [Signing model](docs/signing-model.md): the app key is never in the kit, the index key is the only secret.
- [The index key](docs/index-key.md): back it up, prove the backup with `key-check`, and what to do after a loss or a leak.
- [Play automatic protection](docs/play-protection.md)
- [Setup traps](docs/setup-traps.md)
- [Own server](docs/own-server.md): nginx + rsync deploy + a Gitea / Forgejo release job, the kit's default setup.
- [GitHub Pages](docs/github-pages.md): repo on a hosted runner + Pages, key from secrets.
- [GitLab Pages](docs/gitlab.md): the same on GitLab CI, key from masked CI/CD variables, scheduled doctor.
- [Other static hosts](docs/static-hosts.md): Codeberg Pages, Cloudflare Pages, Netlify, S3/R2 buckets, with each host's limits.
- [doctor](docs/doctor.md): what each live check reads and how to fix a failure.
- [Migrating](docs/migrating.md): move a hand-run fdroidserver repo to the kit and keep its index key.
- [Retiring an app](docs/retiring-apps.md): take an app out of the repo with `remove-app`, and what its users see.
- [Developer verification](docs/developer-verification.md): Google's 2027 developer verification and how an own F-Droid repo stays installable.

## Roadmap

- v0.1: `publish` (Play and file sources), `site` + `verify`, `init`, `add-app`, both actions.
- v0.1.1: `doctor` (live repo audit), Obtainium link.
- v0.1.2: GitHub Release source with self-signed pins (`--source github-release`, `add-app --from-github`).
- v0.1.3: fix for rotated Play signing keys on build-tools 37.
- v0.1.4: translated listings on the landing page (`site.locales`, `add-app --locale`).
- v0.1.5: `refresh` (metadata-only changes reach the live index), `restore`, `source: none` in both actions.
- v0.1.6: reusable doctor action (GitHub + Gitea) for a scheduled audit, weekly canary against the newest upstream tools, community files and a migration guide.
- v0.1.7: `doctor --budget` (storage against the GitHub Pages 1 GB limit or any size, `archive_older` projection), `budget` input on both doctor actions.
- v0.1.8: per-app `title_badge` (status badge after the name, validated colour, contrast text, CSP-safe classes), `site.badges` from a JSON file.
- v0.1.9: `$appdata` (per-app JSON for a custom template) and `data-app` on every row.
- v0.1.10: `site.base_css: false` (site.css carries only the title badge rules, for a custom template with its own theme).
- v0.1.11: install hints that work (the git URL with the extra; fdroidkit is not on PyPI), plus a guard test against bare PyPI hints.
- v0.1.12: keys stay out of git (`publish`/`refresh` refuse an index key or passphrase in the work tree), `secrets-scan` over the whole history, and a guide for Codeberg Pages, Cloudflare Pages, Netlify and S3/R2.
- v0.1.13: `remove-app` (retire an app: metadata, pins, APKs, config entries, re-index, deploy, read back that it is gone) and the "Retiring an app" guide.
- v0.1.14: GitLab CI + GitLab Pages pipeline (publish, refresh, live read-back, scheduled doctor), `doctor --budget gitlab-pages`.
- v0.1.15: `key-check` (restore drill: the backup keystore opens, signs and is the key behind the live index) and the index key backup/recovery guide.
- v0.1.16: a website link per app row on the landing page (from the app's `WebSite` metadata).
- v0.1.17: the [own server guide](docs/own-server.md), nginx example fix (`index-v2.json` and `entry.jar` were served as `application/octet-stream`), docs sitemap `lastmod` and IndexNow.
- v0.1.18: doctor `index-cert` rows (index signing certificate validity end, key size, signature algorithm) and the same facts in `key-check`.
- v0.1.19: `doctor --upstream` (warns when a GitHub Release or the Play track has a newer versionCode than the live repo, with the catch-up command).

## In production

Extracted from [fdroid.oxisoft.io](https://fdroid.oxisoft.io), the F-Droid repo of
[OxiSoft](https://oxisoft.io)'s apps, which runs on this kit (Play-signed APKs published from
each app's release job on a Gitea runner). The GitHub Pages variant runs in
[oxisoft/fdroid-kit-example](https://github.com/oxisoft/fdroid-kit-example).

## Related

- **[OxiLytics](https://oxilytics.com/)**: self-hosted analytics for App Store and Google Play
  (downloads, crashes, ratings and reviews), MIT licensed. Also for app publishers.

## Development

```
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]' && .venv/bin/pytest
```

Source: [github.com/oxisoft/fdroid-kit](https://github.com/oxisoft/fdroid-kit). Issues and pull requests
are welcome on GitHub: see [CONTRIBUTING.md](CONTRIBUTING.md) (setup, fixture rules, PR checklist).
Found a key handling or secrets problem? Report it privately, see [SECURITY.md](SECURITY.md).

## License

MIT, see [LICENSE](LICENSE).
