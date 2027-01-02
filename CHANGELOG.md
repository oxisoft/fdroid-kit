# Changelog

## 0.1.19 (2027-01-02)

- **`doctor --upstream`**: warns when a GitHub Release (sources stored in `fdroidkit.json`) or the
  Play track (`--play-sa-file` / `$PLAY_SA_FILE`, `--play-track`) has a newer versionCode than the
  live repo, with the publish command that catches up. API errors are skips, never failures.
  Opt-in, so a default run stays offline from GitHub and Google. The doctor actions get `upstream`,
  `play-sa-file` and `play-track` inputs.

## 0.1.18 (2027-01-01)

- **doctor `index-cert` rows**: the certificate that signs `entry.jar` is now checked itself:
  validity end (failure when expired, warning under 365 days), public key size (warning for RSA or
  DSA under 2048 bits) and signature algorithm (warning for SHA1/MD5). It comes from the same
  keytool call that reads the fingerprint. An index key cannot be renewed in place, so a repo owner
  sees early when a new repo has to be planned.
- **`fdroidkit key-check`** prints the same certificate facts for the keystore it drilled, after the
  OK. Warnings there do not change the exit code.

## 0.1.17 (2026-12-30)

- **Docs:** new guide [Own server](docs/own-server.md) for the kit's default setup: layout,
  `serverwebroot` over an ssh alias, how `fdroid deploy` orders the rsync, nginx, the umask 403
  trap, publish/refresh/remove-app with `--rsync-site`, the Gitea / Forgejo action and a weekly
  doctor. Linked from the README, setup traps, static hosts, GitHub Pages, doctor and alternatives.
- **Fix (example):** `examples/nginx-fdroid.conf` used a `types { }` block in `/fdroid/`, which
  replaced nginx's MIME map there: `index-v2.json` and `entry.jar` were served as
  `application/octet-stream`. The APK type is now set with `default_type`; read back on nginx
  1.30.9. Also adds the port 80 to https redirect.
- **Docs:** the docs site's sitemap.xml now carries a `<lastmod>` per page, the date of the last
  commit touching that page's source, so search engines see which guides are new or changed.
- **Docs:** each docs deploy now notifies IndexNow (Bing, Yandex, Seznam, Naver; Bing also feeds
  DuckDuckGo and ChatGPT search) with the site's pages. The key file is published at the site root.

## 0.1.16 (2026-12-19)

- **Website link per app row.** When an app's metadata has a `WebSite` (http or https), its row on
  the landing page carries a plain "<App> website" link next to Download APK, so the app's own
  site is reachable without the detail dialog's script and by crawlers. Class `applink site`.

## 0.1.15 (2026-12-18)

- **`fdroidkit key-check`**: the restore drill for the index key. It proves a keystore (your
  backup) opens with its passphrase, holds a private key that signs, and is the key behind the
  live `entry.jar` (or a local `repo/entry.jar`). Exit 1 with its own reason for a missing file,
  wrong passphrase, wrong alias, a certificate-only entry or a different key; the passphrase never
  reaches a command line or the output.
- **Index key guide.** [docs/index-key.md](docs/index-key.md): index key vs app signing key,
  backup rules, the drill, and what to do after a loss or a leak. `init`'s backup reminder links it.

## 0.1.14 (2026-12-17)

- **GitLab CI + GitLab Pages.** [examples/gitlab-pages.gitlab-ci.yml](examples/gitlab-pages.gitlab-ci.yml)
  publishes an APK or refreshes the index from Run pipeline (or a trigger), deploys the landing
  page and the repo to Pages, reads the live repo back, and runs `doctor` on a pipeline schedule.
  The index key comes from masked, protected CI/CD variables and lives only in a temp dir outside
  the checkout. It warns when `repo_url` is not the project's Pages URL (unique domains).
  Guide: [docs/gitlab.md](docs/gitlab.md).
- **`doctor --budget gitlab-pages`**: the 1 GB GitLab.com Pages site limit.

## 0.1.13 (2026-12-17)

- **`fdroidkit remove-app <pkg>`** retires an app: it deletes the app's metadata (and with it the
  signer pins), listings, APKs and signature files in `repo/` (and `archive/` unless
  `--keep-archive`), the graphics `fdroid update` wrote, and its `fdroidkit.json` entries, then
  re-indexes and deploys like `refresh` and reads back that the live index and the landing page
  no longer list it. `--dry-run` lists every path; an unknown package is refused, and so is a
  tree where another app lost its APK (the re-index would drop it too).
