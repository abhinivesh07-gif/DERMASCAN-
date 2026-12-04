import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';
import '../../core/config/app_config.dart';
import '../../core/theme/app_theme.dart';
import '../../data/models/models.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/medical_disclaimer_card.dart';

class HistoryScreen extends ConsumerStatefulWidget {
  const HistoryScreen({super.key});

  @override
  ConsumerState<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends ConsumerState<HistoryScreen> {
  final Set<int> _selectedForCompare = {};
  bool _compareMode = false;

  Future<void> _pickDateRange() async {
    final picked = await showDateRangePicker(
      context: context,
      firstDate: DateTime(2023),
      lastDate: DateTime.now().add(const Duration(days: 1)),
    );
    if (picked != null) {
      final fmt = DateFormat('yyyy-MM-dd');
      final current = ref.read(historyFilterProvider);
      ref.read(historyFilterProvider.notifier).state = (
        category: current.category,
        dateFrom: fmt.format(picked.start),
        dateTo: fmt.format(picked.end),
      );
    }
  }

  void _clearFilters() {
    ref.read(historyFilterProvider.notifier).state = (
      category: null,
      dateFrom: null,
      dateTo: null,
    );
  }

  Future<void> _deleteItem(AnalysisSummary item) async {
    final confirm = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Delete Analysis #${item.id}?'),
        content: const Text(
          'This will permanently remove this analysis record and its stored images from the server.',
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: DermaColors.danger),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (confirm != true) return;

    try {
      await ref.read(apiClientProvider).deleteAnalysis(item.id);
      ref.invalidate(historyProvider);
      ref.invalidate(statsProvider);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Analysis #${item.id} deleted.')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Delete failed: $e')));
      }
    }
  }

