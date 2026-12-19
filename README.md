# Client Work Manager — Skills with Hamid

A simple, clean PC app for social media managers. Your client data stays
on your own PC in a fixed safe folder
(`%APPDATA%\ClientWorkManager\client_data.json` on Windows) — no login,
no third-party CRM, so no company can reach out to your clients.

## What's new in v2.2.0

- **Platform-wise posting ticks** — in the To-Do Planner day panel, tick
  exactly what you uploaded on each platform: Facebook, Instagram,
  TikTok, YouTube and LinkedIn, each with **Reel / Image / Carousel**
  checkboxes. Any tick today turns the client **GREEN**; no tick keeps
  the **RED** uploading-pending alert. Reports now count reels, images
  and carousels per platform, with a platform breakdown in the summary.
- **LinkedIn** link field added to client profiles (bonus icon;
  100% profile still = Facebook + Instagram + TikTok).
- **Creative calendar** — modern month grid with soft colours, today
  ring, selected day filled, status dots; date-picker popup redesigned
  the same way.
- **Proper platform icons** — brand-style drawn icons (Facebook,
  Instagram camera, TikTok note, YouTube play, LinkedIn "in"), filled
  in brand colour when the link is saved, soft grey when missing.
- **Compact "Your Data" popup** — backup/restore/export/import moved
  into one small sidebar button, so the sidebar stays clean.
- **Crisp contact footer** — name and number in a clear footer card,
  plus high-DPI sharp rendering on Windows.

## What's new in v2.1.0

- **Data can never be lost on update** — data now lives in a fixed
  per-user folder (`%APPDATA%\ClientWorkManager` on Windows), NOT next to
  the EXE. Download the new version anywhere (Downloads, Desktop, USB):
  it always shows the same clients. Old data found next to the old EXE is
  automatically copied into the safe folder on first run.
- **Automatic backups** — one backup every day in
  `AppData\ClientWorkManager\backups` (last 10 kept), plus sidebar
  buttons: **Backup Data**, **Restore Backup**, **Export Backup File**
  (one JSON file to keep in Google Drive / move to another PC),
  **Import Backup File**, and **Open Data Folder**.
- **Design polish** — bigger creative checkboxes with green tick, modern
  buttons with hover effect, cleaner spacing.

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
double-click. No Python needed. The EXE can live anywhere — your data is
saved separately in `%APPDATA%\ClientWorkManager`, so replacing the EXE
never deletes your clients.

Source mode: Python 3.11+, then `python app.py`
(or double-click `Run_ClientWorkManager.bat`).

## Updating

When a new version is released, a gold banner appears at the top of the
app: **Update Now**. Click it, the new version downloads, then close the
old app and run the new file. Your data stays safe in the AppData folder
and appears automatically — nothing to copy, nothing to move.

Note on Gmail/Google sync: this version does not log in with Gmail.
Automatic Google Sheet sync needs a Google OAuth app setup (separate
step). Until then, use **Export Backup File** to keep a copy in Google
Drive, and CSV export + Open Google Sheet for reports.

---
Hamid Raza (Skills with Hamid) — 03213420224
