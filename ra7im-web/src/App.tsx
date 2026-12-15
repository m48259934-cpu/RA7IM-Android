import { useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Plus, Send, Square, Menu, MessageSquare, Paperclip, Mic, Sparkles, X, LoaderCircle } from 'lucide-react';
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
  type: string;
  attachment_id?: string;
  skill_attachment_id?: string;
  skill_id?: string;
};

export default function App() {
  const [chats, setChats] = useState<Chat[]>(() => {
    try { return JSON.parse(localStorage.getItem('ra7im_chats') || '[]'); }
    catch { return []; }
  });
  const [chatId, setChatId] = useState('');
  const [prompt, setPrompt] = useState('');
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('جارٍ الاتصال...');
  const [sidebar, setSidebar] = useState(true);
  const [attachment, setAttachment] = useState<Attachment | null>(null);
  const [notice, setNotice] = useState('');
  const [question, setQuestion] = useState<{text:string; options:string[]}|null>(null);
  const [answer, setAnswer] = useState('');
  const [tasks, setTasks] = useState<string[]>([]);
  const controller = useRef<AbortController | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  const active = chats.find(c => c.id === chatId);
  const messages = active?.messages || [];

  useEffect(() => {
    localStorage.setItem('ra7im_chats', JSON.stringify(chats));
  }, [chats]);

  useEffect(() => {
    fetch(API + '/api/health').then(r => r.json()).then(d =>
      setStatus(d.assistant === 'ready' ? 'متصل' : 'الخادم يعمل')
    ).catch(() => setStatus('غير متصل'));
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, busy]);

  function updateMessages(id: string, next: Message[]) {
    setChats(old => old.map(c => c.id === id
      ? { ...c, messages: next, title: c.title === 'محادثة جديدة' && next[0] ? next[0].text.slice(0, 32) : c.title }
      : c));
  }

  function newChat() {
    const id = crypto.randomUUID();
    setChats(old => [{ id, title: 'محادثة جديدة', messages: [] }, ...old]);
    setChatId(id);
    setQuestion(null);
    setAttachment(null);
  }

  function openChat(id: string) {
    setChatId(id);
    setQuestion(null);
    setAttachment(null);
  }

  async function uploadFile(file: File) {
    const skill = file.name.toLowerCase().endsWith('.zip');
    const form = new FormData();
    form.append('file', file);
    setNotice('جارٍ رفع الملف...');
    try {
      const r = await fetch(API + (skill ? '/api/skills/upload' : '/api/audio/upload'), {
        method: 'POST', body: form
      });
      const d = await r.json();
      if (!r.ok || !d.ok) throw new Error(d.error || 'فشل رفع الملف');
      setAttachment(skill
        ? { name: file.name, type: 'skill', skill_attachment_id: d.scan_id, skill_id: d.skill?.id || '' }
        : { name: file.name, type: 'audio', attachment_id: d.attachment_id });
      setNotice('تم إرفاق الملف');
    } catch (e) {
      setNotice('تعذر رفع الملف: ' + (e as Error).message);
    }
  }

  async function send(text = prompt) {
    const content = text.trim();
    if ((!content && !attachment) || busy) return;
    let id = chatId;
    if (!id) {
      id = crypto.randomUUID();
      setChats(old => [{ id, title: content.slice(0, 32) || 'محادثة جديدة', messages: [] }, ...old]);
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
    setStatus('RA7IM يعمل...');
    const abort = new AbortController();
    controller.current = abort;
    let assistantText = '';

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
      if (!r.ok) throw new Error('HTTP ' + r.status);
      if (!r.body) throw new Error('البث غير مدعوم');
      const reader = r.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      const handle = (event: any) => {
        if (event.type === 'delta') {
          assistantText += event.text || '';
          updateMessages(id, [...history, { role: 'assistant', text: assistantText }]);
        } else if (event.type === 'status') {
          setStatus(event.status === 'thinking' ? 'RA7IM يفكر...' : 'RA7IM يعمل...');
        } else if (event.type === 'tool_start') {
          setStatus('يستخدم الأداة: ' + (event.name || ''));
        } else if (event.type === 'tool_end') {
          setStatus('يتابع العمل...');
        } else if (event.type === 'question' || event.type === 'requirement_question') {
          if (event.question) setQuestion({
            text: event.question,
            options: Array.isArray(event.options) ? event.options : []
          });
        } else if (event.type === 'done') {
          if (Array.isArray(event.task_cards)) {
            setTasks(old => [...old, ...event.task_cards.map((t: any) => t.task_id).filter(Boolean)]);
          }
        } else if (event.type === 'error') {
          assistantText += '\n\nتعذر إكمال الرد: ' + (event.error || 'خطأ غير معروف');
          updateMessages(id, [...history, { role: 'assistant', text: assistantText }]);
        }
      };

      while (true) {
        const part = await reader.read();
        if (part.done) break;
        buffer += decoder.decode(part.value, { stream: true }).replace(/\r\n/g, '\n');
        let cut;
        while ((cut = buffer.indexOf('\n\n')) !== -1) {
          const block = buffer.slice(0, cut);
          buffer = buffer.slice(cut + 2);
          for (const line of block.split('\n')) {
            if (line.startsWith('data:')) {
              try { handle(JSON.parse(line.slice(5).trim())); } catch {}
            }
          }
        }
      }
      setStatus('متصل');
    } catch (e) {
      if ((e as Error).name !== 'AbortError') {
        const msg = 'تعذر الاتصال: ' + (e as Error).message;
        updateMessages(id, [...history, { role: 'assistant', text: msg }]);
        setStatus('خطأ في الاتصال');
      }
    } finally {
      setBusy(false);
      controller.current = null;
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
      setTasks(old => old.filter(x => x !== taskId));
      send('تمت موافقتي الصريحة على المهمة task_id: ' + taskId + '. Gemini، تابع تنفيذ المهارة وفق وثائقها.');
    } catch (e) {
      setNotice('تعذرت الموافقة: ' + (e as Error).message);
    }
  }

  return (
    <div className="app-shell" dir="rtl">
      {sidebar && <aside className="sidebar">
        <div className="brand"><div className="brand-mark"><Sparkles /></div><span>RA7IM</span><button className="icon-btn close-side" onClick={() => setSidebar(false)}><X /></button></div>
        <button className="new-chat" onClick={newChat}><Plus /> محادثة جديدة</button>
        <div className="side-label">المحادثات</div>
        <div className="history">
          {chats.map(c => <button key={c.id} className={'history-item ' + (c.id === chatId ? 'selected' : '')} onClick={() => openChat(c.id)}>
            <MessageSquare size={17} /><span>{c.title}</span>
          </button>)}
        </div>
        <div className="side-footer"><span className="status-dot" />{status}</div>
      </aside>}

      <main className="main-panel">
        <header className="topbar">
          <button className="icon-btn" onClick={() => setSidebar(!sidebar)}><Menu /></button>
          <div className="top-title">RA7IM <span>AI</span></div>
          <div className="top-status"><i /> {status}</div>
        </header>

        <section className="conversation">
          {messages.length === 0 ? <div className="welcome">
            <div className="welcome-icon"><Sparkles /></div>
            <h1>مرحبًا بك في <span>RA7IM</span></h1>
            <p>مساعدك الذكي لتنفيذ المهام والعمل بالمهارات.</p>
            <div className="suggestions">
              <button onClick={() => setPrompt('حلّل طلبي وساعدني في تنفيذه خطوة بخطوة')}> <Sparkles /> ساعدني في تنفيذ مهمة</button>
              <button onClick={() => fileRef.current?.click()}><Paperclip /> أرفق مهارة أو ملفًا</button>
            </div>
          </div> : <div className="message-list">
            {messages.map((m, i) => <motion.article initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} key={i} className={'message ' + m.role}>
              {m.role === 'assistant' && <div className="assistant-avatar"><Sparkles size={17} /></div>}
              <div className="message-content">
                {m.role === 'assistant'
                  ? <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.text}</ReactMarkdown>
                  : <div className="user-bubble">{m.text || 'مرفق'}</div>}
                {m.attachment_name && <div className="message-file"><Paperclip size={14} />{m.attachment_name}</div>}
              </div>
            </motion.article>)}
            {busy && <div className="working"><LoaderCircle className="spin" size={17} /> {status}</div>}
            {tasks.map(t => <div className="task-card" key={t}>هناك مهمة تنتظر موافقتك <button onClick={() => approveTask(t)}>الموافقة والمتابعة</button></div>)}
            {question && <div className="question-card"><strong>{question.text}</strong>
              {question.options.map(o => <button key={o} onClick={() => setAnswer(o)} className={answer === o ? 'chosen' : ''}>{o}</button>)}
              <input value={answer} onChange={e => setAnswer(e.target.value)} placeholder="اكتب إجابتك..." />
              <button className="question-send" onClick={() => { const a = answer; setQuestion(null); setAnswer(''); send(a); }}>إرسال الإجابة</button>
            </div>}
            <div ref={bottomRef} />
          </div>}
        </section>

        <footer className="composer-wrap">
          {attachment && <div className="attached"><Paperclip size={15} />{attachment.name}<button onClick={() => setAttachment(null)}><X size={15} /></button></div>}
          {notice && <div className="notice">{notice}</div>}
          <div className="composer">
            <button className="icon-btn attach-btn" onClick={() => fileRef.current?.click()} title="إرفاق ملف"><Plus /></button>
            <input ref={fileRef} type="file" hidden accept=".zip,audio/*,.mp3,.wav,.m4a" onChange={e => {
              const f = e.target.files?.[0]; if (f) uploadFile(f); e.currentTarget.value = '';
            }} />
            <textarea value={prompt} onChange={e => setPrompt(e.target.value)} onKeyDown={e => {
              if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
            }} placeholder="اكتب رسالتك إلى RA7IM..." rows={1} />
            <button className="icon-btn mic-btn" title="الإملاء الصوتي" onClick={() => setNotice('الإملاء الصوتي سيُفعّل في مرحلة الربط التالية.')}><Mic /></button>
            <button className="send-btn" disabled={!busy && !prompt.trim() && !attachment} onClick={() => busy ? controller.current?.abort() : send()}>
              {busy ? <Square size={17} /> : <Send size={18} />}
            </button>
          </div>
          <div className="composer-hint">قد يخطئ RA7IM؛ راجع النتائج المهمة قبل اعتمادها.</div>
        </footer>
      </main>
    </div>
  );
}
