import 'dart:io';
import 'dart:math' as math;
import 'dart:ui' as ui;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:image_picker/image_picker.dart';
import 'package:path_provider/path_provider.dart';
import '../../core/config/app_config.dart';
import '../../core/theme/app_theme.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/medical_disclaimer_card.dart';

class AnalyzeScreen extends ConsumerStatefulWidget {
  const AnalyzeScreen({super.key});

  @override
  ConsumerState<AnalyzeScreen> createState() => _AnalyzeScreenState();
}

class _AnalyzeScreenState extends ConsumerState<AnalyzeScreen> {
  final ImagePicker _picker = ImagePicker();
  XFile? _selectedFile;
  int _fileSizeBytes = 0;
  String _analysisMode = 'clinical'; // 'clinical' (65 conditions) | 'dermoscopic' (7 HAM10000)
  bool _centerCropCamera = true;
  bool _consentGranted = false;
  bool _analyzing = false;
  double _uploadProgress = 0.0;
  String? _error;

  @override
  void initState() {
    super.initState();
    _loadSavedConsent();
  }

  Future<void> _loadSavedConsent() async {
    final saved = await ref.read(secureStoreProvider).hasUploadConsent();
    if (mounted) setState(() => _consentGranted = saved);
  }

  Future<XFile> _cropCenterSquare(XFile original) async {
    try {
      final bytes = await original.readAsBytes();
      final codec = await ui.instantiateImageCodec(bytes);
      final frame = await codec.getNextFrame();
      final src = frame.image;
      final side = (math.min(src.width, src.height) * 0.68).round();
      if (side < 128) return original;

      final sx = ((src.width - side) / 2).roundToDouble();
      final sy = ((src.height - side) / 2).roundToDouble();
      final outSide = math.max(side, 512);

      final recorder = ui.PictureRecorder();
      final canvas = Canvas(recorder);
      final paint = Paint()..filterQuality = FilterQuality.high;
      canvas.drawImageRect(
        src,
        Rect.fromLTWH(sx, sy, side.toDouble(), side.toDouble()),
        Rect.fromLTWH(0, 0, outSide.toDouble(), outSide.toDouble()),
        paint,
      );
      final cropped = await recorder.endRecording().toImage(outSide, outSide);
      final byteData = await cropped.toByteData(format: ui.ImageByteFormat.png);
      if (byteData == null) return original;

      final dir = await getTemporaryDirectory();
      final outPath =
          '${dir.path}/dermascan_center_${DateTime.now().millisecondsSinceEpoch}.png';
      final outFile = File(outPath);
      await outFile.writeAsBytes(byteData.buffer.asUint8List(), flush: true);
      return XFile(outFile.path, name: outFile.uri.pathSegments.last);
    } catch (_) {
      return original;
    }
  }

  Future<void> _pickImage(
    ImageSource source, {
    CameraDevice cameraDevice = CameraDevice.rear,
  }) async {
    setState(() => _error = null);
    try {
      var picked = await _picker.pickImage(
        source: source,
        preferredCameraDevice: cameraDevice,
        maxWidth: 2048,
        maxHeight: 2048,
        imageQuality: 95,
      );
      if (picked == null) return;

      if (source == ImageSource.camera && _centerCropCamera) {
        picked = await _cropCenterSquare(picked);
      }

      final ext = picked.path.split('.').last.toLowerCase();
      if (!AppConfig.allowedExtensions.contains(ext)) {
        setState(() {
          _error = 'Unsupported format ".$ext". Please use JPG, JPEG, PNG, or WEBP.';
        });
        return;
      }

      final size = await picked.length();
      if (size > AppConfig.maxUploadBytes) {
        setState(() {
          _error = 'Selected image exceeds the 10 MB maximum upload limit.';
        });
        return;
      }

      setState(() {
        _selectedFile = picked;
        _fileSizeBytes = size;
      });
    } catch (e) {
      setState(() {
        _error = source == ImageSource.camera
            ? 'Camera access unavailable or permission denied: $e'
            : 'Unable to open gallery: $e';
      });
    }
  }

