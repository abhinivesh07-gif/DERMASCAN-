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
  MessageSquare,
  Pencil,
  Check,
  X,
  BookmarkCheck,
  Mic,
  MicOff,
  Volume2,
  VolumeX,
} from 'lucide-react';
import {
  chatWithAssistant,
  fetchAssistantPrompts,
  fetchAssistantConversations,
  fetchAssistantConversation,
  renameAssistantConversation,
  deleteAssistantConversation,
  fetchHistory,
  fetchBotMemories,
  addBotMemory,
  deleteBotMemory,
} from '../services/api';
import { getLocalizedCategory } from '../i18n';
import { Button, Card, CardContent, Badge, Input } from '../components/ui/primitives';
import MedicalDisclaimer from '../components/MedicalDisclaimer';

const LANG_TO_BCP47: Record<string, string> = {
  en: 'en-IN',
  ta: 'ta-IN',
  hi: 'hi-IN',
  te: 'te-IN',
  ml: 'ml-IN',
  kn: 'kn-IN',
  bn: 'bn-IN',
  mr: 'mr-IN',
  gu: 'gu-IN',
  pa: 'pa-IN',
  or: 'or-IN',
  as: 'as-IN',
  ur: 'ur-IN',
  ks: 'ks-IN',
};

interface Message {
  id?: number;
  role: 'user' | 'assistant';
  content: string;
  mode?: string;
  created_at?: string;
}

interface SavedConversation {
  id: number;
  title: string;
  analysis_id?: number | null;
  language?: string;
  message_count: number;
  preview?: string;
  created_at?: string;
  updated_at?: string;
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

  // ChatGPT-style per-user saved conversation threads
  const [conversations, setConversations] = useState<SavedConversation[]>([]);
  const [accountName, setAccountName] = useState<string>('');
  const [activeConversationId, setActiveConversationId] = useState<number | null>(null);
  const [activeConversationTitle, setActiveConversationTitle] = useState<string>('');
  const [loadingConvId, setLoadingConvId] = useState<number | null>(null);
  const [editingConvId, setEditingConvId] = useState<number | null>(null);
  const [editingTitle, setEditingTitle] = useState<string>('');

  const bottomRef = useRef<HTMLDivElement>(null);
  const messagesBoxRef = useRef<HTMLDivElement>(null);
  const recognitionRef = useRef<any>(null);
  const [listening, setListening] = useState(false);
  const [speakingIdx, setSpeakingIdx] = useState<number | null>(null);

  const speechRecAvailable =
    typeof window !== 'undefined' &&
    Boolean((window as any).SpeechRecognition || (window as any).webkitSpeechRecognition);
  const speechSynthAvailable =
    typeof window !== 'undefined' && typeof window.speechSynthesis !== 'undefined';

  useEffect(() => {
    return () => {
      try {
        recognitionRef.current?.stop();
      } catch {
        // ignore
      }
      try {
        window.speechSynthesis?.cancel();
      } catch {
        // ignore
      }
    };
  }, []);

  const toggleVoiceInput = () => {
    if (!speechRecAvailable) return;
    if (listening) {
      try {
        recognitionRef.current?.stop();
      } catch {
        // ignore
      }
      setListening(false);
      return;
    }
    const Rec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!Rec) return;
    const rec = new Rec();
    rec.lang = LANG_TO_BCP47[i18n.language] || 'en-IN';
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    rec.onresult = (event: any) => {
      const transcript = event?.results?.[0]?.[0]?.transcript || '';
      if (transcript) {
        setInput((prev) => (prev ? `${prev} ${transcript}` : transcript));
      }
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    recognitionRef.current = rec;
    try {
      rec.start();
      setListening(true);
    } catch {
      setListening(false);
    }
  };

