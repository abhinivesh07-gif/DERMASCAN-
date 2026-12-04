import React, { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  Bot,
  Send,
  Sparkles,
  User,
  FileText,
  ShieldAlert,
  Cpu,
  Brain,
  Plus,
  Trash2,
} from 'lucide-react';
import {
  chatWithAssistant,
  fetchAssistantPrompts,
  fetchHistory,
  fetchBotMemories,
  addBotMemory,
  deleteBotMemory,
} from '../services/api';
import { getLocalizedCategory } from '../i18n';
import { Button, Card, CardContent, Badge, Input } from '../components/ui/primitives';
import MedicalDisclaimer from '../components/MedicalDisclaimer';

interface Message {
  role: 'user' | 'assistant';
  content: string;
  mode?: string;
}

interface HistoryOption {
  id: number;
  predicted_short_name: string;
  predicted_category: string;
  confidence_percentage: number;
  analysis_date: string;
}

function renderFormattedText(text: string) {
  const blocks = text.split(/(```[\s\S]*?```)/g);
  return blocks.map((block, bIdx) => {
    if (block.startsWith('```') && block.endsWith('```')) {
      const codeBody = block.replace(/^```[a-zA-Z0-9_-]*\n?/, '').replace(/```$/, '');
      return (
        <pre
          key={`code-${bIdx}`}
          dir="ltr"
          className="my-2 overflow-x-auto rounded-xl bg-navy-950 p-3 text-[11.5px] leading-relaxed text-cyan-100"
        >
          <code>{codeBody}</code>
        </pre>
      );
    }
    return block.split('\n').map((line, i) => {
      const trimmed = line.trim();
      if (!trimmed) return <div key={`${bIdx}-${i}`} className="h-1.5" />;
      if (trimmed.startsWith('### ')) {
        return (
          <h4 key={`${bIdx}-${i}`} className="text-sm font-extrabold text-navy-900 mt-1 mb-1">
            {trimmed.replace('### ', '')}
          </h4>
        );
      }
      const parts = trimmed.split(/(\*\*.*?\*\*|\*[^*]+\*|`[^`]+`)/g);
      return (
        <p key={`${bIdx}-${i}`} className="text-xs sm:text-sm leading-relaxed">
          {parts.map((part, idx) => {
            if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
              return (
                <strong key={idx} className="font-bold text-navy-900">
                  {part.slice(2, -2)}
                </strong>
              );
            }
            if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
              return (
                <em key={idx} className="italic text-slate-600">
                  {part.slice(1, -1)}
                </em>
              );
            }
            if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
              return (
                <code
                  key={idx}
                  dir="ltr"
                  className="rounded bg-slate-100 px-1 py-0.5 font-mono text-[11px] text-navy-900"
                >
                  {part.slice(1, -1)}
                </code>
              );
            }
            return <span key={idx}>{part}</span>;
          })}
        </p>
      );
    });
  });
}

export default function AssistantPage() {
  const { t, i18n } = useTranslation();
  const [searchParams] = useSearchParams();
  const initialAnalysisId = searchParams.get('analysisId') || '';

  const [messages, setMessages] = useState<Message[]>([
    {
      role: 'assistant',
      content: t('assistant.welcome'),
      mode: 'offline_clinical_engine',
    },
  ]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [prompts, setPrompts] = useState<string[]>([]);
  const [historyItems, setHistoryItems] = useState<HistoryOption[]>([]);
  const [selectedAnalysisId, setSelectedAnalysisId] = useState<string>(initialAnalysisId);
  const [engineMode, setEngineMode] = useState<string>('local_personal_llm');
  const [botMemories, setBotMemories] = useState<Array<{ id: number; topic: string; instruction: string }>>([]);
  const [botStatus, setBotStatus] = useState<any>(null);
  const [memTopic, setMemTopic] = useState('');
  const [memInstruction, setMemInstruction] = useState('');
  const [savingMem, setSavingMem] = useState(false);

  const bottomRef = useRef<HTMLDivElement>(null);

  // Update welcome greeting when language changes (if conversation hasn't started)
  useEffect(() => {
    setMessages((prev) =>
      prev.length === 1 && prev[0].role === 'assistant'
        ? [{ ...prev[0], content: t('assistant.welcome') }]
        : prev
    );
  }, [i18n.language, t]);

  const loadMemories = () => {
    fetchBotMemories()
      .then((res) => {
        setBotMemories(res.items || []);
        setBotStatus(res.status || null);
        if (res.status?.cloud_llm_configured) {
          setEngineMode('llm_api');
        } else if (res.status?.local_llm_trained) {
          setEngineMode('local_personal_llm');
        }
      })
      .catch(() => {});
  };

  useEffect(() => {
    fetchAssistantPrompts(i18n.language)
      .then((res) => setPrompts(res.prompts || []))
      .catch(() => {});
    fetchHistory({ limit: 30, lang: i18n.language || 'en' })
      .then((res) => setHistoryItems(res.items || []))
      .catch(() => {});
  }, [i18n.language]);

  useEffect(() => {
    loadMemories();
  }, []);

  const handleTeachBot = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!memTopic.trim() || !memInstruction.trim() || savingMem) return;
    setSavingMem(true);
    try {
      await addBotMemory({ topic: memTopic.trim(), instruction: memInstruction.trim() });
      setMemTopic('');
      setMemInstruction('');
      loadMemories();
    } finally {
      setSavingMem(false);
    }
  };

  const handleDeleteMemory = async (id: number) => {
    try {
      await deleteBotMemory(id);
      loadMemories();
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending]);

  const sendMessage = async (text: string) => {
    const clean = text.trim();
    if (!clean || sending) return;

    const nextMessages: Message[] = [...messages, { role: 'user', content: clean }];
    setMessages(nextMessages);
    setInput('');
    setSending(true);

    try {
      const res = await chatWithAssistant({
        message: clean,
        analysis_id: selectedAnalysisId ? Number(selectedAnalysisId) : null,
        language: i18n.language || 'en',
        history: nextMessages.slice(-6).map((m) => ({ role: m.role, content: m.content })),
      });
      setEngineMode(res.mode || 'offline_clinical_engine');
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', content: res.reply, mode: res.mode },
      ]);
    } catch (err: any) {
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: `Unable to reach the assistant right now: ${err.message || 'Unknown error'}.`,
        },
      ]);
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold text-navy-900">{t('assistant.title')}</h1>
          <p className="text-sm text-slate-600">{t('assistant.subtitle')}</p>
        </div>
        <Badge variant="medical">
          <Cpu className="h-3.5 w-3.5" />
          {engineMode === 'llm_api'
            ? t('assistant.badgeOnline')
            : engineMode === 'local_personal_llm'
              ? 'Personal Bot LLM (Qwen2.5 LoRA • Offline)'
              : t('assistant.badgeOffline')}
        </Badge>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-5 lg:col-span-4 min-w-0">
          <Card>
            <CardContent className="space-y-3">
              <div className="flex items-center gap-2 text-navy-900">
                <FileText className="h-4.5 w-4.5 text-medical-600 shrink-0" />
                <h2 className="text-sm font-bold">{t('assistant.refTitle')}</h2>
              </div>
              <p className="text-xs text-slate-500">{t('assistant.refDesc')}</p>
              <select
                value={selectedAnalysisId}
                onChange={(e) => setSelectedAnalysisId(e.target.value)}
                className="w-full min-w-0 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-navy-900 focus:border-medical-500 focus:outline-none"
              >
                <option value="">{t('assistant.generalMode')}</option>
                {historyItems.map((item) => {
                  const locName =
                    i18n.language && i18n.language !== 'en' && item.predicted_short_name
                      ? item.predicted_short_name
                      : getLocalizedCategory(item.predicted_category, {
                          name: item.predicted_short_name,
                        }).name;
                  return (
                    <option key={item.id} value={String(item.id)}>
                      #{item.id} — {locName} ({item.predicted_category.toUpperCase()} •{' '}
                      {item.confidence_percentage.toFixed(1)}%)
                    </option>
                  );
                })}
              </select>
              {selectedAnalysisId && (
                <Button
                  type="button"
                  variant="medical"
                  size="sm"
                  className="w-full"
                  onClick={() =>
                    sendMessage(`Explain Analysis #${selectedAnalysisId} in plain language.`)
                  }
                  disabled={sending}
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  {t('assistant.explainBtn', { id: selectedAnalysisId })}
                </Button>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardContent className="space-y-2.5">
              <h2 className="text-sm font-bold text-navy-900">{t('assistant.topicsTitle')}</h2>
              <div className="flex flex-col gap-2">
                {prompts.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    disabled={sending}
                    onClick={() => sendMessage(prompt)}
                    className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-start text-xs font-medium text-navy-900 transition-colors hover:border-medical-300 hover:bg-medical-50 disabled:opacity-50"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </CardContent>
          </Card>

          {/* Teach / Customize Your Personal Bot */}
          <Card>
            <CardContent className="space-y-3">
              <div className="flex items-center justify-between gap-2 text-navy-900">
                <div className="flex items-center gap-2">
                  <Brain className="h-4.5 w-4.5 text-medical-600 shrink-0" />
                  <h2 className="text-sm font-bold">Teach My Personal Bot</h2>
                </div>
                {botStatus?.local_llm_trained && (
                  <span className="rounded-md bg-emerald-100 px-1.5 py-0.5 text-[10px] font-extrabold text-emerald-800">
                    LoRA Trained
                  </span>
                )}
              </div>
              <p className="text-[11.5px] text-slate-500 leading-relaxed">
                Add personal facts, preferences, or custom Q&amp;As. Your bot remembers them immediately in every chat — relevant or off-topic.
              </p>
              <form onSubmit={handleTeachBot} className="space-y-2">
                <Input
                  type="text"
                  value={memTopic}
                  onChange={(e) => setMemTopic(e.target.value)}
                  placeholder="Topic (e.g. My Name, Tone, Routine)"
                  className="text-xs"
                  disabled={savingMem}
                />
                <Input
                  type="text"
                  value={memInstruction}
                  onChange={(e) => setMemInstruction(e.target.value)}
                  placeholder="What should your bot remember?"
                  className="text-xs"
                  disabled={savingMem}
                />
                <Button
                  type="submit"
                  variant="medical"
                  size="sm"
                  className="w-full"
                  disabled={savingMem || !memTopic.trim() || !memInstruction.trim()}
                >
                  <Plus className="h-3.5 w-3.5" />
                  {savingMem ? 'Saving...' : 'Teach Bot'}
                </Button>
              </form>
              {botMemories.length > 0 && (
                <div className="space-y-1.5 pt-1 max-h-[150px] overflow-y-auto">
                  {botMemories.map((m) => (
                    <div
                      key={m.id}
                      className="flex items-start justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-2 text-[11px]"
                    >
                      <div className="min-w-0">
                        <p className="font-bold text-navy-900 truncate">{m.topic}</p>
                        <p className="text-slate-600 break-words">{m.instruction}</p>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleDeleteMemory(m.id)}
                        className="shrink-0 text-slate-400 hover:text-red-600 p-0.5"
                        aria-label="Remove memory"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900 space-y-1">
            <div className="flex items-center gap-1.5 font-bold">
              <ShieldAlert className="h-4 w-4 shrink-0" />
              {t('assistant.safetyTitle')}
            </div>
            <p className="leading-relaxed">{t('assistant.safetyDesc')}</p>
          </div>
        </div>

        <Card className="lg:col-span-8 min-w-0 flex flex-col h-[520px] sm:h-[580px] overflow-hidden">
          <div className="flex items-center justify-between border-b border-slate-200 bg-navy-900 px-5 py-3.5 text-white">
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-medical-500/25 text-medical-300">
                <Bot className="h-4.5 w-4.5" />
              </div>
              <div className="min-w-0">
                <p className="text-sm font-bold truncate">{t('assistant.chatHeader')}</p>
                <p className="text-[11px] text-medical-200 truncate">{t('assistant.chatSub')}</p>
              </div>
            </div>
          </div>

          <div className="flex-1 overflow-y-auto p-4 sm:p-5 space-y-4 bg-slate-50/60">
            {messages.map((msg, idx) => (
              <div
                key={idx}
                className={`flex items-start gap-3 ${
                  msg.role === 'user' ? 'flex-row-reverse' : ''
                }`}
              >
                <div
                  className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-xl ${
                    msg.role === 'user'
                      ? 'bg-medical-600 text-white'
                      : 'bg-navy-900 text-medical-300'
                  }`}
                >
                  {msg.role === 'user' ? <User className="h-4 w-4" /> : <Bot className="h-4 w-4" />}
                </div>
                <div
                  className={`max-w-[85%] min-w-0 break-words rounded-2xl px-4 py-3 shadow-sm ${
                    msg.role === 'user'
                      ? 'bg-medical-600 text-white'
                      : 'border border-slate-200 bg-white text-slate-700'
                  }`}
                >
                  {msg.role === 'user' ? (
                    <p className="text-xs sm:text-sm leading-relaxed break-words">{msg.content}</p>
                  ) : (
                    <div className="space-y-1 break-words">{renderFormattedText(msg.content)}</div>
                  )}
                </div>
              </div>
            ))}

            {sending && (
              <div className="flex items-center gap-3">
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-navy-900 text-medical-300">
                  <Bot className="h-4 w-4 animate-pulse" />
                </div>
                <div className="rounded-2xl border border-slate-200 bg-white px-4 py-2.5 text-xs font-medium text-slate-500">
                  {t('assistant.preparing')}
                </div>
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage(input);
            }}
            className="flex items-center gap-2 border-t border-slate-200 bg-white p-3.5"
          >
            <Input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={t('assistant.inputPlaceholder')}
              disabled={sending}
              className="flex-1 text-xs sm:text-sm"
            />
            <Button type="submit" disabled={sending || !input.trim()} className="shrink-0">
              <Send className="h-4 w-4 rtl:-scale-x-100" />
              {t('assistant.sendBtn')}
            </Button>
          </form>
        </Card>
      </div>

      <MedicalDisclaimer compact />
    </div>
  );
}