  Future<void> _runAnalysis() async {
    final file = _selectedFile;
    if (file == null) return;
    if (!_consentGranted) {
      setState(() {
        _error = 'Please confirm storage & processing consent before uploading your image.';
      });
      return;
    }

    setState(() {
      _analyzing = true;
      _uploadProgress = 0.0;
      _error = null;
    });

    try {
      await ref.read(secureStoreProvider).setUploadConsent(true);
      final api = ref.read(apiClientProvider);
      final result = await api.analyzeImage(
        filePath: file.path,
        fileName: file.name,
        mode: _analysisMode,
        onProgress: (p) {
          if (mounted) setState(() => _uploadProgress = p);
        },
      );

      ref.invalidate(statsProvider);
      ref.invalidate(historyProvider);

      if (!mounted) return;
      context.push('/results/${result.id}', extra: result);
    } catch (e) {
      if (mounted) {
        setState(() => _error = e.toString());
      }
    } finally {
      if (mounted) setState(() => _analyzing = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('AI Skin Analysis')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Text(
                    'Capture or Select Skin Image',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    'Use bright, even lighting and focus closely on the skin area. '
                    'Accepted formats: JPG, JPEG, PNG, WEBP (max 10 MB).',
                    style: TextStyle(
                      fontSize: 12.5,
                      color: Theme.of(context).colorScheme.onSurfaceVariant,
                    ),
                  ),
                  const SizedBox(height: 14),
                  const Text(
                    'AI Analysis Model',
                    style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
                  ),
                  const SizedBox(height: 6),
                  SegmentedButton<String>(
                    segments: const [
                      ButtonSegment<String>(
                        value: 'clinical',
                        label: Text('Clinical (65)', style: TextStyle(fontSize: 12)),
                        icon: Icon(Icons.medical_services_outlined, size: 16),
                      ),
                      ButtonSegment<String>(
                        value: 'dermoscopic',
                        label: Text('Dermoscopic (7)', style: TextStyle(fontSize: 12)),
                        icon: Icon(Icons.biotech_outlined, size: 16),
                      ),
                    ],
                    selected: {_analysisMode},
                    onSelectionChanged: _analyzing
                        ? null
                        : (s) => setState(() => _analysisMode = s.first),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    _analysisMode == 'clinical'
                        ? 'Covers 65 clinical dermatology conditions (Acne, Eczema, Psoriasis, Rosacea, Melanoma, Vitiligo, Ringworm, Shingles, Scabies, etc.) with uncertainty & OOD screening.'
                        : 'Specialized HAM10000 7-class dermoscopic pigmented lesion model.',
                    style: TextStyle(
                      fontSize: 11.5,
                      color: Theme.of(context).colorScheme.onSurfaceVariant,
                    ),
                  ),
                  const SizedBox(height: 16),
                  Row(
                    children: [
                      Expanded(
                        child: FilledButton.icon(
                          onPressed: _analyzing
                              ? null
                              : () => _pickImage(
                                    ImageSource.camera,
                                    cameraDevice: CameraDevice.rear,
                                  ),
                          icon: const Icon(Icons.camera_rear_rounded, size: 18),
                          label: const Text('Rear Cam', style: TextStyle(fontSize: 12)),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: FilledButton.tonalIcon(
                          onPressed: _analyzing
                              ? null
                              : () => _pickImage(
                                    ImageSource.camera,
                                    cameraDevice: CameraDevice.front,
                                  ),
                          icon: const Icon(Icons.camera_front_rounded, size: 18),
                          label: const Text('Front Cam', style: TextStyle(fontSize: 12)),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: OutlinedButton.icon(
                          onPressed: _analyzing ? null : () => _pickImage(ImageSource.gallery),
                          icon: const Icon(Icons.photo_library_outlined, size: 18),
                          label: const Text('Gallery', style: TextStyle(fontSize: 12)),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  SwitchListTile.adaptive(
                    value: _centerCropCamera,
                    onChanged: _analyzing ? null : (v) => setState(() => _centerCropCamera = v),
                    dense: true,
                    contentPadding: EdgeInsets.zero,
                    title: const Text(
                      'Capture centered skin area only (recommended)',
                      style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
                    ),
                    subtitle: const Text(
                      'Crops out room background for a clear skin-only scan',
                      style: TextStyle(fontSize: 11),
                    ),
                  ),
                  const SizedBox(height: 16),
                  if (_selectedFile != null) ...[
                    ClipRRect(
                      borderRadius: BorderRadius.circular(14),
                      child: Stack(
                        alignment: Alignment.center,
                        children: [
                          Image.file(
                            File(_selectedFile!.path),
                            height: 250,
                            width: double.infinity,
                            fit: BoxFit.cover,
                          ),
                          if (_analyzing)
                            Container(
                              height: 250,
                              width: double.infinity,
                              color: DermaColors.navy.withValues(alpha: 0.72),
                              child: Column(
                                mainAxisAlignment: MainAxisAlignment.center,
                                children: [
                                  const CircularProgressIndicator(color: DermaColors.medicalCyan),
                                  const SizedBox(height: 14),
                                  Text(
                                    _uploadProgress < 0.99
                                        ? 'Uploading securely (${(_uploadProgress * 100).toInt()}%)...'
                                        : 'Running EfficientNet-B0 + Grad-CAM...',
                                    style: const TextStyle(
                                      color: Colors.white,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 10),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Expanded(
                          child: Text(
                            '${_selectedFile!.name} (${(_fileSizeBytes / 1024).toStringAsFixed(1)} KB)',
                            style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                        TextButton.icon(
                          onPressed: _analyzing
                              ? null
                              : () => setState(() {
                                    _selectedFile = null;
                                    _error = null;
                                  }),
                          icon: const Icon(Icons.refresh_rounded, size: 16),
                          label: const Text('Replace'),
                        ),
                      ],
                    ),
                  ] else
                    Container(
                      height: 180,
                      decoration: BoxDecoration(
                        borderRadius: BorderRadius.circular(14),
                        border: Border.all(
                          color: DermaColors.medicalBlue.withValues(alpha: 0.35),
                          width: 1.5,
                        ),
                        color: DermaColors.medicalBlue.withValues(alpha: 0.05),
                      ),
                      child: const Column(
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          Icon(Icons.add_a_photo_outlined,
                              size: 42, color: DermaColors.medicalBlue),
                          SizedBox(height: 10),
                          Text(
                            'No skin image selected yet',
                            style: TextStyle(fontWeight: FontWeight.w700),
                          ),
                          SizedBox(height: 4),
                          Text(
                            'Choose Camera or Gallery above to preview',
                            style: TextStyle(fontSize: 12, color: Colors.grey),
                          ),
                        ],
                      ),
                    ),
                  const SizedBox(height: 14),
                  CheckboxListTile(
                    value: _consentGranted,
                    onChanged: _analyzing
                        ? null
                        : (v) => setState(() => _consentGranted = v ?? false),
                    controlAffinity: ListTileControlAffinity.leading,
                    contentPadding: EdgeInsets.zero,
                    title: const Text(
                      'I consent to send this image to the configured DermaScan AI backend for educational AI analysis and private history storage.',
                      style: TextStyle(fontSize: 12),
                    ),
                  ),
                  if (_error != null) ...[
                    const SizedBox(height: 10),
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
                  ],
                  const SizedBox(height: 14),
                  FilledButton.icon(
                    style: FilledButton.styleFrom(backgroundColor: DermaColors.medicalBlue),
                    onPressed: (_selectedFile != null && !_analyzing) ? _runAnalysis : null,
                    icon: const Icon(Icons.biotech_rounded),
                    label: Text(_analyzing ? 'Analyzing Image...' : 'Analyze Skin Image'),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 14),
          const MedicalDisclaimerCard(compact: true),
        ],
      ),
    );
  }
}
