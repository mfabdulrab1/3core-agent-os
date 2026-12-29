#!/usr/bin/env python3
"""
3 Core Agent OS v1.1 - Muhammad's local AI agent system for his Windows PC.
Stdlib only (no pip installs). Runs a local dashboard at http://127.0.0.1:8790

- Commander assigns every task to a RAW agent waiting for its first task
  (or an idle trained agent), then auto-creates a fresh raw agent so the
  pool never empties.
- Tools: file copy / move / list / search / zip / write text / draft reply.
- Brain: optional 9Router (OpenAI-compatible) configured LOCALLY in
  data/config.json - the key never leaves this computer.
- Permissions are Muhammad's policy, set in the dashboard or config:
  auto = do it, ask = wait for his Approve click, never = refuse.
  Defaults: copy/write auto, move/send/run ask, delete never.
  "Delete" (if he ever enables it) only moves files to data/trash.
- File work is restricted to allowed_roots (default D:\\ only; C: is
  off-limits unless Muhammad himself adds a folder in config).
"""
import hashlib, json, os, re, shutil, sys, threading, time, urllib.request, uuid, zipfile
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
HOME = Path(os.environ.get("AGENT_OS_HOME", APP_DIR.parent / "data"))
HOME.mkdir(parents=True, exist_ok=True)
(HOME / "agents").mkdir(exist_ok=True)
(HOME / "trash").mkdir(exist_ok=True)
CONFIG_PATH = HOME / "config.json"
STATE_PATH = HOME / "state.json"
LOCK = threading.RLock()

DEFAULT_CONFIG = {
    "pool_size": 5,
    "port": 8790,
    "allowed_roots": ["D:\\"] if os.name == "nt" else [str(HOME.parent)],
    "permissions": {
        "file_copy": "auto", "file_move": "ask", "file_delete": "never",
        "write_file": "auto", "send_message": "ask", "run_program": "ask",
    },
    "llm": {"base_url": "", "model": "", "api_key": ""},
    "reply_style": "Short, polite, clear. Sign as Muhammad only when asked.",
}

def load_config():
    if CONFIG_PATH.exists():
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            merged = json.loads(json.dumps(DEFAULT_CONFIG))
            for k, v in cfg.items():
                if isinstance(v, dict) and isinstance(merged.get(k), dict):
                    merged[k].update(v)
                else:
                    merged[k] = v
            return merged
        except Exception:
            # never silently destroy a config (it may hold his 9Router key)
            CONFIG_PATH.replace(HOME / f"config-corrupt-{datetime.now():%Y%m%d-%H%M%S}.json")
    CONFIG_PATH.write_text(json.dumps(DEFAULT_CONFIG, indent=2), encoding="utf-8")
    return json.loads(json.dumps(DEFAULT_CONFIG))

CONFIG = load_config()

def save_config():
    CONFIG_PATH.write_text(json.dumps(CONFIG, indent=2), encoding="utf-8")

def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def load_state():
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except Exception:
            STATE_PATH.replace(HOME / f"state-corrupt-{datetime.now():%Y%m%d-%H%M%S}.json")
    return {"agents": [], "tasks": [], "approvals": [], "logs": [], "counter": 0}

STATE = load_state()

def save_state():
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(STATE, indent=2), encoding="utf-8")
    tmp.replace(STATE_PATH)

def log(msg, agent=None):
    with LOCK:
        STATE["logs"].append({"at": now(), "agent": agent, "msg": msg})
        STATE["logs"] = STATE["logs"][-400:]
        save_state()
    print(f"[{now()}] {agent or 'Commander'}: {msg}", flush=True)

# ---------------------------------------------------------------- agents
def create_raw_agent():
    with LOCK:
        STATE["counter"] += 1
        n = STATE["counter"]
        agent = {
            "id": uuid.uuid4().hex[:8], "name": f"Agent-{n:03d}",
            "status": "raw", "specialty": "Raw - waiting for first task",
            "created_at": now(), "tasks_done": 0, "current_task": None,
        }
        (HOME / "agents" / agent["name"]).mkdir(parents=True, exist_ok=True)
        STATE["agents"].append(agent)
        save_state()
    log(f"Created raw {agent['name']} - waiting for its first task")
    return agent

