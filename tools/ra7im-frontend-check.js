

let chats = [];
let current = [];
let currentChatId = null;
let attached = null;
let selectedAudioAttachment = null;
let chatBusy = false;

const API = 'http://127.0.0.1:8765';

function makeId(){
  return Date.now().toString(36) + Math.random().toString(36).slice(2,8);
}

function save(){
  try{
    localStorage.setItem('ra7im_chats', JSON.stringify(chats));
    localStorage.setItem('ra7im_current', JSON.stringify({
      id: currentChatId,
      messages: current
    }));
  }catch(e){
    console.warn('Could not save chats:', e);
  }
}

function loadSavedChats(){
  try{
    const value = JSON.parse(localStorage.getItem('ra7im_chats') || '[]');
    chats = Array.isArray(value) ? value : [];
  }catch(e){
    chats = [];
  }

  try{
    const saved = JSON.parse(localStorage.getItem('ra7im_current') || 'null');
    if(saved && Array.isArray(saved.messages)){
      currentChatId = saved.id || makeId();
      current = saved.messages;
    }
  }catch(e){
    current = [];
    currentChatId = null;
  }

  if(!currentChatId) currentChatId = makeId();
  render();
  renderHistory();
}

function chatTitle(messages){
  const first = messages.find(x => x.role === 'user' && x.text);
  if(!first) return 'محادثة جديدة';
  return first.text.slice(0,42) + (first.text.length > 42 ? '…' : '');
}

function archiveCurrent(){
  if(!current.length) return;
  const existing = chats.findIndex(c => c.id === currentChatId);
  const item = {
    id: currentChatId || makeId(),
    title: chatTitle(current),
    messages: current
  };
  if(existing >= 0) chats[existing] = item;
  else chats.unshift(item);
}

function renderHistory(){
  const history = document.getElementById('history');
  if(!history) return;
  history.replaceChildren();

  if(!chats.length){
    const empty = document.createElement('div');
    empty.className = 'skill-empty';
    empty.textContent = 'ستظهر محادثاتك هنا.';
    history.appendChild(empty);
    return;
  }

  chats.forEach(chat => {
    const row = document.createElement('div');
    row.className = 'history-item';

    const open = document.createElement('button');
    open.className = 'history-title';
    open.textContent = chat.title || chatTitle(chat.messages || []);
    open.onclick = () => openChat(chat.id);

    const remove = document.createElement('button');
    remove.className = 'history-delete';
    remove.textContent = '×';
    remove.title = 'حذف المحادثة';
    remove.onclick = () => deleteChat(chat.id);

    row.append(open, remove);
    history.appendChild(row);
  });
}

function openChat(id){
  archiveCurrent();
  const index = chats.findIndex(c => c.id === id);
  if(index < 0) return;

  const selected = chats[index];
  current = Array.isArray(selected.messages) ? selected.messages : [];
  currentChatId = selected.id;
  chats.splice(index, 1);
  document.getElementById('sidebar').style.display = 'none';
  render();
  renderHistory();
  save();
  refreshExecutionReviews();
}

function deleteChat(id){
  chats = chats.filter(c => c.id !== id);
  if(currentChatId === id){
    current = [];
    currentChatId = makeId();
  }
  renderHistory();
  render();
  save();
}

function newChat(){
  if(chatBusy) return;
  archiveCurrent();
  current = [];
  currentChatId = makeId();
  attached = null;
  selectedAudioAttachment = null;
  document.getElementById('attachment').textContent = 'لا يوجد ملف مرفق';
  document.getElementById('prompt').value = '';
  document.getElementById('sidebar').style.display = 'none';
  render();
  renderHistory();
  save();
}

function toggleSidebar(){
  const sidebar = document.getElementById('sidebar');
  sidebar.style.display = sidebar.style.display === 'block' ? 'none' : 'block';
  if(sidebar.style.display === 'block') renderHistory();
}

function addTextMessage(role, text){
  current.push({role, text});
}

function render(){
  const messages = document.getElementById('messages');
  messages.replaceChildren();

  if(!current.length){
    const welcome = document.createElement('div');
    welcome.className = 'welcome';
    const logo = document.createElement('div');
    logo.className = 'logo';
    logo.textContent = '✦';
    const heading = document.createElement('h2');
    heading.textContent = 'ماذا سنصنع اليوم؟';
    const sub = document.createElement('div');
    sub.className = 'sub';
    sub.textContent = 'تحدث مع RA7IM، أو أرفق مهارة ZIP لفحصها.';
    welcome.append(logo, heading, sub);
    messages.appendChild(welcome);
  }

  current.forEach((item, index) => {
    if(item.type === 'skill_review'){
      renderSkillReview(messages, item, index);
      return;
    }
    if(item.type === 'execution_review'){
      renderExecutionReview(messages, item, index);
      return;
    }

    const element = document.createElement('div');
    element.className = 'message ' + (item.role === 'assistant' ? 'assistant' : 'user');
    element.textContent = item.text || '';
    messages.appendChild(element);
  });

  messages.scrollTop = messages.scrollHeight;
}