- **Retiring an app guide.** [docs/retiring-apps.md](docs/retiring-apps.md): what installed users
  see, the last release that points them on, renamed packages, and a manual CI workflow.

## 0.1.12 (2026-12-16)

- **Keys stay out of git.** `publish` and `refresh` now refuse to start when the index keystore
  from `config.yml`, or any key or passphrase file in the repo, sits inside a git work tree, and
  when a committed `config.yml` holds a literal passphrase. They print the fix. `--allow-key-in-tree`
  (unsafe) accepts only a key that is ignored by git; a tracked or unignored one is always refused.
- **`fdroidkit secrets-scan`** checks every commit on every branch and tag for keystores (by name
  and by content, so a renamed key is found), passphrase files and `config.yml` versions with a
  literal passphrase, and exits 1 with the commits. Run it before your first push.
- **Static hosts guide.** [docs/static-hosts.md](docs/static-hosts.md) covers Codeberg Pages,
  Cloudflare Pages (25 MiB per file), Netlify and S3/R2 for the published repo.

## 0.1.11 (2026-12-10)

- **Install hints that work.** fdroidkit is not on PyPI, yet some error messages and docs told you to
  install the `play` or `site` extra by package name alone, which fails ("No matching distribution")
  and would install a stranger's package if anyone took the name. Docs now give the git URL with
  the extra (`pip install "fdroidkit[play] @ git+https://github.com/oxisoft/fdroid-kit@v0.1.11"`),
  runtime messages name the missing extra and point to README Install, and a test fails on any
  bare PyPI install hint in the repo.

## 0.1.10 (2026-11-25)

- **Bring your own theme.** `site.base_css: false` makes the generated site.css hold only the
  title badge rules (the `.tbadge` base and one class per colour). A custom template links it
  first and its own stylesheet after it, and the kit's body font, card and row spacing no longer
  leak into the page. Any value other than true or false stops `site` with a clear error. The
  default stays `true`: the full stylesheet, unchanged.

## 0.1.9 (2026-11-25)

- **App data for custom templates.** A custom `template` can place `$appdata`: one JSON object
  keyed by applicationId with each app's name, summary, description paragraphs, icon, APK,
  website, screenshots, category, tags, title badge (with its generated CSS class) and Obtainium
  link, paths relative to the page (subpages of other locales included). Put it in a
  `<script type="application/json">` element and a same-origin script can build an app details
  dialog without breaking the strict CSP. Every `<` is written as `\u003c`, so a hostile app name
  cannot close the element.
- Every app row now carries `data-app="<applicationId>"` for such scripts.

## 0.1.8 (2026-11-25)

- **Title badges.** `site.badges.<app>.title_badge` puts a status badge (BETA, ALPHA,
  ARCHIVED...) right after the app name: `{"text": "BETA", "color": "#FF6A00"}` or just
  `"BETA"` (colour defaults to `accent`). The colour must be `#RGB` or `#RRGGBB`, anything else
  stops `site` with a clear error. The text colour picks dark or light by WCAG contrast. Each
  colour becomes a generated class in site.css, never an inline `style=`, so the strict CSP holds.
- **Badges from a file.** `site.badges` may be a path to a JSON file relative to the repo, in the
  same shape (`applicationId` -> `category`, `tags`, `title_badge`; keys starting with `_` are
  comments). A hand-kept `app_tags.json` from an older landing page script loads unchanged.
- Tags were already written to each app's JSON-LD `keywords`; now covered by a test.

## 0.1.7 (2026-11-23)

- **`doctor` checks the storage budget.** It sums the APK sizes that the signed indexes of
  `repo/` and `archive/` list (no download) and compares them with `--budget`: `github-pages`
  (the 1 GB Pages site limit), a byte count, or `500M` / `2G`. Warning from 80%, failure from
  100%; without a budget only the total is reported. With `--repo` it also reads
  `archive_older` and warns when the steady state (every app holding that many versions) would
  pass the budget, naming the `archive_older` that fits. `--json` carries a `storage` block with
  the biggest apps first, the job summary shows them as a table, and both doctor actions take a
  `budget` input. On the demo repo: 434 MB today, about 1.3 GB at `archive_older: 3`.

## 0.1.6 (2026-11-23)

- **Community health files and a migration guide.** `CONTRIBUTING.md` (dev setup, fixture and
  no-real-keys rules, PR checklist), `SECURITY.md` (private reports via GitHub security
  advisories; scope: index key handling, secrets in the actions, check bypasses), issue forms
  (bug report asks for the fdroidkit and fdroidserver versions and `doctor --json`) and a PR
  template. `docs/migrating.md` moves a hand-run fdroidserver repo to the kit and keeps its index
  key, tested end to end on a repo made with `fdroid init`. `docs/signing-model.md` no longer
  claims a keystore-in-tree guard that `publish` does not have.

