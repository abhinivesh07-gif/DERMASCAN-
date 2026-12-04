import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:dermascan_ai/core/config/app_config.dart';
import 'package:dermascan_ai/data/models/models.dart';
import 'package:dermascan_ai/features/onboarding/onboarding_screen.dart';
import 'package:dermascan_ai/shared/widgets/medical_disclaimer_card.dart';

void main() {
  testWidgets('Onboarding screen renders branding and slides cleanly', (tester) async {
    await tester.pumpWidget(
      const ProviderScope(
        child: MaterialApp(home: OnboardingScreen()),
      ),
    );
    expect(find.text('DermaScan AI'), findsOneWidget);
    expect(find.text('Evidence-Based Vision AI'), findsOneWidget);
    expect(find.text('Continue'), findsOneWidget);
  });

  testWidgets('Medical disclaimer widget renders mandatory warning', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(body: MedicalDisclaimerCard()),
      ),
    );
    expect(find.text('MEDICAL SAFETY DISCLAIMER'), findsOneWidget);
    expect(find.textContaining('not a substitute for professional medical diagnosis'), findsOneWidget);
  });

  test('AnalysisDetail JSON serialization parses HAM10000 API payload', () {
    final detail = AnalysisDetail.fromJson({
      'id': 42,
      'user_id': 1,
      'original_filename': 'lesion.jpg',
      'image_url': '/uploads/scan_42.jpg',
      'gradcam_url': '/uploads/gradcam_42.png',
      'predicted_category': 'mel',
      'predicted_category_name': 'Melanoma',
      'predicted_short_name': 'Melanoma',
      'clinical_group': 'High-Risk Malignant Melanocytic Tumor',
      'triage_note': 'Consult a dermatologist promptly.',
      'description': 'Malignant melanocytic tumor.',
      'confidence_score': 0.742,
      'confidence_percentage': 74.2,
      'top_predictions': [
        {
          'category': 'mel',
          'category_name': 'Melanoma',
          'short_name': 'Melanoma',
          'clinical_group': 'Malignant',
          'probability': 0.742,
          'percentage': 74.2,
        }
      ],
      'all_predictions': [],
      'analysis_date': '2026-11-27T10:00:00Z',
      'model_version': 'efficientnet_b0_ham10000_v1.0',
      'image_quality_status': 'good',
      'quality_assessment': {'status': 'good', 'is_suitable': true, 'warnings': [], 'metrics': {}},
      'unsuitable_flag': false,
      'general_observations': ['Top prediction: Melanoma'],
      'educational_recommendations': ['Schedule a dermatologist exam'],
      'precautions': ['Do not self-diagnose'],
      'model_limitations': ['HAM10000 only'],
      'medical_disclaimer': AppConfig.medicalDisclaimer,
      'report_url': '/api/analyses/42/report',
    });

    expect(detail.id, 42);
    expect(detail.predictedCategory, 'mel');
    expect(detail.confidencePercentage, 74.2);
    expect(detail.topPredictions.length, 1);
    expect(detail.generalObservations.first, 'Top prediction: Melanoma');
  });

  test('AnalysisDetail parses 60-condition clinical symptoms, next steps & uncertainty', () {
    final detail = AnalysisDetail.fromJson({
      'id': 99,
      'user_id': 1,
      'analysis_mode': 'clinical',
      'prediction_status': 'POSSIBLE LESION',
      'warning_message': 'Educational AI screening result only — not a medical diagnosis.',
      'image_url': '/uploads/scan_99.jpg',
      'predicted_category': 'shingles',
      'predicted_category_name': 'Shingles (Herpes Zoster)',
      'predicted_short_name': 'Shingles',
      'clinical_group': 'Viral Skin Infection',
      'urgency': 'high',
      'triage_note': 'Prompt evaluation recommended within 72 hours.',
      'description': 'Grouped painful blisters in a unilateral dermatome.',
      'symptoms': ['Burning or tingling on one side of body', 'Grouped fluid-filled blisters'],
      'recommended_next_steps': ['See a doctor promptly within 72 hours'],
      'confidence_score': 0.61,
      'confidence_percentage': 61.0,
      'uncertainty': {
        'normalized_entropy': 0.31,
        'top2_margin': 0.42,
        'level': 'low',
        'is_uncertain': false,
        'message': 'Relatively concentrated model probability.',
      },
      'top_predictions': [],
      'all_predictions': [],
      'analysis_date': '2026-12-01T12:00:00Z',
      'model_version': 'efficientnet_b0_clinical_50plus_v2.0',
      'image_quality_status': 'good',
      'quality_assessment': {'status': 'good', 'is_suitable': true, 'warnings': [], 'metrics': {}},
      'unsuitable_flag': false,
      'general_observations': [],
      'educational_recommendations': [],
      'precautions': [],
      'model_limitations': [],
      'medical_disclaimer': AppConfig.medicalDisclaimer,
      'report_url': '/api/analyses/99/report',
    });

    expect(detail.analysisMode, 'clinical');
    expect(detail.predictionStatus, 'POSSIBLE LESION');
    expect(detail.urgency, 'high');
    expect(detail.symptoms.length, 2);
    expect(detail.recommendedNextSteps.first, contains('72 hours'));
    expect(detail.uncertainty?.level, 'low');
  });
}
