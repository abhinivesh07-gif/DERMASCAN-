# DermaScan AI — Native Android Mobile Application (Flutter)

Native Material 3 Flutter Android application (`com.dermascan.ai`) connecting directly to the existing **DermaScan AI FastAPI + PyTorch EfficientNet-B0 + OpenCV + ReportLab** backend and optional **Supabase Auth/PostgreSQL**.

## Architecture & Stack
- **UI & Theme:** Flutter Material 3 with Light & Dark medical themes, custom brand splash screen, 3-slide onboarding, and 5-tab bottom navigation (`Home`, `Analyze`, `History`, `AI Assistant`, `Profile`).
- **State & Routing:** `flutter_riverpod` + `go_router` (`StatefulShellRoute.indexedStack`) with protected routes.
- **Networking & Auth:** `dio` HTTP client with auth interceptors, `flutter_secure_storage` (Android encrypted shared preferences), and unified `supabase_flutter` + FastAPI `/api/auth/*` authentication (Login, Sign Up, Forgot Password, Reset Password, Logout, Account Deletion).
- **Vision & Reports:** `image_picker` (Camera & Gallery, JPG/JPEG/PNG/WEBP <= 10 MB, explicit privacy consent), live upload progress, Grad-CAM toggle on Results, `fl_chart` trend visualizations, side-by-side History comparison, and `pdf` + `printing` for backend ReportLab PDF preview, local download, and Android native sharing.

## Connecting the Mobile App to Your Backend

### Option A: Local / LAN FastAPI Backend (Zero Cloud Keys Required)
1. Start the existing FastAPI backend on your PC listening on all LAN interfaces:
   ```powershell
   cd C:\Users\deeks\.gemini\antigravity\scratch\DermaScan-AI
   python run.py --host 0.0.0.0 --no-browser
   ```
2. On **Android Emulator**, the default URL `http://10.0.2.2:8000` connects automatically to your PC's port `8000`.
3. On a **Physical Android Phone** on the same Wi-Fi network:
   - Find your PC's local IPv4 address (`ipconfig`, e.g., `192.168.1.42`).
   - Tap the server icon on the Login screen or go to **Profile → Backend API Server** and enter `http://192.168.1.42:8000`, then tap **Test Backend Connectivity**.

### Option B: Cloud Deployment (Render + Supabase)
Build with `--dart-define` (never embed service-role keys):
```powershell
flutter build apk --release \
  --dart-define=API_BASE_URL=https://your-dermascan-api.onrender.com \
  --dart-define=SUPABASE_URL=https://your-project.supabase.co \
  --dart-define=SUPABASE_ANON_KEY=your-public-anon-key
```

## Installing the Release APK on an Android Device

1. **Via USB (`adb`):**
   ```powershell
   adb install -r build\app\outputs\flutter-apk\app-release.apk
   ```
2. **Direct On-Device Install:**
   - Copy `mobile\build\app\outputs\flutter-apk\app-release.apk` to your Android phone's Downloads folder.
   - Open the APK in your phone's Files app, allow *Install unknown apps* for your file manager if prompted, and tap **Install**.
