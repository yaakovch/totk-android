# Build the separate TotK FG Lab app

This fork can be packaged as **TotK FG Lab**, app id **`com.aure.totk.test`**,
version **`1.1.0-fg.2`**. It installs alongside the upstream `com.aure.totk` app.
The test app has its own settings, private data and signing key. Version fg.2
updates fg.1 in place when signed with the same lab key; never generate a new key
for an update or uninstall the lab app just to install a new build. Keep the upstream
app installed and use its Saves export when you want to copy a save to the lab.
Do not select the same writable game-data directory for simultaneous runs.

The build reads the source repository, open-source dependencies and the two
prebuilt components described below. It does not need or package a game dump,
console keys or `Lossless.dll`. Set up those user-owned inputs on the test device
through the app's normal setup screens.

## Toolchain

Use Linux x86-64, including WSL2, with Python 3.12+, Java/Javac 17+, Git, Make,
CMake, a C++ build environment and the Android SDK (platform 33+ and build-tools).
The NDK version is **28.2.13676358**. See [building.md](building.md) for the upstream
build process and its required validation.

Create a dedicated Python environment and work directory outside the checkout:

```sh
FG_WORK="$HOME/totk-fg-build"
python3.12 -m venv "$FG_WORK/venv"
"$FG_WORK/venv/bin/pip" install cryptography==50.0.2
```

Set `FG_SDK` to an existing Linux Android SDK and `JAVA_HOME` to the chosen JDK;
put `"$JAVA_HOME/bin"` on `PATH`. Avoid pointing WSL at Windows SDK executables.
Build output under WSL's Linux filesystem is substantially faster than object
files under `/mnt/c`.

## Prebuilt provenance

The build accepts the exact upstream Turnip driver. The unchanged shader
translator can also be extracted from the official **v1.1.0** APK instead of
rebuilding its .NET 10 NativeAOT dependencies.