def replenish_pool():
    with LOCK:
        raw = [a for a in STATE["agents"] if a["status"] == "raw"]
        need = int(CONFIG.get("pool_size", 5)) - len(raw)
    for _ in range(max(0, need)):
        create_raw_agent()

def pick_agent():
    """Reserve the agent atomically so parallel tasks never share one."""
    with LOCK:
        for status in ("raw", "idle"):
            for a in STATE["agents"]:
                if a["status"] == status:
                    a["_prev_status"] = status
                    a["status"] = "working"
                    save_state()
                    return a
    a = create_raw_agent()
    with LOCK:
        a["_prev_status"] = "raw"
        a["status"] = "working"
        save_state()
    return a

def release_agent(agent):
    with LOCK:
        agent["status"] = agent.pop("_prev_status", "idle")
        agent["current_task"] = None
        save_state()

# ---------------------------------------------------------------- safety
def path_allowed(p: Path) -> bool:
    try:
        rp = str(p.resolve()).lower()
    except Exception:
        rp = str(p).lower()
    for root in CONFIG.get("allowed_roots", []):
        r = str(Path(root)).lower().rstrip("\\/")
        if rp == r or rp.startswith(r + "\\") or rp.startswith(r + "/"):
            return True
    return False

def permission(action):
    return CONFIG.get("permissions", {}).get(action, "ask")

def sha256(p: Path):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

# ---------------------------------------------------------------- brain
def llm_chat(system, user):
    llm = CONFIG.get("llm", {})
    if not (llm.get("base_url") and llm.get("model")):
        return None
    url = llm["base_url"].rstrip("/") + "/chat/completions"
    body = json.dumps({
        "model": llm["model"],
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
    }).encode()
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json",
        **({"Authorization": "Bearer " + llm["api_key"]} if llm.get("api_key") else {}),
    })
    with urllib.request.urlopen(req, timeout=120) as r:
        data = json.loads(r.read().decode())
    return data["choices"][0]["message"]["content"].strip()

# ---------------------------------------------------------------- tasks
def extract_paths(text):
    """Quoted paths first; otherwise slice between drive/root starts so
    paths with spaces (D:\\My Videos\\ep 1.mp4) survive unquoted."""
    quoted = [q for q in re.findall(r'"([^"]+)"|\'([^\']+)\'', text)
              for q in [q[0] or q[1]] if "\\" in q or q.startswith("/")]
    if quoted:
        return quoted
    starts = [m.start() for m in re.finditer(r"(?<![\w])(?:[A-Za-z]:\\|/[A-Za-z])", text)]
    out = []
    for i, s in enumerate(starts):
        seg = text[s:starts[i + 1] if i + 1 < len(starts) else len(text)].strip(" ,;")
        seg = re.sub(r"\s+(to|ko|mein|main|par|please|kar do|kardo)\s*$", "", seg, flags=re.I)
        seg = re.sub(r"\s+(mein|main)\s+(kya kya hai|kya hai|files? dikhao)\s*$", "", seg, flags=re.I)
        out.append(seg.rstrip("."))
    return out

def specialty_for(kind):
    return {"file_copy": "File Agent", "file_move": "File Agent",
            "file_delete": "File Agent", "file_list": "File Agent",
            "file_search": "File Agent", "zip": "File Agent",
            "write_file": "Writer Agent", "reply": "Reply Agent",
            "create_agents": "Commander Helper", "general": "General Agent"}.get(kind, "General Agent")

