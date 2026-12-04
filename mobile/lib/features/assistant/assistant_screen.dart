import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../core/theme/app_theme.dart';
import '../../data/models/models.dart';
import '../../providers/app_providers.dart';

class AssistantScreen extends ConsumerStatefulWidget {
  final int? initialAnalysisId;

  const AssistantScreen({super.key, this.initialAnalysisId});

  @override
  ConsumerState<AssistantScreen> createState() => _AssistantScreenState();
}

class _AssistantScreenState extends ConsumerState<AssistantScreen> {
  final TextEditingController _msgCtrl = TextEditingController();
  final ScrollController _scrollCtrl = ScrollController();

  final List<ChatMessage> _messages = [
    ChatMessage(
      role: 'assistant',
      content:
          'Welcome to your DermaScan AI Personal Assistant!\n\n'
          'Ask me anything — your skin analysis results, symptoms and next steps for '
          'all 65 supported dermatology conditions, OR any general question (coding, math, '
          'science, writing, or everyday chat). '
          'Note: For medical questions, I provide educational guidance only — never confirmed diagnoses or prescriptions.',
    ),
  ];

  int? _selectedAnalysisId;
  bool _sending = false;
  List<String> _prompts = const [
    'Explain my latest skin analysis result',
    'What are common symptoms of psoriasis or eczema?',
    'What are the ABCDE warning signs of melanoma?',
    'Explain why the sky is blue in simple terms',
  ];

  @override
  void initState() {
    super.initState();
    _selectedAnalysisId = widget.initialAnalysisId;
    _loadPrompts();
  }