  Future<void> _downloadReport(AnalysisSummary item) async {
    try {
      final detail = await ref.read(apiClientProvider).fetchAnalysisById(item.id);
      await ref.read(pdfReportServiceProvider).shareReport(detail);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Report error: $e')));
      }
    }
  }

  void _openCompareSheet(List<AnalysisSummary> allItems) {
    final selected = allItems.where((i) => _selectedForCompare.contains(i.id)).toList();
    if (selected.length != 2) return;
    final api = ref.read(apiClientProvider);

    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Text(
              'Side-by-Side Analysis Comparison',
              style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800),
            ),
            const SizedBox(height: 14),
            Row(
              children: selected.map((a) {
                return Expanded(
                  child: Card(
                    margin: const EdgeInsets.symmetric(horizontal: 4),
                    child: Padding(
                      padding: const EdgeInsets.all(10),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          ClipRRect(
                            borderRadius: BorderRadius.circular(10),
                            child: Image.network(
                              api.resolveMediaUrl(a.imageUrl),
                              height: 110,
                              width: double.infinity,
                              fit: BoxFit.cover,
                            ),
                          ),
                          const SizedBox(height: 8),
                          Text(
                            '#${a.id} • ${a.predictedCategory.toUpperCase()}',
                            style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 12),
                          ),
                          Text(
                            a.predictedShortName,
                            style: const TextStyle(fontSize: 12),
                            maxLines: 2,
                          ),
                          const SizedBox(height: 4),
                          Text(
                            'Conf: ${a.confidencePercentage.toStringAsFixed(1)}%',
                            style: const TextStyle(
                              fontWeight: FontWeight.w700,
                              color: DermaColors.medicalBlue,
                              fontSize: 12,
                            ),
                          ),
                          Text(
                            DateFormat('MMM d, y').format(a.analysisDate.toLocal()),
                            style: const TextStyle(fontSize: 11, color: Colors.grey),
                          ),
                        ],
                      ),
                    ),
                  ),
                );
              }).toList(),
            ),
            const SizedBox(height: 14),
            FilledButton(
              onPressed: () => Navigator.pop(ctx),
              child: const Text('Close Comparison'),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final filter = ref.watch(historyFilterProvider);
    final historyAsync = ref.watch(historyProvider);
    final api = ref.watch(apiClientProvider);

    return Scaffold(
      appBar: AppBar(
        title: const Text('Analysis History'),
        actions: [
          IconButton(
            tooltip: 'Filter by Date',
            onPressed: _pickDateRange,
            icon: const Icon(Icons.date_range_rounded),
          ),
          IconButton(
            tooltip: 'Compare 2 Analyses',
            onPressed: () => setState(() {
              _compareMode = !_compareMode;
              _selectedForCompare.clear();
            }),
            icon: Icon(
              Icons.compare_arrows_rounded,
              color: _compareMode ? DermaColors.medicalBlue : null,
            ),
          ),
        ],
      ),
      body: Column(
        children: [
          // Filter bar
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
            child: Row(
              children: [
                if (filter.dateFrom != null)
                  Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: InputChip(
                      label: Text('${filter.dateFrom} → ${filter.dateTo}',
                          style: const TextStyle(fontSize: 11)),
                      onDeleted: _clearFilters,
                    ),
                  ),
                FilterChip(
                  label: const Text('All', style: TextStyle(fontSize: 11.5)),
                  selected: filter.category == null,
                  onSelected: (_) => ref.read(historyFilterProvider.notifier).state = (
                    category: null,
                    dateFrom: filter.dateFrom,
                    dateTo: filter.dateTo,
                  ),
                ),
                const SizedBox(width: 6),
                ...AppConfig.ham10000ShortNames.keys.map((code) {
                  return Padding(
                    padding: const EdgeInsets.only(right: 6),
                    child: FilterChip(
                      label: Text(code.toUpperCase(), style: const TextStyle(fontSize: 11.5)),
                      selected: filter.category == code,
                      onSelected: (_) => ref.read(historyFilterProvider.notifier).state = (
                        category: filter.category == code ? null : code,
                        dateFrom: filter.dateFrom,
                        dateTo: filter.dateTo,
                      ),
                    ),
                  );
                }),
              ],
            ),
          ),

          if (_compareMode)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              color: DermaColors.medicalBlue.withValues(alpha: 0.12),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Text(
                    'Select 2 records to compare (${_selectedForCompare.length}/2)',
                    style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
                  ),
                  FilledButton(
                    style: FilledButton.styleFrom(
                      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                    ),
                    onPressed: _selectedForCompare.length == 2 && historyAsync.hasValue
                        ? () => _openCompareSheet(historyAsync.requireValue)
                        : null,
                    child: const Text('Compare', style: TextStyle(fontSize: 12)),
                  ),
                ],
              ),
            ),

          Expanded(
            child: RefreshIndicator(
              onRefresh: () async => ref.invalidate(historyProvider),
              child: historyAsync.when(
                data: (items) {
                  if (items.isEmpty) {
                    return ListView(
                      padding: const EdgeInsets.all(24),
                      children: [
                        const SizedBox(height: 60),
                        const Icon(Icons.history_toggle_off_rounded,
                            size: 52, color: Colors.grey),
                        const SizedBox(height: 12),
                        const Text(
                          'No analysis records found',
                          textAlign: TextAlign.center,
                          style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
                        ),
                        const SizedBox(height: 6),
                        const Text(
                          'Start a new skin analysis or adjust your date/category filters.',
                          textAlign: TextAlign.center,
                          style: TextStyle(fontSize: 12.5, color: Colors.grey),
                        ),
                      ],
                    );
                  }

                  return ListView.separated(
                    padding: const EdgeInsets.all(14),
                    itemCount: items.length,
                    separatorBuilder: (_, __) => const SizedBox(height: 10),
                    itemBuilder: (_, index) {
                      final item = items[index];
                      final isChecked = _selectedForCompare.contains(item.id);

                      return Card(
                        child: InkWell(
                          borderRadius: BorderRadius.circular(18),
                          onTap: _compareMode
                              ? () => setState(() {
                                    if (isChecked) {
                                      _selectedForCompare.remove(item.id);
                                    } else if (_selectedForCompare.length < 2) {
                                      _selectedForCompare.add(item.id);
                                    }
                                  })
                              : () => context.push('/results/${item.id}'),
                          child: Padding(
                            padding: const EdgeInsets.all(12),
                            child: Row(
                              children: [
                                if (_compareMode)
                                  Checkbox(
                                    value: isChecked,
                                    onChanged: (_) => setState(() {
                                      if (isChecked) {
                                        _selectedForCompare.remove(item.id);
                                      } else if (_selectedForCompare.length < 2) {
                                        _selectedForCompare.add(item.id);
                                      }
                                    }),
                                  ),
                                ClipRRect(
                                  borderRadius: BorderRadius.circular(12),
                                  child: Image.network(
                                    api.resolveMediaUrl(item.imageUrl),
                                    width: 64,
                                    height: 64,
                                    fit: BoxFit.cover,
                                    errorBuilder: (_, __, ___) => Container(
                                      width: 64,
                                      height: 64,
                                      color: Colors.grey.shade200,
                                      child: const Icon(Icons.image_not_supported_outlined),
                                    ),
                                  ),
                                ),
                                const SizedBox(width: 12),
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      Text(
                                        item.predictedCategoryName,
                                        style: const TextStyle(
                                          fontWeight: FontWeight.w800,
                                          fontSize: 13.5,
                                        ),
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                      ),
                                      const SizedBox(height: 3),
                                      Text(
                                        'ID #${item.id} • ${DateFormat('MMM d, y').format(item.analysisDate.toLocal())} • '
                                        '${item.confidencePercentage.toStringAsFixed(1)}%',
                                        style: const TextStyle(fontSize: 11.5, color: Colors.grey),
                                      ),
                                      const SizedBox(height: 5),
                                      QualityStatusBadge(
                                        status: item.imageQualityStatus,
                                        unsuitable: item.unsuitableFlag,
                                      ),
                                    ],
                                  ),
                                ),
                                if (!_compareMode)
                                  PopupMenuButton<String>(
                                    onSelected: (v) {
                                      if (v == 'view') context.push('/results/${item.id}');
                                      if (v == 'pdf') _downloadReport(item);
                                      if (v == 'delete') _deleteItem(item);
                                    },
                                    itemBuilder: (_) => const [
                                      PopupMenuItem(value: 'view', child: Text('View Report')),
                                      PopupMenuItem(value: 'pdf', child: Text('Download / Share PDF')),
                                      PopupMenuItem(
                                        value: 'delete',
                                        child: Text('Delete Record',
                                            style: TextStyle(color: DermaColors.danger)),
                                      ),
                                    ],
                                  ),
                              ],
                            ),
                          ),
                        ),
                      );
                    },
                  );
                },
                loading: () => const Center(child: CircularProgressIndicator()),
                error: (err, _) => Center(
                  child: Padding(
                    padding: const EdgeInsets.all(24),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const Icon(Icons.cloud_off_rounded, size: 42, color: DermaColors.danger),
                        const SizedBox(height: 10),
                        Text(err.toString(), textAlign: TextAlign.center),
                        const SizedBox(height: 12),
                        FilledButton(
                          onPressed: () => ref.invalidate(historyProvider),
                          child: const Text('Retry'),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