  const toggleSpeakMessage = (idx: number, content: string) => {
    if (!speechSynthAvailable) return;
    if (speakingIdx === idx) {
      window.speechSynthesis.cancel();
      setSpeakingIdx(null);
      return;
    }
    window.speechSynthesis.cancel();
    const cleanText = String(content || '')
      .replace(/```[\s\S]*?```/g, '')
      .replace(/[*_`#>]/g, '')
      .replace(/\s+/g, ' ')
      .trim();
    if (!cleanText) return;
    const utter = new SpeechSynthesisUtterance(cleanText);
    utter.lang = LANG_TO_BCP47[i18n.language] || 'en-IN';
    utter.onend = () => setSpeakingIdx(null);
    utter.onerror = () => setSpeakingIdx(null);
    setSpeakingIdx(idx);
    window.speechSynthesis.speak(utter);
  };

  const loadConversations = async (autoRestoreLast = false) => {
    try {
      const res = await fetchAssistantConversations(50);
      const list: SavedConversation[] = res.items || [];
      setConversations(list);
      if (res.user?.username) {
        setAccountName(res.user.username);
      }
      if (autoRestoreLast && !initialAnalysisId) {
        const storedId = Number(sessionStorage.getItem('dermascan_active_conv_id') || '0');
        const target = list.find((c) => c.id === storedId);
        if (target) {
          await handleSelectConversation(target.id);
        }
      }
    } catch {
      // ignore offline/startup race
    }
  };

  const handleSelectConversation = async (convId: number) => {
    setLoadingConvId(convId);
    try {
      const data = await fetchAssistantConversation(convId);
      setActiveConversationId(data.id);
      setActiveConversationTitle(data.title || 'Saved Chat');
      sessionStorage.setItem('dermascan_active_conv_id', String(data.id));
      if (data.analysis_id) {
        setSelectedAnalysisId(String(data.analysis_id));
      }
      const loadedMsgs: Message[] = (data.messages || []).map((m: any) => ({
        id: m.id,
        role: m.role === 'user' ? 'user' : 'assistant',
        content: m.content,
        mode: m.mode,
        created_at: m.created_at,
      }));
      setMessages(
        loadedMsgs.length > 0
          ? loadedMsgs
          : [{ role: 'assistant', content: t('assistant.welcome'), mode: 'offline_clinical_engine' }]
      );
    } catch {
      // ignore
    } finally {
      setLoadingConvId(null);
    }
  };

  const handleNewChat = () => {
    setActiveConversationId(null);
    setActiveConversationTitle('');
    sessionStorage.removeItem('dermascan_active_conv_id');
    setMessages([
      {
        role: 'assistant',
        content: t('assistant.welcome'),
        mode: 'offline_clinical_engine',
      },
    ]);
  };

  const handleSaveRename = async (convId: number) => {
    const clean = editingTitle.trim();
    if (!clean) {
      setEditingConvId(null);
      return;
    }
    try {
      const updated = await renameAssistantConversation(convId, clean);
      setConversations((prev) =>
        prev.map((c) => (c.id === convId ? { ...c, title: updated.title } : c))
      );
      if (activeConversationId === convId) {
        setActiveConversationTitle(updated.title);
      }
    } catch {
      // ignore
    } finally {
      setEditingConvId(null);
      setEditingTitle('');
    }
  };

  const handleDeleteConversation = async (convId: number, e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      await deleteAssistantConversation(convId);
      setConversations((prev) => prev.filter((c) => c.id !== convId));
      if (activeConversationId === convId) {
        handleNewChat();
      }
    } catch {
      // ignore
    }
  };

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
    loadConversations(true);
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
    if (messages.length <= 1 && !sending) return;
    const box = messagesBoxRef.current;
    if (box) {
      box.scrollTo({ top: box.scrollHeight, behavior: 'smooth' });
    }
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
        conversation_id: activeConversationId,
        language: i18n.language || 'en',
        history: nextMessages.slice(-10).map((m) => ({ role: m.role, content: m.content })),
      });
      setEngineMode(res.mode || 'offline_clinical_engine');
      if (Array.isArray(res.suggested_prompts) && res.suggested_prompts.length > 0) {
        setPrompts(res.suggested_prompts);
      }
      if (res.conversation_id) {
        setActiveConversationId(res.conversation_id);
        setActiveConversationTitle(res.conversation_title || clean);
        sessionStorage.setItem('dermascan_active_conv_id', String(res.conversation_id));
      }
      setMessages((prev) => [
        ...prev,
        {
          id: res.assistant_message_id || undefined,
          role: 'assistant',
          content: res.reply,
          mode: res.mode,
        },
      ]);
      loadConversations(false);
    } catch (err: any) {
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: `Unable to reach the assistant right now: ${String(err?.message || 'Unknown error').replace(/\.+$/, '')}.`,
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
              ? 'DermaScan Personal AI Assistant'
              : t('assistant.badgeOffline')}
        </Badge>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-5 lg:col-span-4 min-w-0">
          {/* ChatGPT-Style Saved Chat History (Scoped to User Account) */}
          <Card>
            <CardContent className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-navy-900 min-w-0">
                  <MessageSquare className="h-4.5 w-4.5 text-medical-600 shrink-0" />
                  <div className="min-w-0">
                    <h2 className="text-sm font-bold truncate">Saved Chats</h2>
                    {accountName && (
                      <p className="text-[10.5px] text-slate-500 truncate">
                        Account: <span className="font-semibold text-navy-800">{accountName}</span>
                      </p>
                    )}
                  </div>
                </div>
                <Button
                  type="button"
                  variant="medical"
                  size="sm"
                  onClick={handleNewChat}
                  disabled={sending}
                  className="shrink-0 px-2.5 py-1.5 text-xs"
                >
                  <Plus className="h-3.5 w-3.5" />
                  New Chat
                </Button>
              </div>

              {conversations.length === 0 ? (
                <p className="rounded-xl border border-dashed border-slate-200 bg-slate-50 px-3 py-3 text-center text-[11.5px] text-slate-500">
                  Every message you send is automatically saved to your account here — just like ChatGPT.
                </p>
              ) : (
                <div className="space-y-1.5 max-h-[220px] overflow-y-auto pe-0.5">
                  {conversations.map((conv) => {
                    const isActive = conv.id === activeConversationId;
                    const isEditing = conv.id === editingConvId;
                    return (
                      <div
                        key={conv.id}
                        onClick={() => !isEditing && handleSelectConversation(conv.id)}
                        className={`group flex items-start justify-between gap-2 rounded-xl border px-2.5 py-2 text-xs transition-colors cursor-pointer ${
                          isActive
                            ? 'border-medical-400 bg-medical-50/80 text-navy-900'
                            : 'border-slate-200 bg-slate-50/70 text-slate-700 hover:border-medical-300 hover:bg-white'
                        }`}
                      >
                        <div className="min-w-0 flex-1">
                          {isEditing ? (
                            <div
                              className="flex items-center gap-1"
                              onClick={(e) => e.stopPropagation()}
                            >
                              <input
                                type="text"
                                value={editingTitle}
                                onChange={(e) => setEditingTitle(e.target.value)}
                                onKeyDown={(e) => {
                                  if (e.key === 'Enter') handleSaveRename(conv.id);
                                  if (e.key === 'Escape') setEditingConvId(null);
                                }}
                                autoFocus
                                className="w-full min-w-0 rounded-lg border border-medical-400 bg-white px-2 py-0.5 text-xs text-navy-900 focus:outline-none"
                              />
                              <button
                                type="button"
                                onClick={() => handleSaveRename(conv.id)}
                                className="p-0.5 text-emerald-700 hover:text-emerald-900"
                                aria-label="Save title"
                              >
                                <Check className="h-3.5 w-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={() => setEditingConvId(null)}
                                className="p-0.5 text-slate-400 hover:text-slate-700"
                                aria-label="Cancel rename"
                              >
                                <X className="h-3.5 w-3.5" />
                              </button>
                            </div>
                          ) : (
                            <>
                              <p className="font-semibold text-navy-900 truncate">
                                {loadingConvId === conv.id ? 'Loading…' : conv.title}
                              </p>
                              <p className="text-[10.5px] text-slate-500 truncate mt-0.5">
                                {conv.message_count} {conv.message_count === 1 ? 'msg' : 'msgs'}
                                {conv.updated_at
                                  ? ` • ${new Date(conv.updated_at).toLocaleDateString()}`
                                  : ''}
                              </p>
                            </>
                          )}
                        </div>
                        {!isEditing && (
                          <div className="flex items-center gap-0.5 shrink-0">
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                setEditingConvId(conv.id);
                                setEditingTitle(conv.title);
                              }}
                              className="p-1 text-slate-400 hover:text-medical-700 rounded"
                              aria-label="Rename chat"
                            >
                              <Pencil className="h-3 w-3" />
                            </button>
                            <button
                              type="button"
                              onClick={(e) => handleDeleteConversation(conv.id, e)}
                              className="p-1 text-slate-400 hover:text-red-600 rounded"
                              aria-label="Delete chat"
                            >
                              <Trash2 className="h-3 w-3" />
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>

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
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-navy-900 px-4 sm:px-5 py-3 text-white">
            <div className="flex items-center gap-2.5 min-w-0 flex-1">
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-medical-500/25 text-medical-300">
                <Bot className="h-4.5 w-4.5" />
              </div>
              <div className="min-w-0">
                <p className="text-sm font-bold leading-snug break-words">
                  {activeConversationTitle || t('assistant.chatHeader')}
                </p>
                <p className="text-[11px] text-medical-200 leading-snug">{t('assistant.chatSub')}</p>
              </div>
            </div>
            <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-emerald-500/20 border border-emerald-400/30 px-2.5 py-1 text-[10.5px] font-semibold text-emerald-200">
              <BookmarkCheck className="h-3 w-3" />
              {activeConversationId ? 'Saved' : 'Auto-Save On'}
            </span>
          </div>

          <div
            ref={messagesBoxRef}
            className="flex-1 overflow-y-auto overscroll-y-auto touch-pan-y p-4 sm:p-5 space-y-4 bg-slate-50/60"
          >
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
                    <div className="space-y-1.5 break-words">
                      <div>{renderFormattedText(msg.content)}</div>
                      {speechSynthAvailable && (
                        <div className="pt-1 flex justify-end">
                          <button
                            type="button"
                            onClick={() => toggleSpeakMessage(idx, msg.content)}
                            aria-label={speakingIdx === idx ? 'Stop reading aloud' : 'Listen to reply'}
                            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2 py-0.5 text-[10.5px] font-semibold text-slate-500 hover:text-medical-700 hover:border-medical-300 transition-colors"
                          >
                            {speakingIdx === idx ? (
                              <>
                                <VolumeX className="h-3 w-3" />
                                Stop
                              </>
                            ) : (
                              <>
                                <Volume2 className="h-3 w-3" />
                                Listen
                              </>
                            )}
                          </button>
                        </div>
                      )}
                    </div>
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

          {prompts.length > 0 && !sending && (
            <div className="flex flex-wrap items-center gap-1.5 border-t border-slate-200 bg-slate-50/70 px-3.5 py-2">
              {prompts.slice(0, 3).map((chip) => (
                <button
                  key={chip}
                  type="button"
                  onClick={() => sendMessage(chip)}
                  className="rounded-full border border-slate-200 bg-white px-3 py-1 text-[11px] font-medium text-navy-900 transition-colors hover:border-medical-300 hover:bg-medical-50"
                >
                  {chip}
                </button>
              ))}
            </div>
          )}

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
              placeholder={listening ? 'Listening… speak now' : t('assistant.inputPlaceholder')}
              disabled={sending}
              className="flex-1 text-xs sm:text-sm"
            />
            {speechRecAvailable && (
              <button
                type="button"
                onClick={toggleVoiceInput}
                disabled={sending}
                aria-label={listening ? 'Stop voice input' : 'Speak question'}
                title={listening ? 'Stop listening' : `Speak in ${i18n.language?.toUpperCase() || 'EN'}`}
                className={`inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border transition-colors ${
                  listening
                    ? 'border-red-400 bg-red-50 text-red-700 animate-pulse'
                    : 'border-slate-300 bg-white text-slate-700 hover:border-medical-400 hover:text-medical-700'
                }`}
              >
                {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
              </button>
            )}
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
