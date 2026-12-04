import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/theme/app_theme.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/medical_disclaimer_card.dart';

enum _AuthMode { login, signup, forgot, reset }

class AuthScreen extends ConsumerStatefulWidget {
  const AuthScreen({super.key});

  @override
  ConsumerState<AuthScreen> createState() => _AuthScreenState();
}

class _AuthScreenState extends ConsumerState<AuthScreen> {
  _AuthMode _mode = _AuthMode.login;
  final _formKey = GlobalKey<FormState>();

  final _usernameCtrl = TextEditingController();
  final _emailCtrl = TextEditingController();
  final _passwordCtrl = TextEditingController();
  final _resetTokenCtrl = TextEditingController();
  final _newPassCtrl = TextEditingController();

  bool _obscure = true;
  bool _submitting = false;
  String? _error;
  String? _info;

  @override
  void dispose() {
    _usernameCtrl.dispose();
    _emailCtrl.dispose();
    _passwordCtrl.dispose();
    _resetTokenCtrl.dispose();
    _newPassCtrl.dispose();
    super.dispose();
  }

  Future<void> _openServerSettingsDialog() async {
    final currentUrl = ref.read(serverUrlProvider);
    final ctrl = TextEditingController(text: currentUrl);
    final updated = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Backend Server URL'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Enter your FastAPI DermaScan AI backend URL.\n'
              '• Android Emulator: http://10.0.2.2:8000\n'
              '• Physical Phone on Wi-Fi: http://<PC-IP>:8000\n'
              '• Cloud Render URL: https://your-app.onrender.com',
              style: TextStyle(fontSize: 12),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: ctrl,
              keyboardType: TextInputType.url,
              decoration: const InputDecoration(
                labelText: 'FastAPI Base URL',
                hintText: 'http://10.0.2.2:8000',
              ),
            ),
          ],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, ctrl.text.trim()),
            child: const Text('Save'),
          ),
        ],
      ),
    );
    if (updated != null && updated.isNotEmpty) {
      await ref.read(serverUrlProvider.notifier).updateUrl(updated);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Backend URL updated to $updated')),
        );
      }
    }
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() {
      _submitting = true;
      _error = null;
      _info = null;
    });

    try {
      if (_mode == _AuthMode.login) {
        final ok = await ref
            .read(authProvider.notifier)
            .login(_usernameCtrl.text.trim(), _passwordCtrl.text);
        if (!mounted) return;
        if (ok) {
          context.go('/home');
        } else {
          setState(() => _error = ref.read(authProvider).error ?? 'Login failed.');
        }
      } else if (_mode == _AuthMode.signup) {
        final ok = await ref.read(authProvider.notifier).signUp(
              _usernameCtrl.text.trim(),
              _emailCtrl.text.trim(),
              _passwordCtrl.text,
            );
        if (!mounted) return;
        if (ok) {
          context.go('/home');
        } else {
          setState(() => _error = ref.read(authProvider).error ?? 'Sign up failed.');
        }
      } else if (_mode == _AuthMode.forgot) {
        final res = await ref.read(authServiceProvider).forgotPassword(_emailCtrl.text.trim());
        setState(() {
          _info = (res['message'] ?? 'Reset instructions prepared.').toString();
          final localToken = res['offline_reset_token']?.toString();
          if (localToken != null && localToken.isNotEmpty) {
            _resetTokenCtrl.text = localToken;
            _mode = _AuthMode.reset;
          }
        });
      } else if (_mode == _AuthMode.reset) {
        final res = await ref.read(authServiceProvider).resetPassword(
              resetToken: _resetTokenCtrl.text.trim(),
              newPassword: _newPassCtrl.text,
            );
        setState(() {
          _info = (res['message'] ?? 'Password updated. Please sign in.').toString();
          _passwordCtrl.clear();
          _newPassCtrl.clear();
          _mode = _AuthMode.login;
        });
      }
    } catch (e) {
      setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final serverUrl = ref.watch(serverUrlProvider);

    return Scaffold(
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(22),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  const Row(
                    children: [
                      DermaScanLogo(size: 40),
                      SizedBox(width: 10),
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            'DermaScan AI',
                            style: TextStyle(fontSize: 18, fontWeight: FontWeight.w900),
                          ),
                          Text(
                            'Clinical Vision Platform',
                            style: TextStyle(fontSize: 11, color: DermaColors.medicalBlue),
                          ),
                        ],
                      ),
                    ],
                  ),
                  IconButton(
                    tooltip: 'Configure Backend Server URL',
                    onPressed: _openServerSettingsDialog,
                    icon: const Icon(Icons.dns_outlined),
                  ),
                ],
              ),
              const SizedBox(height: 22),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(20),
                  child: Form(
                    key: _formKey,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        SegmentedButton<_AuthMode>(
                          segments: const [
                            ButtonSegment(value: _AuthMode.login, label: Text('Login')),
                            ButtonSegment(value: _AuthMode.signup, label: Text('Sign Up')),
                            ButtonSegment(value: _AuthMode.forgot, label: Text('Reset')),
                          ],
                          selected: {
                            _mode == _AuthMode.reset ? _AuthMode.forgot : _mode,
                          },
                          onSelectionChanged: (set) {
                            setState(() {
                              _mode = set.first;
                              _error = null;
                              _info = null;
                            });
                          },
                        ),
                        const SizedBox(height: 18),
                        Text(
                          switch (_mode) {
                            _AuthMode.login => 'Welcome back',
                            _AuthMode.signup => 'Create your account',
                            _AuthMode.forgot => 'Forgot Password',
                            _AuthMode.reset => 'Set a New Password',
                          },
                          style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          switch (_mode) {
                            _AuthMode.login =>
                              'Sign in securely to access AI skin analysis, reports, and history.',
                            _AuthMode.signup =>
                              'Passwords are protected using bcrypt / Supabase Auth.',
                            _AuthMode.forgot =>
                              'Enter your registered email to request a password reset.',
                            _AuthMode.reset =>
                              'Confirm your reset token and choose a new password.',
                          },
                          style: TextStyle(
                            fontSize: 12.5,
                            color: Theme.of(context).colorScheme.onSurfaceVariant,
                          ),
                        ),
                        const SizedBox(height: 16),
                        if (_error != null) ...[
                          Container(
                            padding: const EdgeInsets.all(12),
                            decoration: BoxDecoration(
                              color: const Color(0xFFFEE2E2),
                              borderRadius: BorderRadius.circular(12),
                            ),
                            child: Text(
                              _error!,
                              style: const TextStyle(fontSize: 12.5, color: Color(0xFF991B1B)),
                            ),
                          ),
                          const SizedBox(height: 14),
                        ],
                        if (_info != null) ...[
                          Container(
                            padding: const EdgeInsets.all(12),
                            decoration: BoxDecoration(
                              color: const Color(0xFFD1FAE5),
                              borderRadius: BorderRadius.circular(12),
                            ),
                            child: Text(
                              _info!,
                              style: const TextStyle(fontSize: 12.5, color: Color(0xFF065F46)),
                            ),
                          ),
                          const SizedBox(height: 14),
                        ],
                        if (_mode == _AuthMode.login || _mode == _AuthMode.signup) ...[
                          TextFormField(
                            controller: _usernameCtrl,
                            decoration: InputDecoration(
                              labelText:
                                  _mode == _AuthMode.login ? 'Username or Email' : 'Username',
                              prefixIcon: const Icon(Icons.person_outline),
                            ),
                            validator: (v) =>
                                (v == null || v.trim().length < 3) ? 'Enter at least 3 characters' : null,
                          ),
                          const SizedBox(height: 12),
                        ],
                        if (_mode == _AuthMode.signup || _mode == _AuthMode.forgot) ...[
                          TextFormField(
                            controller: _emailCtrl,
                            keyboardType: TextInputType.emailAddress,
                            decoration: const InputDecoration(
                              labelText: 'Email Address',
                              prefixIcon: Icon(Icons.email_outlined),
                            ),
                            validator: (v) => (v == null || !v.contains('@'))
                                ? 'Enter a valid email address'
                                : null,
                          ),
                          const SizedBox(height: 12),
                        ],
                        if (_mode == _AuthMode.login || _mode == _AuthMode.signup) ...[
                          TextFormField(
                            controller: _passwordCtrl,
                            obscureText: _obscure,
                            decoration: InputDecoration(
                              labelText: 'Password',
                              prefixIcon: const Icon(Icons.lock_outline),
                              suffixIcon: IconButton(
                                icon: Icon(_obscure ? Icons.visibility_off : Icons.visibility),
                                onPressed: () => setState(() => _obscure = !_obscure),
                              ),
                            ),
                            validator: (v) => (v == null || v.length < 6)
                                ? 'Password must be at least 6 characters'
                                : null,
                          ),
                          const SizedBox(height: 16),
                        ],
                        if (_mode == _AuthMode.reset) ...[
                          TextFormField(
                            controller: _resetTokenCtrl,
                            decoration: const InputDecoration(
                              labelText: 'Reset Token',
                              prefixIcon: Icon(Icons.vpn_key_outlined),
                            ),
                            validator: (v) =>
                                (v == null || v.trim().isEmpty) ? 'Enter reset token' : null,
                          ),
                          const SizedBox(height: 12),
                          TextFormField(
                            controller: _newPassCtrl,
                            obscureText: true,
                            decoration: const InputDecoration(
                              labelText: 'New Password',
                              prefixIcon: Icon(Icons.lock_reset_outlined),
                            ),
                            validator: (v) =>
                                (v == null || v.length < 6) ? 'Minimum 6 characters' : null,
                          ),
                          const SizedBox(height: 16),
                        ],
                        FilledButton(
                          onPressed: _submitting ? null : _submit,
                          child: _submitting
                              ? const SizedBox(
                                  width: 20,
                                  height: 20,
                                  child: CircularProgressIndicator(
                                    strokeWidth: 2.2,
                                    color: Colors.white,
                                  ),
                                )
                              : Text(
                                  switch (_mode) {
                                    _AuthMode.login => 'Sign In',
                                    _AuthMode.signup => 'Create Account',
                                    _AuthMode.forgot => 'Request Reset Token',
                                    _AuthMode.reset => 'Update Password',
                                  },
                                ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
              const SizedBox(height: 14),
              Center(
                child: TextButton.icon(
                  onPressed: _openServerSettingsDialog,
                  icon: const Icon(Icons.link_rounded, size: 16),
                  label: Text(
                    'Server: $serverUrl',
                    style: const TextStyle(fontSize: 12),
                  ),
                ),
              ),
              const SizedBox(height: 10),
              const MedicalDisclaimerCard(compact: true),
            ],
          ),
        ),
      ),
    );
  }
}