def classify(text):
    """Offline understanding: English + Roman Urdu, many ways of saying it."""
    paths = extract_paths(text)
    t = text.lower()
    for p in paths:  # a folder named "Backup" must not trigger the copy verb
        t = t.replace(p.lower(), " ")
    t = re.sub(r'"[^"]*"', " ", t)
    if re.search(r"\b(create|make|add|spawn|banao|bana do|tayar karo)\b.*\b(raw\s+)?agents?\b", t) \
            or re.search(r"\bagents?\b.*\b(banao|bana do|create|make)\b", t):
        return "create_agents"
    if re.search(r"\b(delete|remove|trash|hata do|mita do|khatam kar do)\b", t):
        return "file_delete"
    if re.search(r"\b(move|shift|utha kar|wahan rakh do|transfer and delete)\b", t):
        return "file_move"
    if re.search(r"\b(copy|transfer|duplicate|backup|bhej do|bhejo|send file|copy kar do|dusri jagah rakh)\b", t):
        return "file_copy"
    if re.search(r"\b(zip|compress|archive)\b", t):
        return "zip"
    if re.search(r"\b(list|show|dikhao|what files|kya kya hai)\b", t) and (paths or "file" in t or "folder" in t):
        return "file_list"
    if re.search(r"\b(find|search|locate|dhundo|dhoondo|talash)\b", t):
        return "file_search"
    if re.search(r"\b(write|likho|create file|save .* to)\b", t) and paths:
        return "write_file"
    if re.search(r"\b(reply|respond|jawab|answer|draft|message kar|msg kar|keh do|bol do)\b", t):
        return "reply"
    return "general"

NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
                "seven": 7, "eight": 8, "nine": 9, "ten": 10,
                "ek": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5, "panch": 5}

def interpret(text):
    """
    UNDERSTANDING layer. With 9Router connected, the model reads the task
    like a person (any wording, English/Roman Urdu) and returns a plan.
    Without it, the offline parser above does its best.
    Plan: {kind, paths, count, message, understood, missing}
    """
    plan = {"kind": classify(text), "paths": extract_paths(text), "count": None,
            "message": None, "understood": "", "missing": ""}
    try:
        raw = llm_chat(
            "You interpret tasks for Muhammad's local computer agents. "
            "Reply with ONLY JSON, no markdown: "
            '{"kind":"file_copy|file_move|file_delete|file_list|file_search|zip|'
            'write_file|reply|create_agents|general","paths":["..."],"count":null,'
            '"message":"reply text or file content or null",'
            '"understood":"one short sentence: what Muhammad wants",'
            '"missing":"what info is missing to do it, or empty string"} '
            "Keep Windows paths exactly as written. If he speaks Roman Urdu, "
            "understand it the same. Never invent a path he did not give.",
            text)
    except Exception as e:
        raw = None
        log(f"9Router understanding failed, using offline parser: {e}")
    if raw:
        try:
            j = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
            if j.get("kind") in ("file_copy", "file_move", "file_delete", "file_list",
                                 "file_search", "zip", "write_file", "reply",
                                 "create_agents", "general"):
                plan.update({k: j.get(k) for k in plan
                             if k != "paths" and j.get(k) not in (None, "", [])})
                # Safety: the brain may only use paths Muhammad actually wrote,
                # never invent a file to copy/move/delete.
                norm_text = text.lower().replace("/", "\\")
                plan["paths"] = [p for p in (j.get("paths") or [])
                                 if str(p).lower().replace("/", "\\") in norm_text] \
                    or plan["paths"]
        except Exception:
            pass
    # fill gaps / ask instead of guessing
    if plan["kind"] == "create_agents" and not plan["count"]:
        m = re.search(r"(\d+)", text)
        if m:
            plan["count"] = int(m.group(1))
        else:
            for w, n in NUMBER_WORDS.items():
                if re.search(rf"\b{w}\b", text.lower()):
                    plan["count"] = n
                    break
            plan["count"] = plan["count"] or 1
    if plan["kind"] in ("file_copy", "file_move") and len(plan["paths"]) < 2 and not plan["missing"]:
        plan["missing"] = ("which file, and where should it go? "
                           'Example: copy "D:\\Videos\\ep1.mp4" to "D:\\Backup"')
    if plan["kind"] in ("file_delete", "file_list", "zip", "write_file") \
            and not plan["paths"] and not plan["missing"]:
        plan["missing"] = 'the exact file/folder path, e.g. "D:\\Videos\\ep1.mp4"'
    if not plan["understood"]:
        plan["understood"] = {
            "file_copy": "Copy a file/folder to another place",
            "file_move": "Move a file/folder to another place",
            "file_delete": "Delete a file (policy-controlled)",
            "file_list": "Show what is inside a folder",
            "file_search": "Find a file",
            "zip": "Zip a file/folder",
            "write_file": "Write a text file",
            "reply": "Draft a reply on your behalf",
            "create_agents": f"Create {plan['count'] or 1} raw agent(s)",
            "general": "General task (needs the 9Router brain for full understanding)",
        }[plan["kind"]]
    return plan

