# Android "App Link Verification" Tester

Tool that helps with checking if an Android application has successfully completed the "App Link Verification" process for Android App Links.

It also supports **iOS**: pass an `.ipa` with `-ipa` to list custom URL schemes and Universal Links, and to verify the `apple-app-site-association` (AASA) file for each associated domain. See [iOS support](#ios-support).

You can see more info about this process [here](https://developer.android.com/training/app-links/verify-site-associations).

## How does it work?

This tool supports 7 operation modes:

* `list-all`: simple enumeration, lists all deep links registered by the application regardless of format
* `list-applinks`: lists all Android App Links registered by the application
* `verify-applinks`: for each App Link, displays checklist with each of the necessary steps for verification, indicates if they've been completed successfully
* `adb-test`: uses `adb` to open all of the application's App Links and allows you to check if they're being automatically opened by the intended application
* `build-poc`: creates an HTML page with links to all of the registered Android App Links, in order to simplify the process of testing their verification process
* `launch-poc`: sends the HTML page created on the previus mode to a connected device (via `adb`), and opens it with Chrome
* `serve-poc`: builds the HTML page and serves it on your LAN (`--port`, default 8000) so you can open it on any phone; this is the iOS replacement for `launch-poc`

It also supports 3 additional flags:

* `clear`: removes the decompiled directory after execution
* `verbose`: prints additional information about the execution
* `ci-cd`: ideal for running in CI/CD pipelines, exits with `1` if any of the App Links are not correctly verified; automatically runs with `clear`and `verbose` flags

## Installation

```
python3 -m pip install -r requirements.txt
```

**Important Notes**

1. If you want to provide an `.apk` file instead of the `AndroidManifest.xml` and `strings.xml`, then you need to have [apktool](https://ibotpeaches.github.io/Apktool/) installed and accessible on the `$PATH`;
2. If you want to use the `adb-test` or `launch-poc` operation modes, you need to have [adb](https://developer.android.com/studio/command-line/adb) installed and accessible on the `$PATH`;
3. If you want to use the `verify-applinks` operation mode or if you want to be able to install the package on the device, you must use the `-apk` option instead of the manifest+strings file combination.
4. If you want to use the `verify-applinks` operation mode, you need to have [apksigner](https://developer.android.com/tools/apksigner) (Android build-tools; `apt install apksigner` on Debian/Kali) installed and accessible on the `$PATH`;
5. If you want to use the `adb-test`, `launch-poc` or `verify-applinks` operation modes you must specify the `-p` option.

## Usage

```
~ python3 Android-App-Link-Verification-Tester/deeplink_analyser.py --help
usage: deeplink_analyser.py [-h] [-apk FILE] [-m FILE] [-s FILE] -op OP
                            [-p PACKAGE] [-v] [-c]

optional arguments:
  -h, --help            show this help message and exit
  -apk FILE             Path to the APK (required for `verify-applinks`
                        operation mode)
  -m FILE, --manifest FILE
                        Path to the AndroidManifest.xml file
  -s FILE, --strings FILE
                        Path to the strings.xml file
  -op OP, --operation-mode OP
                        Operation mode: "list-all", "list-applinks", "verify-
                        applinks", "build-poc", "launch-poc", "adb-test".
  -p PACKAGE, --package PACKAGE
                        Package identifier, e.g.: "com.myorg.appname"
                        (required for some operation modes)
  -v, --verbose         Verbose mode
  --clear               Whether or not the script should delete the decompiled
                        directory after running (default: False)
  --ci-cd               Ideal for running in CI/CD pipelines (default: False)
```

## Examples

### Use an APK to list all registered deep links

```
~ python3 Android-App-Link-Verification-Tester/deeplink_analyser.py \
-op list-all \
-apk <path-to-apk>
```

### Use the manifest+strings file to list all registered Android App links

```
~ python3 Android-App-Link-Verification-Tester/deeplink_analyser.py \
-op list-applinks \
-m <path-to-android-manifest> \
-s <path-to-strings-file>
```

Note that the strings.xml file is typically under `/res/values/strings.xml`.

### Use an APK to check for DALs for all App Links

```
~ python3 Android-App-Link-Verification-Tester/deeplink_analyser.py \
-op verify-applinks \
-apk <path-to-apk> \
-p <package-name>
```

Note that you can also specify the `-v` flag to print the entire DAL file.

An example output for the Twitter Android app would be:

```
~ python3 Android-App-Link-Verification-Tester/deeplink_analyser.py \
-apk com.twitter.android_2021-10-22.apk \
-p com.twitter.android \
-op verify-applinks

[...]

The APK's signing certificate's SHA-256 fingerprint is: 
0F:D9:A0:CF:B0:7B:65:95:09:97:B4:EA:EB:DC:53:93:13:92:39:1A:A4:06:53:8A:3B:04:07:3B:C2:CE:2F:E9

[...]

Checking http://mobile.twitter.com/.*

✓ includes autoverify=true
✓ includes VIEW action
✓ includes BROWSABLE category
✓ includes DEFAULT category
✓ DAL verified

  Relations: 
    - [Standard] delegate_permission/common.get_login_creds
    - [Standard] delegate_permission/common.handle_all_urls
    - [Custom]   delegate_permission/common.use_as_origin

Checking http://twitter.com/.*

✓ includes autoverify=true
✓ includes VIEW action
✓ includes BROWSABLE category
✓ includes DEFAULT category
✓ DAL verified

  Relations: 
    - [Standard] delegate_permission/common.get_login_creds
    - [Standard] delegate_permission/common.handle_all_urls
    - [Custom]   delegate_permission/common.use_as_origin

[...]

Read more about relation strings here: https://developers.google.com/digital-asset-links/v1/relation-strings
```

### Use an APK to automatically test all of the App Links using ADB

```
~ python3 Android-App-Link-Verification-Tester/deeplinks_analyser.py \
-op adb-test \
-apk <path-to-apk> \
-p <package-name>
```

Note that the package was not installed on the phone previously, so the script installed the APK using `adb`.

### Use the manifest+strings file to create a local POC

```
~ python3 Android-App-Link-Verification-Tester/deeplink_analyser.py \
-op build-poc \
-m <path-to-android-manifest> \
-s <path-to-strings-file>
```

### Use an APK to send the POC to the device via adb

```
~ python3 Android-App-Link-Verification-Tester/deeplink_analyser.py \
-op launch-poc \
-apk <path-to-apk> \
-p <package-name>
```

As a result, your Android device should display something like this:

![Screenshot_20210820-210127](https://user-images.githubusercontent.com/39055313/130288058-625056b5-c569-4597-b852-c911de1d4704.png)

Then, you can manually click on each of the links: **if the OS prompts you to choose between Chrome and one or more apps, then the App Link Verification process is not correctly implemented**.

## iOS support

Pass an `.ipa` with `-ipa`. No Mac, Xcode, apktool or decryption is needed: the bundle ID and custom URL schemes come from `Info.plist`, and the entitlements (App ID and associated domains) are read from the main executable's code signature, which is not encrypted even in App Store builds. `embedded.mobileprovision` is used as a fallback when present.

Supported modes: `list-all`, `list-applinks`, `verify-applinks`, `build-poc`, `serve-poc`. (`adb-test` and `launch-poc` are Android only; `-p` is optional because the bundle ID is read from the IPA.)

`verify-applinks` checks, for every `applinks:` domain:

* the domain is declared in `com.apple.developer.associated-domains` (wildcard `*.` and `?mode=developer` entries are recognised)
* `https://<domain>/.well-known/apple-app-site-association` returns 200 over HTTPS with no redirect, is valid JSON and under 128 KB (the legacy root path is tried with a warning; a non-JSON `Content-Type` is a warning)
* Apple's CDN (`app-site-association.cdn-apple.com`) has a copy, and it matches the origin (iOS 14+ devices fetch through the CDN; skipped for `developer`/`managed` mode)
* an `applinks.details` entry lists the app's `TEAMID.bundle.id` in `appID` or `appIDs` (and says so if the bundle ID is listed under a different team)
* the entry's `components` (or legacy `paths`) rules are printed; any URL passed with `-u` is evaluated against them (first match wins, `exclude`, `?` query and `#` fragment rules, `caseSensitive`)

With `--ci-cd`, the script exits with `1` if any domain fails.

### Use an IPA to list all URL schemes and Universal Links

```
~ python3 Android-App-Link-Verification-Tester/deeplink_analyser.py \
-op list-all \
-ipa <path-to-ipa>
```

### Use an IPA to verify Universal Links and test specific URLs

```
~ python3 Android-App-Link-Verification-Tester/deeplink_analyser.py \
-op verify-applinks \
-ipa <path-to-ipa> \
-u https://shop.example.com/p/123 \
-u https://shop.example.com/admin
```

Example output:

```
App ID: ABCDE12345.com.example.shop  (team ABCDE12345, bundle com.example.shop)
Entitlements read from: code signature

Checking https://shop.example.com
✓ associated-domains includes applinks:shop.example.com
✓ AASA served over HTTPS with 200, no redirect
✓ served as application/json
✓ AASA is valid JSON
✓ Apple CDN copy present and matches origin
✓ AASA applinks entry lists ABCDE12345.com.example.shop
✓ Universal Link verified
  Components:
    - {"/":"/admin/*","exclude":true}
    - {"/":"/p/*"}
✓ https://shop.example.com/p/123 -> opens app (matched components[1] {"/":"/p/*"})
! https://shop.example.com/admin -> opens in Safari (excluded by components[0] ...)
```

### Test on a real iPhone

```
~ python3 Android-App-Link-Verification-Tester/deeplink_analyser.py \
-op serve-poc \
-ipa <path-to-ipa> \
-u https://shop.example.com/p/123
```

Open the printed `http://<your-lan-ip>:8000/` URL in Safari on the iPhone (same network) and **tap** each link. Universal Links only open the app when a link is tapped, not when a URL is typed into the address bar. If the page opens in Safari instead of the app, the link is not verified on that device. Universal Link entries only provide the bare `https://domain/`, so use `-u` to add real app URLs.

### Tests

```
python3 -m unittest discover -s tests -v
```

The tests build synthetic IPAs and mock the network, so they run offline.
