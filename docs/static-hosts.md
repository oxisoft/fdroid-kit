# F-Droid repo on Codeberg Pages, Cloudflare, Netlify or S3

An F-Droid repository is a folder of static files: a signed `entry.jar`, `index-v2.json`,
`index-v1.jar`, the APKs and some icons. Any host that serves files exactly as uploaded can
serve it. fdroidkit builds that folder (the landing page included); this guide shows how to
ship it to hosts other than your own server ([nginx + rsync, Gitea action](own-server.md))
and [GitHub Pages](github-pages.md).

Status of each recipe, so you know what you are copying:

- **Tree build and doctor check:** the same code that runs the GitHub Pages demo every week.
- **Codeberg Pages:** facts checked against Codeberg's docs and a live codeberg.page site
  (Range requests answered with 206, see below); the upload snippet is **untested** with a real
  F-Droid repo.
- **Cloudflare Pages, Netlify, S3 and R2:** limits taken from each vendor's docs (December
  2026); snippets **untested**.

Found a mistake or made one of them work? An issue or PR with your doctor output is welcome.

## What every host must do

- **Serve every file byte for byte.** No HTML rewriting, no minifying, no "pretty URL"
  redirect on anything under `fdroid/repo/`. `entry.jar` signs the SHA-256 of
  `index-v2.json`: one changed byte and clients reject the index.
- **Serve the URL in `repo_url` without a redirect.** Set `repo_url` in `fdroid/config.yml`
  to the final address before the first publish (for example
  `https://<user>.codeberg.page/<repo>/fdroid/repo`). Moving a repo later means every user
  adds it again.
- **Upload APKs before the index, delete old APKs last.** If a client fetches a new index
  while the APK it names is still uploading, the install fails. Atomic hosts (Netlify,
  Cloudflare Pages, git-pages) switch the whole site at once; on a bucket you order it
  yourself (see S3 below).
- **Keep the index fresh.** A CDN that keeps serving an old `index-v2.json` next to a new
  `entry.jar` makes doctor report "stale CDN". Short cache times for the three index files
  help where the host lets you set them.
- **Range requests are optional.** Clients and `fdroidkit doctor` use them for APKs when the
  host supports them (doctor then reads only the signature block); without them the APK is
  downloaded in full.
- **Size limits matter more than anywhere else.** A Flutter APK is about 50 MB and the index
  keeps `archive_older` versions of each app. Check the per-file limit and the total before
  you choose a host, and run `fdroidkit doctor --budget <size>` against it.

## Build the tree

The publish action for GitHub Actions builds it already. Whatever `pages` deploy you use, it
leaves the finished tree in `$FDROIDKIT_PAGES` for the later steps of the same job:

```text
$FDROIDKIT_PAGES/
  index.html  qr.svg  ...     landing page (fdroidkit site)
  fdroid/repo/                entry.jar, index-v2.json, index-v1.jar, APKs, icons
  fdroid/archive/             only when archive_older moved versions there
```

So the recipes below are the [GitHub Pages workflow](../examples/github-pages.yml) with the
`deploy` job replaced by an upload step in the `publish` job, right after the
`oxisoft/fdroid-kit/.github/actions/publish` step. Its `restore` step downloads the APKs the
live index lists from `repo_url`, so it works the same on every host and APKs never go into
git.

Without GitHub Actions, build the same tree on your machine:

```sh
fdroidkit --repo fdroid publish com.example.app 42 1.4.0 --source file --apk app-release.apk \
  --no-deploy --no-readback
fdroidkit --repo fdroid site --out site
fdroidkit --repo fdroid verify --site site
rm -rf public && mkdir -p public/fdroid
cp -a fdroid/site/. public/
cp -a fdroid/repo public/fdroid/repo
[ -d fdroid/archive ] && cp -a fdroid/archive public/fdroid/archive
```

A metadata-only change (new translation, screenshots) is
`fdroidkit --repo fdroid refresh --restore --no-deploy --no-readback` instead of `publish`.

