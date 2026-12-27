# Mobile Release Checklist (Android & iOS)

## 1. Pre-Release Checks
- [ ] Update `version:` in `pubspec.yaml` (`MAJOR.MINOR.PATCH+BUILD`).
- [ ] Confirm `flutter analyze --no-pub --no-fatal-infos` has zero errors or warnings.
- [ ] Confirm `flutter test --no-pub` passes (including `api_service_test.dart` and `offline_cache_test.dart`).
- [ ] Verify release API base URL defaults to **HTTPS** (cleartext traffic is restricted to `android/app/src/debug/AndroidManifest.xml`).

## 2. Android Signed AAB (Google Play)
1. Generate upload keystore (store securely outside git):
   ```bash
   keytool -genkey -v -keystore ~/pipingqc-upload.jks -keyalg RSA -keysize 2048 -validity 10000 -alias upload
   ```
2. Create `android/key.properties` (never commit):
   ```properties
   storePassword=<PASSWORD>
   keyPassword=<PASSWORD>
   keyAlias=upload
   storeFile=/path/to/pipingqc-upload.jks
   ```
3. Build release App Bundle:
   ```bash
   flutter build appbundle --release
   ```
4. Upload `build/app/outputs/bundle/release/app-release.aab` to Play Console (Internal Testing → Production).

## 3. iOS TestFlight / App Store
1. Open `ios/Runner.xcworkspace` in Xcode on macOS.
2. Configure Signing & Capabilities (Bundle ID, Team, Automatic/Provisioning Profile).
3. Verify `NSCameraUsageDescription` and `NSPhotoLibraryUsageDescription` in `ios/Runner/Info.plist`.
4. Build archive:
   ```bash
   flutter build ipa --release
   ```
5. Upload via Xcode Organizer or Transporter to App Store Connect / TestFlight.

## 4. Flutter 3.47+ Maintenance Note
- The app currently imports `package:flutter/material.dart`, which emits deprecation `info` hints under Flutter 3.47+ recommending `package:material_ui/material_ui.dart`. Plan a dedicated migration once all third-party packages (`fl_chart`, `go_router`, etc.) stabilize on `material_ui`.