- **`doctor` as a reusable action, for a scheduled audit of your own repo.**
  `.github/actions/doctor` (GitHub: job summary, JSON report artifact, annotations) and
  `actions/doctor` (Gitea / Forgejo) run `fdroidkit doctor` and fail the run on a failed check
  (`fail-on-warn` for warnings too). Read only, no secrets. Example:
  `examples/doctor-weekly.yml`.
- **Weekly canary against the newest upstream tools.** `canary.yml` installs the newest
  fdroidserver from PyPI and the newest Android build-tools, runs the tests, builds and signs a
  real APK (one key, then a rotated key with a v3.1 lineage) to check the signer parser against
  the real apksigner, publishes it end to end through the real `fdroid update`, and runs doctor on
  fdroid.oxisoft.io and the fdroid-kit-example demo. build-tools 37 broke signer parsing once
  (0.1.3) and was found by a release; now a red canary finds it first.

## 0.1.5 (2026-11-21)

- **`fdroidkit refresh`: metadata-only changes reach the live index.** A new translation, an
  edited description or new screenshots used to stay invisible until some app shipped a new
  APK, because `publish` refuses a duplicate versionCode and was the only path that ran
  `fdroid update` + deploy. `refresh` rebuilds the index, runs the site hooks, deploys and reads
  the new index timestamp back from the live repo; no APK added, no version bump. It refuses to
  run when a published app has no APK locally (the new index would drop it); `--restore` fetches
  the missing APKs from the live index first.
- `fdroidkit restore`: just the download step, now shared with the GitHub Pages action.
- Both actions take `source: none` for a refresh; `package` is optional then.

## 0.1.4 (2026-11-21)

- **Translated listings on the landing page.** `site.locales` in `fdroidkit.json` (default
  `["en-US"]`, so existing sites do not change) renders one page per extra language (`/pl/`,
  `/ru/`) from the localized names, summaries and descriptions in the signed index, with
  `html lang`, canonical, `hreflang` + `x-default`, a no-script language switcher and every page
  in sitemap.xml. Missing fields fall back per field: same language other region, then en-US.
  `verify` checks the fingerprints on every page.
- `add-app --locale xx` (repeatable) scaffolds `metadata/<package>/<xx>/`; alone it adds a
  language to an app that is already set up.

## 0.1.3 (2026-11-21)

- **Fix: rotated Play signing keys on Android build-tools 37.** After a key rotation apksigner 37
  prints `V3.1 Signer: (minSdkVersion=33, ...) certificate ...`, with the colon before the SDK
  range. 0.1.2 and earlier did not match that line, so `publish` refused such APKs with
  "apksigner reported no signer" on GitHub's runners (build-tools 37). Found publishing Habit
  Observer into the demo; tests now carry the verbatim output.

## 0.1.2 (2026-11-21)

- **GitHub Release source** for apps you sign yourself (IzzyOnDroid style):
  `fdroidkit publish <package> --source github-release --github-repo owner/name [--asset GLOB]
  [--tag TAG]` downloads the release APK (latest non-prerelease by default), reads versionCode and
  versionName from it, refuses a downgrade or duplicate, checks identity, the pinned signer and
  pairip, then publishes like the other sources. `add-app --from-github owner/name` pins the
  self-signed signer from the release APK and saves the source in `fdroidkit.json`
  (`apps.<package>.source`), so later publishes need only the package. Optional token via
  `{"env": NAME}` (default `$GITHUB_TOKEN`), never required for public repos.
- Both actions take `source: github-release` with `github-repo`, `asset` and `tag` inputs;
  `version-code` and `version-name` are optional for that source.
- Docs: GitHub Pages limits for big APKs (the 100 MB file limit is git only; the 1 GB site cap,
  10 minute deploy and 100 GB/month bandwidth are what count). Actions and examples pin `@v0.1.2`.

## 0.1.1 (2026-11-20)

