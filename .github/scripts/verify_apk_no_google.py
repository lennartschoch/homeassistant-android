#!/usr/bin/env python3
"""Fails when a fork APK carries Google services or telemetry, or lost its UnifiedPush receiver.

The fork ships only the minimal flavor, which should have no Firebase, Play services, ML Kit,
datatransport or Sentry code. A dependency bump can bring one of them back transitively, and the
APK still installs and runs, so the artifact is checked rather than trusted. See FORK.md.

Usage:
    python3 .github/scripts/verify_apk_no_google.py <app.apk>
"""

from __future__ import annotations

import re
import sys
import zipfile

# Class descriptor prefixes that must not appear in any DEX file.
FORBIDDEN_CLASSES = (
    "Lcom/google/firebase/",
    "Lcom/google/android/gms/",
    "Lcom/google/android/datatransport/",
    "Lcom/google/mlkit/",
    "Lcom/google/android/play/",
    "Lcom/google/android/libraries/",
    "Lcom/crashlytics/",
    "Lio/sentry/",
)

# Resource and metadata files that Play services and Firebase libraries bundle.
FORBIDDEN_ENTRIES = re.compile(r"(^|/)(firebase-|play-services-|sentry)", re.IGNORECASE)

# Classes the fork needs; their absence means the build silently lost a feature.
REQUIRED_CLASSES = (
    "Lio/homeassistant/companion/android/notifications/push/UnifiedPushService;",
    "Lorg/unifiedpush/android/connector/",
)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    apk = sys.argv[1]
    failures: list[str] = []
    with zipfile.ZipFile(apk) as archive:
        names = archive.namelist()
        dex_names = [n for n in names if re.fullmatch(r"classes\d*\.dex", n)]
        if not dex_names:
            failures.append("no classes*.dex: the APK has no code")
        dex = b"".join(archive.read(n) for n in dex_names)
        for prefix in FORBIDDEN_CLASSES:
            if prefix.encode() in dex:
                failures.append(f"contains {prefix}")
        for name in names:
            if FORBIDDEN_ENTRIES.search(name):
                failures.append(f"contains the entry {name}")
        for required in REQUIRED_CLASSES:
            if required.encode() not in dex:
                failures.append(f"does not contain {required}")
    for failure in failures:
        print(f"::error::{apk} {failure}")
    if not failures:
        print(f"{apk}: no Google services or telemetry, UnifiedPush present ({len(dex_names)} DEX files)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