PERMISSION_FOR = {"file_copy": "file_copy", "file_move": "file_move",
                  "file_delete": "file_delete", "write_file": "write_file"}

def backup_existing(dst: Path):
    """Never silently overwrite Muhammad's file: keep a timestamped backup."""
    if dst.is_file():
        bak = dst.with_name(f"{dst.name}.bak-{datetime.now():%Y%m%d-%H%M%S}")
        shutil.move(str(dst), str(bak))
        return f" | previous file kept as {bak.name}"
    return ""

def do_file_op(kind, text, plan=None):
    raw_paths = (plan or {}).get("paths") or extract_paths(text)
    paths = [Path(p) for p in raw_paths]
    for p in paths:
        if not path_allowed(p):
            return f"Refused: {p} is outside your allowed folders {CONFIG['allowed_roots']}. Add the folder in data/config.json if you want me to work there."
    if kind in ("file_copy", "file_move"):
        src, dst = paths[0], paths[1]
        if not src.exists():
            return f"Source not found: {src}"
        if dst.is_dir() or str(dst).endswith(("\\", "/")) or not dst.suffix:
            dst.mkdir(parents=True, exist_ok=True)
            dst = dst / src.name
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
        if src.resolve() == dst.resolve() if dst.exists() else False:
            return "Source and destination are the same file - nothing to do."
        if src.is_dir():
            if kind == "file_copy":
                shutil.copytree(src, dst, dirs_exist_ok=True)
                return f"Copied folder {src} -> {dst} (merged into existing folder if present)"
            if dst.exists():
                dst = dst.with_name(f"{dst.name}-{datetime.now():%Y%m%d-%H%M%S}")
            shutil.move(str(src), str(dst))
            return f"Moved folder {src} -> {dst}"
        size_before = src.stat().st_size
        note = backup_existing(dst)
        if kind == "file_copy":
            shutil.copy2(src, dst)
            ok = sha256(dst) == sha256(src)
        else:
            shutil.move(str(src), str(dst))
            ok = dst.exists() and dst.stat().st_size == size_before and not src.exists()
        return (f"{'Copied' if kind=='file_copy' else 'Moved'} {src.name} "
                f"({dst.stat().st_size:,} bytes) -> {dst} | verified: {'YES' if ok else 'CHECK'}{note}")
    if kind == "file_delete":
        src = paths[0]
        if not src.exists():
            return f"Not found: {src}"
        dest = HOME / "trash" / f"{datetime.now():%Y%m%d-%H%M%S}-{src.name}"
        shutil.move(str(src), str(dest))
        return f"Moved to Agent OS trash (not permanently deleted): {src} -> {dest}"
    if kind == "file_list":
        folder = paths[0]
        if not folder.is_dir():
            return f"Not a folder: {folder}"
        items = sorted(folder.iterdir(), key=lambda x: x.name.lower())[:200]
        lines = [f"{'[folder]' if i.is_dir() else f'{i.stat().st_size:>12,} B'}  {i.name}" for i in items]
        return f"{len(items)} items in {folder}:\n" + "\n".join(lines)
    if kind == "file_search":
        m = re.search(r"(?:find|search|locate)(?:\s+file)?\s+(.+?)(?:\s+in\s+|\s*$)", text, re.I)
        term = (m.group(1).strip(" \"'") if m else "")
        root = paths[0] if paths else Path(CONFIG["allowed_roots"][0])
        if not path_allowed(root):
            return f"Refused: {root} is outside your allowed folders."
        hits, deadline, partial = [], time.time() + 30, False
        for dirpath, dirnames, filenames in os.walk(root):
            if time.time() > deadline:
                partial = True
                break
            dirnames[:] = [d for d in dirnames
                           if d not in ("$RECYCLE.BIN", "System Volume Information")
                           and Path(dirpath, d) != HOME]
            for fn in filenames:
                if term.lower() in fn.lower():
                    hits.append(str(Path(dirpath) / fn))
                    if len(hits) >= 100:
                        break
            if len(hits) >= 100:
                break
        return (f"Found {len(hits)} match(es) for '{term}' under {root}"
                f"{' (stopped after 30s - narrow the folder to search deeper)' if partial else ''}:\n"
                + "\n".join(hits))
    if kind == "zip":
        src = paths[0]
        if not src.exists():
            return f"Not found: {src}"
        dst = paths[1] if len(paths) > 1 else src.with_suffix(".zip")
        if not path_allowed(dst):
            return f"Refused: {dst} is outside your allowed folders."
        note = backup_existing(dst)
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
            if src.is_dir():
                for f in src.rglob("*"):
                    if f.is_file():
                        z.write(f, f.relative_to(src.parent))
            else:
                z.write(src, src.name)
        return f"Zipped {src} -> {dst} ({dst.stat().st_size:,} bytes){note}"
    if kind == "write_file":
        dst = paths[0]
        m = re.search(r"(?:saying|with text|content:?)\s+(.+)$", text, re.I | re.S)
        content = (plan or {}).get("message") or (m.group(1).strip() if m else "")
        if not content:
            content = llm_chat("Write the requested file content only, no commentary.", text) or ""
        if not content:
            return "Tell me the text, e.g. write file D:\\notes\\hello.txt saying Assalamualaikum"
        dst.parent.mkdir(parents=True, exist_ok=True)
        note = backup_existing(dst)
        dst.write_text(content, encoding="utf-8")
        return f"Wrote {len(content)} characters -> {dst}{note}"
    return "Unknown file operation."

