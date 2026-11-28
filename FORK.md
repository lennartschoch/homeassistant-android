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
- `VERSION_NAME` overrides the version name in `AndroidApplicationConventionPlugin`, as
  `VERSION_CODE` already overrides the version code.
- `.github/workflows/fork-release.yml` and `.github/scripts/fork_release.py` build the releases.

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

## Versions and tags

- A fork release is `<base>-fork.<n>`, for example `2026.11.2-fork.1`, tagged
  `fork-v2026.11.2-fork.1`. `<base>` is the newest upstream release tag (`YYYY.M.P`) reachable from
  the released commit. Fetch the upstream tags (`git fetch upstream --tags`) and push the release
  tags, not the ~1,400 `beta-*` ones, so Reckon in CI sees the same history:
  `git tag | grep -E '^[0-9]{4}\.[0-9]+\.[0-9]+$' | xargs git push origin`.
- `n` is global: it does not restart at 1 for a new upstream base, so the version code only rises.
- The version name is the fork version; the minimal flavor appends `-minimal`.
- The version code is `YY*10^7 + MM*10^5 + patch*10^3 + n`: `2026.11.2-fork.1` gives `261102001`.
  `n` must stay under 1000 and `patch` under 100.

## Cut a release

```sh
python3 .github/scripts/fork_release.py cut --push   # tags HEAD of main and pushes main + the tag
```

The tag starts `.github/workflows/fork-release.yml`. It builds **only the minimal (FOSS) phone app
for `arm64-v8a`** (`./gradlew :app:assembleMinimalRelease -Pabis=arm64-v8a`), signs it with the
fork key, checks that the APK holds no other ABI and no debug signature, and attaches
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

Verify a downloaded APK against the fork certificate (a new key must change this line too):

```sh
apksigner verify --print-certs home-assistant-fork-*.apk
# certificate SHA-256 digest: 860f14aa44f70347af222ecbc7eb7fdb898ffcbe208639f5fdfa708a184d7333
```

## Sync with upstream

```sh
git fetch upstream --tags
git merge <newest upstream release tag>    # e.g. 2026.12.0
./gradlew alldependencies --write-locks    # when the merge touched dependencies
git tag | grep -E '^[0-9]{4}\.[0-9]+\.[0-9]+$' | xargs git push origin
git push origin main
python3 .github/scripts/fork_release.py cut --push
```

Upstream workflows stay in the tree; every one that would publish checks
`github.repository == 'home-assistant/android'`, so in this repository only `fork-release.yml`
runs on a tag.