- **Add to Obtainium** on the landing page: every app gets a link that imports it into
  [Obtainium](https://obtainium.imranr.dev/) with the F-Droid third-party repo source and the
  app id preset (`obtainium://app/<config>`, per the Obtainium deep link docs), plus a one-line
  note under the add-repo QR. `site.obtainium` in fdroidkit.json: `"direct"` (default, no third
  party), `"redirect"` (Obtainium's redirect page, which offers to install Obtainium) or `false`.
- **`fdroidkit doctor`**: one command that audits a live repo: TLS expiry, entry.jar signature,
  index-v2.json vs the signed entry.json, index-v1.jar signer, index age, landing page
  fingerprints, add-repo link and QR, signer pins (with `--repo`), Play automatic protection in
  the newest APK of each app (HTTP Range, no full download) and versionCode lag. Table or
  `--json`, exit 1 on any failure.
- Node 24 ready: the GitHub action and examples use `actions/setup-python@v7`,
  `actions/checkout@v7`, `actions/upload-pages-artifact@v5` (with `include-hidden-files`, so
  `.nojekyll` still ships) and `actions/deploy-pages@v5`. GitHub deprecated the Node 20 versions.

## 0.1.0 (2026-11-19)

First release. Everything you need to run an F-Droid repo for apps that are also on Google Play:

- Five commands: `init` (index key + a secret-free `config.yml`), `add-app` (metadata + Play
  signer pin), `publish` (Play or file source, hard checks, update, deploy, live read-back),
  `site` (landing page with fingerprint and add-repo QR from the signed index) and `verify`.
- Two CI targets: a Gitea / Forgejo composite action for your own server, and a GitHub Actions
  + GitHub Pages action that needs no server at all.
- Pin actions to `@v0.1.0`; the docs and examples do.

Details of the work that went in:
- **GitHub Actions + GitHub Pages target** (`.github/actions/publish`): index key from the
  `FDROID_KEYSTORE_B64` / `FDROID_KEYSTORE_PASS` secrets, written under `$RUNNER_TEMP` with umask 077
  and shredded in an `if: always()` step; APKs restored from the live index (none in git); landing
  page rendered and verified; Pages artifact uploaded. `examples/github-pages.yml` publishes,
  deploys and checks the live site; demo at oxisoft/fdroid-kit-example. Kit CI runs the action on a
  fixture. `publish --no-deploy` for hosts that take an artifact.
- Signer parsing understands Android build-tools 37 (`V3.0 Signer: certificate ...`; found on the
  GitHub runner, which ships 37.0.0): before, every APK was refused with "no signer".
- `site` with a relative `--repo` no longer fails its own check ("NO fingerprint found"): it
  scanned `<repo>/<repo>/site`.
- `verify` compares the QR by its modules, not bytes: the same QR serialises differently on
  Python 3.12 and 3.13, so a page built on one failed the live check run on the other.
- **Gitea / Forgejo action works** (`actions/gitea`): installs fdroidkit from the action's own
  checkout into a throwaway venv and runs `publish` with every option as an input. Secrets only as
  env: `PLAY_SA_JSON` goes to a 0600 temp file that is removed afterwards. Kit CI runs it on a
  fixture repo (dry run, then a publish with the stand-in fdroid).
- **`init` and `add-app` work**. `init` creates the index key with keytool (passphrase only from
  an environment variable, never argv or a prompt) and a `config.yml` with `{env: NAME}`
  passphrases, so it can be committed; repo and archive icons land where fdroidserver reads them.
  `add-app --discover-signer` pins the signer read from a real APK after an identity, Play
  signer (`O=Google Inc.`) and pairip check; `--pin` adds a rotated key without touching the rest.
- `publish` stops before `fdroid update` when config.yml reads an unset environment variable
  (fdroidserver would crash with a TypeError deep in keytool).
- **`site` and `verify` work**: a neutral, CSP-clean landing page from the signed index
  (index-v2.json is refused unless entry.json vouches for it), fingerprint and add-repo QR (SVG)
  from the certificate that signed entry.jar, brand via `fdroidkit.json`, llms.txt, sitemap,
  JSON-LD. `verify` checks every printed fingerprint and the QR against the local or live key.
- **`publish` works** (`--source play|file`, `--dry-run`): ported from the script that ships
  OxiSoft's apps to fdroid.oxisoft.io, every path a parameter. Play source waits for Play to
  generate the universal APK. Public files written under umask 022 (a 0600 entry.jar is a 403).
- Fixture tests: generated one-key, rotated-key, pairip and stranger APKs, stand-in aapt2 /
  apksigner / fdroid, deploy into a local web root and read-back over HTTP.

- Repo skeleton (0.0.1, never tagged): package layout, CLI surface (`init`, `add-app`, `publish`, `site`, `verify`),
  APK checks (identity, signer pins incl. rotated keys, versionCode, Play automatic protection)
  with tests, Gitea and GitHub composite actions, docs, examples, CI.