function executionStateLabel(state){
  const labels = {
    awaiting_approval:'بانتظار موافقتك على الخطة',
    approved:'تمت الموافقة على الخطة',
    review_required:'الخطة تحتاج مراجعة إضافية',
    blocked:'المهمة متوقفة بسبب متطلبات غير مستوفاة',
    failed:'فشل تقييم المهمة',
    completed:'اكتملت المهمة',
    running:'قيد التنفيذ',
    verifying:'جارٍ التحقق'
  };
  return labels[state] || ('حالة المهمة: ' + (state || 'غير معروفة'));
}

function renderExecutionReview(container, item, index){
  const card = document.createElement('div');
  card.className = 'execution-review';

  const heading = document.createElement('h3');
  heading.textContent = 'خطة المهمة: ' + (item.skill_name || item.skill_id || 'مهارة');

  const status = document.createElement('div');
  status.className = 'review-status';
  status.textContent = executionStateLabel(item.state);

  const summary = document.createElement('div');
  summary.textContent = item.summary || 'تم إنشاء تقييم للمهارة.';

  card.append(heading, status, summary);

  if(Array.isArray(item.reasons) && item.reasons.length){
    const reasons = document.createElement('div');
    reasons.className = 'execution-reasons';
    reasons.textContent = 'ملاحظات ومتطلبات:\\n' +
      item.reasons.map(x => '• ' + String(x)).join('\\n');
    card.appendChild(reasons);
  }

  if(item.state === 'awaiting_approval' &&
     item.plan_status === 'ready_for_review' &&
     !item.approving){
    const approve = document.createElement('button');
    approve.textContent = 'أوافق على خطة المهمة';
    approve.onclick = () => approveExecutionTask(index, approve, status);
    card.appendChild(approve);
  }

  const note = document.createElement('div');
  note.className = 'safe-note';
  note.textContent = item.state === 'approved'
    ? 'تمت الموافقة على الخطة فقط. لم يبدأ تنفيذ كود المهارة ولم تُثبت أي تبعيات.'
    : 'تقييم الخطة أو الموافقة عليها لا يشغّل كود المهارة ولا يثبت تبعيات.';
  card.appendChild(note);

  container.appendChild(card);
}

async function approveExecutionTask(index, button, status){
  const item = current[index];
  if(!item || !item.task_id || item.state !== 'awaiting_approval' ||
     item.plan_status !== 'ready_for_review' || item.approving) return;

  item.approving = true;
  button.disabled = true;
  button.textContent = 'جارٍ تسجيل الموافقة…';
  status.textContent = 'يتم تسجيل موافقتك على الخطة…';

  try{
    const response = await fetch(
      API + '/api/tasks/' + encodeURIComponent(item.task_id) + '/approve',
      {
        method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({approved:true})
      }
    );
    const data = await response.json();
    if(!response.ok || !data.ok) throw new Error(data.error || 'HTTP ' + response.status);

    item.state = (data.task && data.task.state) || 'approved';
    item.approving = false;
    item.execution_started = false;
    item.approved = true;
    status.textContent = executionStateLabel(item.state);
    render();
    archiveCurrent();
    renderHistory();
    save();
  }catch(e){
    item.approving = false;
    button.disabled = false;
    button.textContent = 'أعد محاولة الموافقة';
    status.textContent = 'تعذرت الموافقة: ' + e.message;
  }
}

async function refreshExecutionReviews(){
  let changed = false;
  for(const item of current){
    if(item.type !== 'execution_review' || !item.task_id) continue;
    try{
      const response = await fetch(
        API + '/api/tasks/' + encodeURIComponent(item.task_id)
      );
      const data = await response.json();
      if(!response.ok || !data.ok || !data.task) continue;

      const task = data.task;
      item.state = task.state || item.state;
      if(task.plan && typeof task.plan === 'object'){
        item.plan_status = task.plan.status || item.plan_status;
        if(Array.isArray(task.plan.reasons)) item.reasons = task.plan.reasons;
      }
      item.approved = item.state === 'approved';
      item.execution_started = false;
      changed = true;
    }catch(e){
      console.warn('Could not refresh execution task:', e);
    }
  }
  if(changed){
    render();
    archiveCurrent();
    renderHistory();
    save();
  }
}

