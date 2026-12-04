import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';
import '../../core/theme/app_theme.dart';
import '../../data/models/models.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/medical_disclaimer_card.dart';

class HomeDashboardScreen extends ConsumerWidget {
  const HomeDashboardScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final auth = ref.watch(authProvider);
    final statsAsync = ref.watch(statsProvider);
    final healthAsync = ref.watch(healthProvider);
    final api = ref.watch(apiClientProvider);
    final userName = auth.user?.username ?? 'Clinician';

    return Scaffold(
      appBar: AppBar(
        title: const Row(
          children: [
            DermaScanLogo(size: 32),
            SizedBox(width: 10),
            Text('DermaScan AI'),
          ],
        ),
        actions: [
          healthAsync.when(
            data: (h) => Padding(
              padding: const EdgeInsets.only(right: 12),
              child: Chip(
                visualDensity: VisualDensity.compact,
                backgroundColor:
                    h.modelLoaded ? const Color(0xFFD1FAE5) : const Color(0xFFFEF3C7),
                side: BorderSide.none,
                avatar: Icon(
                  h.modelLoaded ? Icons.check_circle : Icons.sync,
                  size: 15,
                  color: h.modelLoaded ? const Color(0xFF047857) : const Color(0xFFB45309),
                ),
                label: Text(
                  h.modelLoaded ? 'AI Online' : 'Connecting',
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.w700,
                    color: h.modelLoaded ? const Color(0xFF065F46) : const Color(0xFF92400E),
                  ),
                ),
              ),
            ),
            loading: () => const SizedBox.shrink(),
            error: (_, __) => Padding(
              padding: const EdgeInsets.only(right: 12),
              child: ActionChip(
                visualDensity: VisualDensity.compact,
                backgroundColor: const Color(0xFFFEE2E2),
                side: BorderSide.none,
                avatar: const Icon(Icons.cloud_off, size: 15, color: Color(0xFFB91C1C)),
                label: const Text(
                  'Offline',
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.w700,
                    color: Color(0xFF991B1B),
                  ),
                ),
                onPressed: () => context.go('/profile'),
              ),
            ),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: () async {
          ref.invalidate(statsProvider);
          ref.invalidate(healthProvider);
        },
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            // Hero Welcome Card
            Container(
              padding: const EdgeInsets.all(20),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(20),
                gradient: const LinearGradient(
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                  colors: [DermaColors.navy, DermaColors.navyLight],
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Welcome back, $userName',
                    style: const TextStyle(
                      color: Colors.white,
                      fontSize: 21,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    'Analyze dermoscopic pigmented skin lesions with EfficientNet-B0 & Grad-CAM explainability.',
                    style: TextStyle(color: Colors.blue.shade100, fontSize: 13, height: 1.4),
                  ),
                  const SizedBox(height: 16),
                  SizedBox(
                    width: double.infinity,
                    child: FilledButton.icon(
                      style: FilledButton.styleFrom(
                        backgroundColor: DermaColors.medicalCyan,
                        foregroundColor: DermaColors.navy,
                      ),
                      onPressed: () => context.go('/analyze'),
                      icon: const Icon(Icons.camera_alt_rounded),
                      label: const Text('Start Skin Analysis'),
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 16),

            // Quick Shortcuts Row
            Row(
              children: [
                Expanded(
                  child: _ShortcutCard(
                    icon: Icons.history_rounded,
                    label: 'History',
                    onTap: () => context.go('/history'),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: _ShortcutCard(
                    icon: Icons.smart_toy_rounded,
                    label: 'AI Assistant',
                    onTap: () => context.go('/assistant'),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: _ShortcutCard(
                    icon: Icons.person_rounded,
                    label: 'Profile',
                    onTap: () => context.go('/profile'),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 16),

            // Backend Stats, FL Chart & Recent Analysis
            statsAsync.when(
              data: (stats) => Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: _KpiCard(
                          title: 'Total Analyses',
                          value: '${stats.totalAnalyses}',
                          subtitle: '${stats.analysesToday} today',
                          icon: Icons.analytics_outlined,
                        ),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: _KpiCard(
                          title: 'Avg. Confidence',
                          value: stats.totalAnalyses > 0
                              ? '${stats.averageConfidence.toStringAsFixed(1)}%'
                              : '—',
                          subtitle: 'Calibrated',
                          icon: Icons.verified_outlined,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 16),
                  _TrendsChartCard(trends: stats.analysisTrends),
                  const SizedBox(height: 16),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      const Text(
                        'Recent Analysis',
                        style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800),
                      ),
                      TextButton(
                        onPressed: () => context.go('/history'),
                        child: const Text('View All'),
                      ),
                    ],
                  ),
                  if (stats.recentAnalyses.isEmpty)
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(20),
                        child: Column(
                          children: [
                            const Icon(Icons.photo_camera_outlined,
                                size: 36, color: DermaColors.medicalBlue),
                            const SizedBox(height: 8),
                            const Text(
                              'No analyses recorded yet',
                              style: TextStyle(fontWeight: FontWeight.w700),
                            ),
                            const SizedBox(height: 4),
                            const Text(
                              'Tap Start Skin Analysis to run your first AI evaluation.',
                              textAlign: TextAlign.center,
                              style: TextStyle(fontSize: 12.5, color: Colors.grey),
                            ),
                          ],
                        ),
                      ),
                    )
                  else
                    ...stats.recentAnalyses.take(3).map(
                          (item) => Padding(
                            padding: const EdgeInsets.only(bottom: 10),
                            child: Card(
                              child: ListTile(
                                contentPadding: const EdgeInsets.symmetric(
                                  horizontal: 14,
                                  vertical: 6,
                                ),
                                leading: ClipRRect(
                                  borderRadius: BorderRadius.circular(10),
                                  child: Image.network(
                                    api.resolveMediaUrl(item.imageUrl),
                                    width: 52,
                                    height: 52,
                                    fit: BoxFit.cover,
                                    errorBuilder: (_, __, ___) => Container(
                                      width: 52,
                                      height: 52,
                                      color: Colors.grey.shade200,
                                      child: const Icon(Icons.image_not_supported_outlined),
                                    ),
                                  ),
                                ),
                                title: Text(
                                  item.predictedShortName,
                                  style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14),
                                ),
                                subtitle: Text(
                                  '${DateFormat('MMM d, y').format(item.analysisDate.toLocal())} • '
                                  '${item.confidencePercentage.toStringAsFixed(1)}%',
                                  style: const TextStyle(fontSize: 12),
                                ),
                                trailing: const Icon(Icons.chevron_right_rounded),
                                onTap: () => context.push('/results/${item.id}'),
                              ),
                            ),
                          ),
                        ),
                ],
              ),
              loading: () => const Padding(
                padding: EdgeInsets.symmetric(vertical: 28),
                child: Center(child: CircularProgressIndicator()),
              ),
              error: (err, _) => Card(
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Row(
                        children: [
                          Icon(Icons.wifi_off_rounded, color: DermaColors.danger),
                          SizedBox(width: 8),
                          Text(
                            'Backend Connection Unavailable',
                            style: TextStyle(fontWeight: FontWeight.w800),
                          ),
                        ],
                      ),
                      const SizedBox(height: 8),
                      Text(err.toString(), style: const TextStyle(fontSize: 12.5)),
                      const SizedBox(height: 12),
                      Row(
                        children: [
                          OutlinedButton(
                            onPressed: () => ref.invalidate(statsProvider),
                            child: const Text('Retry'),
                          ),
                          const SizedBox(width: 10),
                          FilledButton(
                            onPressed: () => context.go('/profile'),
                            child: const Text('Server Settings'),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
            ),

            const SizedBox(height: 16),
            // Educational Skincare Card
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Row(
                      children: [
                        Icon(Icons.menu_book_rounded, color: DermaColors.medicalBlue, size: 20),
                        SizedBox(width: 8),
                        Text(
                          'ABCDE Skin Self-Check Education',
                          style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14.5),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    const Text(
                      'Monitor pigmented spots for Asymmetry, irregular Borders, uneven Color, '
                      'Diameter > 6 mm, or Evolving size/shape. Consult a dermatologist promptly '
                      'for any changing or bleeding lesion.',
                      style: TextStyle(fontSize: 12.5, height: 1.45),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 14),
            const MedicalDisclaimerCard(compact: true),
          ],
        ),
      ),
    );
  }
}

class _ShortcutCard extends StatelessWidget {
  final IconData icon;
  final String label;
  final VoidCallback onTap;

  const _ShortcutCard({required this.icon, required this.label, required this.onTap});

  @override
  Widget build(BuildContext context) {
    return Card(
      child: InkWell(
        borderRadius: BorderRadius.circular(18),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 14, horizontal: 8),
          child: Column(
            children: [
              Icon(icon, color: DermaColors.medicalBlue, size: 24),
              const SizedBox(height: 6),
              Text(
                label,
                style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _KpiCard extends StatelessWidget {
  final String title;
  final String value;
  final String subtitle;
  final IconData icon;

  const _KpiCard({
    required this.title,
    required this.value,
    required this.subtitle,
    required this.icon,
  });

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Text(
                  title,
                  style: TextStyle(
                    fontSize: 11.5,
                    fontWeight: FontWeight.w700,
                    color: Theme.of(context).colorScheme.onSurfaceVariant,
                  ),
                ),
                Icon(icon, size: 18, color: DermaColors.medicalBlue),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              value,
              style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w900),
            ),
            const SizedBox(height: 2),
            Text(
              subtitle,
              style: TextStyle(
                fontSize: 11,
                color: Theme.of(context).colorScheme.onSurfaceVariant,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _TrendsChartCard extends StatelessWidget {
  final List<TrendPoint> trends;
  const _TrendsChartCard({required this.trends});

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Analysis Activity Trend',
              style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w800),
            ),
            const SizedBox(height: 4),
            Text(
              'Daily scans completed (FL Chart)',
              style: TextStyle(
                fontSize: 11.5,
                color: Theme.of(context).colorScheme.onSurfaceVariant,
              ),
            ),
            const SizedBox(height: 16),
            SizedBox(
              height: 170,
              child: trends.isEmpty
                  ? const Center(
                      child: Text(
                        'Complete scans to visualize trend history.',
                        style: TextStyle(fontSize: 12, color: Colors.grey),
                      ),
                    )
                  : BarChart(
                      BarChartData(
                        borderData: FlBorderData(show: false),
                        gridData: const FlGridData(show: true, drawVerticalLine: false),
                        titlesData: FlTitlesData(
                          topTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
                          rightTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
                          leftTitles: AxisTitles(
                            sideTitles: SideTitles(
                              showTitles: true,
                              reservedSize: 28,
                              interval: 1,
                              getTitlesWidget: (v, _) => Text(
                                v.toInt().toString(),
                                style: const TextStyle(fontSize: 10),
                              ),
                            ),
                          ),
                          bottomTitles: AxisTitles(
                            sideTitles: SideTitles(
                              showTitles: true,
                              getTitlesWidget: (v, _) {
                                final idx = v.toInt();
                                if (idx < 0 || idx >= trends.length) {
                                  return const SizedBox.shrink();
                                }
                                final parts = trends[idx].date.split('-');
                                final label = parts.length == 3 ? '${parts[1]}/${parts[2]}' : trends[idx].date;
                                return Padding(
                                  padding: const EdgeInsets.only(top: 6),
                                  child: Text(label, style: const TextStyle(fontSize: 10)),
                                );
                              },
                            ),
                          ),
                        ),
                        barGroups: trends.asMap().entries.map((e) {
                          return BarChartGroupData(
                            x: e.key,
                            barRods: [
                              BarChartRodData(
                                toY: e.value.analyses.toDouble(),
                                width: 18,
                                color: DermaColors.medicalBlue,
                                borderRadius: const BorderRadius.vertical(top: Radius.circular(6)),
                              ),
                            ],
                          );
                        }).toList(),
                      ),
                    ),
            ),
          ],
        ),
      ),
    );
  }
}
