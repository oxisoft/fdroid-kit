# Setup traps

Each of these cost real time on a production repo. fdroidkit handles them; this page says why.
Still choosing a tool? See [Ways to run your own F-Droid repo](alternatives.md).

- **`fdroid init` ignores a passphrase on stdin.** Pass keystore passphrases through config
  (`{env: NAME}`), not through a prompt.
- **setuptools 81+ breaks fdroidserver 2.4.x** (`pkg_resources` gone). Install fdroidserver with
  `setuptools<81` in the same environment.
- **Placeholder repo icon.** `repo_icon` / `archive_icon` are paths relative to the repo ROOT;
  `fdroid update` copies them into `repo/icons/`. A missing root file only logs a warning and the
  index ships fdroidserver's own placeholder. `fdroidkit init` writes `icon.png` at the root (and
  in both icons folders); replace that root file with your own 512 px PNG.
- **An unset `{env: NAME}` variable** is only logged by fdroidserver, then signing crashes with a
  `TypeError` from inside keytool. `fdroidkit publish` checks the variables first.
- **umask 077 in CI makes `entry.jar` mode 0600**, rsync carries the mode to the web root, and every
  client gets 403. Write public files under umask 022 ([Own server](own-server.md#4-file-modes-the-403-trap)).
- **rsync deploy over a non-standard ssh port**: use an ssh config alias in `serverwebroot`, the
  `user@host:port` form does not work there.
- **Client intent filter**: serve the repo at `/fdroid/repo` so "add repo" links open the F-Droid
  client. See [examples/nginx-fdroid.conf](../examples/nginx-fdroid.conf) and
  [Own server](own-server.md).
- **A `types { }` block in an nginx location** replaces the whole MIME map there: the APK gets its
  type, but `index-v2.json` and `entry.jar` go out as `application/octet-stream`. Set the APK type
  with `default_type` inside the `.apk` location instead ([Own server](own-server.md#3-nginx)).
- **A Play-signed APK that only works when installed from Play.** If the app has Play automatic
  protection on, the APK Play generates carries a `com.pairip` licence check and shows a "get this
  app from Play" wall after an install from your repo. `add-app`, `publish` and `doctor` scan for it;
  the fix is a Play Console setting, see [Play automatic protection](play-protection.md).
- **An app whose package is not registered with Google.** From 2027 certified Android devices
  install an app only if its package name and signing key are registered to a verified developer,
  whatever the source; an unregistered app needs the user's one-day advanced flow setup. Register
  each package and its signer digest yourself (fdroidkit does not check registration), see [Android developer verification](developer-verification.md).
- **Cache**: `index*` and `entry*` must be `no-cache`, or clients see the new APK only hours later.
- **A key that ever reached a commit stays in history.** `git rm` and a later `.gitignore` do not
  remove it. `publish` and `refresh` refuse a key or passphrase file inside the git tree, and
  `fdroidkit secrets-scan` checks the whole history; run it before the first push
  ([signing-model.md](signing-model.md#guards)).
