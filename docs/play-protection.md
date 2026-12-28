# Play automatic protection (com.pairip) in an F-Droid repo: check and turn it off

If your F-Droid repo serves the APKs Google Play generates and signs (Play App Signing), one Play
Console setting decides whether those APKs work for your users at all. With automatic protection
on, Play injects a licence check, and every install from your repo ends on a "get this app from
Play" wall. fdroidkit scans each APK for that check and refuses to publish a protected one; this
page explains the check, how to test an APK yourself and how to get a clean APK from Play again.

## What Play adds

Play Console can add "automatic protection" to an app. Play then injects a licence check
(classes under `com.pairip`) into the APKs it generates and signs. On a device where the app was
not installed by Google Play, the check shows the wall and the app is unusable.

Why it bites F-Droid repos:

- The universal APK you download from Play for F-Droid can carry the check too.
- The setting is per app: one clean app in your repo proves nothing about the next one.
- It may not trigger on the first launch, so "it opened on my test phone" proves nothing.

## Symptoms

- The app opens to a full-screen prompt to get it from Google Play instead of its own UI. The
  text comes from the Play Store app, not from the APK, so you will not find it by grepping the
  APK.
- It can work at first and show the wall hours later with the same APK. The injected client
  first checks the installer on the device, then asks Google's licensing service, and that
  answer can change from "allowed" to "denied" for the same unchanged APK.
- Installs from Google Play are not affected. Installs from F-Droid, Obtainium, `adb install`
  or a browser download are.
- The device log names the mechanism:

```sh
adb logcat -d | grep LicenseClient
# I LicenseClient: Local install check failed due to wrong installer.
# D LicenseClient: Connecting to the main licensing service...
```

Clearing Play Store data or reinstalling through another client does not lift the wall. The
only fix is a new APK without the check.

## Check an APK yourself

The reliable marker is the `com.pairip` package in the app's dex code. Every `classes*.dex`
counts, not only `classes.dex`:

```sh
for d in $(unzip -Z1 app.apk 'classes*.dex'); do
  echo "$d: $(unzip -p app.apk "$d" | grep -c 'Lcom/pairip/')"
done
```

Any count above 0 means the APK is protected and will be walled outside Play. A protected APK
also declares `com.pairip.licensecheck.LicenseActivity` in its manifest:

```sh
aapt2 dump xmltree app.apk --file AndroidManifest.xml | grep -i pairip
```

Signals that mislead: `com.android.vending.CHECK_LICENSE` is declared by protected and
unprotected apps alike, and strings like `finsky` appear in any app that uses the Play in-app
review API.

fdroidkit runs the same dex scan for you:

- `fdroidkit add-app <package> --discover-signer app.apk` refuses a protected APK before it pins
  the signer.
- `fdroidkit publish` refuses to publish one (`publish --dry-run` is the cheapest way to learn
  whether a new release is clean).
- `fdroidkit doctor` checks the APKs your live repo already serves (the newest per app, or every
  version with `--all-versions`). See [doctor](doctor.md).

## How to fix

The fix is in Play Console, and only the app's owner can do it. Google's help page
[Prevent unauthorized redistribution with automatic protection](https://support.google.com/googleplay/android-developer/answer/10183279)
describes both ways (checked December 2026):

- **For the whole app:** open the app in Play Console, go to the **Protected with Play** page
  (left-hand menu on the app dashboard; it replaced the older **App integrity** page), find
  **Automatic protection** and open its settings to turn it off.
- **For one release:** while preparing the release, expand **App bundle enhancements**, click the
  info button next to **Automatic protection**, select **Turn off protection for this release** and
  save. Google notes that the next release you upload gets protection again, so with this route
  you repeat the step for every release you want in your F-Droid repo.

Then get a fresh APK and check it again:

1. Download the universal APK of the release again (App bundle explorer, **Downloads** tab, or
   `fdroidkit publish`, which fetches it through the Play Developer API). Protection is added
   when Play generates the APK, so after turning it off a re-download of the same release can
   already be clean.
2. Compare the SHA-256 of the new file with the protected one. Identical bytes mean Play served
   the cached APK and the change has not reached that release: upload a new release (new
   versionCode) with protection off.
3. Run the dex check (or `fdroidkit publish --dry-run`) before publishing.

Turning protection off changes nothing about Play App Signing: the APK keeps the same Google
signer, so users can still install from your repo and update from Play, and the other way round.

Already published a protected APK? Take it out of the repo (`fdroidkit remove-app`, see
[Retiring an app](retiring-apps.md), or delete the APK and refresh), so clients stop offering
it, then publish the clean release. Users who installed the protected version keep the wall
until they update to the clean one.

If you want to keep protection for Play users, Google suggests a release on a test track with
protection turned off for that release, then downloading its unprotected APK. Google also warns
that publishing unprotected versions outside Play weakens the protection, so decide per app
which matters more.

## FAQ

**Does it affect installs from Google Play?** No. The check passes for apps installed by Play,
so Play users never see the wall, whether protection is on or off.

**Can I strip `com.pairip` from the APK instead?** No. Removing the classes means re-signing
the APK with your own key, and then it no longer carries Google's signer: Android refuses
updates between your build and the Play build, and fdroidkit's signer pin refuses it too. The
injected code is also built to resist removal. Get a clean APK from Play.

**Does it affect apps I sign myself?** No. Automatic protection is applied only to APKs that Play
generates and signs through Play App Signing. An APK you build and sign yourself (for example from
a GitHub release, `add-app --from-github`) has no `com.pairip` unless your own build adds it.

**Why does fdroidkit refuse instead of warning?** A walled app is worse than a missing one: users
install it from your repo, see only a prompt to go to Play, and blame the repo.
