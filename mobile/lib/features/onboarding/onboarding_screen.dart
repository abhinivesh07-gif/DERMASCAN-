import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/theme/app_theme.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/medical_disclaimer_card.dart';

class OnboardingScreen extends ConsumerStatefulWidget {
  const OnboardingScreen({super.key});

  @override
  ConsumerState<OnboardingScreen> createState() => _OnboardingScreenState();
}

class _OnboardingScreenState extends ConsumerState<OnboardingScreen> {
  final PageController _pageController = PageController();
  int _page = 0;

  final List<({IconData icon, String title, String subtitle, String detail})> _slides = const [
    (
      icon: Icons.biotech_rounded,
      title: 'Evidence-Based Vision AI',
      subtitle: 'Trained on the official HAM10000 dermoscopic dataset',
      detail:
          'Capture or upload a pigmented skin lesion image for PyTorch EfficientNet-B0 analysis across 7 validated dermoscopic categories with Grad-CAM visual explainability.',
    ),
    (
      icon: Icons.picture_as_pdf_rounded,
      title: 'Reports, Trends & Assistant',
      subtitle: 'Track changes over time and export PDF summaries',
      detail:
          'Review historical trends with interactive charts, download or share detailed PDF reports, and ask our AI Skincare Assistant to explain dermatology terminology.',
    ),
    (
      icon: Icons.health_and_safety_rounded,
      title: 'Educational Tool — Not Diagnosis',
      subtitle: 'Your privacy and clinical safety come first',
      detail:
          'DermaScan AI is an experimental educational research tool, not a certified medical device. Predictions may be inaccurate and never replace an in-person dermatologist exam.',
    ),
  ];

  Future<void> _completeOnboarding() async {
    await ref.read(secureStoreProvider).setOnboardingCompleted(true);
    if (!mounted) return;
    context.go('/auth');
  }

  @override
  void dispose() {
    _pageController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final isLast = _page == _slides.length - 1;

    return Scaffold(
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            children: [
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  const Row(
                    children: [
                      DermaScanLogo(size: 34),
                      SizedBox(width: 10),
                      Text(
                        'DermaScan AI',
                        style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800),
                      ),
                    ],
                  ),
                  TextButton(
                    onPressed: _completeOnboarding,
                    child: const Text('Skip'),
                  ),
                ],
              ),
              Expanded(
                child: PageView.builder(
                  controller: _pageController,
                  itemCount: _slides.length,
                  onPageChanged: (i) => setState(() => _page = i),
                  itemBuilder: (context, index) {
                    final s = _slides[index];
                    return Column(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        Container(
                          width: 112,
                          height: 112,
                          decoration: BoxDecoration(
                            color: DermaColors.medicalBlue.withValues(alpha: 0.12),
                            shape: BoxShape.circle,
                          ),
                          child: Icon(s.icon, size: 54, color: DermaColors.medicalBlue),
                        ),
                        const SizedBox(height: 30),
                        Text(
                          s.title,
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                            fontSize: 24,
                            fontWeight: FontWeight.w900,
                            letterSpacing: -0.4,
                          ),
                        ),
                        const SizedBox(height: 10),
                        Text(
                          s.subtitle,
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                            fontSize: 14,
                            fontWeight: FontWeight.w700,
                            color: DermaColors.medicalBlue,
                          ),
                        ),
                        const SizedBox(height: 16),
                        Text(
                          s.detail,
                          textAlign: TextAlign.center,
                          style: TextStyle(
                            fontSize: 14,
                            height: 1.55,
                            color: Theme.of(context).colorScheme.onSurfaceVariant,
                          ),
                        ),
                      ],
                    );
                  },
                ),
              ),
              Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: List.generate(_slides.length, (i) {
                  final active = i == _page;
                  return AnimatedContainer(
                    duration: const Duration(milliseconds: 220),
                    margin: const EdgeInsets.symmetric(horizontal: 4),
                    width: active ? 26 : 8,
                    height: 8,
                    decoration: BoxDecoration(
                      color: active ? DermaColors.navy : Colors.grey.shade400,
                      borderRadius: BorderRadius.circular(10),
                    ),
                  );
                }),
              ),
              const SizedBox(height: 24),
              SizedBox(
                width: double.infinity,
                child: FilledButton(
                  onPressed: isLast
                      ? _completeOnboarding
                      : () => _pageController.nextPage(
                            duration: const Duration(milliseconds: 300),
                            curve: Curves.easeOutCubic,
                          ),
                  child: Text(isLast ? 'Get Started' : 'Continue'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
