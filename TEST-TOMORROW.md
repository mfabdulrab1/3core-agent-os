# Tomorrow's test — 3 Core Agent OS v1.1 (5 minutes)

1. Unzip → double-click `INSTALL-ON-D.bat`
2. Double-click `D:\3CoreAgents\START-3CORE-AGENTS.bat` — keep the black window open.
   Dashboard: http://127.0.0.1:8790 — you should see **5 raw agents waiting**.
3. Give these tasks one by one in the dashboard:
   - `teen naye raw agents banao`
   - `write file "D:\AgentTest\hello.txt" saying Assalamualaikum, my agents are working`
   - `ye file copy kar do "D:\AgentTest\hello.txt" ko "D:\AgentTest\Backup" mein`
   - `Ahmed ko jawab do saying I will send the file tonight`
   - `move "D:\AgentTest\hello.txt" to "D:\AgentTest\Backup"` → should wait for your **Approve** click
4. Watch: raw agent takes task → shows **Understood:** → fresh raw agent appears.
5. Optional brain test: put your 9Router base_url/model/api_key into
   `D:\3CoreAgents\data\config.json` (on your PC only), restart START bat,
   click **Test brain (9Router)** in the dashboard.

Send Bella a dashboard screenshot, or the exact error text from the black window.
