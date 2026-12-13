# ResolveAI Demo Video — Synchronized Voiceover Script

- **Video file:** `demo_walkthrough.mp4` (`1920x1080`, `30 fps`, `03:58` total duration, silent)
- **Speaking pace:** ~135 words per minute (natural, clear pace — pause briefly at each chapter cut)

---

## Chapter 1: Intro, Login & CollectPro Sandbox `[00:00 – 00:13]` (13s)
> "This is **ResolveAI**, an autonomous product and engineering agent platform. Let's sign in as Priya from Operations. Inside **Sandbox & Faults**, we see our live production sandbox **CollectPro**—with a dashboard mismatch against bank settlements and a paused WhatsApp template."

---

## Chapter 2: Scenario 1 — Ambiguous Bug to Autonomous PR & Human Merge `[00:13 – 01:14]` (61s)
- **`[00:13 – 00:29]` (Launch & Clarification):**
  > "First, Scenario 1: Priya reports an ambiguous bug—*'The collection dashboard is showing incorrect numbers.'* Instead of guessing or blindly creating a ticket, ResolveAI searches logs and business rules, then asks which date and baseline are off. Priya provides December 10th and the HDFC escrow MIS."
- **`[00:29 – 00:48]` (Investigation & Tool Trace):**
  > "Now ResolveAI reproduces the issue autonomously. Opening the tool trace, we see it querying the read-only database, inspecting `dashboard.py`, writing a failing reproduction test, patching the status filter to `SUCCESS` only per rule `BIZ-001`, running the full pytest suite, and opening a pull request."
- **`[00:48 – 01:14]` (RBAC Engineer Review & Requester Validation):**
  > "Because the AI can never merge to production, we switch personas to Arjun, an Engineer. He inspects the unified diff and test summary—21 passed, 0 failed—and clicks **Approve & Merge**. Finally, switching back to Priya, she validates the fix and confirms the case **Resolved**."

---

## Chapter 3: Scenario 3 — Incorrect Initial Classification `[01:14 – 01:32]` (18s)
> "Next, Scenario 3: Priya asks us to *'fix'* agents being blocked from calling customers after 7 PM. ResolveAI checks `config/settings.json`, dialer logs, and active compliance policy `COMP-001`, correctly reclassifies this as `config_operational` rather than a bug, and refuses to bypass the regulatory window."

---

## Chapter 4: Scenario 2 — Ambiguous Requirement to Structured PRD `[01:32 – 01:55]` (23s)
> "In Scenario 2, Priya asks for *'AI to improve agent productivity.'* ResolveAI avoids jumping straight to AI—first checking existing productivity telemetry and asking about the real bottleneck. Once Priya describes manual post-call wrap-up delays, ResolveAI explores non-AI alternatives and generates a versioned, implementation-ready PRD with measurable metrics."

---

## Chapter 5: Scenario 4 — Conflicting Stakeholder Requirements `[01:55 – 02:51]` (56s)
- **`[01:55 – 02:18]` (First Stakeholder Confirmation):**
  > "Scenario 4 demonstrates requirement conflict protection. Signing in as Vikram from Finance, he requests daily report exports and confirms CSV format with masked customer phone numbers. ResolveAI records this as an immutable **agreed** decision backed by his confirmation quote."
- **`[02:18 – 02:38]` (Contradiction Detected Without Overwriting):**
  > "Next, we add Ananya from Compliance and switch to her account. She demands unmasked phone numbers in Excel XLSX format. Instead of silently overwriting Vikram's requirement, ResolveAI preserves the agreed decision and flags a formal **Conflict**."
- **`[02:38 – 02:51]` (PM Resolution):**
  > "Finally, switching to Rohan, the Product Manager, he reviews both options in the **PRD & Conflicts** tab and resolves the conflict cleanly with full auditability."

---

## Chapter 6: Scenario 5 — Failed Autonomous Resolution & Escalation `[02:51 – 03:14]` (23s)
> "In Scenario 5, customers aren't receiving WhatsApp reminders since December 9th. ResolveAI checks error logs and the `whatsapp_templates` table, finding both a code defect (`131026`) and an external operational block—Meta paused the template (`132015`). When a fix cannot ship cleanly on its own, ResolveAI escalates with a complete investigation report."

---

## Chapter 7: Knowledge Base & Admin Controls `[03:14 – 03:31]` (17s)
> "Under **Knowledge Base**, searching *'calling window'* shows how ResolveAI ranks active official policies like `COMP-001` above outdated 2024 memos. As Admin Kavita, **Sandbox & Faults** also provides live governance toggles and failure injection for LLM outages and test-runner crashes."

---

## Chapter 8: Observability, Proactive Follow-ups & AI Evaluations `[03:31 – 03:58]` (27s)
> "Finally, **Observability & Audit** tracks real-time LLM cost, token usage, latency, tool errors, and lets us trigger a **Proactive Follow-up Sweep** across stale approvals and blocked tickets. And in **AI Evaluations**, clicking **Run Deterministic Suite** verifies all 8 benchmark cases—passing 8 out of 8 with a 5 out of 5 score. Thanks for watching!"

---

## Quick Ways to Add Your Audio Track

1. **Windows Clipchamp (Built into Windows 11, easiest):**
   - Open **Clipchamp** → **Create a new video** → **Import media** → select `demo_walkthrough.mp4`.
   - Drag it onto the timeline → click **Record & create → Audio** (or **Voiceover**) and read the chapters above while watching the preview → **Export (1080p)**.
2. **Or record an `.mp3` / `.wav` separately and merge in 1 command with `ffmpeg`:**
   ```powershell
   ffmpeg -i demo_walkthrough.mp4 -i my_voiceover.mp3 -c:v copy -c:a aac -shortest demo_with_audio.mp4
   ```