Check the live result after every upload:

```sh
fdroidkit doctor --repo fdroid          # url = repo_url from config.yml
fdroidkit --repo fdroid verify --live   # landing page fingerprint = live index key
```

## Codeberg Pages

Codeberg Pages runs [git-pages](https://codeberg.org/git-pages/git-pages) since December 2025
(the old pages server stops serving on 2026-12-31). A site lives at
`https://<user>.codeberg.page/<repo>/` (or `https://<user>.codeberg.page/` for a repo named
`pages`), and custom domains work.

**Upload from GitHub Actions with git-pages-cli (untested).** Create a public repository on
Codeberg with the name you want in the URL (it can stay empty), then an access token under
Settings > Applications with *Read* on user and *Read and write* on repository, and store it as
the GitHub secret `CODEBERG_TOKEN`. After the publish step:

```yaml
      - name: Upload to Codeberg Pages
        env:
          CODEBERG_TOKEN: ${{ secrets.CODEBERG_TOKEN }}
        run: |
          curl -fsSL -o git-pages-cli \
            https://codeberg.org/git-pages/git-pages-cli/releases/download/v1.13.2/git-pages-cli.linux-amd64
          chmod +x git-pages-cli
          ./git-pages-cli "https://<user>.codeberg.page/<repo>/" \
            --token "$CODEBERG_TOKEN" --upload-dir "$FDROIDKIT_PAGES"
```

Newer versions are on the [git-pages-cli release page](https://codeberg.org/git-pages/git-pages-cli/releases).
Do not pass `--pretty-urls`: it adds redirects the repo does not need.

**On Codeberg's own CI** (Forgejo Actions; Codeberg's hosted runners are limited, see its CI docs), the
[git-pages action](https://codeberg.org/git-pages/action) uploads a directory with the
workflow's own token (`source:` = the tree). The kit's Gitea/Forgejo action expects
fdroidserver and the Android build-tools on the runner, so this route suits a self-hosted
runner more than the shared one.

**Pushing to a `pages` branch** with the git-pages webhook works too, but every release adds
its APKs to the git history and Codeberg reviews repositories above 750 MiB of git storage.
If you go this way, push a fresh single-commit branch each time instead of stacking commits.
Git LFS files are not served by the webhook path.

What we saw on a live codeberg.page site: Range requests answer `206` with `Content-Range`,
and responses carry `Cache-Control: max-age=60, stale-while-revalidate=3600`. Cache-Control
cannot be changed through `_headers` on Codeberg (only CORS, CSP, Content-Type and a few
security headers can). The maximum site size on Codeberg is not documented (git-pages itself
defaults to 128 MB in its example config), so expect trouble with big APKs and several
archived versions; ask Codeberg before you put a large repo there. Codeberg is a non-profit
for free/libre projects: an F-Droid repo of your FOSS apps fits, a mirror of someone else's
APKs does not.

## Cloudflare Pages

**One file may be at most 25 MiB.** Most Flutter and many native APKs are bigger, so Cloudflare
Pages fits only repos of small apps. For bigger APKs, Cloudflare's own advice is R2 (see the S3
section); the whole repo goes there, because the index links APKs relative to `repo_url`.

If your APKs fit (untested):

```yaml
      - name: Upload to Cloudflare Pages
        env:
          CLOUDFLARE_API_TOKEN: ${{ secrets.CLOUDFLARE_API_TOKEN }}
          CLOUDFLARE_ACCOUNT_ID: ${{ secrets.CLOUDFLARE_ACCOUNT_ID }}
        run: npx --yes wrangler@4 pages deploy "$FDROIDKIT_PAGES" --project-name my-fdroid --branch main
```

Other limits: 20,000 files per site on the free plan. Deploys are atomic. A `_headers` file in
the tree can shorten caching of the index files:

```text
/fdroid/repo/entry.jar
  Cache-Control: no-cache
/fdroid/repo/index-v2.json
  Cache-Control: no-cache
/fdroid/repo/index-v1.jar
  Cache-Control: no-cache
```

Write it into `$FDROIDKIT_PAGES/_headers` before the upload step. It is not part of the
signed index, so it does not disturb clients.

## Netlify

Deploys are atomic and any file type is served as uploaded. The free plan is credit based:
300 credits a month, 15 per production deploy and 20 per GB of bandwidth, with a hard stop when
they run out. One publish a month leaves about 14 GB of traffic, roughly 280 downloads of a
50 MB APK. Count your downloads before you pick it.

Untested:

```yaml
      - name: Upload to Netlify
        env:
          NETLIFY_AUTH_TOKEN: ${{ secrets.NETLIFY_AUTH_TOKEN }}
          NETLIFY_SITE_ID: ${{ secrets.NETLIFY_SITE_ID }}
        run: npx --yes netlify-cli deploy --dir "$FDROIDKIT_PAGES" --prod --no-build
```

The same `_headers` file as for Cloudflare works on Netlify. Leave "Pretty URLs" off in the
site settings.

## S3, R2, Backblaze B2 and other buckets

A bucket has no size cap that matters here and serves big APKs fine, but it is not atomic:
upload in this order, so no client ever sees an index whose APK is missing (untested):

```yaml
      - name: Upload to the bucket
        env:
          AWS_ACCESS_KEY_ID: ${{ secrets.BUCKET_KEY_ID }}
          AWS_SECRET_ACCESS_KEY: ${{ secrets.BUCKET_SECRET }}
          AWS_DEFAULT_REGION: auto            # R2; your region on AWS
          ENDPOINT: https://<account>.r2.cloudflarestorage.com   # omit on AWS
          DEST: s3://my-fdroid
        run: |
          idx=(--exclude "fdroid/repo/entry.jar" --exclude "fdroid/repo/index-v2.json"
               --exclude "fdroid/repo/index-v1.jar")
          # 1. APKs, icons, index diffs, landing page: new files appear, nothing is removed yet
          aws s3 sync "$FDROIDKIT_PAGES" "$DEST" --endpoint-url "$ENDPOINT" "${idx[@]}"
          # 2. the index, last, with a short cache time
          aws s3 sync "$FDROIDKIT_PAGES/fdroid/repo" "$DEST/fdroid/repo" --endpoint-url "$ENDPOINT" \
            --exclude "*" --include "entry.jar" --include "index-v2.json" --include "index-v1.jar" \
            --cache-control "no-cache"
          # 3. now remove what the new index no longer lists
          aws s3 sync "$FDROIDKIT_PAGES" "$DEST" --endpoint-url "$ENDPOINT" --delete
```

Then serve the bucket over HTTPS on the domain in `repo_url`:

- **AWS S3:** a CloudFront distribution in front of the bucket (S3 website endpoints have no
  HTTPS). Invalidate `/fdroid/repo/*` after step 2, or rely on `no-cache`.
- **Cloudflare R2:** connect a custom domain to the bucket. The `r2.dev` address is rate
  limited and meant for development, not for a repo your users depend on.
- **Backblaze B2 and other S3-compatible stores:** set `ENDPOINT` to the provider's S3 endpoint
  and use its CDN or custom-domain feature for HTTPS.

The landing page needs `index.html` served for `/` (doctor reads the site URL with a trailing
slash): on CloudFront set the default root object; on other stores check that the custom
domain serves index documents, or the landing page check in doctor fails.

## Picking a host

- APKs above 25 MiB: not Cloudflare Pages.
- Many downloads: a bucket behind a CDN, or your own server, before Netlify's free plan.
- FOSS apps, small repo, no account at a big provider: Codeberg Pages.
- Total size near 1 GB: GitHub Pages is out (see [its limits](github-pages.md#limits)); a
  bucket has room.

Whatever you pick, add the [weekly doctor check](doctor.md) pointed at the new URL, so a broken
certificate or a stale index shows up in your CI before your users see it.
