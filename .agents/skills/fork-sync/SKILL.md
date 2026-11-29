---
name: fork-sync
description: Merge the newest upstream Home Assistant Android release into the fork, cut a fork release, and report the GitHub release. Use when the daily fork sync schedule runs.
---

# Fork sync

The repository is `lennartschoch/homeassistant-android`, a fork of `home-assistant/android`.
`origin` is the fork; `upstream` is `home-assistant/android`. Read `FORK.md` for the release
design, the secrets, and the files that need care at each merge.

## Run the sync

From the fork checkout (normally `/home/agent/workspace/homeassistant-android`):

```bash
python3 .github/scripts/fork_release.py sync --push
```

The script fetches the upstream tags and takes the newest upstream release tag (`YYYY.M.P`, no
`beta-*` builds) that `main` does not contain. It merges that tag, records it in
`.fork/state.json`, tags `fork-v<base>-fork.<n>`, and pushes `main`, the upstream tag and the fork
tag. The fork tag starts the `Fork release` workflow.

Exit codes:

- `0`: synced and pushed, or upstream was already included. Report which.
- `2`: the merge has conflicts. Resolve them as below, then continue.
- anything else: stop and report. Do not push a partial result.

Never force-push `main`. Never cut a second release for one upstream tag.

## Resolve a conflict

1. Read `git status` and the conflicted files. `HEAD` is the fork side; the incoming side is the
   upstream release.
2. Keep both sides unless they disagree. Protect these fork-only parts:
   - The cloud push transport and UnifiedPush code: `app/src/main/kotlin/.../notifications/push/`,
     `settings/push/`, `NotificationDataFlattening.kt`, the `UnifiedPushService` entry in
     `app/src/main/AndroidManifest.xml`, the connector removal in
     `automotive/src/main/AndroidManifest.xml`, and the connector dependency in
     `AndroidApplicationDependenciesConventionPlugin.kt` and `gradle/libs.versions.toml`.
   - `CloudPushTransport`, `push_url` handling and `cloudPushRegistrationMutex` in
     `IntegrationRepositoryImpl.kt`, and `getRegistration()` on `IntegrationRepository` (upstream
     removed it as dead code in #7731; the fork uses it).
   - `WebsocketManager.kt` uses the shared `flattenNotificationData()`. If upstream changes its
     own flattening, move the change into `NotificationDataFlattening.kt`; do not restore a copy.
   - `VERSION_NAME` in `AndroidApplicationConventionPlugin.kt`.
   - `app/src/minimal/AndroidManifest.xml` (`FORK(de-google)`): the WebView metrics opt-out and
     the removal of the Play-services entries. If upstream adds a Google service, analytics or
     crash reporting to `main` or `minimal`, keep it out of the minimal flavor.
   - `FORK.md`, the fork note in `README.md`, `.fork/`, `.github/scripts/fork_release.py`,
     `.github/scripts/verify_apk_no_google.py`,
     `.github/workflows/fork-release.yml`, and this skill.
   - Changelog: upstream rewrites `ChangelogContent.kt` and `strings_changelog.xml` every
     release. Take upstream's version and add the `changelog_entry_cloud_push` entry back.
3. Lockfiles (`*/gradle.lockfile`): take upstream's version, then regenerate:
   ```bash
   ./gradlew alldependencies --write-locks --max-workers=4 && ./gradlew --stop
   ```
4. Check the touched area. Only the phone app is released, so do not build or test Wear or
   Automotive. The machine has limited memory (about 30 GB), so run **one step at a time** with
   `--max-workers=4`, and stop the daemons after each step:
   ```bash
   ./gradlew ktlintFormat --max-workers=4 && ./gradlew --stop
   ./gradlew :app:compileMinimalReleaseKotlin -Pabis=arm64-v8a --max-workers=4 && ./gradlew --stop
   ./gradlew :common:testDebugUnitTest --max-workers=4 && ./gradlew --stop      # when common/ changed
   ./gradlew :app:testMinimalDebugUnitTest --max-workers=4 && ./gradlew --stop  # when app/ changed
   ./gradlew detektMain --max-workers=4 && ./gradlew --stop
   ```
   When a merge changed dependencies, build the release APK once and check it for Google and
   telemetry code (the release workflow runs the same check):
   ```bash
   ./gradlew :app:assembleMinimalRelease -Pabis=arm64-v8a --max-workers=4 && ./gradlew --stop
   python3 .github/scripts/verify_apk_no_google.py app/build/outputs/apk/minimal/release/app-minimal-release.apk
   ```
   Never start a second Gradle build while one is running. If a step is killed, check
   `pgrep -af GradleDaemon` and stop leftovers before you retry.
5. Stage the result, then finish the merge, tag, and push:
   ```bash
   git add -A
   python3 .github/scripts/fork_release.py sync --continue --tag <upstream-tag> --push
   ```

## Verify the release

The tag starts the build on GitHub (about 20 to 40 minutes), not on this machine.

```bash
gh run list --repo lennartschoch/homeassistant-android --workflow fork-release.yml --limit 3
gh release view fork-v<version> --repo lennartschoch/homeassistant-android --json isDraft,assets
```

The release stays a draft until the APK is attached. If the job fails, read its log, fix the
cause, and re-run the workflow for the same tag
(`gh workflow run fork-release.yml --ref main -f tag=fork-v<version>`). Never reuse a version for
a changed build.

Report: upstream tag and commit, fork version and tag, release URL, and whether the build failed.

## If there is no new upstream release

The script exits `0` with `Upstream <tag> is already part of main; nothing to do.` Report that
and stop. Do not cut a release just to have one.

## Fork-only release

When `main` has fixes that must ship without an upstream merge:

```bash
python3 .github/scripts/fork_release.py cut --push
```

This tags another `-fork.<n>` build of the same upstream base. Use it deliberately, not as a
retry for a failed build.

## Prerequisites on the machine that runs this

- The fork is checked out at the path above, with `upstream` pointing at
  `https://github.com/home-assistant/android` and `origin` at the fork.
- `gh` is authenticated and can push to `lennartschoch/homeassistant-android`.
- `app/google-services.json` exists (a copy of `.github/mock-google-services.json`, ignored by
  git), or the Gradle build fails.
- The worktree is clean and on `main`. The script refuses otherwise; do not stash, reset, or
  discard changes to get past that.
