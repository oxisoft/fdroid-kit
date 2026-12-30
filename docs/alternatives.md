# Ways to run your own F-Droid repo

There are four common ways to host your own F-Droid repository: fdroidserver by hand, repomaker,
a GitHub Actions template, or fdroid-kit. All four end in the same thing, a signed index plus
APKs on a web server, and three of them use fdroidserver underneath. They differ in who runs the
commands, where the index key lives and which APKs they expect. This page compares them so you can
pick one, including when fdroid-kit is the wrong choice.

Facts checked 2026-12-29 against each project's own repository and docs (sources linked per
section).

## fdroidserver by hand

- **What it is:** the official F-Droid server tools. You run `fdroid init` once to create the
  repo key, drop APKs into `repo/`, run `fdroid update` to write the signed index, then publish the
  folder to any HTTPS server (or `fdroid deploy`). This is the method the F-Droid docs describe in
  [Setup an F-Droid App Repo](https://f-droid.org/en/docs/Setup_an_F-Droid_App_Repo/).
- **Maintenance:** actively maintained by the F-Droid project; latest release 2.4.6, tagged
  2026-11-25 ([fdroidserver tags](https://gitlab.com/fdroid/fdroidserver/-/tags)).
- **Signing model:** the index key is a `keystore.p12` that `fdroid init` writes next to
  `config.yml`; where it lives and how it is backed up is up to you. APKs keep whatever signature
  they arrive with.
- **Hosting:** any static web server or bucket.
- **Fits:** people who want full control and are fine writing their own scripts for intake,
  checks and deploys.
- **Watch out for:** the traps a bare setup hits (passphrases in `config.yml`, umask 077 making
  `entry.jar` unreadable, placeholder icons, caching of `index*`). They are collected in
  [Setup traps](setup-traps.md).

## repomaker

- **What it is:** a web application from the F-Droid project for creating repositories through a
  UI: add apps and screenshots in the browser, repomaker writes and signs the index and publishes
  it. Runs as a Flatpak on a desktop ([Flathub](https://flathub.org/apps/details/org.fdroid.Repomaker))
  or on a server (Docker image, multi-user), see the
  [repomaker README](https://gitlab.com/fdroid/repomaker).
- **Maintenance:** still beta, active again in 2026 after a long pause: 1.0.0b2 came out in 2020,
  then 1.0.0b3 (2026-04-24) up to 1.0.0b10 (tagged 2026-08-20)
  ([repomaker tags](https://gitlab.com/fdroid/repomaker/-/tags)).
- **Signing model:** repomaker creates and keeps the index key in its own data, on the machine
  where it runs. It signs indexes with `jarsigner`.
- **Hosting:** publishes over rsync, rclone or to git mirrors (from its runtime requirements).
- **Fits:** curating a repo by hand, without a terminal, for a handful of apps you add yourself.
- **Not built for:** running inside a CI release job. Every new version is a manual step in the UI
  or a running server.

## GitHub Actions templates

- **What it is:** a git repository you fork that holds the whole F-Droid repo. A scheduled
  workflow pulls the newest `.apk` from each listed app's GitHub Releases, runs fdroidserver and
  commits the result. The best known one is
  [xarantolus/fdroid](https://github.com/xarantolus/fdroid) ("Auto-updating F-Droid repo using
  GitHub Actions", still updating as of 2026-12-28); forks such as
  [efreak/fdroid-action](https://github.com/efreak/fdroid-action) are archived.
- **Signing model:** `config.yml` and `keystore.p12` go base64-encoded into repository secrets
  (`CONFIG_YML`, `KEYSTORE_P12`), per its
  [setup guide](https://github.com/xarantolus/fdroid/blob/main/setup.md). APKs are the ones you
  built and signed yourself for GitHub Releases; the guide expects exactly one `.apk` per release.
- **Hosting:** the repo is served from `raw.githubusercontent.com` out of the same git
  repository, so every APK version lands in git history.
- **Fits:** a developer who ships self-signed APKs on GitHub Releases and wants a zero-server repo
  in ten minutes.
- **Watch out for:** an app that is also on Google Play with Play App Signing. Play installs carry
  Google's signature, your GitHub APK carries yours, and Android refuses to update one with the
  other. See [Signing model](signing-model.md).

## fdroid-kit

- **What it is:** a CLI (`fdroidkit`) plus actions for Gitea / Forgejo, GitHub and GitLab that
  wrap fdroidserver. It publishes the Play-signed universal APK from Google Play, or a
  self-signed GitHub Release APK, inside your existing release job, then reads the live index back.
  See the [overview](../README.md).
- **Maintenance:** this project; MIT, releases on
  [GitHub](https://github.com/oxisoft/fdroid-kit/releases), and it runs the production repo
  [fdroid.oxisoft.io](https://fdroid.oxisoft.io).
- **Signing model:** two keys. Google keeps the app signing key, you keep the index key in a CI
  secret or on the server, never in git (`publish` refuses a key inside the tree,
  `secrets-scan` checks history). Details in [Signing model](signing-model.md) and
  [Index key backup](index-key.md).
- **Hosting:** [your own server over rsync](own-server.md), [GitHub Pages](github-pages.md),
  [GitLab Pages](gitlab.md) or [other static hosts](static-hosts.md).
- **Fits:** apps that are on Google Play and should also install from your own repo, Obtainium or
  the F-Droid client, without a second signature; and anyone who wants checks run on every release
  (signer pins, the `com.pairip` licence wall, monotonic versionCode, [doctor](doctor.md) audits).

## When not to use fdroid-kit

- **You want a GUI and no terminal.** Use repomaker.
- **Your app is free software and you want it in the main F-Droid catalogue.** Submit it to
  f-droid.org instead (see the [Inclusion Policy](https://f-droid.org/en/docs/Inclusion_Policy/));
  F-Droid then builds and signs it from source. fdroid-kit does not build from source.
- **One self-signed app, GitHub Releases only, and a raw GitHub URL is fine.** A template like
  xarantolus/fdroid is less to set up.
- **You need accounts, private apps or a store front.** fdroid-kit serves a public repo plus a
  landing page with the fingerprint, nothing more.

## Short version

- Full control, own scripts: fdroidserver by hand.
- Click-through UI, apps added by hand: repomaker.
- Self-signed APKs from GitHub Releases, no server: a GitHub Actions template.
- Play-signed apps, CI on every release, checks and audits: fdroid-kit.

Already running a hand-made fdroidserver repo? [Migrating](migrating.md) moves it to fdroid-kit
without changing the index key.
