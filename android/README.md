# Witness World Android

A Jetpack Compose Android client for the Witness World local API.

## Build

Requires JDK 17+ and the Android SDK (compileSdk 35). The Gradle wrapper is
checked in, so from the repository root:

```powershell
$env:ANDROID_HOME = 'C:\Android\Sdk'   # or your SDK path
.\android\gradlew.bat -p android assembleDebug --no-daemon
```

This produces `android/app/build/outputs/apk/debug/app-debug.apk` (verified
on the development machine). A release build additionally needs a signing
keystore.

## Configure

The app calls the local API at `http://10.0.2.2:8001` (Android emulator loopback alias). Change `Api.BASE_URL` in `WitnessWorldApp.kt` for a physical device. The manifest allows cleartext traffic because the local preview API is plain HTTP; use HTTPS and remove that flag before shipping to real devices.

## Screens

Currently implemented:

- Witness feed (`/api/feed`) with investor counts and local funding-candidate markers
- BEO directory (`/api/beo/directory`) with depth, coherence and local funding-candidate markers
- First public BEO Grow/profile (`/api/beo/{beo_id}`) with entropy, negative space, BRT phase, genomic signature, reflexivity availability, the funding gate, certification label and suggested public connections from `automatic_policy.matches`

The authenticated create-action, investment, security, and USSD simulator screens are implemented in the web frontend (`frontend/src/witnessWorldViews.jsx`) and in the TypeScript SDK client. The Android app does not implement account sign-in, so its screens are read-only.

## Honest limits

The Android client is a local preview. It does not perform telecom USSD calls, real payment settlement, or validator network operations. WIT amounts are local accounting units, not money.
