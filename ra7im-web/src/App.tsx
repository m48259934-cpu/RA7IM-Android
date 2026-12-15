import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  Plus, Send, Square, Menu, MessageSquare, Mic, Sparkles, X,
  LoaderCircle, AudioLines, FileArchive, Image as ImageIcon, FileText,
  Copy, Check, Trash2, ChevronDown, ChevronUp, RefreshCw, CircleStop
} from 'lucide-react';
import './styles.css';

const API = 'http://127.0.0.1:8765';

type Message = {
  role: 'user' | 'assistant';
  text: string;
  attachment_id?: string;
  attachment_name?: string;
  attachment_type?: string;
  skill_attachment_id?: string;
  skill_id?: string;
};
type Chat = { id: string; title: string; messages: Message[] };
type Attachment = {
  name: string;
  type: 'skill' | 'audio' | 'image';
  attachment_id?: string;
  skill_attachment_id?: string;
  skill_id?: string;
};
type TaskCard = {
  task_id: string;
  skill_id?: string;
  skill_name?: string;
  state?: string;
  plan_status?: string;
  summary?: string;
  reasons?: string[];
  stages?: any[];
};
type Question = { text: string; options: string[] };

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

export default function App() {
  const [chats, setChats] = useState<Chat[]>(() => {
    try {
      const value = JSON.parse(localStorage.getItem('ra7im_chats') || '[]');
      return Array.isArray(value) ? value : [];
    } catch { return []; }
  });
  const [chatId, setChatId] = useState('');
  const [prompt, setPrompt] = useState('');
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('جارٍ الاتصال...');
  const [sidebar, setSidebar] = useState(true);
  const [attachment, setAttachment] = useState<Attachment | null>(null);
  const [notice, setNotice] = useState('');
  const [question, setQuestion] = useState<Question | null>(null);
  const [answer, setAnswer] = useState('');
  const [tasks, setTasks] = useState<TaskCard[]>([]);
  const [expandedTasks, setExpandedTasks] = useState<string[]>([]);
  const [attachMenu, setAttachMenu] = useState(false);
  const [copied, setCopied] = useState(-1);
  const [health, setHealth] = useState<'online' | 'offline' | 'checking'>('checking');

  const controller = useRef<AbortController | null>(null);
  const audioRef = useRef<HTMLInputElement>(null);
  const imageRef = useRef<HTMLInputElement>(null);
  const skillRef = useRef<HTMLInputElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const promptRef = useRef<HTMLTextAreaElement>(null);

  const active = chats.find(c => c.id === chatId);
  const messages = active?.messages || [];

  useEffect(() => {
    try { localStorage.setItem('ra7im_chats', JSON.stringify(chats)); } catch {}
  }, [chats]);

  const checkHealth = useCallback(async () => {
    try {
      const r = await fetch(API + '/api/health');
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const d = await r.json();
      setHealth(d.assistant === 'ready' ? 'online' : 'offline');
      setStatus(d.assistant === 'ready' ? 'متصل' : 'الخادم يعمل، إعداد النموذج يحتاج مراجعة');
    } catch {
      setHealth('offline');
      setStatus('الخادم غير متصل');
    }
  }, []);

  const loadTasks = useCallback(async () => {
    try {
      const r = await fetch(API + '/api/tasks');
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
          stages: plan.stages || t.stages || []
        };
      }).filter((t: TaskCard) => !!t.task_id);
      setTasks(normalized);
    } catch {}
  }, []);

  useEffect(() => {
    checkHealth();
    loadTasks();
    const id = window.setInterval(checkHealth, 30000);
    return () => window.clearInterval(id);
  }, [checkHealth, loadTasks]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages, busy, tasks, question]);

  function updateMessages(id: string, next: Message[]) {
    setChats(old => old.map(c => c.id === id
      ? { ...c, messages: next, title: c.title === 'محادثة جديدة' && next[0] ? safeTitle(next[0].text) : c.title }
      : c));
  }
  function newChat() {
    if (busy) return;
    const id = makeId();
    setChats(old => [{ id, title: 'محادثة جديدة', messages: [] }, ...old]);
    setChatId(id);
    setQuestion(null);
    setAnswer('');
    setAttachment(null);
    setNotice('');
    setAttachMenu(false);
    if (window.innerWidth < 760) setSidebar(false);
  }
  function openChat(id: string) {
    if (busy) return;
    setChatId(id);
    setQuestion(null);
    setAnswer('');
    setAttachment(null);
    setNotice('');
    if (window.innerWidth < 760) setSidebar(false);
  }
  function deleteChat(id: string) {
    if (busy) return;
    setChats(old => old.filter(c => c.id !== id));
    if (chatId === id) setChatId('');
  }

  async function uploadFile(file: File, kind: 'skill' | 'audio' | 'image') {
    const form = new FormData();
    form.append('file', file);
    setNotice('جارٍ رفع ' + (kind === 'skill' ? 'ملف المهارة' : kind === 'audio' ? 'الملف الصوتي' : 'الصورة') + '...');
    setAttachMenu(false);
    try {
      const r = await fetch(API + (kind === 'skill' ? '/api/skills/upload' : kind === 'audio' ? '/api/audio/upload' : '/api/images/upload'), {
        method: 'POST', body: form
      });
      const d = await r.json();
      if (!r.ok || !d.ok) throw new Error(d.error || 'فشل رفع الملف');
      setAttachment(kind === 'skill'
        ? { name: file.name, type: 'skill', skill_attachment_id: d.scan_id, skill_id: d.skill?.id || '' }
        : { name: d.name || file.name, type: kind, attachment_id: d.attachment_id });
      setNotice(kind === 'skill'
        ? 'أُرفقت المهارة للمحادثة. لم يتم تثبيتها أو تشغيل كودها.'
        : kind === 'audio' ? 'تم رفع الصوت وإرفاقه بالمحادثة.' : 'تم رفع الصورة وإرفاقها بالمحادثة.');
    } catch (e) {
      setNotice('تعذر رفع الملف: ' + errorText(e));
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

  async function send(text = prompt) {
    const content = text.trim();
    if ((!content && !attachment) || busy) return;
    let id = chatId;
    if (!id) {
      id = makeId();
      setChats(old => [{ id, title: safeTitle(content), messages: [] }, ...old]);
      setChatId(id);
    }
    const userMessage: Message = {
      role: 'user', text: content,
      ...(attachment?.attachment_id ? {
        attachment_id: attachment.attachment_id,
        attachment_name: attachment.name,
        attachment_type: attachment.type
      } : {}),
      ...(attachment?.skill_attachment_id ? {
        skill_attachment_id: attachment.skill_attachment_id,
        skill_id: attachment.skill_id,
        attachment_name: attachment.name,
        attachment_type: 'skill'
      } : {})
    };
    const history = [...(chats.find(c => c.id === id)?.messages || []), userMessage];
    updateMessages(id, history);
    setPrompt('');
    setAttachment(null);
    setNotice('');
    setBusy(true);
    setStatus('RA7IM يفكر...');
    const abort = new AbortController();
    controller.current = abort;
    let assistantText = '';
    let gotDone = false;
    let streamError = '';

    const handle = (event: any) => {
      if (!event || typeof event !== 'object') return;
      if (event.type === 'delta') {
        const piece = typeof event.text === 'string' ? event.text : '';
        if (!piece) return;
        assistantText += piece;
        updateMessages(id, [...history, { role: 'assistant', text: assistantText }]);
      } else if (event.type === 'status') {
        setStatus(event.status === 'thinking' ? 'RA7IM يفكر...' : 'RA7IM ينفّذ خطوة...');
      } else if (event.type === 'tool_start') {
        setStatus('يستخدم الأداة: ' + (event.name || 'أداة محلية'));
      } else if (event.type === 'tool_end') {
        setStatus('يراجع نتيجة الأداة...');
      } else if (event.type === 'question' || event.type === 'requirement_question') {
        if (event.question) {
          setQuestion({
            text: String(event.question),
            options: Array.isArray(event.options) ? event.options.map(String) : []
          });
          setAnswer('');
          setStatus('ينتظر إجابتك');
        }
      } else if (event.type === 'task_card' && event.task_id) {
        setTasks(old => old.some(t => t.task_id === event.task_id) ? old : [...old, event]);
      } else if (event.type === 'done') {
        gotDone = true;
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
        streamError = String(event.error || 'خطأ غير معروف');
      }
    };

    try {
      const r = await fetch(API + '/api/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          messages: history.map(m => ({
            role: m.role, content: m.text,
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
            } : {})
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
      if (errorText(e) !== 'AbortError' && (e as Error).name !== 'AbortError') {
        const msg = (assistantText ? assistantText + '\n\n' : '') + 'تعذر الاتصال: ' + errorText(e);
        updateMessages(id, [...history, { role: 'assistant', text: msg }]);
        setStatus('خطأ في الاتصال');
      } else {
        setStatus('تم إيقاف التوليد');
      }
    } finally {
      setBusy(false);
      controller.current = null;
      loadTasks();
    }
  }

  async function approveTask(taskId: string) {
    try {
      const r = await fetch(API + '/api/tasks/' + encodeURIComponent(taskId) + '/approve', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ approved: true })
      });
      const d = await r.json();
      if (!r.ok || !d.ok || d.execution_authorized !== true) throw new Error(d.error || 'تعذرت الموافقة');
      setNotice('تم اعتماد المهمة. سيواصل RA7IM تنفيذ المراحل والتحقق منها.');
      setTasks(old => old.map(t => t.task_id === taskId ? { ...t, state: 'running' } : t));
      const instruction = 'وافقت صراحة على تنفيذ المهمة ذات المعرّف ' + taskId + '. تابع الآن مرحلة واحدة وفق وثائق المهارة، واستخدم أدوات RA7IM المحلية، ثم تحقق من نتيجتها قبل الانتقال للمرحلة التالية.';
      await send(instruction);
    } catch (e) {
      setNotice('تعذرت الموافقة: ' + errorText(e));
    }
  }

  async function refreshTask(taskId: string) {
    try {
      const r = await fetch(API + '/api/tasks/' + encodeURIComponent(taskId));
      const d = await r.json();
      if (!r.ok || !d.ok) throw new Error(d.error || 'تعذر تحميل المهمة');
      const t = d.task || {};
      const plan = t.plan || {};
      setTasks(old => old.map(item => item.task_id === taskId ? {
        ...item, state: t.state, plan_status: plan.status || item.plan_status,
        summary: plan.summary || item.summary, reasons: plan.reasons || item.reasons,
        stages: plan.stages || item.stages
      } : item));
    } catch (e) { setNotice('تعذر تحديث المهمة: ' + errorText(e)); }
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

  function answerQuestion() {
    const value = answer.trim();
    if (!value || busy) return;
    setQuestion(null);
    setAnswer('');
    send(value);
  }

  const visibleTasks = useMemo(() => tasks.filter(t => {
    const state = String(t.state || '');
    return !['completed', 'failed', 'cancelled'].includes(state);
  }), [tasks]);

  return (
    <div className="app-shell" dir="rtl">
      <AnimatePresence>
        {sidebar && <motion.aside className="sidebar"
          initial={{ x: 24, opacity: 0 }} animate={{ x: 0, opacity: 1 }}
          exit={{ x: 24, opacity: 0 }} transition={{ duration: .18 }}>
          <div className="brand">
            <div className="brand-mark">R</div>
            <div className="brand-copy"><strong>RA7IM</strong><small>مساعدك الذكي</small></div>
            <button className="icon-btn close-side" onClick={() => setSidebar(false)} aria-label="إغلاق القائمة"><X /></button>
          </div>
          <button className="new-chat" onClick={newChat}><Plus size={19} /> محادثة جديدة</button>
          <div className="side-section-head"><span>مساحة العمل</span><span className="side-line" /></div>
          <div className="history">
            {chats.length === 0 && <div className="empty-history">ستظهر محادثاتك هنا</div>}
            {chats.map(c => <div key={c.id} className={'history-row ' + (c.id === chatId ? 'selected' : '')}>
              <button className="history-item" onClick={() => openChat(c.id)}>
                <MessageSquare size={16} /><span>{c.title}</span>
              </button>
              <button className="delete-chat" title="حذف المحادثة" onClick={() => deleteChat(c.id)}><Trash2 size={14} /></button>
            </div>)}
          </div>
          <div className="sidebar-bottom">
            <div className="connection"><span className={'connection-dot ' + health} /><span>{status}</span></div>
            <button onClick={() => { checkHealth(); loadTasks(); }}><RefreshCw size={15} /> تحديث الاتصال والمهام</button>
          </div>
        </motion.aside>}
      </AnimatePresence>

      <main className="main-panel">
        <header className="topbar">
          <button className="icon-btn" onClick={() => setSidebar(v => !v)} aria-label="القائمة"><Menu /></button>
          <div className="top-brand"><span className="top-brand-mark">R</span><strong>RA7IM</strong><small>AI WORKSPACE</small></div>
          <div className="top-status"><span className={'connection-dot ' + health} />{status}</div>
        </header>

        <section className="conversation">
          {messages.length === 0 ? <div className="welcome">
            <div className="welcome-symbol"><span>R</span><i /></div>
            <div className="eyebrow">مساحة عمل ذكية</div>
            <h1>ماذا ننجز <span>اليوم؟</span></h1>
            <p>اكتب ما تريد إنجازه، أو أرفق مهارة ليحلل RA7IM تعليماتها ويقود تنفيذها معك.</p>
            <div className="suggestions">
              <button onClick={() => setPrompt('حلّل طلبي وحدد خطوات تنفيذه، واسألني عن المعلومات الناقصة عند الحاجة.')}>
                <span className="suggestion-icon"><Sparkles size={18} /></span><span><b>تنفيذ مهمة</b><small>حوّل فكرتك إلى خطوات عمل واضحة</small></span>
              </button>
              <button onClick={() => skillRef.current?.click()}>
                <span className="suggestion-icon"><FileArchive size={18} /></span><span><b>استخدام مهارة</b><small>أرفق ملف ZIP واطلب ما تريد</small></span>
              </button>
            </div>
          </div> : <div className="message-list">
            {messages.map((m, i) => <motion.article initial={{ opacity: 0, y: 7 }} animate={{ opacity: 1, y: 0 }}
              key={i} className={'message ' + m.role}>
              {m.role === 'assistant' && <div className="assistant-avatar">R</div>}
              <div className="message-content">
                {m.role === 'assistant'
                  ? <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.text}</ReactMarkdown>
                  : <div className="user-bubble">{m.text || 'مرفق'}</div>}
                {m.attachment_name && <div className="message-file">
                  {m.attachment_type === 'skill' ? <FileArchive size={16} /> : <AudioLines size={16} />}
                  <span>{m.attachment_name}</span><small>{m.attachment_type === 'skill' ? 'مهارة مرفقة' : 'صوت مرفق'}</small>
                </div>}
                {m.role === 'assistant' && m.text && <div className="message-actions">
                  <button onClick={() => copyMessage(m.text, i)}>{copied === i ? <Check size={14} /> : <Copy size={14} />}{copied === i ? 'نُسخ' : 'نسخ'}</button>
                </div>}
              </div>
            </motion.article>)}
            {busy && <div className="working"><LoaderCircle className="spin" size={16} /><span>{status}</span><button onClick={() => controller.current?.abort()}><CircleStop size={14} /> إيقاف</button></div>}
            <div ref={bottomRef} />
          </div>}
          {visibleTasks.length > 0 && <div className="task-stack">
            <div className="task-stack-title"><span /> مهام قيد المتابعة <small>{visibleTasks.length}</small></div>
            {visibleTasks.map(t => <section className="task-card" key={t.task_id}>
              <div className="task-card-top">
                <div className="task-icon"><FileArchive size={18} /></div>
                <div className="task-heading"><strong>{t.skill_name || t.skill_id || 'مهمة RA7IM'}</strong><small>{t.state || 'قيد التحليل'} · {t.plan_status || 'الخطة قيد الإعداد'}</small></div>
                <button className="icon-btn task-refresh" onClick={() => refreshTask(t.task_id)} title="تحديث"><RefreshCw size={15} /></button>
                <button className="icon-btn task-expand" onClick={() => setExpandedTasks(old => old.includes(t.task_id) ? old.filter(x => x !== t.task_id) : [...old, t.task_id])}>
                  {expandedTasks.includes(t.task_id) ? <ChevronUp size={17} /> : <ChevronDown size={17} />}
                </button>
              </div>
              {t.summary && <p>{t.summary}</p>}
              {expandedTasks.includes(t.task_id) && <div className="task-details">
                {t.reasons?.map((reason, i) => <div className="task-reason" key={i}>{reason}</div>)}
                {t.stages?.length ? <div className="stage-list">{t.stages.map((stage: any, i: number) =>
                  <div className="stage-row" key={stage.id || stage.stage_id || i}>
                    <span className={'stage-state ' + String(stage.status || 'queued')}></span>
                    <span>{stage.title || stage.name || stage.stage_id || 'مرحلة ' + (i + 1)}</span>
                    <small>{stage.status || 'queued'}</small>
                  </div>)}</div> : null}
                <small className="task-id">معرّف المهمة: {t.task_id}</small>
              </div>}
              {t.state === 'awaiting_approval' && t.plan_status === 'ready_for_review' &&
                <button className="approve-task" onClick={() => approveTask(t.task_id)}>مراجعة الخطة والموافقة على التنفيذ</button>}
            </section>)}
          </div>}
          {question && <div className="question-card">
            <div className="question-label">يحتاج RA7IM إلى إجابتك</div>
            <strong>{question.text}</strong>
            {question.options.map(o => <button key={o} onClick={() => setAnswer(o)} className={answer === o ? 'chosen' : ''}>{o}</button>)}
            <input value={answer} onChange={e => setAnswer(e.target.value)} placeholder="اكتب إجابتك..." />
            <button className="question-send" onClick={answerQuestion} disabled={!answer.trim()}>إرسال الإجابة</button>
          </div>}
        </section>

        <footer className="composer-wrap">
          {attachment && <div className="attached">
            {attachment.type === 'skill' ? <FileArchive size={17} /> : <AudioLines size={17} />}
            <span><b>{attachment.name}</b><small>{attachment.type === 'skill' ? 'مهارة مرفقة — لم تثبّت' : 'ملف صوتي جاهز للإرسال'}</small></span>
            <button onClick={() => setAttachment(null)} aria-label="إزالة المرفق"><X size={16} /></button>
          </div>}
          {notice && <div className="notice"><span>{notice}</span><button onClick={() => setNotice('')}><X size={14} /></button></div>}
          <div className="composer">
            <div className="attach-wrap">
              <button className="icon-btn attach-btn" onClick={() => setAttachMenu(v => !v)} title="إضافة مرفق"><Plus /></button>
              <AnimatePresence>
                {attachMenu && <motion.div className="attach-menu" initial={{ opacity: 0, y: 8, scale: .97 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 8 }}>
                  <button onClick={() => skillRef.current?.click()}><FileArchive size={18} /><span><b>مهارة ZIP</b><small>إرفاق تعليمات مهارة</small></span></button>
                  <button onClick={() => audioRef.current?.click()}><AudioLines size={18} /><span><b>ملف صوتي</b><small>MP3 أو WAV أو M4A</small></span></button>
                  <button onClick={() => imageRef.current?.click()}><ImageIcon size={17} /><span><b>صورة</b><small>JPG أو PNG أو WebP - حتى 8MB</small></span></button>
                  <div className="attach-unavailable"><FileText size={17} /><span><b>ملفات أخرى</b><small>دعم الملفات العامة قيد الربط بالخادم</small></span></div>
                </motion.div>}
              </AnimatePresence>
            </div>
            <input ref={skillRef} type="file" hidden accept=".zip,application/zip" onChange={e => {
              const f = e.target.files?.[0]; if (f) uploadFile(f, 'skill'); e.currentTarget.value = '';
            }} />
            <input ref={audioRef} type="file" hidden accept="audio/*,.mp3,.wav,.m4a" onChange={e => {
              const f = e.target.files?.[0]; if (f) uploadFile(f, 'audio'); e.currentTarget.value = '';
            }} />
            <input ref={imageRef} type="file" hidden accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp" onChange={e => {
              const f = e.target.files?.[0]; if (f) uploadFile(f, 'image'); e.currentTarget.value = '';
            }} />
            <textarea ref={promptRef} value={prompt} onChange={e => setPrompt(e.target.value)}
              onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); busy ? null : send(); } }}
              placeholder="اكتب رسالتك إلى RA7IM..." rows={1} />
            <button className="icon-btn mic-btn" title="الإملاء الصوتي غير مفعّل بعد" onClick={() => setNotice('الإملاء الصوتي غير مربوط بعد. يمكنك إرفاق تسجيل صوتي من قائمة +.')}><Mic /></button>
            <button className="send-btn" disabled={!busy && !prompt.trim() && !attachment} onClick={() => busy ? controller.current?.abort() : send()}>
              {busy ? <Square size={16} /> : <Send size={18} />}
            </button>
          </div>
          <div className="composer-hint">Enter للإرسال · Shift + Enter لسطر جديد</div>
        </footer>
      </main>
    </div>
  );
}
