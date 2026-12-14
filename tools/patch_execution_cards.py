from pathlib import Path
from datetime import datetime, timezone
import shutil

path = Path("app/src/main/assets/index.html")
source = path.read_text(encoding="utf-8")
candidate = source

def replace_once(old, new, label):
    global candidate
    count = candidate.count(old)
    if count != 1:
        raise SystemExit(f"STOP: {label}: expected 1 match, found {count}")
    candidate = candidate.replace(old, new, 1)

# 1. Add card styling.
replace_once(
    "</style>",
    """
.execution-review{align-self:stretch;max-width:100%;margin:12px 0;padding:15px;background:#202127;border:1px solid #596078;border-radius:16px;line-height:1.7;overflow-wrap:anywhere}
.execution-review h3{font-size:15px;margin:0 0 10px}
.execution-review .review-status{font-size:13px;color:#c5c8d8;margin:8px 0}
.execution-review .execution-reasons{font-size:12px;color:#e0c9a8;white-space:pre-wrap;margin-top:9px}
.execution-review button{background:#eee;color:#111;border:0;border-radius:10px;padding:12px 15px;font-weight:bold;width:100%;margin-top:10px}
.execution-review button:disabled{opacity:.5}
.execution-review .safe-note{font-size:12px;color:#a9c9ad;margin-top:10px}
</style>
""",
    "execution card CSS"
)

# 2. Render execution review cards separately.
replace_once(
    """    if(item.type === 'skill_review'){
      renderSkillReview(messages, item, index);
      return;
    }
""",
    """    if(item.type === 'skill_review'){
      renderSkillReview(messages, item, index);
      return;
    }
    if(item.type === 'execution_review'){
      renderExecutionReview(messages, item, index);
      return;
    }
""",
    "render dispatch"
)

# 3. Add safe rendering and approval functions.
anchor = "function renderSkillReview(container, item, index){"
functions = r"""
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

"""
replace_once(anchor, functions + anchor, "execution review functions")

# 4. Refresh task cards when opening a saved chat.
replace_once(
    """  document.getElementById('sidebar').style.display = 'none';
  render();
  renderHistory();
  save();
}

function deleteChat(id){""",
    """  document.getElementById('sidebar').style.display = 'none';
  render();
  renderHistory();
  save();
  refreshExecutionReviews();
}

function deleteChat(id){""",
    "open chat refresh"
)

# 5. Never send UI review cards to the AI as conversation messages.
replace_once(
    ".filter(x => x.type !== 'skill_review')",
    ".filter(x => x.type !== 'skill_review' && x.type !== 'execution_review')",
    "chat message filter"
)

# 6. Append returned task cards after the assistant response.
replace_once(
    """    addTextMessage('assistant', data.reply || 'لم يصل رد من المساعد.');
  }catch(e){""",
    """    addTextMessage('assistant', data.reply || 'لم يصل رد من المساعد.');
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
  }catch(e){""",
    "task card response"
)

# 7. Refresh current chat cards on initial app load too.
replace_once(
    """loadSavedChats();
""",
    """loadSavedChats();
refreshExecutionReviews();
""",
    "initial task refresh"
)

if candidate == source:
    raise SystemExit("STOP: No changes produced")

backup_dir = Path("backup")
backup_dir.mkdir(parents=True, exist_ok=True)
stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
backup = backup_dir / f"index-before-execution-cards-{stamp}.html"
shutil.copy2(path, backup)

path.write_text(candidate, encoding="utf-8")

check = path.read_text(encoding="utf-8")
required = [
    "function renderExecutionReview(",
    "function approveExecutionTask(",
    "function refreshExecutionReviews(",
    "type:'execution_review'",
    "x.type !== 'execution_review'"
]
for marker in required:
    if marker not in check:
        shutil.copy2(backup, path)
        raise SystemExit("PATCH ROLLED BACK: missing " + marker)

print("FRONTEND PATCH: PASS")
print("BACKUP:", backup)
print("EXECUTION REVIEW CARD: ADDED")
print("EXPLICIT APPROVAL UI: ADDED")
print("TASK STATE REFRESH: ADDED")
print("UI CARDS EXCLUDED FROM AI MESSAGES: PASS")
print("SKILL INSTALLATION FLOW: PRESERVED")
print("SKILL EXECUTION: NOT ENABLED")
