# Fork releases

This fork adds UnifiedPush (through ntfy) to the Home Assistant Companion for Android, builds
releases from its own tree and publishes them on this repository. It does not publish to Google
Play, F-Droid or the Amazon Appstore, and it is not affiliated with Nabu Casa or the Open Home
Foundation.

## What the fork changes

- **UnifiedPush.** Settings → Companion app → Notifications → *Cloud push* lists the UnifiedPush
  distributors installed on the phone (for example the ntfy app). Picking one registers its
  endpoint as the `push_url` of the device with every server, so Home Assistant posts the
  notification JSON straight to the ntfy server, and the distributor hands it to the app while the
  app is not running. The work comes from upstream pull requests
  [#6619](https://github.com/home-assistant/android/pull/6619),
  [#6621](https://github.com/home-assistant/android/pull/6621) and
  [#7555](https://github.com/home-assistant/android/pull/7555) and the follow-up branch of
  `coxtor/android` (`unifiedpush-testing`); the commits credit their authors.
- **Minimal flavor only, no Google, no telemetry.** See [below](#no-google-no-telemetry).
- `VERSION_NAME` overrides the version name in `AndroidApplicationConventionPlugin`, as
  `VERSION_CODE` already overrides the version code.
- `.github/workflows/fork-release.yml` and `.github/scripts/fork_release.py` build the releases.

### Phone setup with ntfy

1. Install ntfy (F-Droid) and **open it once**. A freshly installed or force-stopped app does not
   receive broadcasts until it has been launched, so the registration would wait forever.
2. In ntfy, set *Settings → Default server* to your ntfy server (or keep `https://ntfy.sh`).
3. In Home Assistant: *Settings → Companion app → Notifications → Cloud push*, pick **ntfy**. The
   status turns to *Registered with the distributor*, and the device's `mobile_app` registration
   gets the ntfy endpoint as `push_url`.
4. Per server, set *Persistent connection* to *Never* (or *Screen on*).

### Limits of UnifiedPush here

- Home Assistant Core posts the notification as **plain JSON**. ntfy accepts that and passes it on.
  Distributors whose push server only accepts RFC 8291 (encrypted WebPush) requests, such as Sunup
  (Mozilla autopush), register fine but never deliver. Use ntfy (the app, with ntfy.sh or your own
  ntfy server). Everything in a notification is readable by the ntfy server, so a self-hosted ntfy
  server is the better choice.
- With the minimal flavor, *Persistent connection* defaults to *Always*; while the WebSocket is
  connected Home Assistant sends over it and not to ntfy. Set it to *Never* (or *Screen on*) to let
  ntfy deliver in the background without the persistent notification.
- ntfy limits the size of a message (4 KB by default). A notification larger than that may not
  arrive.

## No Google, no telemetry

The fork releases only the **minimal** flavor, for `arm64-v8a`. It has no Firebase, Google Play
services, ML Kit, datatransport or Sentry code; the full flavor's Sentry crash reports and FCM
push are not built at all.

What that costs, because upstream builds it on Google Play services: phone **location tracking**
(background location, zones, high-accuracy mode), the activity and Android Auto sensors, Matter
commissioning, Thread credentials and Wear OS setup. Everything else (dashboards, the other
sensors, notification commands, widgets, tiles, Assist, NFC) is the same as upstream.

- `app/src/minimal/AndroidManifest.xml` (`FORK(de-google)`) opts the WebView out of Google usage
  metrics (`android.webkit.WebView.MetricsOptOut`) and removes the dead Play-services entries (the
  Wearable listener and the Play-services activity-recognition permission). Safe Browsing stays
  on deliberately: it only sends a hash prefix on a local match and warns before a known phishing
  or malware page.
- `.github/scripts/verify_apk_no_google.py` fails the release when the APK contains any of those
  libraries, or lacks the UnifiedPush service. A dependency bump can bring Google code back
  transitively, so the artifact is checked rather than trusted:
  `python3 .github/scripts/verify_apk_no_google.py app/build/outputs/apk/minimal/release/app-minimal-release.apk`.
- The public IP sensor (off by default) still calls `ipify.org` when you enable it, as upstream.

## Versions and tags

- A fork release is `<base>-fork.<n>`, for example `2026.11.2-fork.1`, tagged
  `fork-v2026.11.2-fork.1`. `<base>` is the newest upstream release tag (`YYYY.M.P`) reachable from
  the released commit. `fork_release.py` pushes that base tag along with the fork tag, so Reckon in
  CI sees the same history. The ~1,400 upstream `beta-*` tags are not pushed.
- `.fork/state.json` records the upstream release tag and commit that the tree contains.
- `n` is global: it does not restart at 1 for a new upstream base, so the version code only rises.
- The version name is the fork version; the minimal flavor appends `-minimal`.
- The version code is `YY*10^7 + MM*10^5 + patch*10^3 + n`: `2026.11.2-fork.1` gives `261102001`.
  `n` must stay under 1000 and `patch` under 100. `fork_release.py` (in `cut` and again in the
  workflow) refuses a tag whose version code is not above every earlier fork tag, because Android
  would reject that APK as a downgrade.

## Cut a release

```sh
# After an upstream release: merge it, record it, tag and push. Exit code 2 = merge conflicts.
python3 .github/scripts/fork_release.py sync --push

# Fork-only fixes on the current upstream base:
python3 .github/scripts/fork_release.py cut --push
```

On conflicts, resolve them, `git add -A`, then
`python3 .github/scripts/fork_release.py sync --continue --tag <upstream tag> --push`.
`.agents/skills/fork-sync/SKILL.md` lists what to keep at each merge.

The tag starts `.github/workflows/fork-release.yml`. It builds **only the minimal (FOSS) phone app
for `arm64-v8a`** (`./gradlew :app:assembleMinimalRelease -Pabis=arm64-v8a`), signs it with the
fork key, checks that the APK holds no other ABI, is signed with `.fork/homeassistant-fork-android.crt`
and carries no Google or telemetry code, and attaches
`home-assistant-fork-<version>-minimal-arm64-v8a.apk` and its SHA-256 to a GitHub release. The
release is a draft until the APK is attached.

To rebuild an existing tag:

```sh
gh workflow run fork-release.yml --ref main -f tag=fork-v<version>
```

Not built: the full flavor (it needs the Firebase project of upstream; the fork pushes over
UnifiedPush instead), Wear OS, Automotive, and the other ABIs. The fork has no Lokalise access, so
the workflow takes the translations from the `strings.zip` that upstream attaches to the base
release; strings only the fork has show in English.

The application ID is upstream's minimal one, `io.homeassistant.companion.android.minimal`. The
fork APK installs next to the Play Store app (`io.homeassistant.companion.android`), but not over an
upstream minimal APK (F-Droid or GitHub), which carries another signature: uninstall that first.

## Repository secrets

| Secret | Use |
| --- | --- |
| `FORK_KEYSTORE_BASE64` | The release keystore, base64 of the `.jks` file. Required. |
| `FORK_KEYSTORE_PASSWORD` | Store password. |
| `FORK_KEY_ALIAS` | Key alias inside the keystore. |
| `FORK_KEY_PASSWORD` | Key password. |
| `GRADLE_ENCRYPTION_KEY` | Optional. Encrypts the Gradle configuration cache of `setup-gradle`. |

The keystore is not in this repository and must not be committed. Keep the folder that holds it
(`~/.config/ha-android-fork/`: `fork-release.jks` and `keystore.env`) in a password manager:
losing it means the next APK has a different signature and every user must uninstall first.
Repository secrets are write-only, so GitHub cannot give it back.

The public certificate is committed as `.fork/homeassistant-fork-android.crt`. Verify a
downloaded APK against it (a new key must change the file and this line too):

```sh
apksigner verify --print-certs home-assistant-fork-*.apk
# certificate SHA-256 digest: 860f14aa44f70347af222ecbc7eb7fdb898ffcbe208639f5fdfa708a184d7333
```

## Scheduled sync

The scheduled sync job (it does not live in this repository) runs an agent with the `fork-sync`
skill (`.agents/skills/fork-sync/SKILL.md`). The sync refuses to run on a dirty tree or a branch
other than `main`, so it cannot mix with other work in the checkout. The machine has limited
memory: the skill runs one Gradle step at a time with `--max-workers=4` and only checks the phone
app.

## CI

`fork-release.yml` is the only workflow that runs here: no PR checks, no lint, no tests, no other
flavor or ABI. Every upstream workflow is disabled in **Actions** (`gh workflow disable`), because
they need upstream's credentials and build what the fork does not ship. GitHub has no
per-workflow switch in git, so a workflow that an upstream merge adds starts enabled:
`fork_release.py` disables every active workflow except `fork-release.yml` after each push, always
on the fork repository taken from the `origin` remote (it refuses `home-assistant/android`).
