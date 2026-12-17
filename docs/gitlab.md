# F-Droid repo on GitLab CI + GitLab Pages

No server needed: the repo lives in a GitLab project, a pipeline signs the index on a
shared runner and GitLab Pages serves it. Works on GitLab.com and on a self-managed GitLab
with Pages turned on. The pipeline is one file to copy:
[`examples/gitlab-pages.gitlab-ci.yml`](../examples/gitlab-pages.gitlab-ci.yml).

Status: the pipeline's publish script is tested in the kit's CI against a fixture repo
(stand-in Android tools, no network), and the `pages` job (tools step + script) has been run
in the real `debian:trixie-slim` image with fdroidserver 2.4.6 from trixie-backports, Debian's
aapt2 and apksigner and a real 48 MB Play-signed APK: publish and refresh both pass, `public/`
holds the landing page and the signed repo, and no key file is left behind. A live run on
GitLab.com has not been done yet; if you run it, an issue with the result helps.

The tools step prints a pip `ERROR: ... dependency conflicts` block about fdroidserver's
requirements. It is harmless: it only concerns the venv's view of the system fdroidserver,
and `fdroid` itself runs on Debian's Python packages.

## Set up (once)

1. Find your Pages URL first. New GitLab projects use **unique domains** by default:
   the site is served at `https://<project>-<id>.gitlab.io/`, not
   `https://<namespace>.gitlab.io/<project>/`, and the old form only redirects (308). F-Droid
   clients pin the repo URL, so use the final one. See it under Deploy > Pages after the first
   deployment, or turn unique domains off there (Use unique domain) to keep the namespace form.
   The pipeline warns when `repo_url` and the project's Pages URL (`CI_PAGES_URL`) differ.

2. Create the repo locally and pin your app's signer:

   ```sh
   export FDROID_KEYSTORE_PASS="$(openssl rand -base64 24)"   # keep it in your password manager
   fdroidkit --repo fdroid init --name "My apps" \
     --url https://<project>-<id>.gitlab.io/fdroid/repo \
     --keystore ~/.config/fdroidkit/my-index.p12
   fdroidkit --repo fdroid add-app com.example.app --discover-signer app-release.apk
   ```

3. In `fdroid/config.yml`, let the key path come from the environment as well (the pipeline
   writes the key to a temp dir outside the checkout and sets `FDROID_KEYSTORE`), and drop
   `sdk_path` (the job uses Debian's aapt2 and apksigner):

   ```yaml
   keystore: {env: FDROID_KEYSTORE}
   ```

4. CI/CD variables (Settings > CI/CD > Variables), each **Protected** and **Masked**:
   - `FDROID_KEYSTORE_B64`: `base64 -w0 ~/.config/fdroidkit/my-index.p12`
   - `FDROID_KEYSTORE_PASS`: the passphrase
   - `FDROID_PUSH_TOKEN` (optional): a project access token with role Developer or higher and
     scope `write_repository`. The pipeline commits the bumped metadata (`CurrentVersionCode`)
     back with it. Without it the metadata is kept as a job artifact and you commit it yourself.

   Protected variables reach only protected branches, so keep the default branch protected.
   A File type variable works too for `FDROID_KEYSTORE_B64` (it then holds the path of a file
   with the base64 text).

5. Copy the example to `.gitlab-ci.yml`, commit `fdroid/` (config.yml, metadata/, icon.png,
   fdroidkit.json) and push. Run `fdroidkit --repo . secrets-scan` before the first push.

## Publish

Build > Pipelines > **Run pipeline** on the default branch. The form shows the variables:

- `FDROID_SOURCE=file`, `FDROID_PACKAGE`, `FDROID_VERSION_CODE`, `FDROID_VERSION_NAME`,
  `FDROID_APK_URL` (the signed APK, e.g. a release asset): publishes that APK.
- `FDROID_SOURCE=none`: re-indexes after a metadata edit (translation, description,
  screenshots), nothing is bumped.
- `FDROID_SOURCE=doctor`: audits the live repo.

From your app's own pipeline, trigger it with the same variables (a
[pipeline trigger token](https://docs.gitlab.com/ci/triggers/) or a `trigger:` job).

What the `pages` job does: installs fdroidserver (Debian trixie-backports), aapt2, apksigner and
a JDK, then fdroidkit in a venv; restores the APKs the live index lists (so APKs never go into
git); decodes the index key into a 0600 file outside the checkout; runs every fdroidkit check
(identity, signer pins, versionCode, Play protection guard) and `fdroid update`; renders the
landing page and checks every fingerprint on it against the key (`fdroidkit verify`); copies the
landing page to `public/` and the repo to `public/fdroid/repo`; shreds the key on exit. GitLab
deploys `public/` to Pages. The `verify-live` job then waits until Pages serves the new index
and reads the live repo back (`fdroidkit verify --live`).

The job is named `pages` on purpose: that works on every GitLab version (17.6+ also accepts
`pages: true` on a job with any name).

## Scheduled health check

Build > Pipeline schedules > New schedule (e.g. weekly). A scheduled pipeline runs only the
`doctor` job: `fdroidkit doctor --repo fdroid --budget gitlab-pages`. A failed check fails the
pipeline and GitLab mails you. See [doctor.md](doctor.md).

## Limits

- GitLab.com: a Pages site may be at most 1 GB, which follows the 1 GB maximum artifact size.
  `--budget gitlab-pages` checks the APKs of repo + archive against it (warn from 80%, fail from
  100%) and warns ahead of time when `archive_older` will push you over. On a self-managed
  instance the admin sets the limit: give a byte count instead (`FDROIDKIT_DOCTOR_BUDGET: 5G`).
- The restore step only brings back what the current index lists, so the site settles at
  `archive_older` versions per app. Keep it small for big APKs.
- Job artifacts expire (the example keeps them a week); the deployed Pages site does not.
- Custom domain: Deploy > Pages > New domain, verify it with the TXT record, and use that
  domain in `repo_url`. The URL warning in the job is then expected and harmless.
- Pages on GitLab.com is public for public projects; for private projects check the Pages
  access control setting, F-Droid clients cannot log in.