def do_reply(text, plan=None):
    draft = None
    try:
        draft = llm_chat(
            "You draft replies on Muhammad's behalf. Style: " + CONFIG.get("reply_style", "")
            + " Output ONLY the reply text, ready to send.",
            text)
    except Exception as e:
        draft = None
        log(f"9Router reply draft failed: {e}")
    if not draft:
        m = (re.search(r"\bsaying\s+(.+)$", text, re.I | re.S)
             or re.search(r"\b(?:tell (?:him|her|them)|keh do|bol do)\s+(.+)$", text, re.I | re.S)
             or re.search(r"\breply:?\s+(.+)$", text, re.I | re.S))
        core = (plan or {}).get("message") or (m.group(1).strip() if m else text)
        draft = core[0].upper() + core[1:] if core else core
        note = "\n\n[Draft made without 9Router - connect it in data/config.json for smart replies. Not sent: sending needs a connected channel + your approval policy.]"
    else:
        note = "\n\n[Draft only - not sent. Sending needs a connected channel (WhatsApp/email) + your approval policy.]"
    out = HOME / "agents" / "reply-drafts"
    out.mkdir(exist_ok=True)
    f = out / f"reply-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}.txt"
    f.write_text(draft, encoding="utf-8")
    return f"Reply draft saved to {f}:\n\n{draft}{note}"

def execute_task(task):
    kind, text = task["kind"], task["text"]
    plan = task.get("plan") or {}
    if kind == "create_agents":
        n = min(int(plan.get("count") or 1), 50)
        made = [create_raw_agent()["name"] for _ in range(n)]
        return f"Created {n} raw agent(s): {', '.join(made)} - all waiting for their first task."
    if kind in ("file_copy", "file_move", "file_delete", "file_list", "file_search", "zip", "write_file"):
        return do_file_op(kind, text, plan)
    if kind == "reply":
        return do_reply(text, plan)
    # general task: use the brain if connected
    try:
        answer = llm_chat(
            "You are one of Muhammad's local AI agents on his Windows PC. "
            "Do the task if it is text work; if it needs computer actions you cannot "
            "take, give exact steps and say what you need. Be brief and concrete.",
            text)
    except Exception as e:
        answer = None
        log(f"9Router general task failed: {e}")
    if answer:
        return answer
    return ("I recorded this task, but my brain (9Router) is not connected yet, so I "
            "cannot do open-ended tasks. Connect it locally in data/config.json "
            "(base_url, model, api_key - key stays on this PC). File tasks and "
            "reply drafts work without it.")

