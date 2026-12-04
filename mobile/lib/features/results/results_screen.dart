import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';
import '../../core/theme/app_theme.dart';
import '../../data/models/models.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/medical_disclaimer_card.dart';

class ResultsScreen extends ConsumerStatefulWidget {
  final int analysisId;
  final AnalysisDetail? initialDetail;

  const ResultsScreen({
    super.key,
    required this.analysisId,
    this.initialDetail,
  });

  @override
  ConsumerState<ResultsScreen> createState() => _ResultsScreenState();
}

class _ResultsScreenState extends ConsumerState<ResultsScreen> {
  bool _showGradCam = true;
  bool _busyPdf = false;
  bool _togglingFlag = false;
  AnalysisDetail? _overrideDetail;

  Future<void> _toggleUnsuitable(AnalysisDetail detail) async {
    setState(() => _togglingFlag = true);
    try {
      final updated = await ref
          .read(apiClientProvider)
          .setUnsuitableFlag(detail.id, !detail.unsuitableFlag);
      ref.invalidate(historyProvider);
      if (mounted) setState(() => _overrideDetail = updated);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    } finally {
      if (mounted) setState(() => _togglingFlag = false);
    }
  }

  Future<void> _handlePdfAction(AnalysisDetail detail, {required bool share}) async {
    setState(() => _busyPdf = true);
    try {
      final pdfService = ref.read(pdfReportServiceProvider);
      if (share) {
        await pdfService.shareReport(detail);
      } else {
        await pdfService.previewAndPrint(detail);
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('PDF error: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _busyPdf = false);
    }
  }

  Future<void> _savePdfLocally(AnalysisDetail detail) async {
    setState(() => _busyPdf = true);
    try {
      final file = await ref.read(pdfReportServiceProvider).savePdfToDevice(detail);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('PDF saved locally: ${file.path}')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Download failed: $e')));
      }
    } finally {
      if (mounted) setState(() => _busyPdf = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final asyncDetail = ref.watch(analysisDetailProvider(widget.analysisId));
    final preloaded = _overrideDetail ?? widget.initialDetail;

    return Scaffold(
      appBar: AppBar(
        title: Text('Analysis #${widget.analysisId}'),
        actions: [
          if (preloaded != null || asyncDetail.hasValue)
            IconButton(
              tooltip: 'Share PDF Report',
              onPressed: _busyPdf
                  ? null
                  : () => _handlePdfAction(
                        preloaded ?? asyncDetail.requireValue,
                        share: true,
                      ),
              icon: const Icon(Icons.share_outlined),
            ),
        ],
      ),
      body: preloaded != null
          ? _buildContent(context, preloaded)
          : asyncDetail.when(
              data: (detail) => _buildContent(context, detail),
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (err, _) => Center(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const Icon(Icons.error_outline, size: 44, color: DermaColors.danger),
                      const SizedBox(height: 12),
                      Text(err.toString(), textAlign: TextAlign.center),
                      const SizedBox(height: 14),
                      FilledButton(
                        onPressed: () => ref.invalidate(analysisDetailProvider(widget.analysisId)),
                        child: const Text('Retry'),
                      ),
                    ],
                  ),
                ),
              ),
            ),
    );
  }

