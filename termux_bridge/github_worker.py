import base64,json,os,platform,subprocess,sys,time
from pathlib import Path
from urllib.parse import quote

REPO=os.getenv("RA7IM_BRIDGE_REPO","m48259934-cpu/RA7IM-Android")
BRANCH=os.getenv("RA7IM_BRIDGE_BRANCH","feature/termux-bridge")
ROOT=Path(os.getenv("RA7IM_PROJECT_ROOT",Path(__file__).resolve().parents[1])).resolve()
API=f"repos/{REPO}/contents"

def api(path,method="GET",fields=None):
    cmd=["gh","api",path,"--method",method]
    for k,v in (fields or {}).items(): cmd += ["-f",f"{k}={v}"]
    p=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True,timeout=60)
    if p.returncode: raise RuntimeError(p.stderr[-1500:])
    return json.loads(p.stdout) if p.stdout.strip() else {}

def read_remote(path):
    x=api(f"{API}/{quote(path,safe='/')}?ref={quote(BRANCH)}")
    return base64.b64decode(x["content"]).decode()

def write_remote(path,text,message):
    endpoint=f"{API}/{quote(path,safe='/')}"
    fields={"message":message,"content":base64.b64encode(text.encode()).decode(),"branch":BRANCH}
    try: fields["sha"]=api(f"{endpoint}?ref={quote(BRANCH)}")["sha"]
    except RuntimeError as e:
        if "404" not in str(e): raise
    return api(endpoint,"PUT",fields)

def safe_path(value):
    p=(ROOT/value).resolve()
    if p!=ROOT and ROOT not in p.parents: raise ValueError("Path escapes project")
    if not value or any(x.startswith(".") for x in Path(value).parts): raise ValueError("Hidden path denied")
    return p

def apply_ocr_fix():
    server=safe_path("assistant/server.py")
    tests=safe_path("tests/test_document_extraction.py")
    source=server.read_text(encoding="utf-8")
    test_source=tests.read_text(encoding="utf-8")
    old="def _ocr_pdf_pages(data, page_indexes):\n    # OCR only scanned/near-empty PDF pages when Termux OCR tools are installed.\n"
    new=old+"    deadline = time.monotonic() + 60.0\n"
    if "deadline = time.monotonic() + 60.0" not in source:
        if source.count(old)!=1: raise ValueError("OCR function anchor not unique; no files changed")
        source=source.replace(old,new,1)
    loop_old = "        for page_index in page_indexes:\n            prefix = Path(temp_dir) / ('page-' + str(page_index + 1))\n            try:\n"
    loop_new = "        for page_index in page_indexes:\n            if time.monotonic() >= deadline:\n                break\n            prefix = Path(temp_dir) / ('page-' + str(page_index + 1))\n            try:\n"
    if "if time.monotonic() >= deadline:" not in source:
        if source.count(loop_old)!=1: raise ValueError("OCR loop anchor not unique; no files changed")
        source=source.replace(loop_old,loop_new,1)
    image_old = "                image_path = Path(str(prefix) + '.png')\n                if not image_path.is_file() or image_path.stat().st_size > 12 * 1024 * 1024:\n"
    image_new = "                image_path = Path(str(prefix) + '.png')\n                if time.monotonic() >= deadline:\n                    break\n                if not image_path.is_file() or image_path.stat().st_size > 12 * 1024 * 1024:\n"
    if "if time.monotonic() >= deadline:\n                    break" not in source:
        if source.count(image_old)!=1: raise ValueError("OCR image anchor not unique; no files changed")
        source=source.replace(image_old,image_new,1)
    test_marker="    def test_ocr_is_optional_when_system_tools_are_missing(self):\n        with patch('assistant.server.shutil.which', return_value=None):\n            self.assertEqual(_ocr_pdf_pages(b'%PDF-test', [0]), {})\n"
    additions="""

    def test_ocr_executes_pdf_conversion_and_tesseract(self):
        from pathlib import Path
        from subprocess import CompletedProcess
        def fake_run(command, **kwargs):
            if command[1:] == ['--list-langs']:
                return CompletedProcess(command, 0, stdout='List of available languages (1):\\neng\\n', stderr='')
            if command[0].endswith('pdftoppm'):
                Path(command[-1] + '.png').write_bytes(b'fake image')
                return CompletedProcess(command, 0, stdout=b'', stderr=b'')
            return CompletedProcess(command, 0, stdout='recognized text\\n', stderr='')
        with patch('assistant.server.shutil.which', side_effect=['/usr/bin/pdftoppm', '/usr/bin/tesseract']), \\
             patch('assistant.server.subprocess.run', side_effect=fake_run):
            self.assertEqual(_ocr_pdf_pages(b'%PDF-test', [0]), {0: 'recognized text'})

    def test_ocr_stops_when_global_deadline_is_exhausted(self):
        with patch('assistant.server.shutil.which', side_effect=['/usr/bin/pdftoppm', '/usr/bin/tesseract']), \\
             patch('assistant.server.time.monotonic', side_effect=[0.0, 61.0]), \\
             patch('assistant.server.subprocess.run', return_value=__import__('subprocess').CompletedProcess(['tesseract', '--list-langs'], 0, stdout='List of available languages (1):\\neng\\n', stderr='')) as run:
            self.assertEqual(_ocr_pdf_pages(b'%PDF-test', [0]), {})
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0][1:], ['--list-langs'])
"""
    if "def test_ocr_executes_pdf_conversion_and_tesseract" not in test_source:
        if test_source.count(test_marker)!=1: raise ValueError("OCR test anchor not unique; no files changed")
        test_source=test_source.replace(test_marker,test_marker+additions,1)
    tmp_server=server.with_name(server.name+".ra7im-tmp")
    tmp_tests=tests.with_name(tests.name+".ra7im-tmp")
    tmp_server.write_text(source,encoding="utf-8")
    tmp_tests.write_text(test_source,encoding="utf-8")
    os.replace(tmp_server,server)
    os.replace(tmp_tests,tests)
    return {"ok":True,"changed":["assistant/server.py","tests/test_document_extraction.py"],
            "deadline_seconds":60,"tests_added":2}