function renderSkillReview(container, item, index){
  const card = document.createElement('div');
  card.className = 'skill-review';

  const heading = document.createElement('h3');
  heading.textContent = 'فحص المهارة: ' + (item.skill_name || item.skill_id || 'مهارة مرفوعة');

  const status = document.createElement('div');
  status.className = 'review-status';
  status.textContent = item.installed
    ? 'تم تثبيت المهارة بموافقتك.'
    : 'اكتمل الفحص الأولي. لم يتم تثبيت المهارة.';

  const report = document.createElement('pre');
  report.textContent = JSON.stringify(item.report || {}, null, 2);

  card.append(heading, status, report);

  if(item.installed){
    const note = document.createElement('div');
    note.className = 'safe-note';
    note.textContent = 'التثبيت لا يشغّل كود المهارة ولا يثبت تبعياتها.';
    card.appendChild(note);
  }else if(item.scan_id){
    const approve = document.createElement('button');
    approve.textContent = 'أوافق على تثبيت هذه المهارة';
    approve.disabled = !!item.approving;
    approve.onclick = () => approveSkill(index, approve, status);
    card.appendChild(approve);

    const note = document.createElement('div');
    note.className = 'safe-note';
    note.textContent = 'لن يتم تشغيل كود المهارة أو أوامرها عند التثبيت.';
    card.appendChild(note);
  }

  container.appendChild(card);
}

async function approveSkill(index, button, status){
  const item = current[index];
  if(!item || !item.scan_id || item.installed || item.approving) return;

  item.approving = true;
  button.disabled = true;
  button.textContent = 'جارٍ تثبيت المهارة…';
  status.textContent = 'يتم نقل المهارة إلى المكتبة الدائمة…';

  try{
    const response = await fetch(
      API + '/api/skills/' + encodeURIComponent(item.scan_id) + '/approve',
      {
        method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({approved:true})
      }
    );
    const data = await response.json();
    if(!response.ok || !data.ok || data.status !== 'installed'){
      throw new Error(data.error || 'لم يؤكد الخادم التثبيت');
    }

    item.installed = true;
    item.skill = data.skill || {};
    item.scan_id = null;
    item.approving = false;
    item.report = item.report || {};
    item.report.installation = {
      status:'installed',
      execution_started:false,
      skill_code_executed:false,
      dependencies_installed:false
    };

    save();
    render();
  }catch(e){
    item.approving = false;
    button.disabled = false;
    button.textContent = 'إعادة محاولة التثبيت';
    status.textContent = 'تعذر التثبيت: ' + e.message;
  }
}

async function loadHealth(){
  try{
    const response = await fetch(API + '/api/health');
    const data = await response.json();
    const brand = document.querySelector('.brand');
    if(brand){
      brand.textContent = 'RA7IM Explainer Studio · ' +
        (data.assistant === 'ready' ? 'متصل' : 'غير مهيأ');
    }
  }catch(e){}
}

async function attachFile(el){
  if(!el.files || !el.files.length) return;
  if(chatBusy){
    alert('انتظر حتى ينتهي الرد الحالي.');
    el.value = '';
    return;
  }

  const file = el.files[0];
  const isZip = file.name.toLowerCase().endsWith('.zip');
  const label = document.getElementById('attachment');

  attached = {
    name:file.name,
    uploading:true,
    type:isZip ? 'skill' : 'audio',
    attachment_id:null
  };
  label.textContent = (isZip ? 'جارٍ فحص المهارة: ' : 'جارٍ رفع الصوت: ') + file.name;

  try{
    const form = new FormData();
    form.append('file', file, file.name);

    const endpoint = isZip ? '/api/skills/upload' : '/api/audio/upload';
    const response = await fetch(API + endpoint, {method:'POST', body:form});
    const data = await response.json();

    if(!response.ok || !data.ok){
      throw new Error(data.error || 'HTTP ' + response.status);
    }

    if(isZip){
      if(data.status !== 'pending_review' || !data.scan_id){
        throw new Error('لم يُرجع الخادم تقرير فحص ينتظر الموافقة.');
      }

      const skill = data.skill || {};
      const review = {
        type:'skill_review',
        role:'assistant',
        skill_id:skill.id || '',
        skill_name:skill.name || skill.id || file.name,
        scan_id:data.scan_id,
        report:data.report || {},
        safety:data.safety || {},
        installed:false
      };

      addTextMessage('user', 'أرفقت مهارة ZIP للفحص: ' + file.name);
      current.push(review);
      attached = null;
      label.textContent = 'اكتمل فحص المهارة؛ الموافقة مطلوبة للتثبيت.';
      save();
      render();
    }else{
      if(!data.attachment_id){
        throw new Error('لم يؤكد الخادم حفظ الملف الصوتي.');
      }
      attached = {
        name:data.name || file.name,
        type:'audio',
        attachment_id:data.attachment_id,
        uploading:false
      };
      selectedAudioAttachment = {
        attachment_id:data.attachment_id,
        name:data.name || file.name
      };
      label.textContent = 'تم رفع الصوت: ' + (data.name || file.name);
    }
  }catch(e){
    attached = null;
    label.textContent = 'فشل رفع الملف: ' + e.message;
    alert('تعذر رفع الملف: ' + e.message);
  }finally{
    if(attached) attached.uploading = false;
    el.value = '';
  }
}