  Widget _buildContent(BuildContext context, AnalysisDetail d) {
    final api = ref.watch(apiClientProvider);
    final imgUrl = api.resolveMediaUrl(_showGradCam && d.gradcamUrl != null ? d.gradcamUrl! : d.imageUrl);
    final predStatus = d.predictionStatus.toUpperCase();
    final isNormal = predStatus == 'NORMAL' || d.predictedCategory == 'normal_skin';
    final isInconclusive =
        predStatus == 'INCONCLUSIVE' || d.predictedCategory == 'inconclusive' || d.unsuitableFlag;
    final isPossibleLesion = !isNormal && !isInconclusive;
    final isEmergency = d.urgency == 'emergency';
    final isHighRisk = isEmergency ||
        d.urgency == 'high' ||
        const {'mel', 'bcc', 'scc', 'akiec', 'ack', 'kaposi_sarcoma', 'stevens_johnson_syndrome', 'cellulitis'}
            .contains(d.predictedCategory);

    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        const MedicalDisclaimerCard(compact: true),
        const SizedBox(height: 14),

        // Image + Grad-CAM Toggle Card
        Card(
          clipBehavior: Clip.antiAlias,
          child: Column(
            children: [
              Container(
                color: DermaColors.navy,
                height: 255,
                width: double.infinity,
                child: Image.network(
                  imgUrl,
                  fit: BoxFit.contain,
                  errorBuilder: (_, __, ___) => const Center(
                    child: Icon(Icons.broken_image_outlined, color: Colors.white54, size: 42),
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    QualityStatusBadge(
                      status: d.imageQualityStatus,
                      unsuitable: d.unsuitableFlag,
                    ),
                    if (d.gradcamUrl != null)
                      SegmentedButton<bool>(
                        segments: const [
                          ButtonSegment(value: false, label: Text('Original', style: TextStyle(fontSize: 11))),
                          ButtonSegment(value: true, label: Text('Grad-CAM', style: TextStyle(fontSize: 11))),
                        ],
                        selected: {_showGradCam},
                        onSelectionChanged: (s) => setState(() => _showGradCam = s.first),
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 14),

        // Quality warnings if present
        if (d.unsuitableFlag || d.qualityAssessment.warnings.isNotEmpty) ...[
          Container(
            padding: const EdgeInsets.all(14),
            decoration: BoxDecoration(
              color: const Color(0xFFFEE2E2),
              borderRadius: BorderRadius.circular(14),
              border: Border.all(color: const Color(0xFFFCA5A5)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'Image Quality Notice',
                  style: TextStyle(fontWeight: FontWeight.w800, color: Color(0xFF991B1B)),
                ),
                const SizedBox(height: 4),
                ...d.qualityAssessment.warnings.map(
                  (w) => Padding(
                    padding: const EdgeInsets.only(top: 3),
                    child: Text('• $w', style: const TextStyle(fontSize: 12, color: Color(0xFF7F1D1D))),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 14),
        ],

        // Primary Outcome Card (NORMAL | INCONCLUSIVE | POSSIBLE LESION)
        if (!isPossibleLesion)
          Card(
            color: isNormal ? const Color(0xFFECFDF5) : const Color(0xFFFFFBEB),
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                    decoration: BoxDecoration(
                      color: isNormal ? const Color(0xFF047857) : const Color(0xFFD97706),
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: Text(
                      isNormal ? 'NORMAL' : 'INCONCLUSIVE',
                      style: const TextStyle(
                        color: Colors.white,
                        fontSize: 11,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(
                    isNormal
                        ? 'No Supported Visible Skin Lesion Detected'
                        : 'Unable to Reliably Analyze This Image',
                    style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w900),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    d.warningMessage.isNotEmpty ? d.warningMessage : d.triageNote,
                    style: const TextStyle(fontSize: 12.5, height: 1.45),
                  ),
                ],
              ),
            ),
          )
        else ...[
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text(
                        DateFormat('MMM d, y • h:mm a').format(d.analysisDate.toLocal()),
                        style: const TextStyle(fontSize: 11.5, color: Colors.grey),
                      ),
                      Row(
                        children: [
                          if (isEmergency)
                            Container(
                              margin: const EdgeInsets.only(right: 6),
                              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                              decoration: BoxDecoration(
                                color: DermaColors.danger,
                                borderRadius: BorderRadius.circular(8),
                              ),
                              child: const Text(
                                'EMERGENCY',
                                style: TextStyle(
                                  color: Colors.white,
                                  fontSize: 10,
                                  fontWeight: FontWeight.w900,
                                ),
                              ),
                            ),
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                            decoration: BoxDecoration(
                              color: DermaColors.navy,
                              borderRadius: BorderRadius.circular(8),
                            ),
                            child: Text(
                              d.predictedCategory.toUpperCase(),
                              style: const TextStyle(
                                color: Colors.white,
                                fontSize: 11,
                                fontWeight: FontWeight.w800,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  Text(
                    d.predictedCategoryName,
                    style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w900),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    d.clinicalGroup,
                    style: TextStyle(
                      fontSize: 12.5,
                      fontWeight: FontWeight.w700,
                      color: isHighRisk ? DermaColors.danger : DermaColors.medicalBlue,
                    ),
                  ),
                  const SizedBox(height: 14),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      const Text(
                        'Calibrated Model Confidence',
                        style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700),
                      ),
                      Text(
                        '${d.confidencePercentage.toStringAsFixed(2)}%',
                        style: const TextStyle(
                          fontSize: 18,
                          fontWeight: FontWeight.w900,
                          color: DermaColors.medicalBlue,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 6),
                  LinearProgressIndicator(
                    value: d.confidenceScore.clamp(0.0, 1.0),
                    minHeight: 8,
                    borderRadius: BorderRadius.circular(10),
                    color: DermaColors.medicalBlue,
                    backgroundColor: DermaColors.medicalBlue.withValues(alpha: 0.15),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    d.analysisMode == 'clinical'
                        ? 'Calibrated relative probability among ${d.allPredictions.isNotEmpty ? d.allPredictions.length : 65} trained clinical skin conditions — NOT a confirmed medical diagnosis.'
                        : 'Calibrated relative probability among the 7 HAM10000 dermoscopic categories — NOT a confirmed medical diagnosis.',
                    style: const TextStyle(fontSize: 11, color: Colors.grey),
                  ),
                  if (d.uncertainty != null) ...[
                    const SizedBox(height: 10),
                    Container(
                      padding: const EdgeInsets.all(10),
                      decoration: BoxDecoration(
                        color: d.uncertainty!.isUncertain
                            ? const Color(0xFFFFFBEB)
                            : Colors.grey.withValues(alpha: 0.08),
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: Text(
                        'Uncertainty (${d.uncertainty!.level.toUpperCase()}): ${d.uncertainty!.message}',
                        style: const TextStyle(fontSize: 11.5, height: 1.4),
                      ),
                    ),
                  ],
                  const SizedBox(height: 12),
                  Text(d.triageNote, style: const TextStyle(fontSize: 12.5, height: 1.45)),
                ],
              ),
            ),
          ),
          const SizedBox(height: 14),

          // Common Symptoms & Recommended Next Steps Cards
          if (d.symptoms.isNotEmpty) ...[
            _BulletSectionCard(
              title: 'Common Symptoms',
              icon: Icons.medical_information_outlined,
              color: DermaColors.medicalBlue,
              items: d.symptoms,
            ),
            const SizedBox(height: 12),
          ],
          if (d.recommendedNextSteps.isNotEmpty) ...[
            _BulletSectionCard(
              title: isEmergency ? 'Urgent Recommended Next Steps' : 'Recommended Next Steps',
              icon: isEmergency ? Icons.emergency_outlined : Icons.directions_walk_rounded,
              color: isEmergency ? DermaColors.danger : DermaColors.success,
              items: d.recommendedNextSteps,
            ),
            const SizedBox(height: 12),
          ],
          if (d.possibleCauses.isNotEmpty) ...[
            _BulletSectionCard(
              title: 'Possible Causes & Risk Factors',
              icon: Icons.science_outlined,
              color: DermaColors.navy,
              items: d.possibleCauses,
            ),
            const SizedBox(height: 12),
          ],
          if (d.diagnosticMethodsUsedByDoctors.isNotEmpty) ...[
            _BulletSectionCard(
              title: 'How Dermatologists Confirm Diagnosis',
              icon: Icons.verified_user_outlined,
              color: DermaColors.medicalBlue,
              items: d.diagnosticMethodsUsedByDoctors,
            ),
            const SizedBox(height: 12),
          ],
          if (d.whenToSeekUrgentCare.isNotEmpty) ...[
            _BulletSectionCard(
              title: 'When to Seek Urgent Care',
              icon: Icons.local_hospital_outlined,
              color: DermaColors.danger,
              items: d.whenToSeekUrgentCare,
            ),
            const SizedBox(height: 12),
          ],

          // Top-Three Predictions
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'Top-Three Model Predictions',
                    style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800),
                  ),
                  const SizedBox(height: 12),
                  ...d.topPredictions.asMap().entries.map((entry) {
                    final p = entry.value;
                    return Padding(
                      padding: const EdgeInsets.only(bottom: 10),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            mainAxisAlignment: MainAxisAlignment.spaceBetween,
                            children: [
                              Expanded(
                                child: Text(
                                  '#${entry.key + 1}  ${p.categoryName} (${p.category.toUpperCase()})',
                                  style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700),
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ),
                              Text(
                                '${p.percentage.toStringAsFixed(2)}%',
                                style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w800),
                              ),
                            ],
                          ),
                          const SizedBox(height: 5),
                          LinearProgressIndicator(
                            value: p.probability.clamp(0.0, 1.0),
                            minHeight: 6,
                            borderRadius: BorderRadius.circular(6),
                            color: entry.key == 0 ? DermaColors.navy : DermaColors.medicalCyan,
                            backgroundColor: Colors.grey.withValues(alpha: 0.18),
                          ),
                        ],
                      ),
                    );
                  }),
                ],
              ),
            ),
          ),
        ],
        const SizedBox(height: 14),

        // General Observations, Educational Guidance & Precautions
        if (d.generalObservations.isNotEmpty)
          _BulletSectionCard(
            title: 'General Observations',
            icon: Icons.fact_check_outlined,
            color: DermaColors.medicalBlue,
            items: d.generalObservations,
          ),
        if (d.educationalRecommendations.isNotEmpty) ...[
          const SizedBox(height: 12),
          _BulletSectionCard(
            title: 'Educational Skincare Guidance',
            icon: Icons.favorite_outline_rounded,
            color: DermaColors.success,
            items: d.educationalRecommendations,
          ),
        ],
        if (d.precautions.isNotEmpty) ...[
          const SizedBox(height: 12),
          _BulletSectionCard(
            title: 'Precautions',
            icon: Icons.warning_amber_rounded,
            color: DermaColors.warning,
            items: d.precautions,
          ),
        ],

        const SizedBox(height: 16),
        // Action Buttons (PDF Preview, Download, Share, AI Assistant, Flag Unsuitable)
        Wrap(
          spacing: 10,
          runSpacing: 10,
          children: [
            FilledButton.icon(
              onPressed: _busyPdf ? null : () => _handlePdfAction(d, share: false),
              icon: const Icon(Icons.picture_as_pdf_rounded, size: 18),
              label: const Text('Preview PDF'),
            ),
            OutlinedButton.icon(
              onPressed: _busyPdf ? null : () => _savePdfLocally(d),
              icon: const Icon(Icons.download_rounded, size: 18),
              label: const Text('Download PDF'),
            ),
            OutlinedButton.icon(
              onPressed: _busyPdf ? null : () => _handlePdfAction(d, share: true),
              icon: const Icon(Icons.share_rounded, size: 18),
              label: const Text('Share'),
            ),
            OutlinedButton.icon(
              onPressed: () => context.go('/assistant?analysisId=${d.id}'),
              icon: const Icon(Icons.smart_toy_outlined, size: 18),
              label: const Text('Ask AI Assistant'),
            ),
            OutlinedButton.icon(
              onPressed: _togglingFlag ? null : () => _toggleUnsuitable(d),
              icon: Icon(
                d.unsuitableFlag ? Icons.flag_rounded : Icons.outlined_flag_rounded,
                size: 18,
                color: d.unsuitableFlag ? DermaColors.danger : null,
              ),
              label: Text(d.unsuitableFlag ? 'Flagged Unsuitable' : 'Flag Unsuitable'),
            ),
          ],
        ),
        const SizedBox(height: 24),
      ],
    );
  }
}

class _BulletSectionCard extends StatelessWidget {
  final String title;
  final IconData icon;
  final Color color;
  final List<String> items;

  const _BulletSectionCard({
    required this.title,
    required this.icon,
    required this.color,
    required this.items,
  });

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(icon, size: 19, color: color),
                const SizedBox(width: 8),
                Text(title, style: const TextStyle(fontSize: 14.5, fontWeight: FontWeight.w800)),
              ],
            ),
            const SizedBox(height: 10),
            ...items.map(
              (item) => Padding(
                padding: const EdgeInsets.only(bottom: 7),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('•  ', style: TextStyle(fontWeight: FontWeight.w900, color: color)),
                    Expanded(
                      child: Text(item, style: const TextStyle(fontSize: 12.5, height: 1.4)),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
