import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../core/config/app_config.dart';
import '../core/storage/secure_store.dart';
import '../data/models/models.dart';
import '../data/services/api_client.dart';
import '../data/services/auth_service.dart';
import '../data/services/pdf_report_service.dart';

final secureStoreProvider = Provider<SecureStore>((ref) => SecureStore());

final serverUrlProvider = StateNotifierProvider<ServerUrlNotifier, String>((ref) {
  return ServerUrlNotifier(ref.read(secureStoreProvider));
});

class ServerUrlNotifier extends StateNotifier<String> {
  final SecureStore _store;
  ServerUrlNotifier(this._store) : super(AppConfig.defaultApiBaseUrl) {
    _load();
  }

  Future<void> _load() async {
    state = await _store.getApiBaseUrl();
  }

  Future<void> updateUrl(String url) async {
    final cleaned = url.trim().replaceAll(RegExp(r'/+$'), '');
    await _store.setApiBaseUrl(cleaned);
    state = cleaned;
  }
}

final apiClientProvider = Provider<DermaApiClient>((ref) {
  final store = ref.watch(secureStoreProvider);
  final baseUrl = ref.watch(serverUrlProvider);
  return DermaApiClient(store, baseUrl: baseUrl);
});

final authServiceProvider = Provider<AuthService>((ref) {
  return AuthService(ref.watch(apiClientProvider), ref.watch(secureStoreProvider));
});

final pdfReportServiceProvider = Provider<PdfReportService>((ref) {
  return PdfReportService(ref.watch(apiClientProvider));
});

final themeModeProvider = StateNotifierProvider<ThemeModeNotifier, ThemeMode>((ref) {
  return ThemeModeNotifier(ref.read(secureStoreProvider));
});

class ThemeModeNotifier extends StateNotifier<ThemeMode> {
  final SecureStore _store;
  ThemeModeNotifier(this._store) : super(ThemeMode.light) {
    _load();
  }

  Future<void> _load() async {
    final isDark = await _store.isDarkMode();
    state = isDark ? ThemeMode.dark : ThemeMode.light;
  }

  Future<void> toggle(bool dark) async {
    await _store.setDarkMode(dark);
    state = dark ? ThemeMode.dark : ThemeMode.light;
  }
}

class AuthState {
  final UserProfile? user;
  final bool initialized;
  final bool loading;
  final String? error;

  const AuthState({
    this.user,
    this.initialized = false,
    this.loading = false,
    this.error,
  });

  bool get isAuthenticated => user != null;

  AuthState copyWith({
    UserProfile? user,
    bool clearUser = false,
    bool? initialized,
    bool? loading,
    String? error,
    bool clearError = false,
  }) {
    return AuthState(
      user: clearUser ? null : (user ?? this.user),
      initialized: initialized ?? this.initialized,
      loading: loading ?? this.loading,
      error: clearError ? null : (error ?? this.error),
    );
  }
}

final authProvider = StateNotifierProvider<AuthNotifier, AuthState>((ref) {
  return AuthNotifier(ref.watch(authServiceProvider));
});

class AuthNotifier extends StateNotifier<AuthState> {
  final AuthService _auth;

  AuthNotifier(this._auth) : super(const AuthState()) {
    restore();
  }

  Future<void> restore() async {
    final u = await _auth.restoreSession();
    state = state.copyWith(user: u, initialized: true, clearError: true);
  }

  Future<bool> login(String identifier, String password) async {
    state = state.copyWith(loading: true, clearError: true);
    try {
      final user = await _auth.login(identifier: identifier, password: password);
      state = state.copyWith(user: user, loading: false, initialized: true);
      return true;
    } catch (e) {
      state = state.copyWith(loading: false, error: e.toString());
      return false;
    }
  }

  Future<bool> signUp(String username, String email, String password) async {
    state = state.copyWith(loading: true, clearError: true);
    try {
      final user = await _auth.signUp(username: username, email: email, password: password);
      state = state.copyWith(user: user, loading: false, initialized: true);
      return true;
    } catch (e) {
      state = state.copyWith(loading: false, error: e.toString());
      return false;
    }
  }

  Future<void> logout() async {
    state = state.copyWith(loading: true);
    await _auth.logout();
    state = const AuthState(initialized: true);
  }

  Future<void> deleteAccount() async {
    final u = state.user;
    if (u == null) return;
    state = state.copyWith(loading: true);
    await _auth.deleteAccount(u);
    state = const AuthState(initialized: true);
  }
}

final healthProvider = FutureProvider.autoDispose<BackendHealth>((ref) async {
  return ref.watch(apiClientProvider).fetchHealth();
});

final statsProvider = FutureProvider.autoDispose<DashboardStats>((ref) async {
  return ref.watch(apiClientProvider).fetchStatistics();
});

final historyFilterProvider = StateProvider<({String? category, String? dateFrom, String? dateTo})>(
  (ref) => (category: null, dateFrom: null, dateTo: null),
);

final historyProvider = FutureProvider.autoDispose<List<AnalysisSummary>>((ref) async {
  final filter = ref.watch(historyFilterProvider);
  return ref.watch(apiClientProvider).fetchAnalyses(
        category: filter.category,
        dateFrom: filter.dateFrom,
        dateTo: filter.dateTo,
      );
});

final analysisDetailProvider =
    FutureProvider.autoDispose.family<AnalysisDetail, int>((ref, id) async {
  return ref.watch(apiClientProvider).fetchAnalysisById(id);
});
