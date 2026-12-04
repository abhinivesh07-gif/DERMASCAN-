import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/config/app_config.dart';
import '../../core/theme/app_theme.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/medical_disclaimer_card.dart';

class ProfileScreen extends ConsumerStatefulWidget {
  const ProfileScreen({super.key});

  @override
  ConsumerState<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends ConsumerState<ProfileScreen> {
  bool _uploadConsent = false;
  bool _testingConnection = false;
  String? _connectionStatus;

  @override
  void initState() {
    super.initState();
    _loadConsent();
  }

  Future<void> _loadConsent() async {
    final c = await ref.read(secureStoreProvider).hasUploadConsent();
    if (mounted) setState(() => _uploadConsent = c);
  }

  Future<void> _editServerUrl() async {
    final ctrl = TextEditingController(text: ref.read(serverUrlProvider));
    final result = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('FastAPI Backend URL'),
        content: TextField(
          controller: ctrl,
          keyboardType: TextInputType.url,
          decoration: const InputDecoration(
            labelText: 'Server URL',
            hintText: 'http://10.0.2.2:8000',
          ),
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
    if (result != null && result.isNotEmpty) {
      await ref.read(serverUrlProvider.notifier).updateUrl(result);
      ref.invalidate(healthProvider);
      ref.invalidate(statsProvider);
      ref.invalidate(historyProvider);
    }
  }

  Future<void> _testBackendConnection() async {
    setState(() {
      _testingConnection = true;
      _connectionStatus = null;
    });
    try {
      final h = await ref.read(apiClientProvider).fetchHealth();
      setState(() {
        _connectionStatus =
            'Connected! Model: ${h.modelVersion ?? 'loaded'} (${h.device.toUpperCase()}) • DB: ${h.databaseConnected ? 'OK' : 'Error'}';
      });
    } catch (e) {
      setState(() => _connectionStatus = 'Failed: $e');
    } finally {
      if (mounted) setState(() => _testingConnection = false);
    }
  }

  Future<void> _confirmDeleteAccount() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete Account & Data?'),
        content: const Text(
          'This will request permanent deletion of your profile, analysis history, and stored skin images.',
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: DermaColors.danger),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Delete Account'),
          ),
        ],
      ),
    );
    if (ok != true) return;
    try {
      await ref.read(authProvider.notifier).deleteAccount();
      if (mounted) context.go('/auth');
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Error: $e')));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final auth = ref.watch(authProvider);
    final themeMode = ref.watch(themeModeProvider);
    final serverUrl = ref.watch(serverUrlProvider);
    final user = auth.user;

    return Scaffold(
      appBar: AppBar(title: const Text('Profile & Settings')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          // Profile Card
          Card(
            child: Padding(
              padding: const EdgeInsets.all(18),
              child: Row(
                children: [
                  CircleAvatar(
                    radius: 28,
                    backgroundColor: DermaColors.navy,
                    child: Text(
                      (user?.username.isNotEmpty == true ? user!.username[0] : 'D').toUpperCase(),
                      style: const TextStyle(
                        color: Colors.white,
                        fontSize: 22,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                  const SizedBox(width: 14),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          user?.username ?? 'Guest Profile',
                          style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          user?.email ?? 'Not signed in',
                          style: const TextStyle(fontSize: 12.5, color: Colors.grey),
                        ),
                        const SizedBox(height: 6),
                        Container(
                          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                          decoration: BoxDecoration(
                            color: DermaColors.medicalBlue.withValues(alpha: 0.12),
                            borderRadius: BorderRadius.circular(8),
                          ),
                          child: Text(
                            user?.authProvider == 'supabase'
                                ? 'Supabase Auth'
                                : 'Secure FastAPI Auth (bcrypt)',
                            style: const TextStyle(
                              fontSize: 11,
                              fontWeight: FontWeight.w700,
                              color: DermaColors.medicalBlue,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 14),

          // Appearance & Backend Settings
          Card(
            child: Column(
              children: [
                SwitchListTile(
                  secondary: const Icon(Icons.dark_mode_outlined),
                  title: const Text('Dark Theme', style: TextStyle(fontWeight: FontWeight.w600)),
                  subtitle: const Text('Switch between clinical light and dark mode',
                      style: TextStyle(fontSize: 12)),
                  value: themeMode == ThemeMode.dark,
                  onChanged: (v) => ref.read(themeModeProvider.notifier).toggle(v),
                ),
                const Divider(height: 1),
                ListTile(
                  leading: const Icon(Icons.dns_outlined),
                  title: const Text('Backend API Server',
                      style: TextStyle(fontWeight: FontWeight.w600)),
                  subtitle: Text(serverUrl, style: const TextStyle(fontSize: 12)),
                  trailing: const Icon(Icons.edit_outlined, size: 18),
                  onTap: _editServerUrl,
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 0, 16, 14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      OutlinedButton.icon(
                        onPressed: _testingConnection ? null : _testBackendConnection,
                        icon: _testingConnection
                            ? const SizedBox(
                                width: 16,
                                height: 16,
                                child: CircularProgressIndicator(strokeWidth: 2),
                              )
                            : const Icon(Icons.wifi_tethering_rounded, size: 18),
                        label: const Text('Test Backend Connectivity'),
                      ),
                      if (_connectionStatus != null) ...[
                        const SizedBox(height: 8),
                        Text(
                          _connectionStatus!,
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                            color: _connectionStatus!.startsWith('Connected')
                                ? DermaColors.success
                                : DermaColors.danger,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 14),

          // Privacy & History Management
          Card(
            child: Column(
              children: [
                SwitchListTile(
                  secondary: const Icon(Icons.privacy_tip_outlined),
                  title: const Text('Image Storage Consent',
                      style: TextStyle(fontWeight: FontWeight.w600)),
                  subtitle: const Text(
                    'Allow uploading skin images to your configured backend for analysis history',
                    style: TextStyle(fontSize: 12),
                  ),
                  value: _uploadConsent,
                  onChanged: (v) async {
                    await ref.read(secureStoreProvider).setUploadConsent(v);
                    setState(() => _uploadConsent = v);
                  },
                ),
                const Divider(height: 1),
                ListTile(
                  leading: const Icon(Icons.history_rounded),
                  title: const Text('Manage Analysis History',
                      style: TextStyle(fontWeight: FontWeight.w600)),
                  subtitle: const Text('View, compare, export, or delete stored scans',
                      style: TextStyle(fontSize: 12)),
                  trailing: const Icon(Icons.chevron_right_rounded),
                  onTap: () => context.go('/history'),
                ),
                const Divider(height: 1),
                ListTile(
                  leading: const Icon(Icons.info_outline_rounded),
                  title: const Text('Application Info',
                      style: TextStyle(fontWeight: FontWeight.w600)),
                  subtitle: Text(
                    '${AppConfig.appName} v1.0.0 • ${AppConfig.applicationId}',
                    style: const TextStyle(fontSize: 12),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),

          // Logout & Account Deletion
          FilledButton.icon(
            onPressed: () async {
              await ref.read(authProvider.notifier).logout();
              if (context.mounted) context.go('/auth');
            },
            icon: const Icon(Icons.logout_rounded),
            label: const Text('Log Out'),
          ),
          const SizedBox(height: 10),
          OutlinedButton.icon(
            style: OutlinedButton.styleFrom(
              foregroundColor: DermaColors.danger,
              side: const BorderSide(color: Color(0xFFFCA5A5)),
            ),
            onPressed: _confirmDeleteAccount,
            icon: const Icon(Icons.delete_forever_outlined),
            label: const Text('Request Account Deletion'),
          ),
          const SizedBox(height: 16),
          const MedicalDisclaimerCard(compact: true),
        ],
      ),
    );
  }
}