Source asset:
[AurelioB/totk-android v1.1.0, TotK-Native-1.1.0.apk](https://github.com/AurelioB/totk-android/releases/download/v1.1.0/TotK-Native-1.1.0.apk).

| Component | SHA-256 |
| --- | --- |
| Official v1.1.0 APK | `b37d9162776f9e298d8b4ab14f61d59f0ae6d08d310781f8f52bcbdb82988777` |
| `lib/arm64-v8a/libtotk_turnip.so` | `9b87afeb3d8d30c6a0ad5aab3e0703bc1500e0321e9f17a922106fa556389ec6` |
| `lib/arm64-v8a/libtotk_xlate.so` | `416cea2e5b68fc4c030a8fff379350929541e1ca845168463df14fe20d5ea75a` |

Verify the downloaded APK before extracting only these entries:

```sh
mkdir -p "$FG_WORK/inputs"
curl --fail --location \
  https://github.com/AurelioB/totk-android/releases/download/v1.1.0/TotK-Native-1.1.0.apk \
  --output "$FG_WORK/inputs/TotK-Native-1.1.0.apk"
"$FG_WORK/venv/bin/python" - "$FG_WORK/inputs" <<'PY'
import hashlib, pathlib, sys, zipfile
root = pathlib.Path(sys.argv[1])
apk = root / 'TotK-Native-1.1.0.apk'
assert hashlib.sha256(apk.read_bytes()).hexdigest() == 'b37d9162776f9e298d8b4ab14f61d59f0ae6d08d310781f8f52bcbdb82988777'
files = {
    'driver.so': ('libtotk_turnip.so', '9b87afeb3d8d30c6a0ad5aab3e0703bc1500e0321e9f17a922106fa556389ec6'),
    'totk_xlate': ('libtotk_xlate.so', '416cea2e5b68fc4c030a8fff379350929541e1ca845168463df14fe20d5ea75a'),
}
with zipfile.ZipFile(apk) as archive:
    for output, (entry, digest) in files.items():
        data = archive.read('lib/arm64-v8a/' + entry)
        assert hashlib.sha256(data).hexdigest() == digest
        (root / output).write_bytes(data)
PY
```

Both components retain the upstream license notices packaged by
`build_release.py`. The frame generation backend and application runtime are
rebuilt from this fork's source; the release APK is not used as their binary
source.

## Signing and building

Run from the fork checkout. Create the lab's private signing key **outside the
repository**, once. The helper reuses an existing key at that path. Preserve this
key to update the lab app without uninstalling it; do not publish it.

```sh
FG_KEY_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/totk-fg-lab"
install -d -m 700 "$FG_KEY_DIR"
FG_KEY="$FG_KEY_DIR/signing.pem"
"$FG_WORK/venv/bin/python" - "$FG_KEY" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, 'games/totk/android/apk')
from build_apk import load_key
load_key(Path(sys.argv[1]), make=True)
PY

"$FG_WORK/venv/bin/python" games/totk/android/build_release.py \
  --ndk "$FG_SDK/ndk/28.2.13676358" \
  --android-sdk "$FG_SDK" \
  --turnip "$FG_WORK/inputs/driver.so" \
  --translator "$FG_WORK/inputs/totk_xlate" \
  --key "$FG_KEY" \
  --work "$FG_WORK/build" --jobs 4 \
  --package com.aure.totk.test --label 'TotK FG Lab' \
  --version-name 1.1.0-fg.2 --version-code 10102 \
  --out "$FG_WORK/TotK-FG-Lab-1.1.0-fg.2.apk"
```

`--jobs 4` limits the main native build. Some upstream dependency helpers choose
their own worker count; on a shared Linux machine, prefix the Python build
command with `taskset -c 0-3 nice -n 10` when those CPU indices are available to
limit the entire process tree to four CPUs.

The two new identity arguments are optional. Omitting them retains the upstream
package `com.aure.totk` and label `TotK Native`; always supply both for the lab
build. Java component names stay in their original namespace, as required by
the existing classes; Android app identity and private storage are determined
by the separate manifest package. The prerelease version suffix disables the
upstream updater's normal stable-release checks.

## Verification and device test

Every completed build verifies all v1/v2/v3 signature schemes with `apksigner`
and runs the upstream APK content audit. Record the exact source commit and
output SHA-256:

```sh
git rev-parse HEAD
sha256sum "$FG_WORK/TotK-FG-Lab-1.1.0-fg.2.apk"
"$FG_WORK/venv/bin/python" games/totk/android/build_release.py \
  --audit "$FG_WORK/TotK-FG-Lab-1.1.0-fg.2.apk"
```

`tests/test_release_app_identity.py` tests the full release CLI's identity
forwarding into a real signed synthetic APK, independently decodes its manifest,
and checks both the unchanged upstream default and the separate lab identity.
That test replaces native/dex compilation and the external signature verifier
with fixtures; it does not establish Android runtime behavior.

The focused menu and live-settings checks run with a host JDK on `PATH`:

```sh
python3 -m unittest discover -s tests -p 'test_android_settings.py'
python3 -m unittest discover -s tests -p 'test_android_game_settings*.py'
python3 -m unittest discover -s tests -p 'test_android_setup_controls.py'
```

The second command includes `test_android_game_settings_binder.py`, which exercises
the production Binder protocol and visible-menu client using Android contract
doubles. It covers authentication, bounded payloads, disconnect/death, query
timeout and stale reply ordering. These tests complement the complete Android
Java compilation in the APK build. Live unchanged-settings Resume, changed-profile
Restart and actual frame-generation behavior still require the device checks.

Before installation, independently inspect the actual APK manifest with the
SDK's `aapt2 dump badging` and confirm the package and launcher label. Installation
uses the device's normal package installer or `adb install -r` against one
explicitly selected device. Do not uninstall the upstream app to resolve any
signature error. A successful compile, signature check and content audit do not
prove frame pacing, GPU performance, visual quality or sustained 120 FPS on an
AYN Thor. Those require a connected device and an actual gameplay run.
