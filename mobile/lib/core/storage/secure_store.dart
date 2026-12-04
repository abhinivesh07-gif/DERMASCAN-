import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';
import '../config/app_config.dart';

class SecureStore {
  static const _storage = FlutterSecureStorage(
    aOptions: AndroidOptions(encryptedSharedPreferences: true),
  );

  static const _kToken = 'dermascan_access_token';
  static const _kUserId = 'dermascan_user_id';
  static const _kUsername = 'dermascan_username';
  static const _kEmail = 'dermascan_email';

  static const _kOnboardingDone = 'dermascan_onboarding_done';
  static const _kApiBaseUrl = 'dermascan_api_base_url';
  static const _kDarkMode = 'dermascan_dark_mode';
  static const _kUploadConsent = 'dermascan_upload_consent';

  Future<void> saveSession({
    required String token,
    required int userId,
    required String username,
    required String email,
  }) async {
    await _storage.write(key: _kToken, value: token);
    await _storage.write(key: _kUserId, value: userId.toString());
    await _storage.write(key: _kUsername, value: username);
    await _storage.write(key: _kEmail, value: email);
  }

  Future<String?> getToken() => _storage.read(key: _kToken);
  Future<String?> getUserId() => _storage.read(key: _kUserId);
  Future<String?> getUsername() => _storage.read(key: _kUsername);
  Future<String?> getEmail() => _storage.read(key: _kEmail);

  Future<void> clearSession() async {
    await _storage.delete(key: _kToken);
    await _storage.delete(key: _kUserId);
    await _storage.delete(key: _kUsername);
    await _storage.delete(key: _kEmail);
  }

  Future<bool> isOnboardingCompleted() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getBool(_kOnboardingDone) ?? false;
  }

  Future<void> setOnboardingCompleted(bool value) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_kOnboardingDone, value);
  }

  Future<String> getApiBaseUrl() async {
    final prefs = await SharedPreferences.getInstance();
    final saved = prefs.getString(_kApiBaseUrl);
    if (saved != null && saved.trim().isNotEmpty) {
      return saved.trim().replaceAll(RegExp(r'/+$'), '');
    }
    return AppConfig.defaultApiBaseUrl;
  }

  Future<void> setApiBaseUrl(String url) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kApiBaseUrl, url.trim().replaceAll(RegExp(r'/+$'), ''));
  }

  Future<bool> isDarkMode() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getBool(_kDarkMode) ?? false;
  }

  Future<void> setDarkMode(bool value) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_kDarkMode, value);
  }

  Future<bool> hasUploadConsent() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getBool(_kUploadConsent) ?? false;
  }

  Future<void> setUploadConsent(bool value) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_kUploadConsent, value);
  }
}