async function sendMessage(){
  if(chatBusy) return;

  const prompt = document.getElementById('prompt');
  const value = prompt.value.trim();

  if(!value && !attached) return;

  if(attached && attached.uploading){
    alert('انتظر حتى ينتهي رفع الملف.');
    return;
  }

  if(attached && attached.type === 'skill'){
    alert('تم فحص المهارة. راجع تقريرها ووافق على تثبيتها من داخل المحادثة أولًا.');
    return;
  }

  if(attached && attached.type === 'audio' && attached.attachment_id){
    current.push({
      role:'user',
      text:'أرفقت ملفًا صوتيًا باسم ' + attached.name + '.',
      attachment_id:attached.attachment_id,
      attachment_name:attached.name,
      attachment_type:'audio'
    });
    attached = null;
    document.getElementById('attachment').textContent = 'لا يوجد ملف مرفق';
  }

  if(value){
    addTextMessage('user', value);
    prompt.value = '';
  }

  chatBusy = true;
  const send = document.querySelector('.send');
  send.disabled = true;
  send.textContent = '…';
  render();
  save();

  const thinking = document.createElement('div');
  thinking.className = 'thinking';
  thinking.id = 'ra7im-thinking';
  thinking.innerHTML =
    '<span class="thinking-label">RA7IM يفكر</span>' +
    '<span class="thinking-dots"><i></i><i></i><i></i></span>';
  document.getElementById('messages').appendChild(thinking);

  try{
    const response = await fetch(API + '/api/chat', {
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        messages:current
          .filter(x => x.type !== 'skill_review' && x.type !== 'execution_review')
          .map(x => ({
            role:x.role === 'assistant' ? 'assistant' : 'user',
            content:x.text,
            ...(x.attachment_id ? {
              attachment_id:x.attachment_id,
              attachment_name:x.attachment_name,
              attachment_type:x.attachment_type
            } : {})
          }))
      })
    });

    const data = await response.json();
    if(!response.ok) throw new Error(data.error || 'HTTP ' + response.status);
    addTextMessage('assistant', data.reply || 'لم يصل رد من المساعد.');
    if(Array.isArray(data.task_cards)){
      data.task_cards.forEach(taskCard => {
        if(!taskCard || typeof taskCard !== 'object' || !taskCard.task_id) return;
        current.push({
          type:'execution_review',
          task_id:String(taskCard.task_id),
          skill_id:String(taskCard.skill_id || ''),
          skill_name:String(taskCard.skill_name || taskCard.skill_id || 'مهارة'),
          state:String(taskCard.state || 'unknown'),
          plan_status:String(taskCard.plan_status || 'unknown'),
          summary:String(taskCard.summary || ''),
          reasons:Array.isArray(taskCard.reasons) ? taskCard.reasons : [],
          execution_started:false
        });
      });
    }
  }catch(e){
    addTextMessage(
      'assistant',
      'تعذر الاتصال بالمساعد: ' + e.message +
      '\nتأكد من أن خادم RA7IM يعمل في نافذة Termux الأولى.'
    );
  }finally{
    chatBusy = false;
    send.disabled = false;
    send.textContent = '↑';
    render();
    archiveCurrent();
    renderHistory();
    save();
  }
}

document.getElementById('prompt').addEventListener('keydown', function(event){
  if(event.key === 'Enter' && !event.shiftKey){
    event.preventDefault();
    sendMessage();
  }
});

loadSavedChats();
refreshExecutionReviews();
loadHealth();

