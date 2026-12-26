import React, { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  Bot,
  Send,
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
  Paperclip,
  Loader2,
  Upload,
  Globe,
  ExternalLink,
} from 'lucide-react';
import {
  chatWithAssistant,
  chatWithAssistantFile,
  transcribeAssistantAudio,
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

interface WebSource {
  title: string;
  url: string;
  source?: string;
  published?: string;
  snippet?: string;
}

interface Message {
  id?: number;
  role: 'user' | 'assistant';
  content: string;
  mode?: string;
  created_at?: string;
  attachmentName?: string;
  attachmentPreviewUrl?: string;
  attachmentIsImage?: boolean;
  sources?: WebSource[];
  web_search_used?: boolean;
  web_search_query?: string;
}

const MAX_ATTACH_BYTES = 8 * 1024 * 1024;
const ACCEPTED_FILE_TYPES = 'image/*,.pdf,.docx,.txt,.md,.csv,.json';

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function cleanTextForSpeech(content: string): string {
  return String(content || '')
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/[*_`#>•]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function splitIntoSpeechChunks(text: string, maxLen = 175): string[] {
  if (!text) return [];
  if (text.length <= maxLen) return [text];
  const sentences = text.split(/(?<=[.?!।\n])\s+/);
  const chunks: string[] = [];
  let buf = '';
  for (const s of sentences) {
    const piece = s.trim();
    if (!piece) continue;
    if ((buf ? `${buf} ${piece}` : piece).length <= maxLen) {
      buf = buf ? `${buf} ${piece}` : piece;
    } else {
      if (buf) chunks.push(buf);
      if (piece.length <= maxLen) {
        buf = piece;
      } else {
        const words = piece.split(/\s+/);
        let wBuf = '';
        for (const w of words) {
          if ((wBuf ? `${wBuf} ${w}` : w).length <= maxLen) {
            wBuf = wBuf ? `${wBuf} ${w}` : w;
          } else {
            if (wBuf) chunks.push(wBuf);
            wBuf = w.slice(0, maxLen);
          }
        }
        buf = wBuf;
      }
    }
  }
  if (buf) chunks.push(buf);
  return chunks;
}

function pickBestVoice(voices: SpeechSynthesisVoice[], bcp47: string): SpeechSynthesisVoice | null {
  if (!voices || voices.length === 0) return null;
  const target = (bcp47 || 'en-IN').toLowerCase();
  const prefix = target.split('-')[0];
  return (
    voices.find((v) => v.lang.toLowerCase() === target) ||
    voices.find((v) => v.lang.toLowerCase().startsWith(`${prefix}-`) || v.lang.toLowerCase() === prefix) ||
    voices.find((v) => v.lang.toLowerCase() === 'en-in') ||
    voices.find((v) => v.lang.toLowerCase().startsWith('en-')) ||
    voices[0] ||
    null
  );
}

function pickRecorderMime(): { mimeType: string; ext: string } {
  if (typeof MediaRecorder === 'undefined' || typeof MediaRecorder.isTypeSupported !== 'function') {
    return { mimeType: '', ext: 'webm' };
  }
  const candidates = [
    { mimeType: 'audio/webm;codecs=opus', ext: 'webm' },
    { mimeType: 'audio/webm', ext: 'webm' },
    { mimeType: 'audio/mp4', ext: 'mp4' },
    { mimeType: 'audio/ogg;codecs=opus', ext: 'ogg' },
    { mimeType: 'audio/ogg', ext: 'ogg' },
  ];
  for (const c of candidates) {
    try {
      if (MediaRecorder.isTypeSupported(c.mimeType)) return c;
    } catch {
      // keep trying
    }
  }
  return { mimeType: '', ext: 'webm' };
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
      const parts = trimmed.split(/(\[[^\]]+\]\(https?:\/\/[^\s)]+\)|\*\*.*?\*\*|\*[^*]+\*|`[^`]+`)/g);
      return (
        <p key={`${bIdx}-${i}`} className="text-xs sm:text-sm leading-relaxed">
          {parts.map((part, idx) => {
            const linkMatch = part.match(/^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/);
            if (linkMatch) {
              return (
                <a
                  key={idx}
                  href={linkMatch[2]}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="font-semibold text-medical-700 underline decoration-medical-400 underline-offset-2 hover:text-medical-900"
                >
                  {linkMatch[1]}
                </a>
              );
            }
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
  const fileInputRef = useRef<HTMLInputElement>(null);
  const recognitionRef = useRef<any>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const recordChunksRef = useRef<Blob[]>([]);
  const recordTimerRef = useRef<number | null>(null);
  const voicesRef = useRef<SpeechSynthesisVoice[]>([]);
  const speechSessionRef = useRef(0);
  const previewUrlsRef = useRef<string[]>([]);

  const [recordingMode, setRecordingMode] = useState<'idle' | 'native' | 'recorder' | 'transcribing'>('idle');
  const [voiceStatus, setVoiceStatus] = useState<string>('');
  const [voiceError, setVoiceError] = useState<string>('');
  const [speakingIdx, setSpeakingIdx] = useState<number | null>(null);
  const [attachedFile, setAttachedFile] = useState<File | null>(null);
  const [attachedPreviewUrl, setAttachedPreviewUrl] = useState<string | null>(null);
  const [attachError, setAttachError] = useState<string>('');
  const [isDragging, setIsDragging] = useState(false);
  const [webSearchEnabled, setWebSearchEnabled] = useState<boolean>(true);

  const listening = recordingMode === 'native' || recordingMode === 'recorder';

  const speechRecAvailable =
    typeof window !== 'undefined' &&
    Boolean((window as any).SpeechRecognition || (window as any).webkitSpeechRecognition);
  const mediaRecorderAvailable =
    typeof window !== 'undefined' &&
    Boolean(
      typeof navigator !== 'undefined' &&
        navigator.mediaDevices &&
        typeof navigator.mediaDevices.getUserMedia === 'function' &&
        typeof MediaRecorder !== 'undefined'
    );
  const voiceInputAvailable = speechRecAvailable || mediaRecorderAvailable;
  const speechSynthAvailable =
    typeof window !== 'undefined' && typeof window.speechSynthesis !== 'undefined';

  const stopMediaStream = () => {
    if (recordTimerRef.current !== null) {
      window.clearTimeout(recordTimerRef.current);
      recordTimerRef.current = null;
    }
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((tr) => tr.stop());
      mediaStreamRef.current = null;
    }
  };

  const stopSpeaking = () => {
    speechSessionRef.current += 1;
    try {
      window.speechSynthesis?.cancel();
    } catch {
      // ignore
    }
    setSpeakingIdx(null);
  };

  // Load and cache browser TTS voices (Chrome populates them asynchronously)
  useEffect(() => {
    if (!speechSynthAvailable) return undefined;
    const loadVoices = () => {
      try {
        voicesRef.current = window.speechSynthesis.getVoices() || [];
      } catch {
        voicesRef.current = [];
      }
    };
    loadVoices();
    window.speechSynthesis.addEventListener?.('voiceschanged', loadVoices);
    return () => {
      window.speechSynthesis.removeEventListener?.('voiceschanged', loadVoices);
    };
  }, [speechSynthAvailable]);

  useEffect(() => {
    return () => {
      try {
        recognitionRef.current?.stop();
      } catch {
        // ignore
      }
      try {
        if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
          mediaRecorderRef.current.stop();
        }
      } catch {
        // ignore
      }
      stopMediaStream();
      stopSpeaking();
      previewUrlsRef.current.forEach((u) => {
        try {
          URL.revokeObjectURL(u);
        } catch {
          // ignore
        }
      });
    };
  }, []);

  const clearAttachment = () => {
    if (attachedPreviewUrl) {
      try {
        URL.revokeObjectURL(attachedPreviewUrl);
      } catch {
        // ignore
      }
      previewUrlsRef.current = previewUrlsRef.current.filter((u) => u !== attachedPreviewUrl);
    }
    setAttachedFile(null);
    setAttachedPreviewUrl(null);
    setAttachError('');
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  const handleSelectFile = (file: File | null | undefined) => {
    if (!file) return;
    setAttachError('');
    if (file.size === 0) {
      setAttachError('That file is empty. Please choose another file.');
      return;
    }
    if (file.size > MAX_ATTACH_BYTES) {
      setAttachError('File is larger than 8 MB. Please attach a smaller photo or document.');
      return;
    }
    const lowerName = (file.name || '').toLowerCase();
    const isImage =
      file.type.startsWith('image/') ||
      /\.(jpe?g|png|webp|heic|heif)$/i.test(lowerName);
    const isDoc =
      file.type === 'application/pdf' ||
      file.type === 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' ||
      file.type.startsWith('text/') ||
      file.type === 'application/json' ||
      /\.(pdf|docx|txt|md|csv|json|log|rtf|xml|html?)$/i.test(lowerName);

    if (!isImage && !isDoc) {
      setAttachError(
        'Unsupported file type. Attach a photo (JPG, PNG, WEBP), PDF, Word (.docx), or text file.'
      );
      return;
    }

    if (attachedPreviewUrl) {
      try {
        URL.revokeObjectURL(attachedPreviewUrl);
      } catch {
        // ignore
      }
    }
    setAttachedFile(file);
    if (isImage) {
      const objUrl = URL.createObjectURL(file);
      previewUrlsRef.current.push(objUrl);
      setAttachedPreviewUrl(objUrl);
    } else {
      setAttachedPreviewUrl(null);
    }
  };

  const startMediaRecorderVoice = async () => {
    if (!mediaRecorderAvailable) {
      setVoiceError('Voice input is not supported in this browser. Please type your question.');
      setRecordingMode('idle');
      return;
    }
    setVoiceError('');
    try {
      let stream: MediaStream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        });
      } catch (constraintErr: any) {
        if (constraintErr?.name === 'OverconstrainedError' || constraintErr?.name === 'TypeError') {
          stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        } else {
          throw constraintErr;
        }
      }
      mediaStreamRef.current = stream;
      const { mimeType, ext } = pickRecorderMime();
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);
      recordChunksRef.current = [];
      mediaRecorderRef.current = recorder;

      recorder.ondataavailable = (ev: BlobEvent) => {
        if (ev.data && ev.data.size > 0) {
          recordChunksRef.current.push(ev.data);
        }
      };

      recorder.onstop = async () => {
        stopMediaStream();
        const blobType = recorder.mimeType || mimeType || 'audio/webm';
        const blob = new Blob(recordChunksRef.current, { type: blobType });
        recordChunksRef.current = [];
        if (blob.size < 400) {
          setRecordingMode('idle');
          setVoiceStatus('');
          setVoiceError('Recording was too short. Tap the mic, speak clearly, then tap again.');
          return;
        }
        setRecordingMode('transcribing');
        setVoiceStatus('Transcribing voice…');
        try {
          const res = await transcribeAssistantAudio(
            blob,
            i18n.language || 'en',
            `voice.${ext}`
          );
          const transcript = String(res?.transcript || '').trim();
          if (transcript) {
            setInput((prev) => (prev ? `${prev} ${transcript}` : transcript));
            setVoiceStatus('');
          } else {
            setVoiceStatus('');
            setVoiceError("Didn't catch any clear speech — try speaking a little closer to the mic.");
          }
        } catch (err: any) {
          setVoiceStatus('');
          setVoiceError(err?.message || 'Voice transcription failed. Please try again or type.');
        } finally {
          setRecordingMode('idle');
        }
      };

      recorder.start(250);
      setRecordingMode('recorder');
      setVoiceStatus('Listening (recording)… tap mic again to finish (max 30s)');
      recordTimerRef.current = window.setTimeout(() => {
        if (mediaRecorderRef.current && mediaRecorderRef.current.state === 'recording') {
          mediaRecorderRef.current.stop();
        }
      }, 30000);
    } catch (err: any) {
      stopMediaStream();
      setRecordingMode('idle');
      setVoiceStatus('');
      if (err?.name === 'NotAllowedError' || err?.name === 'PermissionDeniedError') {
        setVoiceError('Microphone access was blocked. Allow mic permission in your browser settings and try again.');
      } else {
        setVoiceError('Could not access your microphone. Check that a mic is connected and not used by another app.');
      }
    }
  };

  const toggleVoiceInput = () => {
    if (recordingMode === 'transcribing') return;
    setVoiceError('');
    stopSpeaking();

    if (recordingMode === 'native') {
      try {
        recognitionRef.current?.stop();
      } catch {
        // ignore
      }
      setRecordingMode('idle');
      setVoiceStatus('');
      return;
    }
    if (recordingMode === 'recorder') {
      try {
        if (mediaRecorderRef.current && mediaRecorderRef.current.state === 'recording') {
          mediaRecorderRef.current.stop();
        } else {
          stopMediaStream();
          setRecordingMode('idle');
          setVoiceStatus('');
        }
      } catch {
        stopMediaStream();
        setRecordingMode('idle');
        setVoiceStatus('');
      }
      return;
    }

    if (!speechRecAvailable) {
      void startMediaRecorderVoice();
      return;
    }

    const Rec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!Rec) {
      void startMediaRecorderVoice();
      return;
    }
    const baseInput = input.trim();
    const rec = new Rec();
    rec.lang = LANG_TO_BCP47[i18n.language] || 'en-IN';
    rec.interimResults = true;
    rec.continuous = false;
    rec.maxAlternatives = 1;

    let fellBack = false;
    let finalText = '';
    let gotSpeechOrAudio = false;
    const startedAt = Date.now();

    rec.onaudiostart = () => {
      gotSpeechOrAudio = true;
    };
    rec.onspeechstart = () => {
      gotSpeechOrAudio = true;
    };

    rec.onresult = (event: any) => {
      gotSpeechOrAudio = true;
      let finals = '';
      let interim = '';
      for (let i = 0; i < (event?.results?.length || 0); i += 1) {
        const res = event.results[i];
        const txt = String(res?.[0]?.transcript || '').trim();
        if (!txt) continue;
        if (res.isFinal) {
          finals = finals ? `${finals} ${txt}` : txt;
        } else {
          interim = interim ? `${interim} ${txt}` : txt;
        }
      }
      if (finals) {
        finalText = finals;
        setInput(baseInput ? `${baseInput} ${finals}` : finals);
      }
      if (interim) {
        setVoiceStatus(`Heard: "${interim}"`);
      }
    };

    rec.onerror = (event: any) => {
      const code = String(event?.error || '');
      if (
        (code === 'service-not-allowed' ||
          code === 'network' ||
          code === 'language-not-supported' ||
          code === 'audio-capture') &&
        mediaRecorderAvailable
      ) {
        fellBack = true;
        try {
          rec.abort();
        } catch {
          // ignore
        }
        setVoiceStatus('Opening microphone recorder…');
        void startMediaRecorderVoice();
        return;
      }
      if (code === 'not-allowed' || code === 'service-not-allowed') {
        setVoiceError('Microphone access was blocked. Allow mic permission in your browser settings and try again.');
      } else if (code === 'no-speech') {
        setVoiceError("Didn't catch that — try speaking closer to the mic.");
      } else if (code !== 'aborted') {
        setVoiceError('Voice recognition had a hiccup. Please try again or type your question.');
      }
      setRecordingMode('idle');
      setVoiceStatus('');
    };

    rec.onend = () => {
      if (fellBack) return;
      if (
        !finalText &&
        !gotSpeechOrAudio &&
        Date.now() - startedAt < 700 &&
        mediaRecorderAvailable
      ) {
        fellBack = true;
        setVoiceStatus('Opening microphone recorder…');
        void startMediaRecorderVoice();
        return;
      }
      setRecordingMode('idle');
      setVoiceStatus('');
      if (finalText) {
        setInput(baseInput ? `${baseInput} ${finalText}` : finalText);
      }
    };

    recognitionRef.current = rec;
    try {
      setVoiceStatus(`Listening… tap mic to stop (${LANG_TO_BCP47[i18n.language] || 'en-IN'})`);
      rec.start();
      setRecordingMode('native');
    } catch {
      if (mediaRecorderAvailable) {
        void startMediaRecorderVoice();
      } else {
        setRecordingMode('idle');
        setVoiceStatus('');
        setVoiceError('Could not start voice input. Please try again or type your question.');
      }
    }
  };

  const toggleSpeakMessage = (idx: number, content: string) => {
    if (!speechSynthAvailable) {
      setVoiceError('Read-aloud is not supported in this browser.');
      return;
    }
    setVoiceError('');
    if (speakingIdx === idx) {
      stopSpeaking();
      return;
    }
    stopSpeaking();
    const cleanText = cleanTextForSpeech(content);
    if (!cleanText) return;

    const chunks = splitIntoSpeechChunks(cleanText, 175);
    if (chunks.length === 0) return;

    const sessionId = speechSessionRef.current;
    const bcp47 = LANG_TO_BCP47[i18n.language] || 'en-IN';
    let voices = voicesRef.current;
    if (!voices || voices.length === 0) {
      try {
        voices = window.speechSynthesis.getVoices() || [];
        voicesRef.current = voices;
      } catch {
        voices = [];
      }
    }
    const chosenVoice = pickBestVoice(voices, bcp47);

    try {
      window.speechSynthesis.resume?.();
    } catch {
      // ignore
    }

    setSpeakingIdx(idx);

    const speakChunk = (chunkIdx: number) => {
      if (sessionId !== speechSessionRef.current) return;
      if (chunkIdx >= chunks.length) {
        setSpeakingIdx(null);
        return;
      }
      const utter = new SpeechSynthesisUtterance(chunks[chunkIdx]);
      utter.lang = chosenVoice?.lang || bcp47;
      if (chosenVoice) utter.voice = chosenVoice;
      utter.rate = 0.98;
      utter.pitch = 1.0;
      utter.onend = () => speakChunk(chunkIdx + 1);
      utter.onerror = (ev: any) => {
        if (sessionId !== speechSessionRef.current) return;
        const errCode = String(ev?.error || '');
        if (errCode === 'canceled' || errCode === 'interrupted') {
          setSpeakingIdx(null);
          return;
        }
        setSpeakingIdx(null);
        setVoiceError(
          `Could not play audio in ${bcp47}. Your device may need that language voice pack installed.`
        );
      };
      try {
        window.speechSynthesis.speak(utter);
      } catch {
        setSpeakingIdx(null);
        setVoiceError('Audio playback could not start. Check your device volume and browser settings.');
      }
    };

    speakChunk(0);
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
        sources: Array.isArray(m.sources) ? m.sources : [],
        web_search_used: Boolean(m.web_search_used || (Array.isArray(m.sources) && m.sources.length > 0)),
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
    const fileToSend = attachedFile;
    const previewToKeep = attachedPreviewUrl;
    if ((!clean && !fileToSend) || sending) return;

    const displayContent = clean || (fileToSend ? `Analyze attached file: ${fileToSend.name}` : '');
    const userMsgObj: Message = {
      role: 'user',
      content: displayContent,
      attachmentName: fileToSend?.name,
      attachmentPreviewUrl: previewToKeep || undefined,
      attachmentIsImage: Boolean(previewToKeep),
    };
    const nextMessages: Message[] = [...messages, userMsgObj];
    setMessages(nextMessages);
    setInput('');
    setAttachError('');
    setVoiceStatus('');
    // Clear composer attachment state without revoking previewToKeep (still shown in chat bubble)
    setAttachedFile(null);
    setAttachedPreviewUrl(null);
    if (fileInputRef.current) fileInputRef.current.value = '';
    setSending(true);

    try {
      const historyPayload = nextMessages.slice(-10).map((m) => ({ role: m.role, content: m.content }));
      const res = fileToSend
        ? await chatWithAssistantFile({
            file: fileToSend,
            message: clean,
            analysis_id: selectedAnalysisId ? Number(selectedAnalysisId) : null,
            conversation_id: activeConversationId,
            language: i18n.language || 'en',
            history: historyPayload,
            web_search: webSearchEnabled,
          })
        : await chatWithAssistant({
            message: clean,
            analysis_id: selectedAnalysisId ? Number(selectedAnalysisId) : null,
            conversation_id: activeConversationId,
            language: i18n.language || 'en',
            history: historyPayload,
            web_search: webSearchEnabled,
          });
      setEngineMode(res.mode || 'offline_clinical_engine');
      if (Array.isArray(res.suggested_prompts) && res.suggested_prompts.length > 0) {
        setPrompts(res.suggested_prompts);
      }
      if (res.conversation_id) {
        setActiveConversationId(res.conversation_id);
        setActiveConversationTitle(res.conversation_title || displayContent);
        sessionStorage.setItem('dermascan_active_conv_id', String(res.conversation_id));
      }
      setMessages((prev) => [
        ...prev,
        {
          id: res.assistant_message_id || undefined,
          role: 'assistant',
          content: res.reply,
          mode: res.mode,
          sources: Array.isArray(res.sources) ? res.sources : [],
          web_search_used: Boolean(res.web_search_used),
          web_search_query: res.web_search_query || undefined,
        },
      ]);
      loadConversations(false);
    } catch (err: any) {
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: `Unable to reach DermaScan Chitti right now: ${String(err?.message || 'Unknown error').replace(/\.+$/, '')}.`,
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
          {engineMode === 'llm_api_web' || engineMode === 'web_search_fallback' ? (
            <Globe className="h-3.5 w-3.5" />
          ) : (
            <Cpu className="h-3.5 w-3.5" />
          )}
          {engineMode === 'llm_api_web'
            ? 'Live Web AI Active'
            : engineMode === 'web_search_fallback'
              ? 'Live Web Results'
              : engineMode === 'llm_api'
                ? t('assistant.badgeOnline')
                : engineMode === 'local_personal_llm'
                  ? 'DermaScan Chitti'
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
                  <FileText className="h-3.5 w-3.5" />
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

        <Card
          className={`relative lg:col-span-8 min-w-0 flex flex-col h-[560px] sm:h-[620px] overflow-hidden ${
            isDragging ? 'ring-2 ring-medical-500 border-medical-500' : ''
          }`}
          onDragOver={(e) => {
            e.preventDefault();
            if (!isDragging) setIsDragging(true);
          }}
          onDragLeave={(e) => {
            if (e.currentTarget === e.target) setIsDragging(false);
          }}
          onDrop={(e) => {
            e.preventDefault();
            setIsDragging(false);
            const dropped = e.dataTransfer?.files?.[0];
            if (dropped) handleSelectFile(dropped);
          }}
        >
          {isDragging && (
            <div className="pointer-events-none absolute inset-0 z-20 flex flex-col items-center justify-center gap-2 bg-navy-950/75 text-white backdrop-blur-sm">
              <Upload className="h-8 w-8 text-cyan-300" />
              <p className="text-sm font-extrabold">Drop photo, PDF, Word, or text file for DermaScan Chitti</p>
              <p className="text-xs text-cyan-100">Read in memory only — never stored</p>
            </div>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-navy-900 px-4 sm:px-5 py-3 text-white">
            <div className="flex items-center gap-2.5 min-w-0 flex-1">
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-medical-500/25 text-medical-300">
                <Bot className="h-4.5 w-4.5" />
              </div>
              <div className="min-w-0">
                <p className="text-sm font-bold leading-snug break-words">
                  DermaScan Chitti
                  {activeConversationTitle ? (
                    <span className="font-medium text-medical-200"> · {activeConversationTitle}</span>
                  ) : null}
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
                    <div className="space-y-2">
                      {msg.attachmentPreviewUrl && msg.attachmentIsImage && (
                        <img
                          src={msg.attachmentPreviewUrl}
                          alt={msg.attachmentName || 'Attached photo'}
                          className="max-h-40 w-auto rounded-xl border border-white/25 object-cover"
                        />
                      )}
                      {msg.attachmentName && !msg.attachmentIsImage && (
                        <div className="inline-flex items-center gap-1.5 rounded-lg bg-white/15 px-2 py-1 text-[11px] font-semibold">
                          <Paperclip className="h-3 w-3 shrink-0" />
                          <span className="truncate max-w-[200px]">{msg.attachmentName}</span>
                        </div>
                      )}
                      <p className="text-xs sm:text-sm leading-relaxed break-words whitespace-pre-wrap">
                        {msg.content}
                      </p>
                    </div>
                  ) : (
                    <div className="space-y-1.5 break-words">
                      <div>{renderFormattedText(msg.content)}</div>
                      {Array.isArray(msg.sources) && msg.sources.length > 0 && (
                        <div className="mt-2.5 pt-2 border-t border-slate-200/80 space-y-1.5">
                          <div className="flex items-center gap-1.5 text-[10.5px] font-bold uppercase tracking-wide text-medical-700">
                            <Globe className="h-3 w-3 shrink-0" />
                            <span>Live Web Sources ({msg.sources.length})</span>
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            {msg.sources.slice(0, 6).map((src, sIdx) => (
                              <a
                                key={`${src.url}-${sIdx}`}
                                href={src.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                title={src.snippet || src.title}
                                className="inline-flex max-w-full items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2 py-1 text-[10.5px] font-medium text-navy-900 transition-colors hover:border-medical-400 hover:bg-medical-50"
                              >
                                <span className="truncate max-w-[190px]">
                                  {src.source || src.title}
                                </span>
                                {src.published ? (
                                  <span className="shrink-0 text-[9.5px] text-slate-500">
                                    · {src.published}
                                  </span>
                                ) : null}
                                <ExternalLink className="h-2.5 w-2.5 shrink-0 text-medical-600" />
                              </a>
                            ))}
                          </div>
                        </div>
                      )}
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
                <div className="rounded-2xl border border-slate-200 bg-white px-4 py-2.5 text-xs font-medium text-slate-500 flex items-center gap-2">
                  {webSearchEnabled ? <Globe className="h-3.5 w-3.5 text-medical-600 animate-spin" /> : null}
                  <span>
                    {webSearchEnabled
                      ? 'Searching the live web & preparing answer…'
                      : t('assistant.preparing')}
                  </span>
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

          {(attachError || voiceError || voiceStatus) && (
            <div className="border-t border-slate-200 bg-slate-50/90 px-3.5 py-2 space-y-1 text-xs">
              {voiceStatus && (
                <p className="font-semibold text-medical-700 flex items-center gap-1.5">
                  {recordingMode === 'transcribing' ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin shrink-0" />
                  ) : (
                    <Mic className="h-3.5 w-3.5 animate-pulse shrink-0" />
                  )}
                  <span className="truncate">{voiceStatus}</span>
                </p>
              )}
              {(attachError || voiceError) && (
                <div className="flex items-start justify-between gap-2 text-red-700">
                  <span className="leading-snug">{attachError || voiceError}</span>
                  <button
                    type="button"
                    onClick={() => {
                      setAttachError('');
                      setVoiceError('');
                    }}
                    className="shrink-0 p-0.5 text-red-500 hover:text-red-800"
                    aria-label="Dismiss notice"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}
            </div>
          )}

          {attachedFile && (
            <div className="border-t border-slate-200 bg-medical-50/60 px-3.5 py-2 flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 min-w-0">
                {attachedPreviewUrl ? (
                  <img
                    src={attachedPreviewUrl}
                    alt={attachedFile.name}
                    className="h-10 w-10 shrink-0 rounded-lg border border-slate-200 object-cover"
                  />
                ) : (
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-medical-200 bg-white text-medical-700">
                    <FileText className="h-5 w-5" />
                  </div>
                )}
                <div className="min-w-0">
                  <p className="text-xs font-bold text-navy-900 truncate">{attachedFile.name}</p>
                  <p className="text-[10.5px] text-slate-600">
                    {formatBytes(attachedFile.size)} • In-memory only (not stored)
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={clearAttachment}
                aria-label="Remove attached file"
                className="rounded-lg p-1.5 text-slate-500 hover:bg-white hover:text-red-600 shrink-0"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          )}

          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage(input);
            }}
            className="flex items-center gap-2 border-t border-slate-200 bg-white p-3.5"
          >
            <input
              ref={fileInputRef}
              type="file"
              accept={ACCEPTED_FILE_TYPES}
              className="hidden"
              onChange={(e) => handleSelectFile(e.target.files?.[0])}
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              disabled={sending}
              aria-label="Attach photo or document"
              title="Attach photo, PDF, Word (.docx), or text file (max 8 MB)"
              className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-slate-300 bg-white text-slate-700 hover:border-medical-400 hover:text-medical-700 transition-colors disabled:opacity-50"
            >
              <Paperclip className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={() => setWebSearchEnabled((v) => !v)}
              disabled={sending}
              aria-pressed={webSearchEnabled}
              aria-label={webSearchEnabled ? 'Disable live web search' : 'Enable live web search'}
              title={
                webSearchEnabled
                  ? 'Live Web Search ON — answers include up-to-date web & medical sources'
                  : 'Live Web Search OFF — click to enable live web search'
              }
              className={`inline-flex h-10 shrink-0 items-center justify-center gap-1 rounded-xl border px-2.5 text-xs font-semibold transition-colors disabled:opacity-50 ${
                webSearchEnabled
                  ? 'border-emerald-500/60 bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
                  : 'border-slate-300 bg-white text-slate-500 hover:border-slate-400 hover:text-slate-700'
              }`}
            >
              <Globe className="h-4 w-4 shrink-0" />
              <span className="hidden md:inline">Web</span>
            </button>
            <Input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onPaste={(e) => {
                const items = e.clipboardData?.items;
                if (!items) return;
                for (let i = 0; i < items.length; i += 1) {
                  if (items[i].type.startsWith('image/')) {
                    const pasted = items[i].getAsFile();
                    if (pasted) {
                      handleSelectFile(pasted);
                      break;
                    }
                  }
                }
              }}
              placeholder={
                listening
                  ? 'Listening… speak now'
                  : attachedFile
                    ? `Ask DermaScan Chitti about ${attachedFile.name}...`
                    : t('assistant.inputPlaceholder')
              }
              disabled={sending}
              className="flex-1 text-xs sm:text-sm min-w-0"
            />
            {voiceInputAvailable && (
              <button
                type="button"
                onClick={toggleVoiceInput}
                disabled={sending || recordingMode === 'transcribing'}
                aria-label={listening ? 'Stop voice input' : 'Speak question'}
                title={
                  recordingMode === 'transcribing'
                    ? 'Transcribing audio…'
                    : listening
                      ? 'Stop listening'
                      : `Speak in ${i18n.language?.toUpperCase() || 'EN'}`
                }
                className={`inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border transition-colors ${
                  listening
                    ? 'border-red-400 bg-red-50 text-red-700 animate-pulse'
                    : recordingMode === 'transcribing'
                      ? 'border-medical-300 bg-medical-50 text-medical-700'
                      : 'border-slate-300 bg-white text-slate-700 hover:border-medical-400 hover:text-medical-700'
                }`}
              >
                {recordingMode === 'transcribing' ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : listening ? (
                  <MicOff className="h-4 w-4" />
                ) : (
                  <Mic className="h-4 w-4" />
                )}
              </button>
            )}
            <Button
              type="submit"
              disabled={sending || (!input.trim() && !attachedFile)}
              className="shrink-0"
            >
              <Send className="h-4 w-4 rtl:-scale-x-100" />
              <span className="hidden sm:inline">{t('assistant.sendBtn')}</span>
            </Button>
          </form>
        </Card>
      </div>

      <MedicalDisclaimer compact />
    </div>
  );
}
