# Retiring an app

An app leaves your repo when you stop it, when it moves to F-Droid main or another repo, or when
it gets a new package name (a new application id is a new app for Android). `fdroidkit remove-app`
takes it out in one step and checks that it is really gone.

## What users see

- The app **stays installed** on every phone that has it. Nothing is uninstalled.
- It gets **no more updates** from your repo. The F-Droid client shows it as installed, but no
  longer in any repo it knows (or only in the other repo, if you moved it there). Obtainium
  finds no newer version for it any more.
- New users can no longer find or install it from your repo or your landing page.

So ship one **last release before you remove it** that tells users where the app lives now (or
that it ends), for example a notice on start with a link. After the removal you cannot reach
them through an update anymore.

A renamed package is a new app: publish the new one first (`add-app` + `publish`), let the last
release of the old one point to it, then remove the old one. Register the new package name with its
signing key for Google's [Android developer verification](developer-verification.md) before that
last release goes out, or the link sends users to an app their phone may refuse to install.

## Remove it

Look first. `--dry-run` lists every file and config entry it would delete and changes nothing:

```
fdroidkit --repo /srv/fdroid remove-app com.example.old --dry-run
```

It deletes:

- `metadata/<pkg>.yml` (with it the signer pins, `AllowedAPKSigningKeys`) and `metadata/<pkg>/`
  (translated listings, screenshots)
- the app's APKs in `repo/` with their signature files, and the graphics `fdroid update` wrote
  to `repo/<pkg>/`
- its APKs in `archive/`, unless you pass `--keep-archive` (they stay on disk, and on the server
  if your deploy copies `archive/`, but are no longer listed: fdroidserver 2.4.5 logs
  "Ignoring package without metadata" and leaves them out of the index)
- its entries in `fdroidkit.json`: `apps.<pkg>` (GitHub release source) and its badge in
  `site.badges` (inline or in the badges JSON file)
- the launcher icons `fdroid update` extracted (`repo/icons*/<pkg>.<versionCode>.png`) and the
  icon `fdroidkit site` copied to `site/appicons/`

Another package that only shares the prefix (`com.example.old_pro`) is never touched.

Then it runs the same steps as `refresh`: `fdroid update`, your `--after-update` hooks,
`fdroid deploy`, `--rsync-site`. At the end it reads the live repo back: the live `index-v2.json`
must carry the new timestamp and **no longer list the package**, and the landing page must not
show it any more, both the local `site/` and the live page at `site.site_url` (if set). Anything
left fails the command with what is still there.

```
fdroidkit --repo /srv/fdroid remove-app com.example.old \
  --after-update "fdroidkit site" --rsync-site host:/var/www/fdroid/
```

Pass `--after-update "fdroidkit site"` whenever you have a landing page: without a re-render the
old page still lists the app and the command stops there.

## Guards

- An unknown package (no metadata and no APK) is refused, so a typo deletes nothing.
- Before anything is deleted, it checks every **other** published app still has its APK in
  `repo/` or `archive/`, the same guard as `refresh`: otherwise the re-index would drop those
  apps too. On hosts that keep no APKs in git, run `fdroidkit restore` first.
- The key guards of `publish` and `refresh` apply (no index key or passphrase in the work tree),
  and the `fdroid` binary, `config.yml` environment variables and the live URL are checked before
  the first file goes.

## In CI

There is no action input for it: a removal is rare and worth doing by hand once. If your repo
only lives in CI, add a manual workflow and commit the changed tree afterwards:

```yaml
on:
  workflow_dispatch:
    inputs:
      package: {description: "application id to remove", required: true}
jobs:
  remove:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      # index key setup as in your publish workflow (docs/github-pages.md)
      - run: pip install "fdroidkit[site] @ git+https://github.com/oxisoft/fdroid-kit@v0.1.19" fdroidserver
      - run: fdroidkit --repo fdroid restore      # Pages: APKs are not in git
      - run: fdroidkit --repo fdroid remove-app "${{ inputs.package }}" --after-update "fdroidkit site" --no-deploy --no-readback
        env:
          FDROID_KEYSTORE_PASS: ${{ secrets.FDROID_KEYSTORE_PASS }}
      # then ship repo/ + site/ as you do on publish, commit metadata/ and fdroidkit.json,
      # and run `fdroidkit doctor` once the deploy is live
```

With `--no-deploy --no-readback` the live check is yours: `fdroidkit doctor --url <repo URL>`
after the deploy shows the remaining apps only. `doctor --repo` does not complain about the
removed app: its metadata is gone and the live index no longer lists it.
