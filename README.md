# 3 Core Agent OS v1.1 — Muhammad's AI agents on his own computer

## Install (2 minutes)
1. Unzip this folder anywhere.
2. Double-click **INSTALL-ON-D.bat** — installs to `D:\3CoreAgents` (C: is never touched).
3. Double-click `D:\3CoreAgents\START-3CORE-AGENTS.bat`.
4. Dashboard opens at http://127.0.0.1:8790 — keep the black window open; closing it stops the agents.

Python is the only requirement (already on your PC). No pip installs, no extra charges.

## How it works
- **Agents understand your task first** — the dashboard shows "Understood: …"
  before/with the result. Say it your way, English or Roman Urdu:
  `ye file copy kar do "D:\a.mp4" se "D:\Backup" mein`, `Ahmed ko jawab do ke
  file aaj raat bhej dunga`, `teen naye raw agents banao`.
  If something is missing (e.g. where to copy), the agent **asks instead of guessing**.
- **5 raw agents** are always waiting for their first task.
- You type a task → the Commander gives it to a raw agent → that agent becomes
  trained (File Agent, Reply Agent…) → **a fresh raw agent is created automatically**
  so the pool never empties.
- `create 3 raw agents` grows the pool any time.
- Every task, result and log is saved in `D:\3CoreAgents\data` and survives restarts.

## Tasks that work right now (no brain connection needed)
- `copy "D:\Videos\ep1.mp4" to "D:\Backup"` — copied + size/hash verified
- `move "D:\a.txt" to "D:\Folder"` — asks your approval first (your policy, changeable)
- `list files in "D:\Videos"` · `find ep1 in "D:\Videos"` · `zip "D:\Project"`
- `write file "D:\notes\hello.txt" saying Assalamualaikum`
- `reply to Ahmed saying I will send the file tonight` — draft saved, ready to send
- `create 3 raw agents`

File work is locked to **D:\ only** by default. To allow another folder, add it to
`allowed_roots` in `D:\3CoreAgents\data\config.json` yourself.

## Your permission policy (dashboard Settings)
`auto` = do it without asking · `ask` = wait for your Approve click · `never` = refuse.
Defaults: copy/write **auto**, move/send/run **ask**, delete **never**
(and even if enabled, delete only moves files to `data\trash`, never permanent).
This is *your* system on *your* PC — you set how much freedom your agents have.

## Connect the brain (9Router) — full understanding, smart replies, open-ended tasks
Without the brain, agents understand common task wordings (English + Roman Urdu)
with a built-in parser. **With your 9Router model connected, they understand like
a person** — any wording, context, and open-ended tasks. Understanding quality =
the model you connect; use your strongest 9Router model for the Commander.
Edit `D:\3CoreAgents\data\config.json` **on your PC only** (never send the key in chat):
```json
"llm": { "base_url": "http://127.0.0.1:PORT/v1", "model": "your-model-name", "api_key": "your-key" }
```
Restart the START bat. Dashboard will show "Brain: connected".

## Honest limits of v1
- Replies are **drafted**, not sent — actual sending needs a channel connected
  (WhatsApp spare number or email), which Bella will wire in v2 once you pick.
- Open-ended tasks need the 9Router brain connected; file tasks work without it.
- Agents run while the START window is open on your PC.
