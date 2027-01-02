# doctor: audit a live repo

```
fdroidkit doctor --url https://fdroid.example.com/fdroid/repo
fdroidkit doctor --repo /srv/fdroid            # URL from repo_url in config.yml
fdroidkit doctor --url ... --repo /srv/fdroid --json
fdroidkit doctor --url https://you.github.io/fdroid/fdroid/repo --budget github-pages
fdroidkit doctor --repo /srv/fdroid --upstream --play-sa-file sa.json   # is anything stuck upstream?
```

`doctor` reads what your users' F-Droid clients read. Run it after every deploy, from a cron job,
or in CI after `publish`. Without `--repo` it needs nothing but the URL; with `--repo` it also
compares the live repo with your working tree.

## The checks

- **tls**: the repo host (and the landing host, when different) presents a certificate the system
  trusts, valid for more than 14 days. F-Droid clients refuse a broken certificate silently.
- **index / entry.jar**: `jarsigner -verify` accepts the jar (a warning when no JDK is installed);
  its signer is the repo key every other check compares with.
- **index / index-v2.json**: the served file has the SHA-256 that the signed entry.json inside
  entry.jar names. A mismatch means a stale CDN copy or a half-finished upload: clients reject it.
- **index / index-v1.jar**: signed by the same key. Missing is a warning (clients before F-Droid
  1.17 cannot read the repo).
