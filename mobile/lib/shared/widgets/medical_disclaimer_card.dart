import 'package:flutter/material.dart';
import '../../core/config/app_config.dart';
import '../../core/theme/app_theme.dart';

class DermaScanLogo extends StatelessWidget {
  final double size;
  const DermaScanLogo({super.key, this.size = 44});

  @override
  Widget build(BuildContext context) {
    return ClipRRect(
      borderRadius: BorderRadius.circular(size * 0.25),
      child: Image.asset(
        'assets/icon/dermascan_icon.png',
        width: size,
        height: size,
        fit: BoxFit.cover,
        errorBuilder: (_, __, ___) => Container(
          width: size,
          height: size,
          decoration: BoxDecoration(
            color: DermaColors.navy,
            borderRadius: BorderRadius.circular(size * 0.25),
          ),
          child: Icon(Icons.biotech_rounded, color: DermaColors.medicalCyan, size: size * 0.56),
        ),
      ),
    );
  }
}

class MedicalDisclaimerCard extends StatelessWidget {
  final bool compact;
  const MedicalDisclaimerCard({super.key, this.compact = false});

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    return Container(
      padding: EdgeInsets.all(compact ? 12 : 14),
      decoration: BoxDecoration(
        color: isDark ? const Color(0xFF2B2111) : const Color(0xFFFFFBEB),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(
          color: isDark ? const Color(0xFF92400E) : const Color(0xFFFCD34D),
        ),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
            Icons.health_and_safety_outlined,
            size: compact ? 18 : 22,
            color: isDark ? const Color(0xFFFBBF24) : const Color(0xFFB45309),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'MEDICAL SAFETY DISCLAIMER',
                  style: TextStyle(
                    fontSize: 10,
                    fontWeight: FontWeight.w800,
                    letterSpacing: 0.6,
                    color: isDark ? const Color(0xFFFDE68A) : const Color(0xFF92400E),
                  ),
                ),
                const SizedBox(height: 3),
                Text(
                  AppConfig.medicalDisclaimer,
                  style: TextStyle(
                    fontSize: compact ? 11.5 : 12.5,
                    height: 1.4,
                    color: isDark ? const Color(0xFFFEF3C7) : const Color(0xFF78350F),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class QualityStatusBadge extends StatelessWidget {
  final String status;
  final bool unsuitable;

  const QualityStatusBadge({
    super.key,
    required this.status,
    this.unsuitable = false,
  });

  @override
  Widget build(BuildContext context) {
    final effective = unsuitable || status == 'unsuitable' ? 'unsuitable' : status;
    Color bg;
    Color fg;
    IconData icon;
    String label;

    switch (effective) {
      case 'unsuitable':
        bg = const Color(0xFFFEE2E2);
        fg = const Color(0xFFB91C1C);
        icon = Icons.cancel_outlined;
        label = 'Unsuitable';
        break;
      case 'warning':
        bg = const Color(0xFFFEF3C7);
        fg = const Color(0xFFB45309);
        icon = Icons.warning_amber_rounded;
        label = 'Quality Warning';
        break;
      default:
        bg = const Color(0xFFD1FAE5);
        fg = const Color(0xFF047857);
        icon = Icons.check_circle_outline_rounded;
        label = 'Good Quality';
    }

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(20),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 13, color: fg),
          const SizedBox(width: 4),
          Text(
            label,
            style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: fg),
          ),
        ],
      ),
    );
  }
}
