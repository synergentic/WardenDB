# Code Signing & Notarization Guide

Until code signing certificates are configured, GitHub Actions produces **unsigned** builds for Windows, macOS, and Linux so you can test and iterate quickly. First-time users may see Windows SmartScreen or macOS Gatekeeper prompts until signed.

---

## 1. Windows Code Signing (Authenticode)

To remove Windows SmartScreen warnings, obtain a personal **Code Signing Certificate** (issued in your name, e.g., `Juan Hernandez`, separate from any employer certificate):

### Certificate Options
- **Individual / OV Code Signing Certificate** (DigiCert, Sectigo, SSL.com, Certum) stored on an HSM/USB token or cloud HSM (note: since June 2023, CAs require FIPS-compliant HSM/cloud key storage rather than plain `.pfx` files).
- **Azure Trusted Signing** (Microsoft's managed cloud signing service, supports individual identity verification and integrates cleanly with GitHub Actions).

### GitHub Actions Integration
Once you have your signing certificate or Azure Trusted Signing profile:
1. Add repository secrets in **GitHub → Settings → Secrets and variables → Actions**:
   - For PFX/cloud signing: `WIN_CERT_BASE64`, `WIN_CERT_PASSWORD` (or Azure Trusted Signing OIDC secrets: `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`).
2. Sign **both**:
   - `dist\WardenDB\WardenDB.exe` and `dist\WardenDB\wardendb-bridge.exe` (before `Compress-Archive` and `makensis`), AND
   - `dist\WardenDB-Setup-*.exe` (after `makensis`).
3. Example `signtool.exe` command (with RFC 3161 timestamp):
   ```powershell
   signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /a `
     dist\WardenDB\WardenDB.exe dist\WardenDB\wardendb-bridge.exe
   ```

---

## 2. Apple macOS Code Signing & Notarization

To eliminate macOS Gatekeeper (`"WardenDB.app is damaged"` / `"cannot be opened because the developer cannot be verified"`):

### What You Need from Apple
1. Enroll in the **Apple Developer Program** ($99/year) using your personal Apple ID at [developer.apple.com](https://developer.apple.com/).
2. On a Mac (or via Keychain Access CSR), create a **Developer ID Application** certificate (for distributing outside the Mac App Store) and export it with its private key as a `.p12` file.
3. Create an **App Store Connect API Key** (`.p8` file, Key ID, and Issuer ID) under *Users and Access → Integrations → App Store Connect API* for unattended CI notarization with `notarytool`.

### GitHub Actions Secrets to Add Later
- `APPLE_CERT_P12_BASE64` — base64-encoded Developer ID Application `.p12`
- `APPLE_CERT_PASSWORD` — password protecting the `.p12`
- `APPLE_API_KEY_P8` — contents of the `.p8` key
- `APPLE_API_KEY_ID` & `APPLE_API_ISSUER_ID`

### Signing & Notarization Flow in `build-mac.sh`
```bash
# 1. Sign nested binaries & app bundle with Hardened Runtime
codesign --deep --force --options runtime --timestamp \
  --sign "Developer ID Application: Juan Hernandez (<TEAM_ID>)" \
  dist/WardenDB.app

# 2. Build DMG, sign the DMG, submit for notarization, and staple
xcrun notarytool submit dist/WardenDB-*.dmg \
  --key AuthKey.p8 --key-id "$APPLE_API_KEY_ID" --issuer "$APPLE_API_ISSUER_ID" --wait
xcrun stapler staple dist/WardenDB.app
xcrun stapler staple dist/WardenDB-*.dmg
```

*(Note: While testing unsigned macOS builds locally, users can right-click `WardenDB.app` → **Open**, or run `xattr -dr com.apple.quarantine /Applications/WardenDB.app`.)*