def run_task(task_id):
    with LOCK:
        task = next(t for t in STATE["tasks"] if t["id"] == task_id)
        agent = next(a for a in STATE["agents"] if a["id"] == task["agent_id"])
        task["status"] = "working"
        agent["status"] = "working"
        agent["current_task"] = task["text"]
        if agent["specialty"].startswith("Raw"):
            agent["specialty"] = specialty_for(task["kind"])
        save_state()
    log(f"Started: {task['text'][:120]}", agent["name"])
    replenish_pool()  # a raw agent was used -> grow a fresh one
    try:
        result = execute_task(task)
        status = "done"
    except Exception as e:
        result, status = f"Failed: {e}", "failed"
    with LOCK:
        task["status"], task["result"], task["finished_at"] = status, result, now()
        agent["status"], agent["current_task"] = "idle", None
        agent.pop("_prev_status", None)
        agent["tasks_done"] += 1
        save_state()
    log(f"{status}: {result[:160]}", agent["name"])

def submit_task(text):
    text = text.strip()
    plan = interpret(text)          # understanding first, then assignment
    kind = plan["kind"]
    if plan.get("missing"):
        task = {"id": uuid.uuid4().hex[:8], "text": text, "kind": kind, "plan": plan,
                "agent_id": None, "agent": "Commander",
                "status": "needs_info",
                "result": f"I understood: {plan['understood']}. But I need one thing: {plan['missing']}",
                "created_at": now(), "finished_at": now()}
        with LOCK:
            STATE["tasks"].append(task)
            save_state()
        log(f"Needs info: {text[:120]} -> {plan['missing']}")
        return task
    agent = pick_agent()
    task = {"id": uuid.uuid4().hex[:8], "text": text, "kind": kind, "plan": plan,
            "agent_id": agent["id"], "agent": agent["name"],
            "status": "queued", "result": "", "created_at": now(), "finished_at": None}
    perm_key = PERMISSION_FOR.get(kind)
    perm = permission(perm_key) if perm_key else "auto"
    with LOCK:
        STATE["tasks"].append(task)
        if perm == "never":
            task["status"] = "refused"
            task["result"] = (f"Refused by your policy: {perm_key} is set to 'never'. "
                              "Change it in the dashboard Settings if you want this allowed.")
            task["finished_at"] = now()
        elif perm == "ask":
            task["status"] = "waiting_approval"
            STATE["approvals"].append({"id": uuid.uuid4().hex[:8], "task_id": task["id"],
                                        "text": text, "agent": agent["name"], "at": now()})
        save_state()
    log(f"Task assigned to {agent['name']} ({kind}, policy={perm}): {text[:120]}")
    if task["status"] == "refused":
        release_agent(agent)
    else:
        replenish_pool()  # reserved raw agent -> grow its replacement now
    if task["status"] == "queued":
        threading.Thread(target=run_task, args=(task["id"],), daemon=True).start()
    return task

def decide_approval(approval_id, approved):
    with LOCK:
        ap = next((a for a in STATE["approvals"] if a["id"] == approval_id), None)
        if not ap:
            return False
        STATE["approvals"].remove(ap)
        task = next(t for t in STATE["tasks"] if t["id"] == ap["task_id"])
        if not approved:
            task["status"], task["result"], task["finished_at"] = "rejected", "Rejected by Muhammad.", now()
            agent = next((a for a in STATE["agents"] if a["id"] == task["agent_id"]), None)
            if agent:
                agent["status"] = "raw" if agent["tasks_done"] == 0 else "idle"
                agent["current_task"] = None
                agent.pop("_prev_status", None)
        save_state()
    log(f"Approval {'GRANTED' if approved else 'REJECTED'}: {ap['text'][:120]}")
    if approved:
        threading.Thread(target=run_task, args=(task["id"],), daemon=True).start()
    return True

