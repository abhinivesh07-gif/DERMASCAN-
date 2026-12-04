/// Runtime configuration for DermaScan AI Mobile.
///
/// Secrets such as Supabase service-role keys or external LLM API keys are NEVER
/// placed in Flutter code. Only public runtime endpoints and optional Supabase
/// anon key may be supplied via `--dart-define`.
class AppConfig {
  static const String appName = 'DermaScan AI';
  static const String applicationId = 'com.dermascan.ai';

  /// Default FastAPI backend URL (10.0.2.2 maps to host localhost on Android Emulator).
  /// Users can change this at runtime in Profile -> Backend Server Settings
  /// (e.g. `http://192.168.1.50:8000` on Wi-Fi or `https://your-backend.onrender.com`).
  static const String defaultApiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://10.0.2.2:8000',
  );

  /// Optional Supabase public URL & anon key for cloud auth/database mode.
  static const String supabaseUrl = String.fromEnvironment('SUPABASE_URL', defaultValue: '');
  static const String supabaseAnonKey = String.fromEnvironment('SUPABASE_ANON_KEY', defaultValue: '');

  static bool get isSupabaseConfigured =>
      supabaseUrl.isNotEmpty && supabaseAnonKey.isNotEmpty;

  static const int maxUploadBytes = 10 * 1024 * 1024; // 10 MB
  static const List<String> allowedExtensions = ['jpg', 'jpeg', 'png', 'webp'];

  static const String medicalDisclaimer =
      'DermaScan AI provides experimental AI-based image analysis and is not a '
      'substitute for professional medical diagnosis. Predictions may be inaccurate. '
      'Consult a qualified dermatologist for medical evaluation.';

  static const Map<String, String> ham10000ShortNames = {
    'akiec': "Actinic Keratosis / Bowen's",
    'bcc': 'Basal Cell Carcinoma',
    'bkl': 'Benign Keratosis',
    'df': 'Dermatofibroma',
    'mel': 'Melanoma',
    'nv': 'Melanocytic Nevus',
    'vasc': 'Vascular Lesion',
  };
}