  @override
  void didUpdateWidget(covariant AssistantScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.initialAnalysisId != null &&
        widget.initialAnalysisId != oldWidget.initialAnalysisId) {
      setState(() => _selectedAnalysisId = widget.initialAnalysisId);
    }
  }

  Future<void> _loadPrompts() async {
    try {
      final fetched = await ref.read(apiClientProvider).fetchAssistantPrompts();
      if (mounted && fetched.isNotEmpty) {
        setState(() => _prompts = fetched);
      }
    } catch (_) {
      // Keep default prompts if offline
    }
  }

  Future<void> _send(String text) async {
    final clean = text.trim();
    if (clean.isEmpty || _sending) return;

    setState(() {
      _messages.add(ChatMessage(role: 'user', content: clean));
      _msgCtrl.clear();
      _sending = true;
    });
    _scrollToBottom();

    try {
      final res = await ref.read(apiClientProvider).sendAssistantMessage(
            message: clean,
            analysisId: _selectedAnalysisId,
            history: _messages,
          );
      setState(() {
        _messages.add(
          ChatMessage(
            role: 'assistant',
            content: (res['reply'] ?? '').toString(),
            mode: res['mode']?.toString(),
          ),
        );
      });
    } catch (e) {
      setState(() {
        _messages.add(
          ChatMessage(
            role: 'assistant',
            content: 'Connection error: $e',
          ),
        );
      });
    } finally {
      if (mounted) setState(() => _sending = false);
      _scrollToBottom();
    }
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scrollCtrl.hasClients) {
        _scrollCtrl.animateTo(
          _scrollCtrl.position.maxScrollExtent + 120,
          duration: const Duration(milliseconds: 250),
          curve: Curves.easeOut,
        );
      }
    });
  }

  @override
  void dispose() {
    _msgCtrl.dispose();
    _scrollCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final historyAsync = ref.watch(historyProvider);

    return Scaffold(
      appBar: AppBar(
        title: const Text('AI Skincare Assistant'),
        actions: [
          if (_selectedAnalysisId != null)
            Padding(
              padding: const EdgeInsets.only(right: 12),
              child: Chip(
                visualDensity: VisualDensity.compact,
                label: Text('Scan #$_selectedAnalysisId', style: const TextStyle(fontSize: 11)),
                onDeleted: () => setState(() => _selectedAnalysisId = null),
              ),
            ),
        ],
      ),
      body: Column(
        children: [
          // Context selector + safety notice
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
            color: DermaColors.medicalBlue.withValues(alpha: 0.08),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                historyAsync.when(
                  data: (items) => items.isEmpty
                      ? const SizedBox.shrink()
                      : DropdownButtonFormField<int?>(
                          initialValue: items.any((e) => e.id == _selectedAnalysisId)
                              ? _selectedAnalysisId
                              : null,
                          isDense: true,
                          decoration: const InputDecoration(
                            labelText: 'Reference Saved Analysis (Optional)',
                            contentPadding: EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                          ),
                          items: [
                            const DropdownMenuItem<int?>(
                              value: null,
                              child: Text('General Skincare Education', style: TextStyle(fontSize: 12)),
                            ),
                            ...items.take(15).map(
                                  (a) => DropdownMenuItem<int?>(
                                    value: a.id,
                                    child: Text(
                                      '#${a.id} — ${a.predictedShortName} (${a.confidencePercentage.toStringAsFixed(1)}%)',
                                      style: const TextStyle(fontSize: 12),
                                      overflow: TextOverflow.ellipsis,
                                    ),
                                  ),
                                ),
                          ],
                          onChanged: (val) => setState(() => _selectedAnalysisId = val),
                        ),
                  loading: () => const SizedBox.shrink(),
                  error: (_, __) => const SizedBox.shrink(),
                ),
                const SizedBox(height: 6),
                SizedBox(
                  height: 34,
                  child: ListView.separated(
                    scrollDirection: Axis.horizontal,
                    itemCount: _prompts.length,
                    separatorBuilder: (_, __) => const SizedBox(width: 8),
                    itemBuilder: (_, i) => ActionChip(
                      label: Text(_prompts[i], style: const TextStyle(fontSize: 11)),
                      onPressed: _sending ? null : () => _send(_prompts[i]),
                    ),
                  ),
                ),
              ],
            ),
          ),

          // Chat list
          Expanded(
            child: ListView.builder(
              controller: _scrollCtrl,
              padding: const EdgeInsets.all(14),
              itemCount: _messages.length + (_sending ? 1 : 0),
              itemBuilder: (context, index) {
                if (_sending && index == _messages.length) {
                  return const Align(
                    alignment: Alignment.centerLeft,
                    child: Padding(
                      padding: EdgeInsets.symmetric(vertical: 8),
                      child: SizedBox(
                        width: 24,
                        height: 24,
                        child: CircularProgressIndicator(strokeWidth: 2.2),
                      ),
                    ),
                  );
                }

                final msg = _messages[index];
                final isUser = msg.role == 'user';
                return Align(
                  alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
                  child: Container(
                    constraints: BoxConstraints(
                      maxWidth: MediaQuery.of(context).size.width * 0.82,
                    ),
                    margin: const EdgeInsets.only(bottom: 10),
                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
                    decoration: BoxDecoration(
                      color: isUser
                          ? DermaColors.medicalBlue
                          : Theme.of(context).cardTheme.color ?? Colors.white,
                      borderRadius: BorderRadius.circular(16),
                      border: isUser
                          ? null
                          : Border.all(color: Colors.grey.withValues(alpha: 0.25)),
                    ),
                    child: Text(
                      msg.content.replaceAll('### ', '').replaceAll('**', ''),
                      style: TextStyle(
                        fontSize: 13,
                        height: 1.45,
                        color: isUser
                            ? Colors.white
                            : Theme.of(context).colorScheme.onSurface,
                      ),
                    ),
                  ),
                );
              },
            ),
          ),

          // Input Bar
          SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 6, 12, 10),
              child: Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _msgCtrl,
                      textInputAction: TextInputAction.send,
                      onSubmitted: _send,
                      decoration: const InputDecoration(
                        hintText: 'Ask about skincare, ABCDE signs, or your scan...',
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  FilledButton(
                    style: FilledButton.styleFrom(
                      padding: const EdgeInsets.all(14),
                      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
                    ),
                    onPressed: _sending ? null : () => _send(_msgCtrl.text),
                    child: const Icon(Icons.send_rounded, size: 20),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}