- **index-cert / validity, key, signature**: the certificate that signs entry.jar. Expired is a
  failure, less than 365 days left a warning; an RSA or DSA key under 2048 bits and a SHA1 or MD5
  signature are warnings. A key made by `fdroid init` (10000 days, RSA 4096, SHA-256) shows three
  ok rows and needs nothing. An index key cannot be renewed in place: a weak or expiring one means
  planning a new repo and moving users over ([the index key guide](index-key.md#after-a-loss-or-a-leak)).
- **freshness**: when the index was signed. Older than 90 days is a warning, never a failure: a
  quiet repo is not a broken one. The version check below catches a deploy that did not land.
- **landing / fingerprint**: every SHA-256 printed on the landing page equals the repo key, and
  there is at least one.
- **landing / add-repo link**: the link (`https://...?fingerprint=` or `fdroidrepos://`) points at
  this repo URL with the repo key.
- **landing / qr.svg**: when the page shows it, it encodes exactly that link (needs the `site`
  extra, `pip install "fdroidkit[site] @ git+https://github.com/oxisoft/fdroid-kit@v0.1.19"`, else skipped).
- **signer**: with `--repo`, every signer of every served version is pinned under
  `AllowedAPKSigningKeys` in `metadata/<app>.yml` (a rotated Play key needs both pins). Without
  `--repo`, a signer change between versions is a warning. Signers come from the signed index.
- **pairip**: the newest APK of each app has no `com.pairip` classes (Play automatic protection
  shows a licence wall outside Play, see [play-protection.md](play-protection.md)). Only the dex
  entries are fetched, with HTTP Range requests; a host without range support costs one full
  download. `--all-versions` scans every served APK, `--no-apk` skips the scan.
- **version**: with `--repo`, the live versionCode is not behind `CurrentVersionCode` in the
  metadata or the local `repo/index-v2.json`. An app in the local index but not live fails (not
  deployed); metadata with no APK yet is a warning.

- **storage / total**: the bytes of every APK the signed `index-v2.json` of `repo/` and of
  `archive/` list (their `file.size`, nothing is downloaded). The archive counts only when it is
  served next to the repo (`.../archive`), signed by the repo key and its index matches its
  entry.jar; otherwise a **storage / archive** warning says why it was left out. The detail names
  the three biggest apps. Without `--budget` this is information only.
- **storage / projected**: with `--repo` and a budget, `archive_older` from `config.yml` (3 when
  unset) times the newest APK of every app, which is what `repo/` holds once each app has that
  many releases. A warning when it passes 80% of the budget while today is still fine, with the
  largest `archive_older` that stays under it.

- **upstream** (only with `--upstream`, see below): the upstream has no newer build than the
  live repo.

## Upstream lag

The kit's promise is that your Play or GitHub builds land in your F-Droid repo. When a publish
fails or nobody runs it, the repo stays healthy and silently old. `--upstream` compares the
newest served versionCode of each app with where the builds come from:

- **GitHub Releases**: every app with a stored source in `fdroidkit.json` of `--repo`
  (`apps.<package>.source`, written by `add-app --from-github`). The same release `publish`
  takes: the stored tag, else the latest non-prerelease. The versionCode comes from a `+N`
  build suffix on the tag (`v1.4.0+42`), else from the one asset matching the stored glob named
  `..._N.apk` or `...-N.apk`; with neither, the tag is compared with the served versionName as
  dotted numbers, and a tag that is not a version (`nightly`) is a skip. Nothing is downloaded.
  `$GITHUB_TOKEN` (or the source's `token: {env: NAME}`) is sent when set; public repos work
  without it. No `--repo` = one skip row.
- **Google Play**, only with `--play-sa-file` or `$PLAY_SA_FILE` (needs the `play` extra): the
  highest versionCode live on `--play-track` (default `production`; a staged rollout counts, a
  draft or halted release does not), for every served app without a GitHub source. It is read
  in a throwaway edit that is deleted again; nothing is committed. Without a service account,
  one skip row.

Per app: **ok** when the live repo is level or ahead, **warn** `behind upstream: live N, <source>
M; run: fdroidkit publish ...` with the command that catches up, **skip** with the reason on any
API error (rate limit, app not in the Play account, network). A lag is never a failure: the repo
still works for your users, it is just old. The check is opt-in so a default run makes no calls
to GitHub or Google. On the doctor action: `upstream: true`, plus `play-sa-file` for Play.

## Storage budget

`--budget` takes a host name or a size:

- `github-pages`: 1,000,000,000 bytes. GitHub: "Published GitHub Pages sites may be no larger
  than 1 GB" ([GitHub Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)).
  1 GB is read as 10^9 bytes, the stricter reading.
- `gitlab-pages`: 1,000,000,000 bytes, the GitLab.com maximum Pages site size (1 GB, set by the
  maximum artifact size; [GitLab.com settings](https://docs.gitlab.com/user/gitlab_com/#gitlab-pages)).
  A self-managed GitLab has its own limit: give it as a size.
- a byte count (`750000000`), or `500M`, `2G`, `1.5GB` (decimal) and `1GiB` (binary).

Under 80% is ok, from 80% a warning, from 100% a failure. Only APKs are counted: the index files,
icons, screenshots and the landing page come on top, usually a few MB.

How to bring the total down:

- lower `archive_older` in `config.yml`: it is the number of versions per app kept in `repo/`
  before older ones move to `archive/`. The total grows with it for every app at once.
- drop old versions from `archive/` (delete the APKs, run `fdroid update`), or stop serving the
  archive (`archive_older: 0` keeps every version in `repo/`, which is worse, not better).
- move big apps to a host without a site limit ([your own server](own-server.md), the Gitea action).

On GitHub Pages with the kit's action the archive does not grow: the restore step brings back
only what the current index lists, so steady state is `archive_older` versions per app. The
`projected` line computes exactly that.

## Exit status

0 nothing failed (warnings allowed), 1 at least one check failed, 3 the repo could not be read
(no entry.jar at the URL: the URL must end in `/repo`).

## JSON

`--json` prints `{"url", "site", "ok", "counts": {ok, warn, fail, skip}, "checks": [{name,
subject, status, detail}], "storage": {...}}` for monitoring. `storage` holds `total_bytes`,
`repo_bytes`, `archive_bytes`, `apks`, `archive` (whether the archive was counted), `budget`,
`budget_bytes`, `percent`, `archive_older` and `projected_bytes` (with `--repo`), and `apps`:
one entry per app, biggest first, with `package`, `bytes`, `versions`, `repo_bytes`,
`archive_bytes`, so you see which app to trim.

Exit status 2 means a `--budget` value it could not read.

## What doctor cannot see: your key backup

doctor proves the live index is signed by the key users pinned, but not that you could sign it
again if the working key were gone. Pair it with the restore drill: `fdroidkit key-check
--keystore <backup>` against the same URL, when you make a backup and once a year. See
[The index key](index-key.md).