# ---------------------------------------------------------------- dashboard
DASHBOARD = r"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>3 Core Agent OS</title>
<style>
body{background:#0b1220;color:#e8eef7;font-family:Segoe UI,Arial,sans-serif;margin:0;padding:20px}
h1{color:#f5c542;margin:0 0 4px}.sub{color:#93a4bb;margin-bottom:16px}
.card{background:#131e33;border:1px solid #24365a;border-radius:12px;padding:14px;margin-bottom:14px}
textarea{width:100%;height:64px;background:#0b1220;color:#fff;border:1px solid #35507f;border-radius:8px;padding:10px;box-sizing:border-box}
button{background:#f5c542;color:#111;border:0;border-radius:8px;padding:10px 18px;font-weight:700;cursor:pointer}
button.ghost{background:#24365a;color:#e8eef7}button.no{background:#7a2733;color:#fff}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:10px}
.agent{background:#0f1930;border:1px solid #24365a;border-radius:10px;padding:12px}
.raw{border-color:#f5c542}.working{border-color:#39d98a}
.badge{font-size:11px;padding:2px 8px;border-radius:20px;background:#24365a}
pre{white-space:pre-wrap;word-break:break-word;background:#0b1220;padding:10px;border-radius:8px;max-height:300px;overflow:auto}
select{background:#0b1220;color:#fff;border:1px solid #35507f;border-radius:6px;padding:4px}
small{color:#93a4bb}
</style></head><body>
<h1>3 Core Agent OS <small>v1.1</small></h1><div class="sub">Your agents on this computer. Give a task - a raw agent takes it, a fresh raw agent grows in its place.</div>
<div class="card"><b>Give a task</b><br><br>
<textarea id="task" placeholder='Examples: copy "D:\Videos\ep1.mp4" to "D:\Backup"  |  reply to Ahmed saying I will send the file tonight  |  create 3 raw agents  |  list files in "D:\Videos"'></textarea><br><br>
<button onclick="send()">Assign task</button> <button class="ghost" onclick="makeRaw()">+ Create raw agent</button>
<button class="ghost" onclick="testBrain()">Test brain (9Router)</button>
<span id="msg"></span></div>
<div class="card" id="approvals" style="display:none"><b>Waiting for your approval</b><div id="aplist"></div></div>
<div class="card"><b>Agents</b> <small id="counts"></small><div class="grid" id="agents" style="margin-top:10px"></div></div>
<div class="card"><b>Tasks</b><div id="tasks"></div></div>
<div class="card"><b>Your permission policy</b> <small>auto = do it without asking, ask = wait for your Approve click, never = refuse</small><div id="settings" style="margin-top:10px"></div></div>
<div class="card"><b>Live log</b><pre id="logs"></pre></div>
<script>
async function api(p,m,b){let r=await fetch(p,{method:m||'GET',headers:{'Content-Type':'application/json'},body:b?JSON.stringify(b):undefined});return r.json()}
async function send(){let t=document.getElementById('task').value.trim();if(!t)return;
 let r=await api('/api/task','POST',{text:t});document.getElementById('task').value='';
 document.getElementById('msg').textContent=' Assigned to '+r.agent+' ('+r.status+')';refresh()}
async function makeRaw(){await api('/api/agents/create','POST',{count:1});refresh()}
async function decide(id,ok){await api('/api/approvals/'+id,'POST',{approved:ok});refresh()}
async function setPerm(k,v){await api('/api/settings','POST',{permissions:{[k]:v}});refresh()}
async function testBrain(){document.getElementById('msg').textContent=' Testing brain...';
 let r=await api('/api/brain/test','POST',{});document.getElementById('msg').textContent=' '+r.message}
async function setPool(v){await api('/api/settings','POST',{pool_size:parseInt(v)});refresh()}
function esc(s){return (s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;')}
async function refresh(){let s=await api('/api/state');
 let raw=s.agents.filter(a=>a.status=='raw').length,work=s.agents.filter(a=>a.status=='working').length;
 document.getElementById('counts').textContent='- '+s.agents.length+' total, '+raw+' raw waiting, '+work+' working. Brain (9Router): '+(s.brain?'connected':'not connected yet');
 document.getElementById('agents').innerHTML=s.agents.map(a=>'<div class="agent '+a.status+'"><b>'+a.name+'</b> <span class="badge">'+a.status+'</span><br><small>'+esc(a.specialty)+'<br>Tasks done: '+a.tasks_done+(a.current_task?'<br>Now: '+esc(a.current_task):'')+'</small></div>').join('');
 let ap=document.getElementById('approvals');ap.style.display=s.approvals.length?'block':'none';
 document.getElementById('aplist').innerHTML=s.approvals.map(a=>'<p>'+esc(a.agent)+': '+esc(a.text)+' <button onclick="decide(\''+a.id+'\',true)">Approve</button> <button class="no" onclick="decide(\''+a.id+'\',false)">Reject</button></p>').join('');
 document.getElementById('tasks').innerHTML=s.tasks.slice(-15).reverse().map(t=>'<p><b>'+t.agent+'</b> <span class="badge">'+t.status+'</span> '+esc(t.text)+((t.plan&&t.plan.understood)?'<br><small>Understood: '+esc(t.plan.understood)+'</small>':'')+(t.result?'<pre>'+esc(t.result)+'</pre>':'')+'</p>').join('')||'<small>No tasks yet.</small>';
 document.getElementById('settings').innerHTML='Raw agents always waiting: <select onchange="setPool(this.value)">'+[3,5,8,10].map(o=>'<option '+(o==s.pool_size?'selected':'')+'>'+o+'</option>').join('')+'</select><br><br>'+Object.entries(s.permissions).map(([k,v])=>k+': <select onchange="setPerm(\''+k+'\',this.value)">'+['auto','ask','never'].map(o=>'<option '+(o==v?'selected':'')+'>'+o+'</option>').join('')+'</select> &nbsp;').join('');
 document.getElementById('logs').textContent=s.logs.slice(-40).map(l=>l.at+'  '+(l.agent||'Commander')+': '+l.msg).join('\n');}
refresh();setInterval(refresh,2500);
</script></body></html>"""

class Handler(BaseHTTPRequestHandler):
    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            body = DASHBOARD.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/state":
            with LOCK:
                self._json({
                    "agents": STATE["agents"], "tasks": STATE["tasks"][-50:],
                    "approvals": STATE["approvals"], "logs": STATE["logs"][-100:],
                    "permissions": CONFIG["permissions"],
                    "pool_size": CONFIG.get("pool_size", 5),
                    "brain": bool(CONFIG["llm"].get("base_url") and CONFIG["llm"].get("model")),
                })
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            data = {}
        if self.path == "/api/brain/test":
            if not (CONFIG["llm"].get("base_url") and CONFIG["llm"].get("model")):
                self._json({"ok": False, "message": "Brain not connected yet - set base_url/model/api_key in data/config.json, then restart."})
            else:
                try:
                    reply = llm_chat("Reply with exactly: BRAIN OK", "ping")
                    self._json({"ok": True, "message": f"Brain connected ({CONFIG['llm']['model']}): {reply}"})
                except Exception as e:
                    self._json({"ok": False, "message": f"Brain test failed: {e}"})
        elif self.path == "/api/task":
            self._json(submit_task(data.get("text", "")))
        elif self.path == "/api/agents/create":
            n = min(int(data.get("count", 1)), 50)
            self._json({"created": [create_raw_agent()["name"] for _ in range(n)]})
        elif self.path.startswith("/api/approvals/"):
            ok = decide_approval(self.path.rsplit("/", 1)[1], bool(data.get("approved")))
            self._json({"ok": ok})
        elif self.path == "/api/settings":
            with LOCK:
                if "permissions" in data:
                    CONFIG["permissions"].update(data["permissions"])
                if "pool_size" in data:
                    CONFIG["pool_size"] = int(data["pool_size"])
                save_config()
            replenish_pool()
            self._json({"ok": True, "permissions": CONFIG["permissions"]})
        else:
            self._json({"error": "not found"}, 404)

    def log_message(self, *args):
        pass

def main():
    replenish_pool()
    port = int(CONFIG.get("port", 8790))
    print(f"3 Core Agent OS running: http://127.0.0.1:{port}")
    print(f"Data folder: {HOME}")
    print("Keep this window open. Press Ctrl+C to stop all agents.")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()

if __name__ == "__main__":
    main()