def execute(op,args):
    if op=="health": return {"ok":True,"python":sys.version.split()[0],"platform":platform.platform(),"root":str(ROOT)}
    if op=="apply_ocr_fix": return apply_ocr_fix()
    if op=="list_files":
        base=safe_path(args.get("directory","."))
        out=[]
        for p in sorted(base.rglob("*")):
            if p.is_symlink() or any(x.startswith(".") for x in p.relative_to(ROOT).parts): continue
            if p.is_file(): out.append({"path":str(p.relative_to(ROOT)),"size":p.stat().st_size})
            if len(out)>=300: break
        return {"ok":True,"files":out}
    if op=="read_file":
        p=safe_path(args.get("path",""))
        if p.is_symlink() or not p.is_file() or p.stat().st_size>1_000_000: raise ValueError("File missing, symlink, or too large")
        try:
            offset=args.get("offset",0)
            limit=args.get("limit",20000)
            if isinstance(offset,bool) or not isinstance(offset,int) or offset<0:
                raise ValueError("offset must be a non-negative integer")
            if isinstance(limit,bool) or not isinstance(limit,int) or not 1<=limit<=30000:
                raise ValueError("limit must be an integer from 1 to 30000")
        except (TypeError,ValueError):
            raise ValueError("Invalid read range: offset >= 0 and limit 1..30000 required")
        s=p.read_text(encoding="utf-8")
        if offset>len(s):
            raise ValueError("offset exceeds file length")
        end=min(len(s),offset+limit)
        return {"ok":True,"path":str(p.relative_to(ROOT)),"content":s[offset:end],
                "offset":offset,"next_offset":end,"total_chars":len(s),"eof":end>=len(s),
                "truncated":end<len(s)}
    commands={
      "git_status":(["git","status","--short","--branch"],ROOT),
      "git_last_commit":(["git","log","-1","--format=%H%n%cs%n%s"],ROOT),
      "python_syntax":([sys.executable,"-m","py_compile","assistant/server.py","tool/agent.py","tool/registry.py"],ROOT),
      "document_tests":([sys.executable,"-m","unittest","tests.test_document_extraction","-v"],ROOT),
      "frontend_build":(["npm","run","build"],ROOT/"ra7im-web")
    }
    if op not in commands: raise ValueError("Operation not allowlisted")
    cmd,cwd=commands[op]
    p=subprocess.run(cmd,cwd=cwd,capture_output=True,text=True,timeout=900)
    return {"ok":p.returncode==0,"returncode":p.returncode,"command":cmd,"output":(p.stdout+"\n"+p.stderr)[-18000:]}

def process(path):
    job=json.loads(read_remote(path)); jid=str(job.get("id",""))
    if not jid or len(jid)>80 or not all(c.isalnum() or c in "-_" for c in jid): raise ValueError("Invalid job id")
    result_path=f"termux_bridge/results/{jid}.json"
    try: api(f"{API}/{quote(result_path,safe='/')}?ref={quote(BRANCH)}"); return
    except RuntimeError as e:
        if "404" not in str(e): raise
    if job.get("approved") is not True: result={"job_id":jid,"status":"rejected","error":"approved=true required"}
    else:
        try: result={"job_id":jid,"status":"completed","result":execute(str(job.get("operation","")),job.get("args") or {})}
        except Exception as e: result={"job_id":jid,"status":"failed","error":f"{type(e).__name__}: {e}"}
    write_remote(result_path,json.dumps(result,ensure_ascii=False,indent=2),f"Termux bridge result {jid}")

def main():
    if subprocess.run(["gh","auth","status"],cwd=ROOT,capture_output=True).returncode:
        raise SystemExit("Authenticate GitHub CLI once with: gh auth login")
    print(f"RA7IM GitHub relay active: {REPO}@{BRANCH}",flush=True)
    while True:
        try:
            items=api(f"{API}/termux_bridge/jobs?ref={quote(BRANCH)}")
            for item in items if isinstance(items,list) else []:
                if item.get("type")=="file" and item.get("name","").endswith(".json"): process(item["path"])
        except Exception as e: print(f"Relay poll error: {type(e).__name__}: {e}",flush=True)
        time.sleep(max(10,int(os.getenv("RA7IM_BRIDGE_POLL_SECONDS","20"))))

if __name__=="__main__": main()
