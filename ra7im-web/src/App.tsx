import { useCallback, useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  Plus, Send, Square, Menu, MessageSquare, X,
  LoaderCircle, AudioLines, FileArchive, Image as ImageIcon, FileText,
  Copy, Check, Trash2, RefreshCw, ChevronDown, Pencil,
  Search, Settings, Save, ExternalLink, Share2
} from 'lucide-react';
import './styles.css';
import { embedLocalText, testLocalEmbeddingModel } from './localEmbeddings';

declare global {
  interface Window {
    RA7IMNative?: {
      transcribeAudio(dataUrl: string, fileName: string, language: string, requestId: string): void;
    };
    __ra7imSpeechResult?: (requestId: string, transcript: string | null, error: string | null) => void;
  }
}

const DEFAULT_API = 'http://127.0.0.1:8765';

type Message = {
  role: 'user' | 'assistant';
  text: string;
  attachment_id?: string;
  attachment_name?: string;
  attachment_type?: string;
  skill_attachment_id?: string;
  skill_id?: string;
  attachments?: Attachment[];
  question_task_id?: string;
  question_skill_id?: string;
  is_question?: boolean;
  question_text?: string;
  question_options?: string[];
};
type Chat = { id: string; title: string; messages: Message[]; project_id?: string; updated_at?: number };
type Project = { id: string; name: string; created_at: number };
type Attachment = {
  name: string;
  type: 'skill' | 'audio' | 'image' | 'file';
  attachment_id?: string;
  skill_attachment_id?: string;
  skill_id?: string;
};
type TaskCard = {
  task_id: string;
  conversation_id?: string | null;
  skill_id?: string;
  skill_name?: string;
  state?: string;
  plan_status?: string;
  summary?: string;
  reasons?: string[];
  stages?: any[];
  stage_progress?: any[];
  events?: any[];
  approving?: boolean;
};
type TaskOutput = { path: string; name: string; size: number; content_type: string; download_url: string };
type Question = { text: string; options: string[]; task_id?: string; skill_id?: string };
type ActivityStep = { id: string; label: string; status: 'running' | 'completed' | 'failed'; detail?: string; started_at: number; ended_at?: number };
type DocumentPreview = { attachment_id: string; name: string; content: string; total_chars: number; next_offset: number; eof: boolean; loading: boolean; error: string };
type ProjectChange = { draft_id: string; chat_id?: string; path: string; reason: string; status: 'awaiting_explicit_approval' | 'applying' | 'applied' | 'error'; error?: string; preview?: string; preview_loading?: boolean };

