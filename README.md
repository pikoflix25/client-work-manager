# Client Work Manager — Skills with Hamid

A simple, clean PC app for social media managers. Your client data stays
on your own PC (`client_data.json`) — no login, no third-party CRM, so no
company can reach out to your clients.

## What's new in v2.0.0

- **Totally English, clean white design** — white background, black text,
  creative platform icons (Facebook / Instagram / TikTok / YouTube),
  big buttons, easy to use.
- **Smart To-Do list** — add today's tasks for any client and tick them
  when done. If a client's uploading is **not** done today, the app
  automatically creates an upload task and shows a **RED alert**
  ("Uploading pending") on that client. Uploading done = **GREEN**
  ("Uploading done").
- **Profile completeness rating** — fill the three main platform links
  (Facebook, Instagram, TikTok) and the profile shows **100% complete**
  with a progress bar. YouTube is shown as a bonus icon.
- **Dashboard** — client cards with WhatsApp, platform icons, profile %,
  red/green status and today's progress, plus stats on top
  (Total Clients, Uploads Today, Tasks Done, Pending Alerts).
- **30-day To-Do Planner** — full month calendar. Click any day to see
  and add that day's tasks, posts/reels count, ad and report ticks.
- **Calendar date picker** — click the calendar button wherever a date
  is needed.
- **Reports** — weekly/monthly totals with a copy-paste English summary
  for WhatsApp, CSV export for Google Sheets, Open Google Sheet button.
- **Auto-update** — the app checks GitHub for a new version and shows an
  update banner at the top. One click downloads the new version as
  `ClientWorkManager_v<version>.exe`.

## How to use (daily, 2 minutes)

1. Open the app. The **Dashboard** shows every client: green = today's
   uploading done, red = pending.
2. Go to **To-Do Planner**, tick the upload task (or add your own tasks)
   and save posts/reels count.
3. At week/month end, open **Reports**, generate, copy the summary and
   send it to the client on WhatsApp.

## Install

Download `ClientWorkManager.exe` from the latest GitHub release and
double-click. No Python needed. Keep `client_data.json` next to the app —
that file is your data and your backup.

Source mode: Python 3.11+, then `python app.py`
(or double-click `Run_ClientWorkManager.bat`).

## Updating

When a new version is released, a gold banner appears at the top of the
app: **Update Now**. Click it, the new version downloads next to the app,
then close the old app and run the new file. Keep `client_data.json`
next to the new app so your data stays safe.

---
Hamid Raza (Skills with Hamid) — 03213420224
