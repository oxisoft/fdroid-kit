# Android developer verification (2027) and your own F-Droid repo

Google is rolling out **Android developer verification**: on certified Android devices, an app
installs the normal way only if its package name and signing key are registered to a developer
whose identity Google verified. This page sums up what Google has published, what it means for an
own F-Droid repository, and the path fdroid-kit takes. Every policy claim links to its source.
Google's pages are updated often, so check the dates there.

**Facts checked: 28 December 2026** against Google's developer verification guides, FAQ (latest
entry dated 30 November 2026) and the Android Developer Console Help Center.

## What Google requires and when

- **Who:** apps installed on [certified Android devices](https://developer.android.com/developer-verification/guides)
  running Android 8 (API 26) or higher, whatever the download source. The check ships through
  Google Play services ([FAQ](https://developer.android.com/developer-verification/guides/faq)).
- **What:** verify your identity (individual: government ID and proof of address; organisation:
  also a D-U-N-S number and a website verified in Search Console), then register each package
  name with its signing key fingerprint
  ([full distribution](https://developer.android.com/developer-verification/guides/full-distribution)).
  Developers who only publish outside Play use the new Android Developer Console, with a $25 fee
  for full distribution ([Help Center](https://support.google.com/android-developer-console/answer/16561738)).
- **When:** since **30 September 2026** it is enforced for users in Brazil, Indonesia, Singapore
  and Thailand, for installs from Google Play and six OEM stores (Honor, OPPO, Samsung, Transsion,
  vivo, Xiaomi). Google says it will expand to all apps on certified devices globally in **2027**
  ([guide](https://developer.android.com/developer-verification/guides),
  [announcement, August 2025](https://android-developers.googleblog.com/2025/08/elevating-android-security.html)).
- **Not covered yet:** sideloaded apps and stores outside that list are not checked during the first
  phase ([FAQ](https://developer.android.com/developer-verification/guides/faq), "What happens
  starting September 30, 2026 if I sideload my app").

## What still installs without registration

- **ADB:** `adb install` stays as it is, no verification
  ([FAQ](https://developer.android.com/developer-verification/guides/faq)).
- **Advanced flow:** a user can allow apps from unverified developers once per device: developer
  mode on, a "nobody is coaching you" check, a restart, a 24 hour wait, then biometric or PIN
  confirmation; the user then enables it for 7 days or indefinitely. Each install of an unverified
  app still shows a warning with an "Install anyway" button. Updates of an unregistered app fail
  while the advanced flow is off
  ([FAQ, advanced flow](https://developer.android.com/developer-verification/guides/faq#advanced-flow)).
- **Limited distribution:** a free account without government ID (a Google Account with 2-Step
  Verification and a payments profile) that can share apps with up to 50 devices the users
  authorise by QR code or link
  ([limited distribution](https://developer.android.com/developer-verification/guides/limited-distribution)).

For an app meant for the public, none of these is a real channel: the advanced flow asks every
user for a day's wait and a warning per install. Registration is what keeps "add the repo, tap
install" working.

## What this means for an F-Droid repository

F-Droid clients and [Obtainium](https://obtainium.imranr.dev/) are installers like any other: the
device checks the APK, not the store it came from. What matters is **whose key signed the APK** and
whether that key is registered for the package.

Google's guide for [open-source repositories](https://developer.android.com/developer-verification/guides/open-source-app-registration)
splits two cases:

1. **The repository ships your signature.** Register the package with your own key fingerprint and
   you are done.
2. **The repository re-signs the app with its own key**, as f-droid.org does for apps it builds
   unless they are set up for [reproducible builds with the developer's signature](https://f-droid.org/docs/Reproducible_Builds/).
   Then you also register the repository's key, and for an existing app prove ownership by shipping
   an `adi-registration.properties` asset in a new release. A new app needs that proof only if it
   reaches 50 installs from the repository before you add the repository's key.

A repository that integrates with the Android Developer Console API can register package names and
keys on your behalf; you still need a verified account to link the app to your identity (same guide).

F-Droid opposes the programme and has said it cannot require its developers to register with Google
([F-Droid, September 2025](https://f-droid.org/2025/09/29/google-developer-registration-decree.html),
[open letter, February 2026](https://f-droid.org/2026/02/24/open-letter-opposing-developer-verification.html),
[Keep Android Open](https://keepandroidopen.org/)). This page does not take a side; it covers what a
developer can do today.

## The own-repo path with fdroid-kit

fdroid-kit never re-signs an app. The index key signs only the repository index; the APK keeps the
signature it already has ([signing model](signing-model.md)). That puts every kit repo in case 1:

- **Apps on Google Play with Play App Signing.** The kit publishes the APK Google already signed.
  Google states that apps using Play App Signing are claimed automatically
  ([FAQ](https://developer.android.com/developer-verification/guides/faq), "I use Play App Signing,
  are my apps claimed automatically?"), and that Play Console is the one place to manage apps
  distributed both on and off Play
  ([Play Console guide](https://developer.android.com/developer-verification/guides/google-play-console)).
  So the APK from your F-Droid repo carries a key that is already registered: check the Android
  developer verification page in Play Console once, then nothing changes for users of either channel.
  The [Play protection](play-protection.md) guard still matters: a Play APK with the `com.pairip`
  check breaks outside Play no matter what it is registered to.
- **Apps signed with your own key (GitHub Releases).** Register the package with that key's
  SHA-256 fingerprint in Play Console or the Android Developer Console; more than one key per package
  is allowed ([FAQ](https://developer.android.com/developer-verification/guides/faq), "Can my app use
  multiple signing keys?"). The fingerprint is the digest you already pinned with
  `add-app --discover-signer` (see the Quickstart in the [README](../README.md)).
- **No server needed.** A repo on GitHub Pages works the same way: [GitHub Pages](github-pages.md).
  Running an fdroidserver repo by hand already: [migrating](migrating.md) keeps its index key.

To check a package and fingerprint pair, Google offers the Android Developer ID Status API
(`CheckPackageRegistrationStatus`, an API key from a Google Cloud project): it answers `REGISTERED`,
`NOT_REGISTERED` or `REGISTERED_WITH_ANOTHER_CERTIFICATE_FINGERPRINT`
([guide](https://developer.android.com/developer-verification/guides/check-registration-status)).
fdroidkit does not call it. Without the API, the status shows on the Android developer verification
page in Play Console, on the Package names tab of the Android Developer Console, and in Android
Studio (Panda 4 or later) when you build a signed APK or bundle
([FAQ](https://developer.android.com/developer-verification/guides/faq), "Where can I check the
status of my package registration?").

## What is still unknown

- The 2027 dates per country, and whether the global rollout keeps a list of checked installers or
  covers every install, as the guide's wording ("all apps on certified Android devices") suggests.
- How the check behaves offline or on devices with an old Google Play services.
- Whether the advanced flow keeps its current steps after the global rollout; Google calls the ADB
  bypass of the 24 hour wait "not supported at this point"
  ([FAQ](https://developer.android.com/developer-verification/guides/faq#advanced-flow)).

This page is updated when Google publishes the 2027 details.