function makeId() {
  try {
    if (typeof crypto !== 'undefined' && crypto.randomUUID) return crypto.randomUUID().replace(/-/g, '');
  } catch {}
  return 'xxxxxxxxxxxx4xxxyxxxxxxxxxxxxxxx'.replace(/[xy]/g, c => {
    const r = Math.random() * 16 | 0;
    return (c === 'x' ? r : (r & 3 | 8)).toString(16);
  });
}
function safeTitle(text: string) {
  const clean = text.trim().replace(/\s+/g, ' ');
  return clean ? clean.slice(0, 38) : 'محادثة جديدة';
}
function errorText(e: unknown) {
  return e instanceof Error ? e.message : String(e);
}
function semanticFingerprint(value: string) {
  let hash = 2166136261;
  for (let index = 0; index < value.length; index++) {
    hash ^= value.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return value.length.toString(36) + ':' + (hash >>> 0).toString(36);
}
function escapeRegExp(value: string) {
  const special = new Set(['.', '*', '+', '?', '^', '$', '{', '}', '(', ')', '|', '[', ']', '\\']);
  return Array.from(value, char => special.has(char) ? '\\' + char : char).join('');
}

function Ra7imMark() {
  return (
    <svg className="ra7im-mark-svg" viewBox="0 0 40 40" aria-hidden="true" focusable="false">
      <path d="M10 29V11h10.2c5.2 0 8.3 2.5 8.3 6.8 0 3.1-1.8 5.3-4.8 6.2L30 29h-7.1l-5.4-4.5h-1.4V29H10Zm6.1-9.1h3.8c1.8 0 2.8-.7 2.8-2s-1-2-2.8-2h-3.8v4Z" fill="currentColor"/>
      <path d="M29.5 8.5v5M27 11h5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"/>
      <circle cx="9" cy="8.5" r="1.5" fill="currentColor" opacity=".7"/>
    </svg>
  );
}

export default function App() {
  const [chats, setChats] = useState<Chat[]>(() => {
    try {
      const value = JSON.parse(localStorage.getItem('ra7im_chats') || '[]');
      return Array.isArray(value) ? value : [];
    } catch { return []; }
  });
  const [chatId, setChatId] = useState(() => {
    try {
      const saved = localStorage.getItem('ra7im_current_chat') || '';
      return chats.some(chat => chat.id === saved) ? saved : (chats[0]?.id || '');
    } catch { return chats[0]?.id || ''; }
  });
  const [prompt, setPrompt] = useState('');
  const [apiBase, setApiBase] = useState(() => {
    try { return (localStorage.getItem('ra7im_api_base') || DEFAULT_API).replace(/\/$/, ''); }
    catch { return DEFAULT_API; }
  });
  const [apiDraft, setApiDraft] = useState(apiBase);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsError, setSettingsError] = useState('');
  const [modelTest, setModelTest] = useState<{ state: 'idle' | 'testing' | 'success' | 'error'; message: string }>({ state: 'idle', message: '' });
  const [localEmbeddingTest, setLocalEmbeddingTest] = useState<{ state: 'idle' | 'testing' | 'success' | 'error'; message: string }>({ state: 'idle', message: '' });
  const [semanticIndexStatus, setSemanticIndexStatus] = useState<{ state: 'idle' | 'indexing' | 'success' | 'error'; message: string }>({ state: 'idle', message: '' });
  const [modelProvider, setModelProvider] = useState('openai_compatible');
  const [modelEndpoint, setModelEndpoint] = useState('');
  const [modelName, setModelName] = useState('');
  const [modelApiKey, setModelApiKey] = useState('');
  const [modelKeyConfigured, setModelKeyConfigured] = useState(false);
  const [modelSaving, setModelSaving] = useState(false);
  const [chatSearch, setChatSearch] = useState('');
  const [projects, setProjects] = useState<Project[]>(() => {
    try { const value = JSON.parse(localStorage.getItem('ra7im_projects') || '[]'); return Array.isArray(value) ? value : []; }
    catch { return []; }
  });
  const [selectedProject, setSelectedProject] = useState(() => localStorage.getItem('ra7im_selected_project') || '');
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('جارٍ الاتصال...');
  const [thinkingSummary, setThinkingSummary] = useState('');
  const [thinkingSummaryOpen, setThinkingSummaryOpen] = useState(false);
  const [sidebar, setSidebar] = useState(true);
  const [mobileTab, setMobileTab] = useState<'chat' | 'projects' | 'settings'>('chat');

  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [notice, setNotice] = useState('');
  const [question, setQuestion] = useState<Question | null>(null);
  const [answer, setAnswer] = useState('');
  const [tasks, setTasks] = useState<TaskCard[]>([]);
  const [taskOutputs, setTaskOutputs] = useState<Record<string, TaskOutput[]>>({});
  const [taskOutputErrors, setTaskOutputErrors] = useState<Record<string, string>>({});
  const [activitySteps, setActivitySteps] = useState<ActivityStep[]>([]);
  const [activityChatId, setActivityChatId] = useState('');
  const [activitySummaryOpen, setActivitySummaryOpen] = useState(false);
  const [projectChanges, setProjectChanges] = useState<ProjectChange[]>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem('ra7im_project_changes') || '[]');
      return Array.isArray(saved) ? saved.filter(item => item && typeof item.draft_id === 'string').map(item => ({ ...item, chat_id: item.chat_id || chatId, status: item.status === 'applying' ? 'awaiting_explicit_approval' : item.status })) : [];
    } catch { return []; }
  });
  const [attachMenu, setAttachMenu] = useState(false);
  const [copied, setCopied] = useState(-1);
  const [health, setHealth] = useState<'online' | 'offline' | 'checking'>('checking');
  const [transcribingId, setTranscribingId] = useState('');
  const [documentPreview, setDocumentPreview] = useState<DocumentPreview | null>(null);
  const [documentSearch, setDocumentSearch] = useState('');
  const localAudioFiles = useRef<Map<string, File>>(new Map());
  const semanticIndexRunning = useRef(false);
  const semanticIndexedRef = useRef<Map<string, string>>(new Map((() => {
    try {
      const saved = JSON.parse(localStorage.getItem('ra7im_semantic_indexed_v1') || '{}');
      return saved && typeof saved === 'object' ? Object.entries(saved) as [string, string][] : [];
    } catch { return []; }
  })()));

  const controller = useRef<AbortController | null>(null);
  const audioRef = useRef<HTMLInputElement>(null);
  const imageRef = useRef<HTMLInputElement>(null);
  const documentRef = useRef<HTMLInputElement>(null);
  const skillRef = useRef<HTMLInputElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const promptRef = useRef<HTMLTextAreaElement>(null);
  const attachWrapRef = useRef<HTMLDivElement>(null);
  const conversationSyncReady = useRef(false);
  const syncedChatsRef = useRef<Map<string, string>>(new Map());

  const active = chats.find(c => c.id === chatId);
  const messages = active?.messages || [];
  const latestUserMessageIndex = messages.reduce((last, message, index) => message.role === 'user' ? index : last, -1);
  const latestAssistantMessageIndex = messages.reduce((last, message, index) => message.role === 'assistant' ? index : last, -1);
  const latestUserMessage = messages[latestUserMessageIndex];
  const latestRequestRunsSkill = !!latestUserMessage && (latestUserMessage.attachments?.some(item => item.type === 'skill') || /(?:استخدم\s+المهارة|شغّل\s+المهارة|شغل\s+المهارة|نفّذ\s+المهارة|نفذ\s+المهارة|ابدأ\s+العمل|اعمل)/i.test(latestUserMessage.text || ''));

  useEffect(() => {
    try { localStorage.setItem('ra7im_project_changes', JSON.stringify(projectChanges)); } catch {}
  }, [projectChanges]);

  useEffect(() => {
    const persist = () => {
      try { localStorage.setItem('ra7im_chats', JSON.stringify(chats)); } catch {}
    };
    const timer = window.setTimeout(persist, 260);
    window.addEventListener('pagehide', persist);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener('pagehide', persist);
    };
  }, [chats]);

  useEffect(() => {
    let cancelled = false;
    conversationSyncReady.current = false;
    (async () => {
      try {
        const response = await fetch(apiBase + '/api/conversations');
        if (!response.ok) throw new Error('conversation restore failed');
        const data = await response.json();
        const remote = Array.isArray(data.conversations) ? data.conversations : [];
        if (cancelled) return;
        const localById = new Map(chats.map(chat => [chat.id, chat]));
        for (const item of remote) {
          if (!item || typeof item.id !== 'string' || !Array.isArray(item.messages)) continue;
          const local = localById.get(item.id);
          if (!local || Number(item.updated_at || 0) >= Number(local.updated_at || 0)) {
            localById.set(item.id, {
              id: item.id,
              title: typeof item.title === 'string' ? item.title : 'محادثة',
              messages: item.messages,
              ...(item.project_id ? { project_id: item.project_id } : {}),
              updated_at: Number(item.updated_at || 0)
            });
          }
        }
        const merged = [...localById.values()].sort(
          (left, right) => Number(right.updated_at || 0) - Number(left.updated_at || 0)
        );
        syncedChatsRef.current = new Map(remote.filter((item: any) => item && typeof item.id === 'string').map((item: any) => [item.id, JSON.stringify({ id: item.id, title: item.title, messages: item.messages, ...(item.project_id ? { project_id: item.project_id } : {}), updated_at: Number(item.updated_at || 0) })]));
        setChats(merged);
        if (!chatId && merged.length) setChatId(merged[0].id);
      } catch {
        // Local storage remains available when the server is offline.
        syncedChatsRef.current = new Map(chats.map(chat => [chat.id, JSON.stringify(chat)]));
      } finally {
        if (!cancelled) conversationSyncReady.current = true;
      }
    })();
    return () => { cancelled = true; };
  }, [apiBase]);

  useEffect(() => {
    if (!conversationSyncReady.current) return;
    const currentIds = new Set(chats.map(chat => chat.id));
    for (const chat of chats) {
      const snapshot = JSON.stringify(chat);
      if (syncedChatsRef.current.get(chat.id) === snapshot) continue;
      syncedChatsRef.current.set(chat.id, snapshot);
      fetch(apiBase + '/api/conversations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          id: chat.id,
          title: chat.title || 'محادثة جديدة',
          project_id: chat.project_id || null,
          updated_at: Number(chat.updated_at || Date.now()),
          messages: chat.messages || []
        })
      }).catch(() => {});
    }
    for (const oldId of [...syncedChatsRef.current.keys()]) {
      if (currentIds.has(oldId)) continue;
      syncedChatsRef.current.delete(oldId);
      fetch(apiBase + '/api/conversations/' + encodeURIComponent(oldId), {
        method: 'DELETE'
      }).catch(() => {});
    }
  }, [chats, apiBase]);

  useEffect(() => {

    setTasks([]);
    setActivitySummaryOpen(false);
    setQuestion(null);
    setAnswer('');
  }, [chatId]);

  useEffect(() => {
    try { localStorage.setItem('ra7im_projects', JSON.stringify(projects)); } catch {}
  }, [projects]);

  useEffect(() => {
    try { localStorage.setItem('ra7im_selected_project', selectedProject); } catch {}
  }, [selectedProject]);

  useEffect(() => {
    try {
      if (chatId && chats.some(chat => chat.id === chatId)) localStorage.setItem('ra7im_current_chat', chatId);
      else localStorage.removeItem('ra7im_current_chat');
    } catch {}
  }, [chatId, chats]);

  const checkHealth = useCallback(async () => {
    try {
      const r = await fetch(apiBase + '/api/health');
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const d = await r.json();
      setHealth(d.assistant === 'ready' ? 'online' : 'offline');
      setStatus(d.assistant === 'ready' ? 'متصل' : 'الخادم يعمل، إعداد النموذج يحتاج مراجعة');
    } catch {
      setHealth('offline');
      setStatus('الخادم غير متصل');
    }
  }, [apiBase]);

  useEffect(() => {
    const key = 'ra7im_activity_v1:' + chatId;
    try {
      const saved = JSON.parse(localStorage.getItem(key) || '[]');
      const valid = Array.isArray(saved) ? saved.filter((step: any) =>
        step && typeof step.id === 'string' &&
        typeof step.label === 'string' &&
        ['running', 'completed', 'failed'].includes(step.status)
      ).slice(-80).map((step: any) => ({
        id: step.id,
        label: step.label.slice(0, 240),
        status: step.status,
        ...(typeof step.detail === 'string' ? { detail: step.detail.slice(0, 1200) } : {}),
        started_at: typeof step.started_at === 'number' ? step.started_at : 0,
        ...(typeof step.ended_at === 'number' ? { ended_at: step.ended_at } : {})
      })) : [];
      setActivitySteps(valid.map(step => step.status === 'running'
        ? { ...step, status: 'failed' as const, detail: 'توقف التنفيذ أو أُعيد فتح التطبيق قبل اكتمال هذه الخطوة.' }
        : step));
      setActivityChatId(chatId);
      setActivitySummaryOpen(false);
    } catch {
      setActivitySteps([]);
      setActivityChatId(chatId);
    }
  }, [chatId]);

  useEffect(() => {
    if (activityChatId !== chatId || !chatId) return;
    try {
      localStorage.setItem('ra7im_activity_v1:' + chatId, JSON.stringify(activitySteps.slice(-80)));
    } catch {}
  }, [activitySteps, activityChatId, chatId]);

  const loadTasks = useCallback(async () => {
    try {
      const r = await fetch(apiBase + '/api/tasks');
      if (!r.ok) return;
      const d = await r.json();
      const rows = Array.isArray(d.tasks) ? d.tasks : [];
      const normalized: TaskCard[] = rows.map((t: any) => {
        const plan = t.plan || {};
        return {
          task_id: t.task_id,
          skill_id: t.skill_id,
          skill_name: t.skill_name || t.name || t.skill_id,
          state: t.state,
          plan_status: plan.status || t.plan_status,
          summary: plan.summary || t.summary,
          reasons: plan.reasons || t.reasons || [],
          stages: plan.stages || t.stages || [],
          stage_progress: t.stage_progress || plan.stage_progress || [],
          events: Array.isArray(t.events) ? t.events : []
        };
      }).filter((t: TaskCard) => !!t.task_id && t.conversation_id === chatId);
      setTasks(normalized);
      const completed = normalized.filter(task => task.state === 'completed');
      await Promise.all(completed.map(async task => {
        try {
          const response = await fetch(apiBase + '/api/tasks/' + encodeURIComponent(task.task_id) + '/outputs');
          const data = await response.json();
          if (!response.ok || data.ok !== true || !Array.isArray(data.outputs)) throw new Error(data.error || 'تعذر جلب مخرجات المهمة');
          const outputs: TaskOutput[] = data.outputs.filter((item: any) => item && typeof item.path === 'string' && typeof item.name === 'string' && typeof item.download_url === 'string' && Number.isFinite(Number(item.size))).map((item: any) => ({
            path: item.path, name: item.name, size: Number(item.size), content_type: String(item.content_type || ''),
            download_url: apiBase + new URL(item.download_url, apiBase).pathname
          }));
          setTaskOutputs(old => ({ ...old, [task.task_id]: outputs }));
          setTaskOutputErrors(old => { const next = { ...old }; delete next[task.task_id]; return next; });
        } catch (error) {
          setTaskOutputErrors(old => ({ ...old, [task.task_id]: errorText(error) }));
        }
      }));
    } catch {}
  }, [apiBase, chatId]);

  useEffect(() => {
    checkHealth();
    loadTasks();
    const id = window.setInterval(checkHealth, 30000);
    return () => window.clearInterval(id);
  }, [checkHealth, loadTasks]);

  useEffect(() => {
    if (!chatId || activityChatId !== chatId) return;
    const labels: Record<string, string> = {
      task_created: 'إنشاء مهمة المهارة',
      task_bound_to_conversation: 'ربط المهمة بالمحادثة',
      stage_started: 'بدء مرحلة التنفيذ',
      stage_result_recorded: 'تسجيل نتيجة المرحلة',
      stage_verification_recorded: 'التحقق من المرحلة',
      command_execution_started: 'بدء تنفيذ أمر',
      command_result_recorded: 'تسجيل نتيجة الأمر',
      execution_result_recorded: 'تسجيل نتيجة التنفيذ',
      verification_result_recorded: 'التحقق النهائي',
      interrupted_after_restart: 'انقطاع المهمة بعد إعادة التشغيل',
      stage_result_unknown_after_restart: 'نتيجة المرحلة غير معروفة بعد الانقطاع',
      command_result_unknown_after_restart: 'نتيجة الأمر غير معروفة بعد الانقطاع',
      task_recovery_prepared: 'تجهيز استعادة المهمة',
      approval_invalidated_after_restart: 'إلغاء الموافقة القديمة بعد إعادة التشغيل',
      stale_approval_cleared_after_restart: 'إزالة موافقة قديمة',
      execution_authorization_cleared_after_restart: 'إلغاء تصريح التنفيذ القديم'
    };
    const rows = tasks.flatMap(task => (Array.isArray(task.events) ? task.events : []).map((event: any, index: number) => {
      const eventName = String(event?.event || 'task_event');
      const details = event?.details && typeof event.details === 'object' ? event.details : {};
      const timestamp = Date.parse(String(event?.timestamp || ''));
      const at = Number.isFinite(timestamp) ? timestamp : Date.now();
      const failed = /failed|unknown|interrupted|blocked/.test(eventName) ||
        eventName === 'stage_verification_recorded' && details.passed === false;
      const running = ['stage_started', 'command_execution_started'].includes(eventName);
      const suffix = typeof details.stage_id === 'string' ? ': ' + details.stage_id :
        typeof details.command === 'string' ? ': ' + details.command.slice(0, 100) :
        typeof details.order === 'number' ? ' #' + details.order : '';
      return {
        id: task.task_id + ':' + index,
        label: (labels[eventName] || eventName.replace(/_/g, ' ')) + suffix,
        status: failed ? 'failed' as const : running ? 'running' as const : 'completed' as const,
        detail: 'المهمة: ' + task.task_id.slice(0, 8) + ' · الحالة: ' + String(event?.state || task.state || 'غير معروفة'),
        started_at: at,
        ...(!running ? { ended_at: at } : {})
      };
    }));
    if (rows.length) setActivitySteps(rows.slice(-80));
  }, [tasks, chatId, activityChatId]);

  useEffect(() => {
    const activeTasks = tasks.some(task => ['running', 'verifying', 'approved', 'analyzing', 'checking', 'planning'].includes(String(task.state)));
    if (!busy && !activeTasks) return;
    const timer = window.setInterval(() => { loadTasks(); }, 1000);
    return () => window.clearInterval(timer);
  }, [busy, tasks, loadTasks]);

  useEffect(() => {
    const currentMessages = active?.messages || [];
    const lastMessage = currentMessages[currentMessages.length - 1];
    if (lastMessage?.is_question && typeof lastMessage.question_text === 'string') {
      setQuestion({
        text: lastMessage.question_text,
        options: Array.isArray(lastMessage.question_options) ? lastMessage.question_options : [],
        ...(lastMessage.question_task_id ? { task_id: lastMessage.question_task_id } : {}),
        ...(lastMessage.question_skill_id ? { skill_id: lastMessage.question_skill_id } : {})
      });
    } else {
      setQuestion(null);
      setAnswer('');
    }
  }, [chatId, active?.messages]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: busy ? 'auto' : 'smooth', block: 'end' });
  }, [messages, busy, tasks, question]);

  useEffect(() => {
    const viewport = window.visualViewport;
    let frame = 0;
    const syncViewport = () => {
      if (frame) return;
      frame = window.requestAnimationFrame(() => {
        frame = 0;
        const height = viewport?.height || window.innerHeight;
        document.documentElement.style.setProperty('--ra7im-viewport-height', Math.round(height) + 'px');
      });
    };
    syncViewport();
    viewport?.addEventListener('resize', syncViewport, { passive: true });
    viewport?.addEventListener('scroll', syncViewport, { passive: true });
    window.addEventListener('resize', syncViewport, { passive: true });
    return () => {
      if (frame) window.cancelAnimationFrame(frame);
      viewport?.removeEventListener('resize', syncViewport);
      viewport?.removeEventListener('scroll', syncViewport);
      window.removeEventListener('resize', syncViewport);
      document.documentElement.style.removeProperty('--ra7im-viewport-height');
    };
  }, []);

  useEffect(() => {
    const field = promptRef.current;
    if (!field) return;
    field.style.height = 'auto';
    field.style.height = Math.min(field.scrollHeight, 180) + 'px';
  }, [prompt]);

  useEffect(() => {
    if (!attachMenu && !sidebar) return;
    const handlePointer = (event: PointerEvent) => {
      if (attachMenu && attachWrapRef.current && !attachWrapRef.current.contains(event.target as Node)) {
        setAttachMenu(false);
      }
    };
    const handleKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      setAttachMenu(false);
      if (window.innerWidth < 760) setSidebar(false);
    };
    document.addEventListener('pointerdown', handlePointer);
    document.addEventListener('keydown', handleKey);
    return () => {
      document.removeEventListener('pointerdown', handlePointer);
      document.removeEventListener('keydown', handleKey);
    };
  }, [attachMenu, sidebar]);

  function updateMessages(id: string, next: Message[]) {
    setChats(old => old.map(c => c.id === id
      ? { ...c, messages: next, updated_at: Date.now(), title: c.title === 'محادثة جديدة' && next[0] ? safeTitle(next[0].text) : c.title }
      : c));
  }
  function newChat() {
    if (busy) return;
    const id = makeId();
    setChats(old => [{ id, title: 'محادثة جديدة', messages: [], updated_at: Date.now(), ...(selectedProject ? { project_id: selectedProject } : {}) }, ...old]);
    setChatId(id);
    setQuestion(null);
    setAnswer('');
    setAttachments([]);
    setNotice('');
    setAttachMenu(false);
    if (window.innerWidth < 760) setSidebar(false);
  }
  function createProject() {
    const name = window.prompt('اسم المشروع الجديد:');
    if (!name?.trim()) return;
    const project = { id: makeId(), name: name.trim().slice(0, 60), created_at: Date.now() };
    setProjects(old => [project, ...old]);
    setSelectedProject(project.id);
    setNotice('تم إنشاء المشروع. ستُحفظ المحادثات الجديدة داخله.');
  }
  function assignChatToProject() {
    if (!chatId) return;
    setChats(old => old.map(chat => chat.id === chatId
      ? { ...chat, project_id: selectedProject || undefined }
      : chat));
    setNotice(selectedProject ? 'أُضيفت المحادثة إلى المشروع المحدد.' : 'أُزيلت المحادثة من المشروع.');
  }
  function renameProject() {
    const project = projects.find(item => item.id === selectedProject);
    if (!project) return;
    const name = window.prompt('الاسم الجديد للمشروع:', project.name);
    if (!name?.trim()) return;
    setProjects(old => old.map(item => item.id === project.id ? { ...item, name: name.trim().slice(0, 60) } : item));
  }
  function deleteProject() {
    const project = projects.find(item => item.id === selectedProject);
    if (!project || !window.confirm('حذف المشروع؟ ستبقى محادثاته في كل المحادثات.')) return;
    setProjects(old => old.filter(item => item.id !== project.id));
    setChats(old => old.map(chat => chat.project_id === project.id ? { ...chat, project_id: undefined } : chat));
    setSelectedProject('');
  }

  function openChat(id: string) {
    if (busy) return;
    setChatId(id);
    setQuestion(null);
    setAnswer('');
    setAttachments([]);
    setNotice('');
    if (window.innerWidth < 760) setSidebar(false);
  }
  function deleteChat(id: string) {
    if (busy) return;
    setChats(old => old.filter(c => c.id !== id));
    for (const key of semanticIndexedRef.current.keys()) {
      if (key.startsWith(id + ':')) semanticIndexedRef.current.delete(key);
    }
    try { localStorage.setItem('ra7im_semantic_indexed_v1', JSON.stringify(Object.fromEntries(semanticIndexedRef.current))); } catch {}
    if (chatId === id) setChatId(chats.find(c => c.id !== id)?.id || '');
  }

  async function uploadFile(file: File, kind: 'skill' | 'audio' | 'image' | 'file') {
    const form = new FormData();
    form.append('file', file);
    setNotice('جارٍ رفع ' + (kind === 'skill' ? 'ملف المهارة' : kind === 'audio' ? 'الملف الصوتي' : kind === 'image' ? 'الصورة' : 'الملف النصي') + '...');
    setAttachMenu(false);
    try {
      const r = await fetch(apiBase + (kind === 'skill' ? '/api/skills/upload' : kind === 'audio' ? '/api/audio/upload' : kind === 'image' ? '/api/images/upload' : '/api/files/upload'), {
        method: 'POST', body: form
      });
      const d = await r.json();
      if (!r.ok || !d.ok) throw new Error(d.error || 'فشل رفع الملف');
      const nextAttachment: Attachment = kind === 'skill'
        ? { name: file.name, type: 'skill', skill_attachment_id: d.scan_id, skill_id: d.skill?.id || '' }
        : { name: d.name || file.name, type: kind, attachment_id: d.attachment_id };
      if (attachments.length < 10) {
        if (kind === 'audio' && nextAttachment.attachment_id) {
          localAudioFiles.current.set(nextAttachment.attachment_id, file);
        }
        setAttachments(old => old.length >= 10 ? old : [...old, nextAttachment]);
      }
      if (attachments.length >= 10) setNotice('وصلت إلى الحد الأقصى: 10 مرفقات.');
      setNotice(kind === 'skill'
        ? 'أُرفقت المهارة للمحادثة. لم يتم تثبيتها أو تشغيل كودها.'
        : kind === 'audio' ? 'تم رفع الصوت وإرفاقه بالمحادثة.' : kind === 'image' ? 'تم رفع الصورة وإرفاقها بالمحادثة.' : 'تم رفع الملف النصي وإرفاقه بالمحادثة.');
    } catch (e) {
      setNotice('تعذر رفع الملف: ' + errorText(e));
    }
  }

  async function openDocumentPreview(file: Attachment) {
    if (file.type !== 'file' || !file.attachment_id) return;
    setDocumentSearch('');
    setDocumentPreview({
      attachment_id: file.attachment_id, name: file.name, content: '',
      total_chars: 0, next_offset: 0, eof: false, loading: true, error: ''
    });
    try {
      const response = await fetch(apiBase + '/api/files/' + encodeURIComponent(file.attachment_id) + '?offset=0&limit=8000');
      const data = await response.json();
      if (!response.ok || !data.ok) throw new Error(data.error || 'تعذرت قراءة المستند');
      setDocumentPreview({
        attachment_id: file.attachment_id, name: file.name,
        content: String(data.content || ''), total_chars: Number(data.total_chars || 0),
        next_offset: Number(data.next_offset || 0), eof: data.eof === true,
        loading: false, error: ''
      });
    } catch (error) {
      setDocumentPreview(current => {
        if (!current || current.attachment_id !== file.attachment_id) return current;
        return { ...current, loading: false, error: errorText(error) };
      });
    }
  }

  async function loadMoreDocumentText() {
    if (!documentPreview || documentPreview.loading || documentPreview.eof) return;
    const current = documentPreview;
    setDocumentPreview({ ...current, loading: true, error: '' });
    try {
      const response = await fetch(apiBase + '/api/files/' + encodeURIComponent(current.attachment_id)
        + '?offset=' + current.next_offset + '&limit=8000');
      const data = await response.json();
      if (!response.ok || !data.ok) throw new Error(data.error || 'تعذرت متابعة قراءة المستند');
      setDocumentPreview(latest => {
        if (!latest || latest.attachment_id !== current.attachment_id) return latest;
        return {
          ...latest,
          content: latest.content + String(data.content || ''),
          total_chars: Number(data.total_chars || latest.total_chars),
          next_offset: Number(data.next_offset || latest.next_offset),
          eof: data.eof === true, loading: false, error: ''
        };
      });
    } catch (error) {
      setDocumentPreview(latest => {
        if (!latest || latest.attachment_id !== current.attachment_id) return latest;
        return { ...latest, loading: false, error: errorText(error) };
      });
    }
  }

  async function loadEntireDocument() {
    if (!documentPreview || documentPreview.loading || documentPreview.eof) return;
    const initial = documentPreview;
    let offset = initial.next_offset;
    let content = initial.content;
    let eof = false;
    setDocumentPreview({ ...initial, loading: true, error: '' });
    try {
      while (!eof) {
        const response = await fetch(apiBase + '/api/files/' + encodeURIComponent(initial.attachment_id)
          + '?offset=' + offset + '&limit=8000');
        const data = await response.json();
        if (!response.ok || !data.ok) throw new Error(data.error || 'تعذرت متابعة قراءة المستند');
        content += String(data.content || '');
        offset = Number(data.next_offset || offset);
        eof = data.eof === true;
        setDocumentPreview(current => {
          if (!current || current.attachment_id !== initial.attachment_id) return current;
          return { ...current, content, next_offset: offset, total_chars: Number(data.total_chars || current.total_chars), eof, loading: !eof, error: '' };
        });
        if (!eof && !data.content) throw new Error('توقفت القراءة دون تقدم في موضع المستند');
      }
    } catch (error) {
      setDocumentPreview(current => {
        if (!current || current.attachment_id !== initial.attachment_id) return current;
        return { ...current, loading: false, error: errorText(error) };
      });
    }
  }

  async function transcribeAudioAttachment(attachment: Attachment) {
    const attachmentId = attachment.attachment_id || '';
    const file = localAudioFiles.current.get(attachmentId);
    if (!file) {
      setNotice('أعد إرفاق الملف الصوتي لاستخدام التفريغ المحلي.');
      return;
    }
    if (!/\.(mp3|wav|flac)$/i.test(file.name)) {
      setNotice('التفريغ المحلي يدعم MP3 وWAV وFLAC. يمكنك إرفاق M4A وإرساله إلى RA7IM دون تفريغ محلي.');
      return;
    }
    if (!window.RA7IMNative?.transcribeAudio) {
      setNotice('ميزة التفريغ المحلي غير متاحة في هذا الإصدار من التطبيق.');
      return;
    }

    setTranscribingId(attachmentId);
    setNotice('جارٍ تجهيز الصوت للتفريغ المحلي على الجهاز...');
    try {
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => typeof reader.result === 'string'
          ? resolve(reader.result) : reject(new Error('تعذر قراءة الملف الصوتي'));
        reader.onerror = () => reject(new Error('تعذر قراءة الملف الصوتي'));
        reader.readAsDataURL(file);
      });
      const requestId = makeId();
      const transcript = await new Promise<string>((resolve, reject) => {
        const timeout = window.setTimeout(() => {
          window.__ra7imSpeechResult = undefined;
          reject(new Error('انتهت مهلة التفريغ المحلي'));
        }, 300000);
        window.__ra7imSpeechResult = (returnedId, text, error) => {
          if (returnedId !== requestId) return;
          window.clearTimeout(timeout);
          window.__ra7imSpeechResult = undefined;
          if (error) reject(new Error(error));
          else resolve(text || '');
        };
        try {
          window.RA7IMNative!.transcribeAudio(dataUrl, file.name, 'auto', requestId);
        } catch (error) {
          window.clearTimeout(timeout);
          window.__ra7imSpeechResult = undefined;
          reject(error);
        }
      });
      if (!transcript.trim()) throw new Error('لم يتم استخراج نص من التسجيل');
      setPrompt(current => (current.trim() ? current.trim() + '\n\n' : '')
        + 'تفريغ الصوت محليًا (' + file.name + '):\n' + transcript);
      setNotice('اكتمل التفريغ محليًا. راجع النص في مربع الرسالة قبل إرساله.');
    } catch (error) {
      setNotice('تعذر التفريغ المحلي: ' + errorText(error));
    } finally {
      setTranscribingId('');
    }
  }

  async function loadProjectChangePreview(change: ProjectChange) {
    if (change.preview !== undefined || change.preview_loading) return;
    setProjectChanges(old => old.map(item => item.draft_id === change.draft_id ? { ...item, preview_loading: true } : item));
    try {
      const response = await fetch(apiBase + '/api/development/' + encodeURIComponent(change.draft_id));
      const result = await response.json();
      if (!response.ok || result?.ok !== true || result?.content_available !== true || typeof result.content !== 'string') {
        throw new Error(result?.error || 'المعاينة غير متاحة');
      }
      setProjectChanges(old => old.map(item => item.draft_id === change.draft_id
        ? { ...item, preview: result.content, preview_loading: false } : item));
    } catch (error) {
      setProjectChanges(old => old.map(item => item.draft_id === change.draft_id
        ? { ...item, preview_loading: false, error: errorText(error) } : item));
    }
  }

  async function prepareTaskRecovery(task: TaskCard) {
    try {
      const response = await fetch(apiBase + '/api/tasks/' + encodeURIComponent(task.task_id) + '/recover', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ prepare: true })
      });
      const result = await response.json();
      if (!response.ok || result?.ok !== true) throw new Error(result?.error || 'تعذر تجهيز الاستعادة');
      await loadTasks();
      setNotice('تم تجهيز استعادة المهمة. راجعها ثم وافق على استكمالها.');
    } catch (error) {
      setNotice('تعذر استعادة المهمة: ' + errorText(error));
    }
  }

  async function continueTaskRecovery(task: TaskCard) {
    try {
      setNotice('يجري إبلاغ الوكيل بمتابعة المهمة المحفوظة...');
      await send(
        'استأنف المهمة المحفوظة ذات task_id=' + task.task_id +
        '. ابدأ باستدعاء get_execution_task لقراءة الخطة وسجل التنفيذ كاملًا. ' +
        'اقرأ تعليمات المهارة اللازمة من ملفات المهمة قبل المتابعة. ' +
        'لا تعِد أي مرحلة حالتها verified ولا أي أمر مكتمل؛ نفّذ فقط المراحل queued بالترتيب وبعد التحقق من الاعتماديات. ' +
        'إذا وجدت مرحلة أو أمرًا حالته unknown أو أي تعارض، فتوقف واشرح المشكلة بدل إعادة التنفيذ.'
      );
    } catch (error) {
      setNotice('تم حفظ الموافقة، لكن تعذر إرسال طلب المتابعة. يمكنك المحاولة مجددًا: ' + errorText(error));
    }
  }

  async function approveExecutionTask(task: TaskCard) {
    if (task.state !== 'awaiting_approval' || task.plan_status !== 'ready_for_review') return;
    setTasks(old => old.map(item => item.task_id === task.task_id ? { ...item, approving: true } : item));
    try {
      const response = await fetch(apiBase + '/api/tasks/' + encodeURIComponent(task.task_id) + '/approve', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ approved: true })
      });
      const result = await response.json();
      if (!response.ok || result?.ok !== true) throw new Error(result?.error || 'تعذرت الموافقة على الخطة');
      await loadTasks();
      setNotice('تم اعتماد الخطة. يجري الآن إبلاغ Gemini ببدء التنفيذ.');
      await send(
        'أوافق صراحةً على تنفيذ الخطة المعتمدة للمهمة ذات task_id=' + task.task_id +
        '. ابدأ باستدعاء get_execution_task لقراءة الخطة وسجل التنفيذ. ' +
        'اقرأ تعليمات المهارة اللازمة باستخدام read_task_skill_file مع task_id نفسه. ' +
        'بعد ذلك نفّذ مرحلة واحدة مؤهلة فقط في كل مرة، وراجع نتيجة كل مرحلة قبل الانتقال إلى التالية. ' +
        'لا تعِد أي مرحلة verified أو أي أمر مكتمل، وتوقف عند أي فشل أو حالة غير مؤكدة.'
      );
    } catch (error) {
      setNotice('تعذرت الموافقة أو متابعة المهمة: ' + errorText(error));
    } finally {
      setTasks(old => old.map(item => item.task_id === task.task_id ? { ...item, approving: false } : item));
    }
  }

  async function approveTaskRecovery(task: TaskCard) {
    try {
      const response = await fetch(apiBase + '/api/tasks/' + encodeURIComponent(task.task_id) + '/approve', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ approved: true })
      });
      const result = await response.json();
      if (!response.ok || result?.ok !== true) throw new Error(result?.error || 'تعذرت الموافقة');
      await loadTasks();
      await continueTaskRecovery(task);
    } catch (error) {
      setNotice('تعذرت الموافقة على الاستعادة: ' + errorText(error));
    }
  }

  async function approveProjectChange(change: ProjectChange) {
    if (change.status !== 'awaiting_explicit_approval') return;
    setProjectChanges(old => old.map(item => item.draft_id === change.draft_id ? { ...item, status: 'applying' } : item));
    try {
      const response = await fetch(apiBase + '/api/development/' + encodeURIComponent(change.draft_id) + '/approve', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ approved: true })
      });
      const result = await response.json();
      if (!response.ok || result?.ok !== true) throw new Error(result?.error || 'تعذر تطبيق التعديل');
      setProjectChanges(old => old.map(item => item.draft_id === change.draft_id ? { ...item, status: 'applied' } : item));
      setNotice('تم تطبيق التعديل بعد موافقتك: ' + change.path);
    } catch (error) {
      setProjectChanges(old => old.map(item => item.draft_id === change.draft_id ? { ...item, status: 'error', error: errorText(error) } : item));
    }
  }

  function parseSseBlock(block: string, handle: (event: any) => void) {
    for (const line of block.split('\n')) {
      if (!line.startsWith('data:')) continue;
      const raw = line.slice(5).trim();
      if (!raw || raw === '[DONE]') continue;
      try { handle(JSON.parse(raw)); } catch {}
    }
  }

  async function send(text = prompt, retryHistory?: Message[], retryAttachments?: Attachment[]) {
    const content = text.trim();
    const pendingAttachments = retryAttachments ?? attachments;
    if ((!content && pendingAttachments.length === 0) || busy) return;
    let id = chatId;
    if (!id) {
      id = makeId();
      setChats(old => [{ id, title: safeTitle(content), messages: [], updated_at: Date.now(), ...(selectedProject ? { project_id: selectedProject } : {}) }, ...old]);
      setChatId(id);
    }
    const userMessage: Message = { role: 'user', text: content, attachments: [...pendingAttachments] };
    let history = [...(retryHistory ?? (chats.find(c => c.id === id)?.messages || [])), userMessage];
    updateMessages(id, history);
    setPrompt('');
    pendingAttachments.forEach(item => {
      if (item.attachment_id) localAudioFiles.current.delete(item.attachment_id);
    });
    setAttachments([]);
    setNotice('');

    setBusy(true);
    setActivitySummaryOpen(false);
    const isSkillRun = pendingAttachments.some(item => item.type === 'skill') || /(?:استخدم\s+المهارة|شغّل\s+المهارة|شغل\s+المهارة|نفّذ\s+المهارة|نفذ\s+المهارة|ابدأ\s+العمل|اعمل)/i.test(content);
    setActivityChatId(isSkillRun ? id : '');
    setActivitySteps(isSkillRun ? [{ id: 'request-' + Date.now(), label: 'استلام المهارة وبدء تحليلها', status: 'completed', started_at: Date.now(), ended_at: Date.now() }] : []);
    setStatus('RA7IM يفكر...');
    setThinkingSummary('');
    setThinkingSummaryOpen(false);
    const abort = new AbortController();
    controller.current = abort;
    let assistantText = '';
    let gotDone = false;
    let streamError = '';
    let revealTimer: number | null = null;
    let visibleCharCount = 0;
    const assistantChars: string[] = [];
    const responseStartedAt = Date.now();
    const minimumThinkingMs = 180;
    const revealStep = () => {
      if (visibleCharCount >= assistantChars.length) return;
      visibleCharCount = Math.min(assistantChars.length, visibleCharCount + 28);
      const visibleText = assistantChars.slice(0, visibleCharCount).join('');
      updateMessages(id, [...history, { role: 'assistant', text: visibleText }]);
    };
    const runReveal = () => {
      revealTimer = null;
      revealStep();
      if (visibleCharCount < assistantChars.length) revealTimer = window.setTimeout(runReveal, 24);
    };
    const flushAssistantText = () => {
      if (revealTimer !== null) {
        window.clearTimeout(revealTimer);
        revealTimer = null;
      }
      if (assistantText) {
        visibleCharCount = assistantChars.length;
        updateMessages(id, [...history, { role: 'assistant', text: assistantText }]);
      }
    };

    const handle = (event: any) => {
      if (!event || typeof event !== 'object') return;
      if (event.type === 'delta') {
        const piece = typeof event.text === 'string' ? event.text : '';
        if (!piece) return;
        assistantText += piece;
        for (const character of piece) assistantChars.push(character);
        if (revealTimer === null && visibleCharCount < assistantChars.length) {
          const elapsed = Date.now() - responseStartedAt;
          revealTimer = window.setTimeout(runReveal, Math.max(24, minimumThinkingMs - elapsed));
        }
      } else if (event.type === 'thinking_delta') {
        const safeSummary = typeof event.text === 'string' ? event.text : '';
        if (safeSummary) setThinkingSummary(safeSummary);
      } else if (event.type === 'status') {
        setStatus(event.status === 'thinking' ? 'RA7IM يفكر...' : 'RA7IM ينفّذ خطوة...');
        if (isSkillRun && event.status === 'thinking') setActivitySteps(old => old.some(step => step.status === 'running') ? old : [...old, { id: 'planning-' + Date.now(), label: 'تحليل المهارة والتخطيط للخطوة التالية', status: 'running' as const, started_at: Date.now() }].slice(-80));
      } else if (event.type === 'tool_start') {
        if (!isSkillRun) return;
        const toolLabels: Record<string, string> = {
          search_web: 'البحث في الويب والمصادر',
          open_web_page: 'قراءة صفحة مصدر',
          read_project_file: 'قراءة ملف من المشروع',
          search_project_files: 'البحث داخل ملفات المشروع',
          list_project_files: 'استعراض ملفات المشروع',
          read_uploaded_document: 'قراءة المستند المرفق',
          assess_skill_for_task: 'تحليل المهارة ومتطلباتها',
          read_skill_source_file: 'قراءة ملفات المهارة ومراجعها',
          read_task_skill_file: 'قراءة تعليمات المهارة وملفاتها',
          get_execution_task: 'استعادة خطة المهمة وسجلها',
          list_task_outputs: 'فحص الملفات الناتجة',
          read_task_output: 'مراجعة ملف من المخرجات',
          ask_user_question: 'طرح سؤال توضيحي عليك',
          execute_skill_stage: 'تنفيذ مرحلة من المهارة',
          verify_skill_task: 'التحقق من جودة المخرجات',
          propose_project_file_change: 'إعداد تعديل ملف المشروع للموافقة'
        };
        const toolName = String(event.name || 'local_tool');
        const label = toolLabels[toolName] || ('استخدام أداة: ' + toolName);

        setStatus(label + '...');
        setActivitySteps(old => [...old.map(step => step.status === 'running' ? { ...step, status: 'completed' as const, ended_at: Date.now() } : step), { id: String(event.name || 'tool') + '-' + Date.now(), label, status: 'running' as const, started_at: Date.now() }].slice(-80));
      } else if (event.type === 'tool_end') {
        if (!isSkillRun) return;
        setStatus('يراجع نتيجة الأداة...');
        setActivitySteps(old => {
          const next = [...old];
          for (let index = next.length - 1; index >= 0; index--) {
            if (next[index].status === 'running') {
              next[index] = { ...next[index], status: (event.ok === false ? 'failed' : 'completed') as ActivityStep['status'], ended_at: Date.now(), ...(event.ok === false ? { detail: 'الأداة أبلغت عن فشل' } : {}) };
              break;
            }
          }
          return next;
        });
      } else if (event.type === 'question' || event.type === 'requirement_question') {
        if (event.question) {
          flushAssistantText();
          const questionText = String(event.question).trim();
          const optionLines = Array.isArray(event.options) && event.options.length
            ? '\n\nالخيارات: ' + event.options.map(String).join('، ')
            : '';
          const questionMessage: Message = {
            role: 'assistant',
            text: questionText + optionLines,
            is_question: true,
            question_text: questionText,
            question_options: Array.isArray(event.options) ? event.options.map(String) : [],
            ...(typeof event.task_id === 'string' && /^[a-f0-9]{32}$/i.test(event.task_id)
              ? { question_task_id: event.task_id } : {}),
            ...(typeof event.skill_id === 'string' && event.skill_id.trim()
              ? { question_skill_id: event.skill_id.trim() } : {})
          };
          // Preserve the exact question in the transcript for the next model turn.
          const transcript = [...history];
          if (assistantText.trim()) transcript.push({ role: 'assistant', text: assistantText.trim() });
          transcript.push(questionMessage);
          history = transcript;
          assistantText = '';
          updateMessages(id, transcript);
          setQuestion({
            text: questionText,
            options: Array.isArray(event.options) ? event.options.map(String) : [],
            ...(questionMessage.question_task_id ? { task_id: questionMessage.question_task_id } : {}),
            ...(questionMessage.question_skill_id ? { skill_id: questionMessage.question_skill_id } : {})
          });
          setAnswer('');
          setActivitySteps(old => [...old, { id: 'question-' + Date.now(), label: 'بانتظار إجابتك عن سؤال توضيحي', status: 'running' as const, started_at: Date.now() }]);
          setStatus('ينتظر إجابتك');
        }
      } else if (event.type === 'project_change_review' && typeof event.draft_id === 'string') {
        setProjectChanges(old => old.some(item => item.draft_id === event.draft_id) ? old : [
          ...old,
          { draft_id: event.draft_id, chat_id: id, path: String(event.path || ''), reason: String(event.reason || ''), status: 'awaiting_explicit_approval' }
        ]);
        setStatus('ينتظر موافقتك على تعديل ملف المشروع');
      } else if (event.type === 'task_card' && event.task_id) {
        setTasks(old => old.some(t => t.task_id === event.task_id)
          ? old.map(t => t.task_id === event.task_id ? { ...t, ...event } : t)
          : [...old, event]);
      } else if (event.type === 'done') {
        gotDone = true;
        setActivitySteps(old => old.map(step => step.status === 'running' ? { ...step, status: 'completed' as const, ended_at: Date.now() } : step));
        setStatus(event.awaiting_user ? 'ينتظر إجابتك' : 'اكتمل الرد');
        if (Array.isArray(event.task_cards)) {
          setTasks(old => {
            const map = new Map(old.map(t => [t.task_id, t]));
            event.task_cards.forEach((t: any) => {
              if (t?.task_id) map.set(t.task_id, { ...map.get(t.task_id), ...t });
            });
            return [...map.values()];
          });
        }
        loadTasks();
      } else if (event.type === 'error') {
        flushAssistantText();
        streamError = String(event.error || 'خطأ غير معروف');
        setActivitySteps(old => old.map(step => step.status === 'running' ? { ...step, status: 'failed' as const, ended_at: Date.now(), detail: streamError } : step));
      }
    };

    try {
      let semanticQueryEmbedding: number[] | undefined;
      if (content) {
        try {
          setStatus('RA7IM يسترجع الذاكرة المحلية...');
          semanticQueryEmbedding = await embedLocalText(content, 'query', apiBase);
        } catch (memoryError) {
          console.warn('[RA7IM] Local semantic query embedding unavailable:', memoryError);
        }
      }
      const r = await fetch(apiBase + '/api/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          conversation_id: id,
          ...(semanticQueryEmbedding ? { semantic_query_embedding: semanticQueryEmbedding } : {}),
          messages: history.map(m => ({
            role: m.role,
            content: m.role === 'assistant' && m.question_task_id
              ? m.text + '\nمرجع المهمة الحالي: task_id=' + m.question_task_id
                + '; skill_id=' + String(m.question_skill_id || '')
              : m.text,
            ...(m.attachment_id ? {
              attachment_id: m.attachment_id,
              attachment_name: m.attachment_name,
              attachment_type: m.attachment_type
            } : {}),
            ...(m.skill_attachment_id ? {
              skill_attachment_id: m.skill_attachment_id,
              skill_id: m.skill_id,
              attachment_name: m.attachment_name,
              attachment_type: 'skill'
            } : {}),
            ...(m.attachments?.length ? { attachments: m.attachments } : {})
          }))
        }),
        signal: abort.signal
      });
      if (!r.ok) {
        let detail = 'HTTP ' + r.status;
        try { const d = await r.json(); detail = d.error || detail; } catch {}
        throw new Error(detail);
      }
      if (!r.body) throw new Error('المتصفح لا يدعم استقبال البث');
      const reader = r.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      while (true) {
        const part = await reader.read();
        if (part.done) break;
        buffer += decoder.decode(part.value, { stream: true }).replace(/\r\n/g, '\n');
        let boundary: number;
        while ((boundary = buffer.indexOf('\n\n')) >= 0) {
          const block = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          parseSseBlock(block, handle);
          if (gotDone) break;
        }
        if (gotDone) {
          try { await reader.cancel(); } catch {}
          break;
        }
      }
      if (!gotDone) {
        buffer += decoder.decode();
        if (buffer.trim()) parseSseBlock(buffer, handle);
      }
      if (streamError) {
        const msg = (assistantText ? assistantText + '\n\n' : '') + 'تعذر إكمال الرد: ' + streamError;
        updateMessages(id, [...history, { role: 'assistant', text: msg }]);
        setStatus('تعذر إكمال الرد');
      } else if (!gotDone) {
        setStatus('انتهى الاتصال دون إشارة اكتمال');
        if (!assistantText) {
          updateMessages(id, [...history, { role: 'assistant', text: 'انقطع الاتصال قبل وصول رد مكتمل. يمكنك المحاولة مجددًا.' }]);
        }
      }
    } catch (e) {
      flushAssistantText();
      setActivitySteps(old => old.map(step => step.status === 'running' ? { ...step, status: 'failed' as const, ended_at: Date.now(), detail: errorText(e) } : step));
      if (errorText(e) !== 'AbortError' && (e as Error).name !== 'AbortError') {
        const msg = (assistantText ? assistantText + '\n\n' : '') + 'تعذر الاتصال: ' + errorText(e);
        updateMessages(id, [...history, { role: 'assistant', text: msg }]);
        setStatus('خطأ في الاتصال');
      } else {
        setStatus('تم إيقاف التوليد');
      }
    } finally {
      const remainingThinkingTime = 0;
      if (remainingThinkingTime > 0) await new Promise(resolve => window.setTimeout(resolve, remainingThinkingTime));
      if (revealTimer !== null) {
        window.clearTimeout(revealTimer);
        revealTimer = null;
      }
      while (visibleCharCount < assistantChars.length) {
        revealStep();
        if (visibleCharCount < assistantChars.length) await new Promise(resolve => window.setTimeout(resolve, 40));
      }
      flushAssistantText();
      setBusy(false);
      controller.current = null;
      loadTasks();
    }
  }

  function editUserMessage(messageIndex: number) {
    if (busy || !chatId) return;
    const source = messages[messageIndex];
    if (!source || source.role !== 'user') return;
    const sourceAttachments = source.attachments || (source.attachment_id ? [{
      attachment_id: source.attachment_id,
      name: source.attachment_name || 'مرفق',
      type: (source.attachment_type || 'file') as Attachment['type']
    }] : []);
    setPrompt(source.text || '');
    setAttachments(sourceAttachments);
    updateMessages(chatId, messages.slice(0, messageIndex));
    setQuestion(null);
    setAnswer('');
    setNotice('عدّل رسالتك ثم أرسلها لمتابعة المحادثة من هذه النقطة.');
    window.setTimeout(() => promptRef.current?.focus(), 0);
  }

  function regenerateResponse(messageIndex: number) {
    if (busy) return;
    const sourceIndex = messages.slice(0, messageIndex).map((message, index) => message.role === 'user' ? index : -1).filter(index => index >= 0).pop();
    if (sourceIndex === undefined) return;
    const source = messages[sourceIndex];
    const sourceAttachments = source.attachments || (source.attachment_id ? [{
      attachment_id: source.attachment_id,
      name: source.attachment_name || 'مرفق',
      type: (source.attachment_type || 'file') as Attachment['type']
    }] : []);
    setQuestion(null);
    setAnswer('');
    setNotice('');
    void send(source.text, messages.slice(0, sourceIndex), sourceAttachments);
  }

  async function copyMessage(text: string, index: number) {
    try {
      if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(text);
      else {
        const el = document.createElement('textarea');
        el.value = text; el.style.position = 'fixed'; el.style.opacity = '0';
        document.body.appendChild(el); el.select(); document.execCommand('copy'); el.remove();
      }
      setCopied(index);
      window.setTimeout(() => setCopied(-1), 1600);
    } catch { setNotice('تعذر نسخ النص على هذا الجهاز.'); }
  }

  async function shareConversation() {
    const transcript = messages.map(m => (m.role === 'user' ? 'أنت' : 'RA7IM') + ':\n' + m.text).join('\n\n');
    if (!transcript.trim()) return;
    try {
      if (navigator.share) await navigator.share({ title: active?.title || 'محادثة RA7IM', text: transcript });
      else await copyMessage(transcript, -2);
    } catch (e) {
      if ((e as Error).name !== 'AbortError') await copyMessage(transcript, -2);
    }
  }

  function answerQuestion() {
    const value = answer.trim();
    if (!value || busy) return;
    setQuestion(null);
    setAnswer('');
    send(value);
  }

  async function indexSavedConversations() {
    if (semanticIndexRunning.current) return;
    semanticIndexRunning.current = true;
    setSemanticIndexStatus({ state: 'indexing', message: 'جارٍ تجهيز قائمة المحادثات للفهرسة...' });
    try {
      const pending: Array<{ conversation_id: string; message_index: number; role: 'user' | 'assistant'; text: string; fingerprint: string }> = [];
      for (const chat of [...chats].sort((a, b) => Number(b.updated_at || 0) - Number(a.updated_at || 0))) {
        for (let index = 0; index < chat.messages.length; index++) {
          const message = chat.messages[index];
          if (!message || (message.role !== 'user' && message.role !== 'assistant')) continue;
          const clean = String(message.text || '').trim().slice(0, 4000);
          if (clean.length < 3) continue;
          const fingerprint = semanticFingerprint(clean);
          const key = chat.id + ':' + index;
          if (semanticIndexedRef.current.get(key) === fingerprint) continue;
          pending.push({ conversation_id: chat.id, message_index: index, role: message.role, text: clean, fingerprint });
        }
      }
      if (!pending.length) {
        setSemanticIndexStatus({ state: 'success', message: 'كل الرسائل النصية المتاحة مفهرسة بالفعل.' });
        return;
      }
      const batchLimit = 5000;
      const selected = pending.slice(0, batchLimit);
      let indexed = 0;
      for (let offset = 0; offset < selected.length; offset += 12) {
        const chunk = selected.slice(offset, offset + 12);
        const records = [];
        for (const item of chunk) {
          const embedding = await embedLocalText(item.text, 'passage', apiBase);
          records.push({
            conversation_id: item.conversation_id,
            message_index: item.message_index,
            role: item.role,
            text: item.text,
            embedding
          });
        }
        const response = await fetch(apiBase + '/api/memory/index', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ records })
        });
        const result = await response.json();
        if (!response.ok || result?.ok !== true) throw new Error(result?.error || 'تعذر حفظ دفعة الذاكرة الدلالية');
        for (const item of chunk) {
          semanticIndexedRef.current.set(item.conversation_id + ':' + item.message_index, item.fingerprint);
        }
        indexed += Number(result.indexed || chunk.length);
        try {
          localStorage.setItem('ra7im_semantic_indexed_v1', JSON.stringify(Object.fromEntries(semanticIndexedRef.current)));
        } catch {}
        setSemanticIndexStatus({
          state: 'indexing',
          message: 'تمت فهرسة ' + indexed.toLocaleString('ar') + ' من ' + selected.length.toLocaleString('ar') + ' رسالة في هذه الجولة...'
        });
        await new Promise(resolve => window.setTimeout(resolve, 0));
      }
      const remaining = pending.length - selected.length;
      setSemanticIndexStatus({
        state: 'success',
        message: 'اكتملت فهرسة ' + indexed.toLocaleString('ar') + ' رسالة.' +
          (remaining > 0 ? ' بقيت ' + remaining.toLocaleString('ar') + ' رسالة؛ اضغط الفهرسة مرة أخرى للمتابعة.' : '')
      });
    } catch (error) {
      setSemanticIndexStatus({ state: 'error', message: 'توقفت الفهرسة: ' + errorText(error) + '. يمكنك إعادة المحاولة؛ الدفعات المكتملة محفوظة.' });
    } finally {
      semanticIndexRunning.current = false;
    }
  }

  return (
    <div className="app-shell" dir="rtl">
      <AnimatePresence>
        {sidebar && window.innerWidth < 760 && <motion.button type="button" className="sidebar-backdrop" aria-label="إغلاق القائمة" onClick={() => setSidebar(false)} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: .14 }} />}
      {sidebar && <motion.aside className="sidebar"
          initial={{ x: 24, opacity: 0 }} animate={{ x: 0, opacity: 1 }}
          exit={{ x: 24, opacity: 0 }} transition={{ duration: .16, ease: 'easeOut' }}>
          <div className="brand">
            <div className="brand-mark"><Ra7imMark /></div>
            <div className="brand-copy"><strong>RA7IM</strong><small>RA7IM</small></div>
            <button className="icon-btn close-side" onClick={() => setSidebar(false)} aria-label="إغلاق القائمة"><X /></button>
          </div>
          <button className="new-chat" onClick={newChat}><Plus size={19} /> محادثة جديدة</button>
          <div className="chat-search">
            <Search size={15} />
            <input value={chatSearch} onChange={e => setChatSearch(e.target.value)} placeholder="ابحث في المحادثات..." aria-label="البحث في المحادثات" />
            {chatSearch && <button onClick={() => setChatSearch('')} aria-label="مسح البحث"><X size={13} /></button>}
          </div>
          <div className="side-section-head"><span>مساحات المشاريع</span><span className="side-line" /></div>
          <div className="project-tools">
            <select value={selectedProject} onChange={e => setSelectedProject(e.target.value)} aria-label="تصفية حسب المشروع">
              <option value="">كل المحادثات</option>
              {projects.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}
            </select>
            <button onClick={createProject} title="إنشاء مشروع جديد"><Plus size={15} /></button>
            {selectedProject && <button onClick={renameProject} title="إعادة تسمية المشروع"><FileText size={14} /></button>}
            {chatId && <button onClick={assignChatToProject} title={selectedProject ? 'إضافة المحادثة إلى المشروع' : 'إزالة المحادثة من المشروع'}><MessageSquare size={14} /></button>}
            {selectedProject && <button onClick={deleteProject} title="حذف المشروع"><Trash2 size={14} /></button>}
          </div>
          {projects.length > 0 ? <div className="project-list">
            {projects.slice(0, 6).map(project => <button key={project.id} className={'project-chip ' + (selectedProject === project.id ? 'active' : '')} onClick={() => setSelectedProject(project.id)}>
              <span className="project-chip-icon"><FileText size={13} /></span>
              <span className="project-chip-name">{project.name}</span>
              <small>{chats.filter(chat => chat.project_id === project.id).length}</small>
            </button>)}
          </div> : <div className="project-empty">أنشئ مساحة لتنظيم محادثاتك وملفات عملك.</div>}
          <div className="side-section-head"><span>{selectedProject ? 'محادثات المشروع' : 'المحادثات'}</span><span className="side-line" /></div>
          <div className="history">
            {chats.length === 0 && <div className="empty-history">ستظهر محادثاتك هنا</div>}
            {chats.length > 0 && !chats.some(c => (!selectedProject || c.project_id === selectedProject) && (!chatSearch.trim() || c.title.toLocaleLowerCase().includes(chatSearch.trim().toLocaleLowerCase()) || c.messages.some(m => m.text.toLocaleLowerCase().includes(chatSearch.trim().toLocaleLowerCase())))) && <div className="empty-history">لا توجد محادثات تطابق التصفية</div>}
            {chats.filter(c => (!selectedProject || c.project_id === selectedProject) && (!chatSearch.trim() || c.title.toLocaleLowerCase().includes(chatSearch.trim().toLocaleLowerCase()) || c.messages.some(m => m.text.toLocaleLowerCase().includes(chatSearch.trim().toLocaleLowerCase())))).map(c => <div key={c.id} className={'history-row ' + (c.id === chatId ? 'selected' : '')}>
              <button className="history-item" onClick={() => openChat(c.id)}>
                <MessageSquare size={16} /><span>{c.title}</span>
              </button>
              <button className="delete-chat" title="حذف المحادثة" onClick={() => deleteChat(c.id)}><Trash2 size={14} /></button>
            </div>)}
          </div>
          <div className="sidebar-bottom">
            <div className="connection"><span className={'connection-dot ' + health} /><span>{status}</span></div>
            <button onClick={async () => {
              setApiDraft(apiBase); setSettingsError(''); setModelApiKey(''); setModelTest({ state: 'idle', message: '' });
              setSettingsOpen(true);
              try {
                const response = await fetch(apiBase + '/api/model/config');
                const data = await response.json();
                if (!response.ok || !data.ok) throw new Error(data.error || 'تعذر تحميل إعدادات النموذج');
                setModelProvider(data.provider || 'openai_compatible');
                setModelEndpoint(data.endpoint || '');
                setModelName(data.model || '');
                setModelKeyConfigured(data.api_key_configured === true);
              } catch (error) { setSettingsError(error instanceof Error ? error.message : 'تعذر تحميل إعدادات النموذج'); }
            }}><Settings size={15} /> إعدادات الاتصال</button>
            <button onClick={() => { checkHealth(); loadTasks(); }}><RefreshCw size={15} /> تحديث الاتصال والمهام</button>
          </div>
        </motion.aside>}
      </AnimatePresence>

      {settingsOpen && <div className="modal-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) setSettingsOpen(false); }}>
        <section className="settings-modal" role="dialog" aria-modal="true" aria-labelledby="settings-title">
          <div className="settings-head"><div><span className="settings-kicker">RA7IM WORKSPACE</span><h2 id="settings-title">إعدادات الاتصال والنموذج</h2></div><button className="icon-btn" onClick={() => setSettingsOpen(false)} aria-label="إغلاق"><X size={18} /></button></div>
          <p>عنوان خادم RA7IM المحلي، ثم إعداد النموذج الذي يستخدمه العقل.</p>
          <label htmlFor="api-base">عنوان خادم RA7IM</label>
          <input id="api-base" dir="ltr" value={apiDraft} onChange={e => { setApiDraft(e.target.value); setSettingsError(''); }} placeholder="http://127.0.0.1:8765" />
          <div className="settings-help">هذا عنوان خادم Termux، وليس عنوان مزود النموذج.</div>
          <label htmlFor="model-provider">مزود النموذج</label>
          <select id="model-provider" value={modelProvider} onChange={e => setModelProvider(e.target.value)}>
            <option value="openai_compatible">متوافق مع OpenAI API</option>
            <option value="ollama">Ollama محلي</option>
            <option value="lmstudio">LM Studio محلي</option>
            <option value="vllm">vLLM</option>
            <option value="other">مزود آخر متوافق</option>
          </select>
          <label htmlFor="model-endpoint">عنوان النموذج (Base URL أو Chat Completions)</label>
          <input id="model-endpoint" dir="ltr" value={modelEndpoint} onChange={e => setModelEndpoint(e.target.value)} placeholder="http://127.0.0.1:11434" />
          <label htmlFor="model-name">اسم النموذج</label>
          <input id="model-name" dir="ltr" value={modelName} onChange={e => setModelName(e.target.value)} placeholder="اسم النموذج كما يعرفه المزود" />
          <label htmlFor="model-api-key">مفتاح API {modelKeyConfigured ? '· يوجد مفتاح محفوظ' : '· اختياري للنماذج المحلية'}</label>
          <input id="model-api-key" dir="ltr" type="password" autoComplete="new-password" value={modelApiKey} onChange={e => setModelApiKey(e.target.value)} placeholder={modelKeyConfigured ? 'اتركه فارغًا للإبقاء على المفتاح المحفوظ' : 'أدخل المفتاح إن كان المزود يتطلبه'} />
          {modelKeyConfigured && <div className="settings-help">المفتاح محفوظ على الجهاز ولا يُعاد إرساله إلى الواجهة. اترك الحقل فارغًا للاحتفاظ به.</div>}
          {settingsError && <div className="settings-error" role="alert">{settingsError}</div>}
          <div className="settings-help">يُحفظ المفتاح في ملف محلي بصلاحيات مقيدة، ولا يُخزن في ذاكرة المتصفح. حفظ الإعداد لا يشغّل النموذج؛ استخدم الاختبار للتحقق من الاتصال.</div>
          <div className="settings-help">الذاكرة الدلالية المحلية: يستخدم RA7IM نموذج multilingual-e5-small الموجود في مجلد Termux. اختبار النموذج التالي يشغّله على الجهاز ولا يرسل نص الاختبار إلى مزود خارجي.</div>
          <div className="settings-actions">
            <button className="settings-secondary" disabled={localEmbeddingTest.state === 'testing' || modelSaving} onClick={async () => {
              setLocalEmbeddingTest({ state: 'testing', message: 'جارٍ تحميل نموذج E5 المحلي وتشغيله...' });
              try {
                const result = await testLocalEmbeddingModel(apiDraft.trim().replace(/\/$/, ''));
                setLocalEmbeddingTest({
                  state: 'success',
                  message: 'نجح الاستدلال المحلي: ' + result.dimensions + ' بُعد · ' + result.elapsedMs + 'ms · [' + result.preview + ']'
                });
              } catch (error) {
                setLocalEmbeddingTest({
                  state: 'error',
                  message: error instanceof Error ? error.message : 'فشل تشغيل نموذج E5 المحلي'
                });
              }
            }}>{localEmbeddingTest.state === 'testing' ? 'جارٍ تشغيل E5...' : 'اختبار نموذج الذاكرة المحلي'}</button>
            <button className="settings-secondary" disabled={modelTest.state === 'testing' || modelSaving} onClick={async () => {
              setModelTest({ state: 'testing', message: 'جارٍ اختبار النموذج...' });
              try {
                const response = await fetch(apiDraft.trim().replace(/\/$/, '') + '/api/model/test', { method: 'POST' });
                const result = await response.json();
                if (!response.ok || !result.ok) throw new Error(result.error || 'تعذر الاتصال بالنموذج');
                const latency = typeof result.latency_seconds === 'number' ? ' · ' + result.latency_seconds + 's' : '';
                setModelTest({ state: 'success', message: 'النموذج يستجيب: ' + result.model + latency });
              } catch (error) {
                setModelTest({ state: 'error', message: error instanceof Error ? error.message : 'فشل اختبار النموذج' });
              }
            }}>{modelTest.state === 'testing' ? 'جارٍ الاختبار...' : 'اختبار اتصال النموذج'}</button>
            <button className="settings-save" disabled={modelSaving} onClick={async () => {
              setModelSaving(true); setSettingsError('');
              try {
                const parsed = new URL(apiDraft.trim());
                if (!['http:', 'https:'].includes(parsed.protocol) || !parsed.host || parsed.username || parsed.password) throw new Error('عنوان خادم RA7IM غير صالح');
                const nextApi = parsed.origin.replace(/\/$/, '');
                const response = await fetch(nextApi + '/api/model/config', {
                  method: 'POST', headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ provider: modelProvider, endpoint: modelEndpoint, model: modelName, api_key: modelApiKey })
                });
                const result = await response.json();
                if (!response.ok || !result.ok) throw new Error(result.error || 'تعذر حفظ إعدادات النموذج');
                setApiBase(nextApi);
                try { localStorage.setItem('ra7im_api_base', nextApi); } catch {}
                setModelApiKey('');
                setModelKeyConfigured(result.api_key_configured === true);
                setModelEndpoint(result.endpoint || modelEndpoint);
                setModelTest({ state: 'idle', message: '' });
                setNotice('حُفظت إعدادات النموذج محليًا على خادم RA7IM.');
                setSettingsOpen(false);
                checkHealth();
              } catch (error) { setSettingsError(error instanceof Error ? error.message : 'تعذر حفظ الإعدادات'); }
              finally { setModelSaving(false); }
            }}>{modelSaving ? 'جارٍ الحفظ...' : <><Save size={15} /> حفظ إعدادات النموذج</>}</button>
          </div>
          {modelTest.message && <div className={modelTest.state === 'error' ? 'settings-error' : 'settings-help'} role="status">{modelTest.message}</div>}
          {localEmbeddingTest.message && <div className={localEmbeddingTest.state === 'error' ? 'settings-error' : 'settings-help'} role="status">{localEmbeddingTest.message}</div>}
          <div className="settings-help">فهرسة المحادثات: ينشئ RA7IM متجهات محلية للرسائل المحفوظة ثم يستخدمها لاسترجاع السياق ذي الصلة عند إرسال سؤال جديد. لا تُرسل الرسائل إلى مزود خارجي لإنشاء هذه المتجهات.</div>
          <div className="settings-actions">
            <button className="settings-secondary" disabled={semanticIndexStatus.state === 'indexing' || modelSaving} onClick={indexSavedConversations}>
              {semanticIndexStatus.state === 'indexing' ? 'جارٍ فهرسة المحادثات...' : 'فهرسة المحادثات المحفوظة'}
            </button>
          </div>
          {semanticIndexStatus.message && <div className={semanticIndexStatus.state === 'error' ? 'settings-error' : 'settings-help'} role="status">{semanticIndexStatus.message}</div>}
          <div className="settings-actions"><button className="settings-secondary" onClick={() => setApiDraft(DEFAULT_API)}>استعادة عنوان الخادم الافتراضي</button></div>
          <a className="settings-doc" href="https://github.com/m48259934-cpu/RA7IM-Android" target="_blank" rel="noreferrer"><ExternalLink size={13} /> مستودع المشروع</a>
        </section>
      </div>}
      {documentPreview && <div className="modal-backdrop document-preview-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) setDocumentPreview(null); }}>
        <section className="document-preview-modal" role="dialog" aria-modal="true" aria-labelledby="document-preview-title">
          <div className="document-preview-head">
            <div><span className="settings-kicker">RA7IM FILE INTELLIGENCE</span><h2 id="document-preview-title">{documentPreview.name}</h2></div>
            <button className="icon-btn" onClick={() => setDocumentPreview(null)} aria-label="إغلاق المعاينة"><X size={18} /></button>
          </div>
          <div className="document-reader-toolbar">
            <label className="document-search"><Search size={15} /><input value={documentSearch} onChange={e => setDocumentSearch(e.target.value)} placeholder="ابحث داخل النص المقروء..." aria-label="ابحث داخل المستند" /></label>
            <button className="document-copy" onClick={() => copyMessage(documentPreview.content, -3)} disabled={!documentPreview.content}><Copy size={14} /> نسخ النص</button>
          </div>
          <div className="document-preview-meta">
            <span>{documentPreview.content.length.toLocaleString('ar')} / {documentPreview.total_chars.toLocaleString('ar')} حرف مقروء</span>
            <span>{documentPreview.eof ? 'اكتملت القراءة' : 'قراءة متتابعة'}</span>
            {documentSearch.trim() && <span>{(documentPreview.content.toLocaleLowerCase().split(documentSearch.toLocaleLowerCase()).length - 1).toLocaleString('ar')} نتيجة بحث</span>}
          </div>
          <div className="document-read-progress"><span style={{ width: (documentPreview.total_chars ? Math.min(100, documentPreview.content.length / documentPreview.total_chars * 100) : 0) + '%' }} /></div>
          {documentPreview.error && <div className="document-preview-error" role="alert">{documentPreview.error}</div>}
          <pre className="document-preview-content">{documentSearch.trim() && documentPreview.content
            ? documentPreview.content.split(new RegExp('(' + escapeRegExp(documentSearch) + ')', 'ig')).map((part, index) =>
                part.toLocaleLowerCase() === documentSearch.toLocaleLowerCase()
                  ? <mark key={index}>{part}</mark> : part)
            : documentPreview.content || (documentPreview.loading ? 'جارٍ استخراج النص...' : 'لا يوجد نص للعرض.')}</pre>
          <div className="document-preview-actions">
            {!documentPreview.eof && <button className="settings-secondary" disabled={documentPreview.loading} onClick={loadMoreDocumentText}>
              {documentPreview.loading ? <LoaderCircle className="spin" size={15} /> : <ChevronDown size={15} />}
              تحميل الجزء التالي
            </button>}
            {!documentPreview.eof && <button className="settings-save" disabled={documentPreview.loading} onClick={loadEntireDocument}>
              {documentPreview.loading ? <LoaderCircle className="spin" size={15} /> : <FileText size={15} />}
              قراءة المستند كاملًا
            </button>}
            <button className="settings-secondary" onClick={() => { setDocumentPreview(null); setDocumentSearch(''); }}>إغلاق</button>
          </div>
        </section>
      </div>}
      <main className="main-panel">
        <header className="topbar">
          <button className="icon-btn" onClick={() => setSidebar(v => !v)} aria-label="القائمة" aria-expanded={sidebar}><Menu /></button>
          <div className="top-brand"><span className="top-brand-mark"><Ra7imMark /></span><strong>RA7IM</strong></div>
          {messages.length > 0 && <button className="icon-btn share-chat" onClick={shareConversation} aria-label="مشاركة المحادثة" title="مشاركة المحادثة"><Share2 size={17} /></button>}
          <button className="icon-btn top-settings" onClick={() => { setApiDraft(apiBase); setSettingsOpen(true); }} aria-label="إعدادات الاتصال" title="إعدادات الاتصال"><Settings size={18} /></button>
          {!busy && <div className="top-status"><span className={'connection-dot ' + health} />{status}</div>}
        </header>

        <section className="conversation">
          <div className="message-list">
            {messages.map((m, i) => (
              <div key={i} className="message-group">
                <article className={'message ' + m.role}>
                  <div className="message-content">
                    {m.role === 'assistant'
                      ? <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.text}</ReactMarkdown>
                      : <div className="user-bubble">{m.text || 'مرفق'}</div>}
                    {(m.attachments?.length || m.attachment_name) && <div className="message-file-list">
                      {(m.attachments || [{ name: m.attachment_name || '', type: (m.attachment_type || 'file') as Attachment['type'], attachment_id: m.attachment_id } as Attachment]).map((file, fileIndex) => <button type="button" className="message-file message-file-open" key={fileIndex} onClick={() => file.type === 'file' && file.attachment_id && openDocumentPreview(file)} title={file.type === 'file' ? 'معاينة المستند' : file.name}>
                        {file.type === 'skill' ? <FileArchive size={16} /> : file.type === 'audio' ? <AudioLines size={16} /> : file.type === 'image' ? <ImageIcon size={16} /> : <FileText size={16} />}
                        <span>{file.name}</span><small>{file.type === 'skill' ? 'مهارة' : file.type === 'audio' ? 'صوت' : file.type === 'image' ? 'صورة' : 'مستند'}</small>
                      </button>)}
                    </div>}
                    {m.role === 'assistant' && m.text && <div className="message-actions">
                      <button onClick={() => copyMessage(m.text, i)}>{copied === i ? <Check size={14} /> : <Copy size={14} />}{copied === i ? 'نُسخ' : 'نسخ'}</button>
                      <button onClick={() => regenerateResponse(i)} disabled={busy} aria-label="إعادة توليد الرد" title="إعادة توليد الرد"><RefreshCw size={14} /> إعادة المحاولة</button>
                    </div>}
                    {m.role === 'user' && <div className="message-actions user-message-actions">
                      <button onClick={() => editUserMessage(i)} disabled={busy} aria-label="تعديل الرسالة" title="تعديل الرسالة"><Pencil size={14} /> تعديل</button>
                    </div>}
                  </div>
                </article>
                {i === latestAssistantMessageIndex && latestAssistantMessageIndex > latestUserMessageIndex && latestRequestRunsSkill && activityChatId === chatId && activitySteps.length > 0 && <section className="claude-activity" aria-label="سجل تنفيذ المهارة">
                  <button type="button" className="claude-activity-trigger" onClick={() => setActivitySummaryOpen(true)} aria-expanded={activitySummaryOpen}>
                    <span className="claude-activity-indicator">{busy ? <><i /><i /><i /></> : <span>✓</span>}</span>
                    <span className="claude-activity-copy"><b>{busy ? (activitySteps.slice().reverse().find(step => step.status === 'running')?.label || 'RA7IM يعمل على المهارة') : 'عرض خطوات تنفيذ المهارة'}</b><small>{activitySteps.filter(step => step.status === 'completed').length} مكتملة · {activitySteps.some(step => step.status === 'running') ? 'قيد التنفيذ' : busy ? 'جارٍ العمل' : 'اكتمل التنفيذ'}</small></span>
                    <span className="claude-activity-chevron">›</span>
                  </button>
                </section>}
                {i === latestUserMessageIndex && (
                  (tasks.length > 0 || projectChanges.some(change => change.chat_id === chatId)) && <section className="agent-activity" aria-label="مراجعة المهمة">
                    {tasks.slice(0, 1).map(task => {
                      const stages = Array.isArray(task.stages) ? task.stages : [];
                      const progress = Array.isArray(task.stage_progress) ? task.stage_progress : [];
                      const completed = progress.filter((x: any) => ['verified','completed'].includes(String(x?.status))).length;
                      const failed = String(task.state) === 'failed';
                      const running = ['running','verifying','approved','analyzing','checking','planning'].includes(String(task.state));
                      const recoveryPrepared = (task.events || []).some((event: any) => event?.event === 'task_recovery_prepared');
                      const canApprove = task.state === 'awaiting_approval' && task.plan_status === 'ready_for_review' && !recoveryPrepared;
                      return <div className="agent-task-progress" key={task.task_id}>
                        <div className="agent-task-line"><b>{task.skill_name || 'مهمة RA7IM'}</b><small>{stages.length ? completed + ' من ' + stages.length + ' مراحل' : (task.summary || task.state || 'قيد التحضير')}</small></div>
                        {task.summary && <p className="agent-task-summary">{task.summary}</p>}
                        {canApprove && stages.length > 0 && <ol className="agent-task-plan-stages">
                          {stages.map((stage: any, index: number) => <li key={String(stage?.stage_id || index)}>{String(stage?.title || stage?.name || stage?.description || ('المرحلة ' + (index + 1)))}</li>)}
                        </ol>}
                        {canApprove && Array.isArray(task.reasons) && task.reasons.length > 0 && <ul className="agent-task-plan-reasons">{task.reasons.map((reason, index) => <li key={index}>{reason}</li>)}</ul>}
                        {canApprove && <button type="button" className="task-approval-button" onClick={() => approveExecutionTask(task)} disabled={busy || !!task.approving}>
                          {task.approving ? 'جارٍ اعتماد الخطة...' : 'موافقة على الخطة وبدء التنفيذ'}
                        </button>}
                        {stages.length > 0 && <div className="activity-progress" role="progressbar" aria-valuemin={0} aria-valuemax={stages.length} aria-valuenow={completed}><span style={{width: (Math.min(100, completed / stages.length * 100)) + '%'}} /></div>}
                        {failed && <small className="agent-task-error">توقفت المهمة وتحتاج إلى مراجعة.</small>}
                        {failed && (task.events || []).some((event: any) => event?.event === 'interrupted_after_restart') && (
                          <button type="button" className="task-recovery-button" onClick={() => prepareTaskRecovery(task)} disabled={busy}>
                            تجهيز استعادة المهمة
                          </button>
                        )}
                        {task.state === 'awaiting_approval' && (task.events || []).some((event: any) => event?.event === 'task_recovery_prepared') && (
                          <button type="button" className="task-recovery-button" onClick={() => approveTaskRecovery(task)} disabled={busy}>
                            أوافق على استكمال المهمة
                          </button>
                        )}
                        {task.state === 'approved' && (task.events || []).some((event: any) => event?.event === 'task_recovery_prepared') && (
                          <button type="button" className="task-recovery-button" onClick={() => continueTaskRecovery(task)} disabled={busy}>
                            متابعة المهمة بعد الموافقة
                          </button>
                        )}
                        {!failed && !running && task.state === 'completed' && <small className="agent-task-done">اكتملت المهمة.</small>}
                        {task.state === 'completed' && <div className="task-output-list" aria-label="ملفات المهمة الناتجة">
                          {(taskOutputs[task.task_id] || []).map(output => {
                            const isVideo = /\\.(mp4|webm|mov|m4v)$/i.test(output.name) || output.content_type.startsWith('video/');
                            const url = output.download_url;
                            return <div className="task-output-item" key={output.path}>
                              <div className="task-output-meta"><b>{output.name}</b><small>{(output.size / (1024 * 1024)).toFixed(2)} MB</small></div>
                              {isVideo
                                ? <video className="task-output-video" controls playsInline preload="metadata" src={url}>تعذر تشغيل الفيديو في هذا المتصفح.</video>
                                : <a className="task-output-download" href={url} download={output.name}>تنزيل الملف</a>}
                              {isVideo && <a className="task-output-download" href={url} download={output.name}>تنزيل الفيديو</a>}
                            </div>;
                          })}
                          {taskOutputErrors[task.task_id] && <small className="agent-task-error">{taskOutputErrors[task.task_id]}</small>}
                          {!taskOutputErrors[task.task_id] && taskOutputs[task.task_id]?.length === 0 && <small>اكتمل التحقق، لكن لا توجد ملفات معتمدة للعرض.</small>}
                        </div>}
                      </div>;
                    })}
                    {projectChanges.filter(change => change.chat_id === chatId).map(change => <div className="project-change-review" key={change.draft_id}>
                      <div><b>تعديل مقترح لملف مشروع</b><small>{change.path}</small><p>{change.reason}</p></div>
                      {change.status === 'awaiting_explicit_approval' ? <>
                        {change.preview === undefined
                          ? <button type="button" onClick={() => loadProjectChangePreview(change)} disabled={change.preview_loading}>
                              {change.preview_loading ? 'جارٍ تحميل المعاينة…' : 'معاينة التعديل'}
                            </button>
                          : <>
                              <details className="project-change-preview" open>
                                <summary>محتوى الملف المقترح</summary>
                                <pre>{change.preview}</pre>
                              </details>
                              <button type="button" onClick={() => approveProjectChange(change)} disabled={busy}>موافقة وتطبيق التعديل</button>
                            </>}
                        {change.error && <small className="project-change-error">{change.error}</small>}
                      </> : change.status === 'applying'
                        ? <small>جارٍ تطبيق التعديل…</small>
                        : change.status === 'applied'
                          ? <small className="project-change-success">طُبّق التعديل</small>
                          : <small className="project-change-error">{change.error || 'تعذر التطبيق'}</small>}
                    </div>)}
                  </section>
                )}
              </div>
            ))}

            {busy && thinkingSummary && (
              <details className="thinking-summary" open={thinkingSummaryOpen} onToggle={event => setThinkingSummaryOpen((event.currentTarget as HTMLDetailsElement).open)}>
                <summary>ملخص حالة التفكير</summary>
                <p>{thinkingSummary}</p>
              </details>
            )}
            {busy && messages.length > 0 && messages[messages.length - 1].role === 'user' && (
              <div className="assistant-pending" role="status" aria-label="RA7IM يكتب">
                <span /><span /><span />
              </div>
            )}
            <div ref={bottomRef} />
          </div>
          {question && <div className="question-card">
            <div className="question-label">يحتاج RA7IM إلى إجابتك</div>
            <strong>{question.text}</strong>
            {question.options.map(o => <button key={o} onClick={() => setAnswer(o)} className={answer === o ? 'chosen' : ''}>{o}</button>)}
            <input value={answer} onChange={e => setAnswer(e.target.value)} placeholder="اكتب إجابتك..." />
            <button className="question-send" onClick={answerQuestion} disabled={!answer.trim()}>إرسال الإجابة</button>
          </div>}
        </section>

        <footer className="composer-wrap">
          {attachments.length > 0 && <div className="attached-list">
            {attachments.map((file, index) => <div className="attached" key={file.attachment_id || file.skill_attachment_id || index}>
              {file.type === 'skill' ? <FileArchive size={17} /> : file.type === 'audio' ? <AudioLines size={17} /> : file.type === 'image' ? <ImageIcon size={17} /> : <FileText size={17} />}
              <span><b>{file.name}</b><small>{file.type === 'skill' ? 'مهارة مرفقة — تُقرأ لهذه المحادثة فقط' : file.type === 'audio' ? (/\.(mp3|wav|flac)$/i.test(file.name) ? 'صوت مرفق — التفريغ المحلي متاح' : 'صوت مرفق — التفريغ المحلي لا يدعم هذه الصيغة') : file.type === 'image' ? 'صورة مرفقة' : 'مستند مرفق'}</small></span>
              {file.type === 'audio' && /\.(mp3|wav|flac)$/i.test(file.name) && <button
                className="transcribe-audio-btn"
                title="تفريغ الصوت محليًا على الجهاز"
                disabled={transcribingId === file.attachment_id}
                onClick={() => transcribeAudioAttachment(file)}
              >{transcribingId === file.attachment_id ? <LoaderCircle className="spin" size={14} /> : <FileText size={14} />}<span>تفريغ محلي</span></button>}
              <button onClick={() => {
                if (file.attachment_id) localAudioFiles.current.delete(file.attachment_id);
                setAttachments(old => old.filter((_, i) => i !== index));
              }} aria-label="إزالة المرفق"><X size={16} /></button>
            </div>)}
          </div>}
          {notice && <div className="notice"><span>{notice}</span><button onClick={() => setNotice('')}><X size={14} /></button></div>}
          <div className="composer">
            <div className="attach-wrap" ref={attachWrapRef}>
              <button className="icon-btn attach-btn" onClick={() => setAttachMenu(v => !v)} title="إضافة مرفق" aria-label="إضافة مرفق" aria-haspopup="menu" aria-expanded={attachMenu}><Plus /></button>
              <AnimatePresence>
                {attachMenu && <motion.div className="attach-menu" role="menu" aria-label="أنواع المرفقات" initial={{ opacity: 0, y: 8, scale: .97 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 8 }}>
                  <button onClick={() => skillRef.current?.click()}><FileArchive size={18} /><span><b>مهارة ZIP</b><small>إرفاق تعليمات مهارة</small></span></button>
                  <button onClick={() => audioRef.current?.click()}><AudioLines size={18} /><span><b>ملف صوتي</b><small>MP3 أو WAV أو M4A</small></span></button>
                  <button onClick={() => imageRef.current?.click()}><ImageIcon size={17} /><span><b>صورة</b><small>JPG أو PNG أو WebP - حتى 8MB</small></span></button>
                  <button onClick={() => documentRef.current?.click()}><FileText size={17} /><span><b>ملف نصي أو مستند</b><small>TXT وMD وPDF وDOCX وXLSX وPPTX وCSV وملفات الشيفرة — حتى 10MB</small></span></button>
                </motion.div>}
              </AnimatePresence>
            </div>
            <input ref={skillRef} type="file" hidden accept=".zip,application/zip" onChange={e => {
              const f = e.target.files?.[0]; if (f) uploadFile(f, 'skill'); e.currentTarget.value = '';
            }} />
            <input ref={audioRef} type="file" hidden multiple accept="audio/*,.mp3,.wav,.m4a" onChange={e => {
              Array.from(e.currentTarget.files || []).forEach(file => uploadFile(file, 'audio')); e.currentTarget.value = '';
            }} />
            <input ref={imageRef} type="file" hidden multiple accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp" onChange={e => {
              Array.from(e.currentTarget.files || []).forEach(file => uploadFile(file, 'image')); e.currentTarget.value = '';
            }} />
            <input ref={documentRef} type="file" hidden multiple accept=".txt,.md,.csv,.json,.xml,.html,.htm,.py,.js,.ts,.tsx,.jsx,.css,.yaml,.yml,.log,.sql,.toml,.ini,.pdf,.docx,.xlsx,.pptx,.odt,.ods,.odp,text/*,application/json" onChange={e => {
              Array.from(e.currentTarget.files || []).forEach(file => uploadFile(file, 'file')); e.currentTarget.value = '';
            }} />
            <textarea ref={promptRef} value={prompt} onChange={e => setPrompt(e.target.value)}
              onFocus={() => document.documentElement.classList.add('ra7im-keyboard-active')}
              onBlur={() => document.documentElement.classList.remove('ra7im-keyboard-active')}
              onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); busy ? null : send(); } }}
              placeholder="اكتب رسالتك إلى RA7IM..." rows={1} aria-label="رسالتك إلى RA7IM" />
            <button className="icon-btn mic-btn" title="إرفاق تسجيل صوتي" aria-label="إرفاق تسجيل صوتي" onClick={() => audioRef.current?.click()}><AudioLines /></button>
            <button className="send-btn" disabled={!busy && !prompt.trim() && attachments.length === 0} onClick={() => busy ? controller.current?.abort() : send()} aria-label={busy ? 'إيقاف التوليد' : 'إرسال الرسالة'} title={busy ? 'إيقاف التوليد' : 'إرسال الرسالة'}>
              {busy ? <Square size={16} /> : <Send size={18} />}
            </button>
          </div>
          <div className="composer-hint">Enter للإرسال · Shift + Enter لسطر جديد</div>
        </footer>
        <nav className="mobile-tab-bar" aria-label="التنقل الرئيسي">
          <button className={mobileTab === 'chat' ? 'active' : ''} onClick={() => { setMobileTab('chat'); setSidebar(false); promptRef.current?.focus(); }} aria-label="المحادثة">
            <MessageSquare size={20} /><span>محادثة</span>
          </button>
          <button className={mobileTab === 'projects' ? 'active' : ''} onClick={() => { setMobileTab('projects'); setSidebar(true); }} aria-label="المشاريع">
            <FileText size={20} /><span>المشاريع</span>
          </button>
          <button className={mobileTab === 'settings' ? 'active' : ''} onClick={() => { setMobileTab('settings'); setApiDraft(apiBase); setSettingsOpen(true); }} aria-label="الإعدادات">
            <Settings size={20} /><span>الإعدادات</span>
          </button>
        </nav>
        {activitySummaryOpen && <div className="activity-sheet-backdrop" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget) setActivitySummaryOpen(false); }}>
          <section className="activity-sheet" role="dialog" aria-modal="true" aria-label="ملخص خطوات التنفيذ">
            <div className="activity-sheet-handle" />
            <header className="activity-sheet-header"><button type="button" onClick={() => setActivitySummaryOpen(false)} aria-label="إغلاق الملخص">×</button><b>ملخص العمل</b><span /></header>
            <div className="activity-sheet-scroll">
              {activitySteps.map(step => <div className={'activity-sheet-step ' + step.status} key={step.id}>
                <span className="activity-sheet-node">{step.status === 'completed' ? '✓' : step.status === 'failed' ? '!' : <i />}</span>
                <div><b>{step.label}</b>{step.detail && <small>{step.detail}</small>}</div>
              </div>)}
              {tasks.filter(task => task.stages?.length).slice(0, 1).map(task => {
                const progress = Array.isArray(task.stage_progress) ? task.stage_progress : [];
                return <div className="activity-sheet-stage-group" key={'stages-' + task.task_id}>
                  <div className="activity-sheet-section-title">مراحل خطة المهارة</div>
                  {task.stages!.map((stage: any, index: number) => {
                    const status = String(progress[index]?.status || 'queued');
                    const completed = ['verified', 'completed'].includes(status);
                    const failed = status === 'failed';
                    return <div className={'activity-sheet-step ' + (completed ? 'completed' : failed ? 'failed' : status === 'running' ? 'running' : 'queued')} key={String(stage?.stage_id || index)}>
                      <span className="activity-sheet-node">{completed ? '✓' : failed ? '!' : status === 'running' ? <i /> : index + 1}</span>
                      <div><b>{String(stage?.title || stage?.name || stage?.description || ('المرحلة ' + (index + 1)))}</b><small>{completed ? 'اكتملت وتم التحقق منها' : failed ? 'تحتاج إلى مراجعة' : status === 'running' ? 'قيد التنفيذ' : 'بانتظار التنفيذ'}</small></div>
                    </div>;
                  })}
                </div>;
              })}
              {busy && <div className="activity-sheet-thinking"><i /><i /><i /> RA7IM يواصل العمل...</div>}
            </div>
          </section>
        </div>}
      </main>
    </div>
  );
}
