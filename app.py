#!/usr/bin/env python3
"""
Client Work Manager v2 - Skills with Hamid
Simple, clean PC app for social media managers:
- Dashboard with client cards (platforms, profile %, red/green status)
- Smart To-Do list: add today's tasks, tick when done. If a client's
  uploading is not done today, the app auto-creates a task and shows a
  RED alert on that client. Uploading done = GREEN.
- 30-day planner calendar: click any day to see/add that day's tasks.
- Weekly / monthly reports with copy-paste English summary.
- CSV export for Google Sheets. Auto-update via GitHub Releases.

Data is saved in a fixed per-user folder so updates never lose it:
Windows %APPDATA%\\ClientWorkManager\\client_data.json (other systems:
~/ClientWorkManager). Wherever the EXE file is, it reads the same data.
No login, no third-party CRM - your client data stays on your PC.
"""

import calendar as calendar_mod
import csv
import json
import os
import shutil
import sys
import threading
import urllib.error
import urllib.request
import webbrowser
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def exe_dir():
    """Folder the app lives in (works for source mode and frozen EXE)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return BASE_DIR


def data_dir():
    """Fixed per-user data folder - same for every EXE location/version.

    CWM_DATA_DIR env var overrides (used by tests). On Windows this is
    %APPDATA%\\ClientWorkManager; elsewhere ~/ClientWorkManager.
    """
    override = os.environ.get("CWM_DATA_DIR")
    if override:
        return override
    appdata = os.environ.get("APPDATA")
    if appdata:
        return os.path.join(appdata, "ClientWorkManager")
    return os.path.join(os.path.expanduser("~"), "ClientWorkManager")


DATA_DIR = data_dir()
DATA_PATH = os.path.join(DATA_DIR, config.DATA_FILE)
BACKUP_DIR = os.path.join(DATA_DIR, "backups")
MAX_BACKUPS = 10


def ensure_data_file():
    """Create the data folder; migrate old next-to-EXE data if needed.

    Old versions kept client_data.json next to the EXE, so a new download
    in another folder started empty. If the fixed folder has no data yet
    but an old copy exists next to the EXE / in the working folder, copy
    it in (the old file is left untouched). Returns migrated-from path
    or None.
    """
    os.makedirs(DATA_DIR, exist_ok=True)
    if os.path.exists(DATA_PATH):
        return None
    seen = set()
    for folder in (exe_dir(), os.getcwd(), BASE_DIR):
        candidate = os.path.join(folder, config.DATA_FILE)
        if candidate in seen or os.path.abspath(candidate) == os.path.abspath(DATA_PATH):
            continue
        seen.add(candidate)
        if os.path.exists(candidate):
            try:
                shutil.copy2(candidate, DATA_PATH)
                return candidate
            except OSError:
                continue
    return None


MIGRATED_FROM = ensure_data_file()

CLIENT_FIELDS = [
    ("name", "Client Name"),
    ("whatsapp", "WhatsApp Number"),
    ("facebook", "Facebook Link"),
    ("instagram", "Instagram Link"),
    ("tiktok", "TikTok Link"),
    ("youtube", "YouTube Link"),
    ("linkedin", "LinkedIn Link"),
    ("package", "Package"),
    ("monthly_fee", "Monthly Fee (Rs)"),
    ("start_date", "Start Date"),
    ("notes", "Notes"),
]

# key, short label, full label, brand colour, is_main
PLATFORMS = [
    ("facebook", "f", "Facebook", "#1877f2", True),
    ("instagram", "IG", "Instagram", "#e1306c", True),
    ("tiktok", "TT", "TikTok", "#111111", True),
    ("youtube", "YT", "YouTube", "#ff0000", False),
    ("linkedin", "in", "LinkedIn", "#0a66c2", False),
]
# Content types ticked per platform per day
CONTENT_TYPES = [("reel", "Reel"), ("image", "Image"),
                 ("carousel", "Carousel")]
MAIN_PLATFORMS = [p[0] for p in PLATFORMS if p[4]]

AUTO_TASK_TITLE = "Upload content on social media"


# ---------------------------------------------------------------------------
# Data layer (no GUI here, so it can be tested headless)
# ---------------------------------------------------------------------------

def default_data():
    return {
        "clients": [
            {
                "id": 1,
                "name": "HS Zoox",
                "whatsapp": "",
                "facebook": "",
                "instagram": "",
                "tiktok": "",
                "youtube": "",
                "linkedin": "",
                "package": "Social Media Management",
                "monthly_fee": "",
                "start_date": "",
                "notes": "Daily uploading",
            }
        ],
        # daily_work: {"2026-12-19": {"1": {"posts": 1, "reels": 2,
        #              "ad_run": true, "report_sent": false, "notes": ""}}}
        "daily_work": {},
        # tasks: [{"id": 1, "client_id": 1, "date": "2026-12-19",
        #          "title": "...", "done": false, "auto": true}]
        "tasks": [],
        "next_client_id": 2,
        "next_task_id": 1,
    }


def normalize_data(data):
    """Fill missing keys so old/partial data files always load."""
    if not isinstance(data, dict):
        raise ValueError("Data file is not a Client Work Manager backup.")
    data.setdefault("clients", [])
    data.setdefault("daily_work", {})
    data.setdefault("tasks", [])
    for c in data["clients"]:
        for key, _label in CLIENT_FIELDS:
            c.setdefault(key, "")
    if "next_client_id" not in data:
        ids = [c.get("id", 0) for c in data["clients"]]
        data["next_client_id"] = (max(ids) + 1) if ids else 1
    if "next_task_id" not in data:
        ids = [t.get("id", 0) for t in data["tasks"]]
        data["next_task_id"] = (max(ids) + 1) if ids else 1
    return data


def load_data(path=DATA_PATH):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return normalize_data(json.load(f))
        except (json.JSONDecodeError, OSError, ValueError):
            pass
    return default_data()


def list_backups():
    """Backup files, newest first."""
    if not os.path.isdir(BACKUP_DIR):
        return []
    names = [n for n in os.listdir(BACKUP_DIR)
             if n.startswith("client_data_") and n.endswith(".json")]
    return [os.path.join(BACKUP_DIR, n) for n in sorted(names, reverse=True)]


def make_backup(data=None, when=None):
    """Write a timestamped backup, keep only the newest MAX_BACKUPS."""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    stamp = (when or datetime.now()).strftime("%Y%m%d_%H%M%S")
    dest = os.path.join(BACKUP_DIR, f"client_data_{stamp}.json")
    if data is not None:
        with open(dest, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    elif os.path.exists(DATA_PATH):
        shutil.copy2(DATA_PATH, dest)
    else:
        return None
    for old in list_backups()[MAX_BACKUPS:]:
        try:
            os.remove(old)
        except OSError:
            pass
    return dest


def _daily_backup(data):
    """One automatic backup per day, taken on the first save of the day."""
    prefix = "client_data_" + datetime.now().strftime("%Y%m%d")
    if not any(os.path.basename(p).startswith(prefix) for p in list_backups()):
        try:
            make_backup(data)
        except OSError:
            pass


def save_data(data, path=DATA_PATH):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
    if os.path.abspath(path) == os.path.abspath(DATA_PATH):
        _daily_backup(data)


def export_backup_file(data, dest):
    """Write all data to one JSON file (move between PCs via Drive etc.)."""
    with open(dest, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    return dest


def import_backup_file(src):
    """Read a backup JSON file and return normalized data (raises on bad file)."""
    with open(src, "r", encoding="utf-8") as f:
        return normalize_data(json.load(f))


def restore_backup(src):
    """Replace current data with a backup file; backs up current first."""
    new_data = import_backup_file(src)  # validate before touching anything
    make_backup()
    save_data(new_data)
    return new_data


def add_client(data, fields):
    client = {"id": data["next_client_id"]}
    data["next_client_id"] += 1
    for key, _label in CLIENT_FIELDS:
        client[key] = str(fields.get(key, "")).strip()
    data["clients"].append(client)
    return client


def update_client(data, client_id, fields):
    for client in data["clients"]:
        if client["id"] == client_id:
            for key, _label in CLIENT_FIELDS:
                if key in fields:
                    client[key] = str(fields[key]).strip()
            return client
    return None


def delete_client(data, client_id):
    data["clients"] = [c for c in data["clients"] if c["id"] != client_id]
    for day in data["daily_work"].values():
        day.pop(str(client_id), None)
    data["tasks"] = [t for t in data["tasks"] if t.get("client_id") != client_id]


def get_client(data, client_id):
    for c in data["clients"]:
        if c["id"] == client_id:
            return c
    return None


def empty_platform_ticks():
    return {p[0]: {ct[0]: False for ct in CONTENT_TYPES} for p in PLATFORMS}


def normalize_platform_ticks(raw):
    """{"facebook": {"reel": true, ...}, ...} with every key present."""
    ticks = empty_platform_ticks()
    if isinstance(raw, dict):
        for pkey in ticks:
            sub = raw.get(pkey)
            if isinstance(sub, dict):
                for ckey in ticks[pkey]:
                    ticks[pkey][ckey] = bool(sub.get(ckey))
    return ticks


def get_day_work(data, day_iso, client_id):
    w = data["daily_work"].get(day_iso, {}).get(str(client_id), {})
    return {
        "posts": int(w.get("posts", 0) or 0),
        "reels": int(w.get("reels", 0) or 0),
        "ad_run": bool(w.get("ad_run")),
        "report_sent": bool(w.get("report_sent")),
        "notes": str(w.get("notes", "")),
        "platforms": normalize_platform_ticks(w.get("platforms")),
    }


def set_day_work(data, day_iso, client_id, posts, reels, ad_run, report_sent,
                 notes, platforms=None):
    if platforms is None:  # keep existing platform ticks
        platforms = get_day_work(data, day_iso, client_id)["platforms"]
    day = data["daily_work"].setdefault(day_iso, {})
    day[str(client_id)] = {
        "posts": max(0, int(posts)),
        "reels": max(0, int(reels)),
        "ad_run": bool(ad_run),
        "report_sent": bool(report_sent),
        "notes": str(notes).strip(),
        "platforms": normalize_platform_ticks(platforms),
    }


def set_platform_tick(data, day_iso, client_id, platform, content_type, value):
    """Tick/untick one platform x content-type cell for a client-day."""
    w = get_day_work(data, day_iso, client_id)
    if platform in w["platforms"] and content_type in w["platforms"][platform]:
        w["platforms"][platform][content_type] = bool(value)
    set_day_work(data, day_iso, client_id, w["posts"], w["reels"],
                 w["ad_run"], w["report_sent"], w["notes"],
                 platforms=w["platforms"])
    return w["platforms"]


def day_counts(work):
    """Upload counts for one client-day.

    Platform ticks are the source of truth when any tick exists;
    otherwise fall back to legacy posts/reels counts (old data).
    Returns dict with reels/images/carousels/posts/uploads/by_platform.
    """
    ticks = normalize_platform_ticks(work.get("platforms"))
    by_platform = {}
    reels = images = carousels = 0
    for pkey, _s, _f, _c, _m in PLATFORMS:
        sub = ticks[pkey]
        by_platform[pkey] = {
            "reel": 1 if sub["reel"] else 0,
            "image": 1 if sub["image"] else 0,
            "carousel": 1 if sub["carousel"] else 0,
        }
        by_platform[pkey]["total"] = sum(by_platform[pkey].values())
        reels += by_platform[pkey]["reel"]
        images += by_platform[pkey]["image"]
        carousels += by_platform[pkey]["carousel"]
    if reels + images + carousels == 0:
        # legacy counts from before platform ticks existed
        reels = int(work.get("reels", 0) or 0)
        images = int(work.get("posts", 0) or 0)
    return {
        "reels": reels, "images": images, "carousels": carousels,
        "posts": images + carousels,
        "uploads": reels + images + carousels,
        "by_platform": by_platform,
    }


# --- Profile completeness ---------------------------------------------------

def profile_completeness(client):
    """(percent, filled_main_count). 3 main platforms filled = 100%."""
    filled = sum(1 for k in MAIN_PLATFORMS if str(client.get(k, "")).strip())
    percent = round(filled * 100 / len(MAIN_PLATFORMS))
    return percent, filled


# --- Tasks ------------------------------------------------------------------

def add_task(data, client_id, day_iso, title, auto=False):
    task = {
        "id": data["next_task_id"],
        "client_id": client_id,
        "date": day_iso,
        "title": str(title).strip() or AUTO_TASK_TITLE,
        "done": False,
        "auto": bool(auto),
    }
    data["next_task_id"] += 1
    data["tasks"].append(task)
    return task


def delete_task(data, task_id):
    data["tasks"] = [t for t in data["tasks"] if t.get("id") != task_id]


def set_task_done(data, task_id, done):
    for t in data["tasks"]:
        if t.get("id") == task_id:
            t["done"] = bool(done)
            return t
    return None


def tasks_for_day(data, day_iso, client_id=None):
    out = [t for t in data["tasks"] if t.get("date") == day_iso]
    if client_id is not None:
        out = [t for t in out if t.get("client_id") == client_id]
    return sorted(out, key=lambda t: (t.get("done", False), t.get("id", 0)))


def uploading_done(data, client_id, day_iso):
    """True if uploading recorded (posts/reels > 0) or an upload task ticked."""
    w = get_day_work(data, day_iso, client_id)
    if day_counts(w)["uploads"] > 0:
        return True
    for t in tasks_for_day(data, day_iso, client_id):
        if t.get("done") and "upload" in t.get("title", "").lower():
            return True
    return False


def client_status(data, client_id, day_iso):
    """'green' if today's uploading is done, else 'red' (alert)."""
    return "green" if uploading_done(data, client_id, day_iso) else "red"


def ensure_auto_tasks(data, today_iso):
    """Auto-create today's upload task for clients whose uploading is pending.

    Returns list of newly created tasks. Idempotent per client per day.
    """
    created = []
    for c in data["clients"]:
        if uploading_done(data, c["id"], today_iso):
            continue
        exists = any(
            t.get("auto") and t.get("client_id") == c["id"]
            and t.get("date") == today_iso
            for t in data["tasks"]
        )
        if not exists:
            created.append(add_task(data, c["id"], today_iso,
                                    AUTO_TASK_TITLE, auto=True))
    return created


def planner_month(data, year, month):
    """30-day planner data: list of dicts, one per day of the month."""
    days_in_month = calendar_mod.monthrange(year, month)[1]
    out = []
    for day_num in range(1, days_in_month + 1):
        d = date(year, month, day_num)
        iso = d.isoformat()
        tasks = tasks_for_day(data, iso)
        done = sum(1 for t in tasks if t.get("done"))
        uploads = 0
        for c in data["clients"]:
            uploads += day_counts(get_day_work(data, iso, c["id"]))["uploads"]
        out.append({
            "date": d,
            "iso": iso,
            "tasks_total": len(tasks),
            "tasks_done": done,
            "uploads": uploads,
        })
    return out


def week_dates(anchor):
    """Monday..Sunday dates of the week containing anchor."""
    monday = anchor - timedelta(days=anchor.weekday())
    return [monday + timedelta(days=i) for i in range(7)]


def period_dates(kind, anchor):
    """Return (start_date, end_date) for 'weekly' (Mon-Sun) or 'monthly'."""
    if kind == "weekly":
        start = anchor - timedelta(days=anchor.weekday())
        return start, start + timedelta(days=6)
    start = anchor.replace(day=1)
    if start.month == 12:
        nxt = start.replace(year=start.year + 1, month=1)
    else:
        nxt = start.replace(month=start.month + 1)
    return start, nxt - timedelta(days=1)


def build_report(data, client_id, kind, anchor):
    """Totals + per-day list for a client over a week or month."""
    start, end = period_dates(kind, anchor)
    totals = {"posts": 0, "reels": 0, "images": 0, "carousels": 0,
              "uploads": 0, "ad_days": 0, "report_days": 0, "work_days": 0,
              "by_platform": {p[0]: {"reel": 0, "image": 0, "carousel": 0,
                                     "total": 0} for p in PLATFORMS}}
    days = []
    d = start
    while d <= end:
        w = get_day_work(data, d.isoformat(), client_id)
        dc = day_counts(w)
        worked = dc["uploads"] > 0 or w["ad_run"]
        totals["posts"] += dc["posts"]
        totals["reels"] += dc["reels"]
        totals["images"] += dc["images"]
        totals["carousels"] += dc["carousels"]
        totals["uploads"] += dc["uploads"]
        for pkey, sub in dc["by_platform"].items():
            for ckey in ("reel", "image", "carousel", "total"):
                totals["by_platform"][pkey][ckey] += sub[ckey]
        totals["ad_days"] += 1 if w["ad_run"] else 0
        totals["report_days"] += 1 if w["report_sent"] else 0
        totals["work_days"] += 1 if worked else 0
        days.append({"date": d, "work": w, "worked": worked})
        d += timedelta(days=1)
    return {"start": start, "end": end, "totals": totals, "days": days}


def _platform_summary_lines(totals):
    lines = []
    by_platform = totals.get("by_platform") or {}
    for pkey, _s, full, _c, _m in PLATFORMS:
        sub = by_platform.get(pkey) or {}
        if sub.get("total"):
            parts = [f"{sub[ck]} {label.lower()}{'s' if sub[ck] != 1 else ''}"
                     for ck, label in CONTENT_TYPES if sub.get(ck)]
            lines.append(f"- {full}: " + ", ".join(parts))
    if lines:
        lines = ["", "Platform breakdown:"] + lines + [""]
    return lines


def summary_text(client_name, kind, report):
    t = report["totals"]
    period = "this week" if kind == "weekly" else "this month"
    lines = [
        "Assalam o Alaikum,",
        "",
        f"Here is the work report for {client_name} for {period}:",
        f"- Total uploads: {t.get('uploads', t['posts'] + t['reels'])}",
        f"- Reels uploaded: {t['reels']}",
        f"- Image posts: {t.get('images', t['posts'])}",
        f"- Carousel posts: {t.get('carousels', 0)}",
        f"- Ad running days: {t['ad_days']}",
        f"- Working days: {t['work_days']}",
        "",
        *_platform_summary_lines(t),
        f"Period: {report['start'].strftime('%d %b %Y')} to {report['end'].strftime('%d %b %Y')}",
        "",
        "Thank you,",
        f"{config.CONTACT_NAME} ({config.BRAND})",
        config.CONTACT_PHONE,
    ]
    return "\n".join(lines)


def export_csv(data, export_dir=None):
    """Write clients.csv and daily_work.csv. Returns list of file paths."""
    export_dir = export_dir or os.path.join(DATA_DIR, config.EXPORT_DIR)
    os.makedirs(export_dir, exist_ok=True)

    clients_path = os.path.join(export_dir, "clients.csv")
    with open(clients_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow([label for _k, label in CLIENT_FIELDS])
        for c in data["clients"]:
            writer.writerow([c.get(k, "") for k, _l in CLIENT_FIELDS])

    names = {str(c["id"]): c.get("name", "") for c in data["clients"]}
    work_path = os.path.join(export_dir, "daily_work.csv")
    with open(work_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["Date", "Client", "Post Upload", "Reel Upload",
                         "Ad Check/Run", "Report Sent", "Notes"]
                        + [p[2] for p in PLATFORMS])
        for day_iso in sorted(data["daily_work"]):
            for cid, w in sorted(data["daily_work"][day_iso].items()):
                ticks = normalize_platform_ticks(w.get("platforms"))
                plat_cells = [
                    ", ".join(label for ck, label in CONTENT_TYPES
                              if ticks[p[0]][ck])
                    for p in PLATFORMS]
                writer.writerow([
                    day_iso, names.get(cid, cid), w.get("posts", 0),
                    w.get("reels", 0), "Yes" if w.get("ad_run") else "No",
                    "Yes" if w.get("report_sent") else "No", w.get("notes", ""),
                ] + plat_cells)
    return [clients_path, work_path]


# ---------------------------------------------------------------------------
# Auto-update via GitHub Releases (stdlib only)
# ---------------------------------------------------------------------------

def parse_version(text):
    """'v1.2.3' -> (1, 2, 3). Non-numeric parts become 0."""
    text = str(text or "").strip().lstrip("vV")
    parts = []
    for piece in text.split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) if parts else (0,)


def is_newer(latest_tag, current_version):
    latest = parse_version(latest_tag)
    current = parse_version(current_version)
    length = max(len(latest), len(current))
    latest += (0,) * (length - len(latest))
    current += (0,) * (length - len(current))
    return latest > current


def fetch_latest_release(repo=None, timeout=10):
    """Return the latest GitHub release dict, or None on any error."""
    repo = repo or config.GITHUB_REPO
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"ClientWorkManager/{config.VERSION}",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return None


def pick_asset(release):
    """Prefer a .exe asset, else .zip, else None."""
    assets = (release or {}).get("assets") or []
    for suffix in (".exe", ".zip"):
        for asset in assets:
            if str(asset.get("name", "")).lower().endswith(suffix):
                return asset
    return None


def app_dir():
    """Folder the app lives in (works for source mode and frozen EXE)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return BASE_DIR


def update_filename(asset, version=None):
    """Saved name for a downloaded update - NEVER the running EXE's name.

    Windows locks the running ClientWorkManager.exe, so saving the update
    under the asset's own name fails. Versioned name avoids the lock.
    """
    name = os.path.basename(str(asset.get("name") or "ClientWorkManager.exe"))
    stem, ext = os.path.splitext(name)
    if version:
        return f"{stem}_v{str(version).lstrip('vV')}{ext}"
    return f"{stem}_update{ext}"


def download_asset(asset, dest_dir=None, timeout=120, version=None):
    """Download a release asset next to the app. Returns saved path."""
    dest_dir = dest_dir or app_dir()
    dest = os.path.join(dest_dir, update_filename(asset, version))
    request = urllib.request.Request(
        asset["browser_download_url"],
        headers={"User-Agent": f"ClientWorkManager/{config.VERSION}"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        with open(dest + ".part", "wb") as f:
            while True:
                chunk = response.read(1024 * 64)
                if not chunk:
                    break
                f.write(chunk)
    os.replace(dest + ".part", dest)
    return dest
LOGO_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAQAAAAEACAMAAABrrFhUAAADAFBMVEUDAgIAAAD4tyz6+fr8xzXv"
    "qCUYEwwpGAr91kv6uIozJQzlmRzq6enwp3RNNw7QiRrX1tbvpR1NKA/3yUn8yqf8w5fakxvlmyLK"
    "ycotJyhtSA+wdxdzVhWRZxbTlyb9523+5VX+0zromWmNWBBVRBVPNi2xaUX81LWQdyuthipqNw7T"
    "hlb3snxxRjFMR0qoaBIAAAC0dVEAAACzlTHRpTAAAAA7NBQ4NTbWlW2TVjKsYzoAAACLSSzHeE8A"
    "AAAAAABuOiWnWjeVZk4oCwRoZ2lJGgypqKjruUi5ubnPiWd0Zir22WjSt0vuqof+9HGMaShSRipr"
    "WCuWlpaKiIq2hBtYVliJWkWGSQ9zVUt6ZBr+94h4dnfEexbOqEqXcxyYhDGqeinIiSn53MZJKyOr"
    "mEi1hW1nKxVbVCnllFm1pkzYpYqtemXZtDYiHiGTh0T8sh5oTEPQmoWthkvPlE786oePdm/SeWZ2"
    "Zk6xSS/DaUzMeDHaw1Hni2j44tA8OUGGOietW0a6ojfWx2/nqU1DPUSReEqzlW/WZjbpiFQcHCF2"
    "JyR8czLtdzvxmJLyuanQWS3qzWzg3+BkXWSGOBntion/81ZdWmCXhHOelE2sNRiiWQ6vmYfFWlDL"
    "tZHTxZbnWS/oaDX1fUjx2I18dEWOKhXWpHzoSihdURyJbGW8kR23qpDNRSXGvrXsy8z/4j3/+K4Z"
    "EggVEhQeIRk1Ky1eYmRuHA+VHQqCJyOcl2qkLRO3Qx64ioO0qGe/sla4sWPEKhPTZWXodnn7pqj2"
    "5qUWEhIfIScmHR0pGwkmHyAvJyYqICA7Nz4/QD9ZOBlCOUlcQx1cQBxQRE5aSEdfYF9hPxl3PRlg"
    "Rh9iUi9xUShgWGF4amx/f4CFCgSXbT+RfX+EfYWSgoafoJ+hOjiiSk2xbGandjWxgVC9nE6gn6C/"
    "wL/MX2PeoB7TqmnXraLDunDAv8DYwDbXyq7c0XLf0Kzf3+Df4N/6ZEL9nqIAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAABC5ipwAAABAHRSTlP+AP/////+/v///v////7////+/////////v///////v//"
    "/////v/////////+/v/M/2v//03//v///rL//44u//////7////////////////+//7//v///v//"
    "/v///////v///////////////v/////+///+/////////////////////v//////////////////"
    "/////////////////////////////////////wpJ/8r/////////////////////vv99rZ8RqhX/"
    "BL4ByhDL/wOPHgQ0Ron//33K/3f/////UaoC/////1D//////////////wAAAAAAAAAAQZN26gAA"
    "O9VJREFUeNrdnXVAG9na8E+nyUyYwAQyhRAPkKQJNEBKkKAhWLECLaVUKGWh7W5t267bXbsr9969"
    "7i7vva+7u33u7u7u9u/3POfMTGYmE0N6775nt20SQnKe33nsODn2GMpf+9t/pfCkv//0+PhIb28v"
    "8Xq9RCl/85/+ysj4P/zn/+CX/tLfOPZ4Cznyb/jFv/fv6L9/YeKX/uxf/NNEXwa7PzJICE8EXnju"
    "uRjf/dyVbr77r/7bf/Kf//4v/gkCgGXi9J//FYEHWaHoAPDdn7swyHs/Rrq93eef2xycvjLt9Xav"
    "rojPSL3jpyf+ZAD4u//m7/RCE6PcVHZF7XmCL3mvTAOSbv7Chc3PPfeTm97B6Qv3vINrQixN39Q7"
    "3v8hB9A//tfdKK2h2b1efOrloe3vdZ8HG/B2e89/7nx392Y38W4OAqIUeSclKm8/aghHCOD0nxt+"
    "tLUzwws64akOdH8E/o19tPtL3Re8V66gL+CvTD/XzW9Oe4l3kCcfc++uPSPpmI2c/vABOD1CSPRR"
    "eMftduvdHm37jyIB75XB6e4r3RfOd1N3OL25ycdABUBBCC/kpLlVg7s8OgbkqKSHIj2SLxobn/7j"
    "vdD9EXAEn/vI4JfAAi5coe7hQnf3IN8d87K3CMLbKWIuR8OAHIHdqzVOZNxuTf/RD/DMCU5Pg+Mn"
    "AGF68MrnhO4Y/rh7MOYF7xBjb54S3o4Ri3IE/uCwAZzu1WorSaD9YgHAPR4N3Hth0EvV3vsRyAO8"
    "07wwiM0+CD8TCqmR8HJWsiJAek//KAOYGNdVNSoxn1/w/oPeaZC8e5r/yHkvaj3hB0kM/R4NCl6a"
    "EakAup4RwBAsGYxP/IgC6B8x1DOxQlVeUEMgf2/Q2/3PBkHwCwgBSBByjwggsVdABaHS8orQ7iez"
    "RLSWH71B/48gAJ3us7KSNL2ABKZBch6i3ZdAetbYgvJHNRT2uDO0KvGkdDk8SyBHJD6/NrejNr6a"
    "B3nRCC6AG5gGNfAWdIPoMwX22PdIEkjZclgIDgVAf29R/YStU50FG2aJL//RwY94PweOcHCQDMbK"
    "Sefe2Xr7uuTWBRErBP0/IgBMtq8YwFx2Rteywj3Mf0EDyD2M9RgNygEQBLdvZysZvHrV31FGFQ7D"
    "FxwYwISV+LwvNAwpoM6Newcx/8VAz2PYE6hWlJArxuBcfHtuZ8fldLb4faXd4cQPG8C4RfP5/C7n"
    "daq9YuFV70cH78HPMObF7qntjCCmpky//pPPMTJTF+fevnrV5WrxeDylGYz/UAH0F7d91G+320Nb"
    "XRIxdQOBAIZ6THViLCsUYmDloiAKrLC3iTe+rlqHOLole5yeFmRgd/qjJRD0/9AAFGu/mMhwIH7o"
    "7blOMmXy75j3KbkwDQCCuJvLpTY2UrFYLOd259wCwBDcQ0O7guY43FsJX4/L6fGEQh743KB4+HZw"
    "AACnzRWJ9tlsID8UuWvK2AdincBBSkDcxSQP5I+l8nduzN/YSG3kU7kULdmhoZRXS50GheE1zKmD"
    "Lg8WO2dPWifIp38IACZMoY9fWHLIHBa7X0o8Y2GyApNsSnCj6s/ksvH5odvLQ1jS2Xg+C//NL9/O"
    "50ReGTfp9npHHyn9Cr+HkuVsIUtL6J143ABMzo9PyBGHLIMGhAIg+8IzVnk8NLs7lxulJZvfSN+u"
    "q2uuq6s7caKubrmhob1haLmubiidj+HIIXSLvBc+SuJb2i8HQqABQMCW+YnDdIbkMKyf/7HFs2EH"
    "FFlRUcgCporEd+dGJ+Nj8+3tXV3zQ0MNyyD5iRPN+BcQqDt16lQdK3lRQACD2DXMJnSfIPk5G2iY"
    "7Fi6dXiegByC819YvBwOL0YickJ1Uqufual/w9QU6H0uO/Z+ezu2NJQ62vKFwgjQUtcQg6zJO/ix"
    "QYgh2T2jk70GGmCTHZEt6bDCATmw+t96C8QPh8++slBweKtyp84EhBn3zdH4WFcXBaCIbwTQrBGA"
    "H+dR/9Fh8MLFbbMeBTlQNEc4vCcejhmQA3q/gd+/DPJfvvzWgqGlPrMzZdZ9AKDIf8oaQF1dAwOQ"
    "TqH20750V3FLU3fjCJ8Nv3MovpAcSP35+2Eq/v9cMLXTYlbXswHxQX4NgGrrqvAnKYFmBgDfMJ9f"
    "ZRpAprqsIj+fAA1YDF9+a/UQzIAcRP1vvXUWlP/y4o8V1WPruqYBAsS7eBrlf0YPoLmO+b+TUDQj"
    "oArSMJR/4GVTKcIz1qmPeB80AMB/hT+wGZD9yy/s0XZ49r5FpyZRMAF3SgXwpN4CVACUwEkDALQB"
    "9pnS9VK9oIHfu/xs+NnLi6sHJVAbAL35ry2GF0H+pyzbaOGZKc0DjGYnAUBXAYBCoFmzgZNGDWiY"
    "VwH4Vkp3mdcWL1srQe+RAdC7P9b8Z63MkOroTgFANjs5TAG0t1MbUH2AHkBzs1EDYl46XrSyVmbQ"
    "gP/K5cvPPnv5rYEDucIaAEzovmP1M9j8Vo5YKdfVRICPjWaHhxUNMMjfXEiEGIBTKoAb2EFCJbg+"
    "UHZYbBUj8LPhhaIfTBwFAH3fJwHiL4aXylQvgakg9WPS6KQC4Bk9AOYDmrXCEgHVBFKoAwJZ4csP"
    "DJL74AnCl/f4/feOyD7kF5cg7w2HE2UbR7UBIZYdjsfjZg0AianYVHglCp5SCcRTqU3UAfcjUqms"
    "Ll6GpnhL3DcBUrv8URmy/vCSVLZi4taM0gGKjQ4PD8fTmhNk4ivy4980EWAmoALY2NhMPYh5c4mK"
    "AAj/1GVwRou39kuA1Cx/gqai9ytVbMunTHS40QSoClAAGANAaNrwrPWVMMh0QPGCG/mNVGw3tUCq"
    "KJ8Ioz9a2ScBUqv8fZCHLjrWKlbr0QrrAIMGTCo20K5qgOr/mfxPQKGBoE4NBKcaHqXzm6nYylo1"
    "ABSPfH9/BEht8gtb0OsPL4mVa7Vwnckv5qgCAAAtD1QzgJMsDXritdeAgOIR65gKnBrKgx/MilUB"
    "IAJ1Snv7IkBqkn9ABvkd29VUStxhQ53u0WHUgHTXEJV/mWUAJ0+qKTA8RAWgT2hw0HKBVCwlkCrL"
    "XtghL24J+yBAapEf3B84wIXq6rTTCdILQnZ4kuZBQw0N7cBgWc2BTj7BEkCWCC3fvv3wxo137+Tf"
    "+UEz8wND4AezpOqSWISqLe2DQGUAhe7fGja/HK2ySisXRbcb2x8AjHWl0zfu3LmRvjN0+/Yy9QNU"
    "drT75ds3btzZfLC5+eDBg9XYbuxOXZ3iCNdS1QOAzBgIzIk1dw5J9fnfCsq/JFZbo1QW5E/FQfzJ"
    "+FhqdxczG6839mDzTnq+XRkTAVmH7mzEvN573sFBHASD4C/EhlineGNDqgEAU88iAhMHBTChC38g"
    "f4avukLiCgAYToMGxDdEgXVvcaxXiKU20kNKPtQ1n0/tCnQN5cf+jJfnBW9sFwgwG9gQagHAHFTN"
    "BEi1/T8qf18tFVrplHLxOLjAnGmhlBDbSLejHZxqgPAwCo5CoPNju7nNjXh+YyOVhkCIAPiaABBx"
    "Ti4m0HswAAX5ZU52JGuqTyolpRBATjc4qkwMpEbTLC3sGh3tdLtn4D935xtj8w11y/Pp+XQah4ba"
    "82uEf+GFGgnM1UqgPIARnfxzjkSNDZLNjSIAtyAK7lgqno6P3pwRhBkUtnP0JcgMoZmHP39zZmZm"
    "aso9eudOPptNzw8NDc3TiNkej8VONX/v3Zq+cgkJmCxnZP8AxvXyyyu1yU+ELA6GDWfBElLZ9NhY"
    "PJvN5gQcJIZycxQyI9CAyc/fdAOS3Ohm/oUX8nc2Roe7lIyhIZ8/daJ5rEGs6TtRBzJCDWNEpJoA"
    "GLRxnLxAai3ZVDY+PJzN5XKjWdD0XC71IBVz7wpTM8KU0DnWAJlP+yTYQG709dgU6faSmJjKAwEF"
    "QPxR88n2X+8aIDVbQaiGYEiqCABU/hrbf3DvHV5CAJPZ0VznaG6GLXf5VSGWez0HPk/IddU98URd"
    "+xhYRjy3+fVOgQju2S8LM7nJ+QY2PJ6eb27/9v+tTQMUAsnqQwGp7AADIL+tRvn5zzz5wfU10Pxh"
    "bOLOTrcATYwLImZmZ3M30fG//n7dyZPNDV3zJ+cn47d/Lt3pvvnczz2czI2OtSudIkgX3nv/1VM1"
    "AgACc5x8vWpHSCo6gChXu/zk1stf/eDTk24AMJzNjt68OUNI7nc2wd9vPPHEndzNNwBCO86KNkBK"
    "NP/8/PMPH965ceO/PJx/Iw4vYJ8IVKArPt/Q3t48UKvlSfJckcKO1w5AdQAix9ltiVorEX3vH0++"
    "PDqDPmB4bHgUTSB753fyG/GHn1p+ODQfz70+SQFg1ls39PxLL40NPXw4P99Oc0TaKzzVMB/HnlHz"
    "YM2+J4oEfFW6AVLBAQh2kD9Zcx0GXv6DP3gRNGBsGLvBXelszj2afSN+Z37++efnH96Oj44OFwB8"
    "anl+bGweAuCrNEVmQ4SnTg11AYDlmk0A+wW4UEGqzg2QChlAiLNzodqr8Mvv//jPvDjaORkfHnsG"
    "AUDCNzqJE4Qg6e26ofgkAmg+iQ19qu7Ep+qWl5fpnzptjPRUw9CL79eBepB9FAjbnF2oKhsg5bvA"
    "fpA/w9deA/7JH//xT3/+5mQ8jkOh7ZDcdIE1xMeGGkDM5a4x6CMxAHU4RAYE6j6lnyrF1xvmJ7+7"
    "vNz8wn4AkKSNs4Wq6hqTsgYQwDUZ+9BBBPDt9z7dmY2n1fkgdTQE5G8HGvHJV+tOnKTjgPpJIjZC"
    "yAB0pduX6/bhAuj3Z8BzJ6oxAlIuAkoov7SvGjzz7U+/9x4AiI89qU2GsbLc0P7qWJoBOKGfI1GG"
    "iRQAdQ1dN0D+IeNGu+qDIa5W8lURC0kZAxBwVVJgX/KTxHe//emvzqgA2EwIXREEbq8dTOCNl9oL"
    "AAqNr4yPsjzgOfAFj3RrqmsqmL2YlPd0tQBUA1gH+f37k58MvP/t3/7172fpYCgjoEz/AIH2rpcm"
    "J7sa6tR1EXU4KEab/onX1PFhBHADoLxL9qcB0AS2Ivc9USUAJQIEcckn2W+5/p0Xf+uro3RSjBJo"
    "LgBoGJscnQT7PkHbGuKgqvxPvPaaNlHa0LCRbj5Z966y0nwfBQNYsGIkICVTIMnusdvFfQOQnvyZ"
    "r/5MDj0/joer4Z0ZAQCIQxA48QQSaMBwwAaGUQHY4DhoQHsqf2J5+V3zdtsa3YBUKR2yAKD40RYA"
    "4Nu3/IR/+72vvogA4nRCQEtwoLTHJ7Nj7cvNJ4+/xlKhZsX80QNoAIZiz51ob/4yBbA/Ar7iHKYa"
    "AOOqAXjsfnKA8sz7v/V9N5sUa28oEADp2uNjQKWu7onj9dQLLKMbVB3gCXWCqGv3dnPdiXcYgP0R"
    "SBYZwXhlABMFA2jhD6AAJPHkp39NgM4ApALtjACT/0Tdqy+NTY5Bn+fEa6+dOKGtmDqJMwUnm9UZ"
    "sva0N91Qd/KFgwDg7UVhfKIiAMUDhgCAdAD5ebLwwXvvzaTiqhdQVADzvLGXxkZH48t0fgSav1mN"
    "BGyOVIkB7XnhB/AshTvP9wsAExmTEYxUAtCvGkDI3nMA8aHGq0/+9sudYAPQHaRjPDQbQgDLk5OT"
    "o52fH6NzA/P5eNerdSfVCdNmdalIe/taDJSlOaYA2CcCf5ER9FcAwBTADe0f4mtReMNDWl/xye9M"
    "fl7IDmsqoOZD7Tdff32GCKPQ92t43j019f2XaDwsLBXB4aD2odQqugNJUAHsCwI1ArGcChBLBXDV"
    "YABYMUEo7I/U6vrMdz/9opBDFUhrBKgPvDnjxtHhLIDZmIeYuHySRf/CUpmG9oYbsU1QgCGcX+UP"
    "gAAjwU45FSBWnQAfGIC/Okun4/wCq6aRAL/1wXvfEcQsTg6PaWsDmpuX2ydvziAAdy6XXT6hOMAT"
    "qg4oLnAovxuvW26PERMBUokEz4vi4MDqgD4S+Mp0CYiFAvAtTk91KdCUO5X/8k//j//1szfcGgGt"
    "plsffPDBTSE1nJ3UVkecop2h+bHJm1P0t+fr5uNDdWoXUMkUWXch5c29mA29KRFB5WslOYo7IEVv"
    "rS0ktpN9Ty0tvSI7IrSoq1dF3GfBl1YBYqEAHU0t9o7K0ns3v/zNk7/wC5fpctmTKVZHxSIIH8jI"
    "3/3uBxeJOztJVWBIIdAAvcH2MTedCovfyedjsbxKgAp/isaAoXRM2M78d8fPt/WJxEhgFaQFcfv6"
    "3szclWUHlfeLX8S/HQ7ZdjeT6UtuXwvedagtGDT7wd7SAFgvUGjyeFoqZJndV77+rT91+fLZs/i1"
    "WC6fdGt1BPF9mTab7eXvfOf7xC1lJ+kaqSfbFTOAEJ8VBdEb+8nbqdjm7m4sf+P2bTAEtf3RBXZt"
    "xCQ5Emlra/t52yVeR0D46bNfVMW1KeImFhYCUWlA1PcbAxHNh6EKCCV7haRYAfzgAUrnwHz39Ne/"
    "9b1nz4YVydXyC89NaQFL+ikbDqXbJ2/eFAQxlaWB4Em2Sg4ad2NjV/R6Y6n55dGZjdhuCjDk79yZ"
    "VxKCU1QBNmMxR5tSmBKwj37h8tJCgIorlvWIUYek94P+kipAijyAu8ljd1nLPvjCb37ze88+C7K3"
    "tTlMJfzTLGJD8wfp3inc25GxBQkuEsAlMs8ggPYbeRANzGU3dme5rn1+6FNDN+bzD1Kx7s3NG5r8"
    "7V3xDcGnALDZ2mwBogJ47mx1CzQkR+F9LrupV9dfAsCIogAWIZAfuHX/qc+Eqeg2m8OiRL7FzJ+I"
    "600QexUEbUlcKZjFDQNUBfKpWMzr9aZG4/OvQoe4bvnV9k/WLc9nd73dmw9usBAw1D4f30iRxM8r"
    "8mO5Bp/MNAAAVBMLBxyFkRzJ3K0ZsQYwoSnAutHgo4k3wbc6HLQycpHo6IkcsuOkiASIr8XZQje4"
    "MQSQhYjuXGpyOI0A0rveQS8v5OLxN16E8vzz33jjpTcgSEzOuGOx2AY1gqF0Og2+UUjq5Ods6wJV"
    "MLJ2trohKtGhmxrxm1VgwhLAuPLmFr0CrPbdhQZXK1IomvTKc9nxp2LYNIEWLAUCXCfYQCyVSsW7"
    "3n+yPSt4cWf4650zMzO/9vGPvz76Gzc//vrrH58RyNTMrpjHQDiUzqfzG6ldQdbJD6VFpOdRrZ69"
    "VF16ph8SdUN1/CU6hcQ0DuA2qstTkWLZS5RnLwCAgMvlAgAhjYCtgwhAIJZLYacwB02D5wqBuB+H"
    "8hv/8ht/+PwnvzD/r++k46NuETWg4VF6Ix1PxQTJZpC/iftPbgQ8eDZRJQD9bA6atWg9LkBMMdDo"
    "AfYitqrLs9NE8PX4/UggFLKrCK5C0ifGQAlW4l1jblw9n3Pv5v7Vf/yjL/y/P/7kJz/1c5/6whc+"
    "iSNG7bndDVwzdQP0P58SSVJTACp/U5O9BUUYDFusUhTXij0jp1/O4zZ7gdMWAGgMFJz6ELBag/y2"
    "8JeJ1BHs8Zt14CLhcZt4DhxfPCfsbnR1vRR/441v/OEfffKPQfblT746TycEG/K7mw0N81030ADA"
    "cdzVy28HAC0tfojm3nDROqWBPnBQSwum1PVuxtArNHmB3mIA/do4UCEH+IqjBgCOd4nk66AqgAQ8"
    "CgHbMO4aEd2xXC6VzYmbuHM0Pjo6+uJL4AK/AX9BgGD5QWw33ZBO38hvbMZ4iOMmAC0tLn8QYuxi"
    "xijo6lPMD0cce6v61zN3DVHRbkoH+4sA0BjIgwLoksCltloAfFNw6wAwIwAEHjfBIwJ2UQncu3eG"
    "up7s6hpOuWPYI6RpUpytCBnKibEhCAEQKUWe9JkMwNnicvl7oG1kg2BrS5AQaoFpKVFo5T7OwMll"
    "GuEeKQLAEkhQAF2YyRQBsHCJGOvog2+JYmdH0G9QAQBg62GrpgV3KiXENuaHurq6xoZHO0XCs8Xk"
    "Q2zabD4mxvKQAoIDZApQaH87k9/f4RPJ0lxhQdACim9TAjFVg0gfr80O8sZusWmI1wyAuUDcp69L"
    "m/vMJiBFkxyTWa1codi+B65brwKqEdjR74P8uzk3H9vNDyGBrq5JyJJ3U7nYKBsZqmtIr3pjD9Lp"
    "TbpdKuOw2fQAWqgCdAC1LVm3DiCCbwPJkQClkNQAXLMZZ4dBI11WbpDoLUCCbqB+ICzhMDS0zTaA"
    "Z2QkuCLhaVlcRQCgAlcZAadHsQJqfOAJcxDIdzfT83T3WDsuH75x+yGbGIP4n495IUneWMV6px45"
    "bGYFuMoA7Mm6lv2JN9swE5FpccjbIrmkih1sM3rFoCkSjpgA0Bd77E67/vi/BV01aCOzaMNHr2Us"
    "GDjWEEBBBVqcTH47R5MyQXRDNheLbabZuEDD8o2v3/7mw9vLdDz09p3NVbZWGORzp8mawyA/tYCe"
    "i5JIHjkMLStuy442pgLbSEbzAgETABEABC1sgOgsQGgxdYNWHUZNt+ny62DGjEB+AQBcVABQFWhi"
    "BGSfm+kA1YNU/gd0YwS0fz7/7tDteRwROXH7nQeD3YP32NDafJqQRxFV/oIC+ADAOw6DYFGeX7iL"
    "HiApkhVon4xaRV+bqUOzbre3WNgA0VmADyzAZ+xSmQAYEEpBg/x22ztE6vRhKqAQcCIBzg79suHC"
    "mVJg6Dfw4Ix0/uHDzdid527fGFq+/fDhjXz3R3HDNMofbwAAqbBOfuoBGICFiEGwJccKuMwM9JjX"
    "liIL0PlXqyjZqCjiLZWXz9TJGzEAYNlCk9Np0C9p0aTpxl5SB1aQ1pH6OtsecXcyG7iqUwF5i5DJ"
    "0QKBe6v5/AaU/I2NB6ub8AAQ5F/Iv9CtHp6SbUAAwpIKgMqPCkABrEUMWV8fHlsBMq4uQX8MAPgD"
    "GoAAHRaIqPubeI8pG9QDYBYALWZ4hyCaAehDqeB6mqm4WrgtwU2dQEEF4A1N2C0bHS4Q8HpXV2Ob"
    "D+C/1Cp4vdRmHv7zxgbxgClEkIKwmMc03NHEHIBiAD0dFxHAasTQHVzAjqgjk0EryOiNQ7ThqF7G"
    "lpG5QofAwxfZAClYQAAsQE8XwvS3HEYAGX1uhfmJUhiBLUFEJ4AErio2gABAFd2TozlBmTbA80Fi"
    "tKzi2EDswWZ3N6j/x9hhksJoVwMDkHbYafvrFKCTAjB2Bwe251gWtOUzzQ2DMfAcJ2U4ReqoabZ3"
    "RAeAeQmnxzAbCFnKNyN6FbDrVl51PN3UZALQxImC1KmogEIAXqUr9iAL7nRrUye8V/DGuru93kG6"
    "iUQ9MIMusB7DvCgFT9Iy/dCCAgAAt0hijqC54xfok+U+c3eIp8NgfQ5O6xbyHruFDRCtHyBCexkt"
    "QBB+EFblV7RcUTJhnWsyFjv8x0kI4CK4QZUAqoCDbn0aHU2l3IXTlXjBq5TBe/w9rzra7Y5T+Yfo"
    "5CoFoMjPLAABiI7rFovELfaW0GEdIZkpnL3kN8WBfg3AuBIDmkwW4H73sgJANXP2YVJLk1XhAgJ4"
    "QZ0KuFAFlHW7QCDXqT86kif3eDxpVXesXC6Nm8sa6mI45ZK1gWJ5UH5NASS3yItylcs2WxSPLWqO"
    "yxwHxjUAtCfsd5piAABIXy4EYyxPB9i8gXXhsuAF0QZ0KuBxcsrmtxxdNE2VwMvr5xG1ucVcPD2E"
    "k0dr9MUUfqtHNQCqAAiAl6tctuNSUxrNNwqmXKhXA8CyIFMMQBVYe5YCsGsyomPBaKm9oH+IGkBt"
    "AFSAEQAbcGrrzNzgBiS6ap43Tayy80JS8TQ4wLrmTfY8JasGwBSAAoBkei5TcTRIEEVRcqnqnrik"
    "6xK6zE6AqC4A+gFNPjMA9/fU7qhS/Kj+zqLCANglCgBUoOAHnS5OG8OaAQJ4alxRhb30oAncXdpQ"
    "hw6QAsrKTqfOAEB++G3IFHXdQVVaSYr6AoFg8FoyGQoVhmJaOugHSdoQSofd2SSanABRXUAQ5BLN"
    "rkV4CwAU/L2zydUBeZnTqoAfDAkMwEVmBFepG/DonNaUG2TAdjRProPvyKZxHW3dkFaHi7LsdIVQ"
    "AXp6vqYogFsUyBYXjYK0ievJ5E4oQzvcbOCYZa24tK0FOg7+a8EWjk3xa1toJOjr+ExOgKguwOX0"
    "uExoiTD1u7ann9aUncrpLFXsdp/gBgCMQI+SDMiLcxf1h0q5aZnRu+2pqRmQPz4GnYK6vHYIIy8k"
    "5xbnUAF6VAVA+xETtNtLRwuoc4ImD637g8FAwCdJomF6jPjZvHBSNUIc7/GbnABRXAAGQUOAFd+K"
    "EYHcd+ilR51kf7WY1aAJ5RcLABQjWHyms8PY4ICg8yZCoIMkU7iDyo1HLYH/a0iLhP+Yphapix2L"
    "c9QBfE2zgNXPRJaSycQKzo5JYtEiUp4ZhM8XCF7z+9c9LGpFk4VA6DQ7AaJMiPhM2rG6eHYVKrHQ"
    "ZhDf2aIr9Clr+6amlh4c+aIAOhUAPT0u+foUuUhMGg/6jghm6DIJAcWPp3ElVTpmPIPTLU3dPBXC"
    "z/mapgDvRhIm80frpw8lavxNT3OF4Rq1SbXFLgGTE5igAE6z8QKDC1gLR+jhLFGbTn4mt0srtL/X"
    "5HT5gz50zwIFUFCBkLyYhKjntshb3DdvdqIlAISbYP3prvmuvEl8dEE8cTvkkKoACGAvElpJJJN9"
    "1NUVUlSlO2ZvodZfsAd1eCxacAIGT3+aAhhnLkCvHImIwxHZpl0KFYBJeBd9zeXvkOjX0OE93C1O"
    "AVy8eLEjJL/dkSy5+RcMgdqBOzWZHhtLp/FGDfNsL82Or2/Jjh34PAXA6iLN+5m3C4V2IEUMdvh8"
    "viikCELJ6eKAavjY3wsavSBhPlAwuIC+SBsAoCcyZAryG4QH3xRQjzxW5u8ZAFSAzo6Q4+2LRPKZ"
    "V1AZGOAOUjxmK5sTCbFYEExfcF+cWlmc64FPZQSkhZU1X7TI3ZUvgpY7uZqaXEYvSJgPlHRjIeKS"
    "A6f+Ik/RsUVOkb/Q7qjy+uOe2SIpTf7OzmAmIl8E5a+4zGpKUNW09Fw/WFDnYnjOf7ETCYi1bSjX"
    "RoPUqvQ0eZy8wQsS5gMhvGveoQ/DDI6ys261HbKZFk32Dp9o4Xr1AHqWIo5E0Zm6lddalWo9+GHn"
    "zlxYTl5EAgI9hrjW5WIB1Rh9pqHRCQDQr3QECqohRO/iAgg2/CrdpYmAs2U9WCy7QQEQQOd1OTy3"
    "onT7qqokX3ERHvzdOZOVzzqug+MURcOStGrXjdtsfm2pgM+QCxIWBKB99RkC15ZJ3FWGVfkA+NWo"
    "WGZdmiK/KEjX5chWh3uKHF5hkkLeNLMin5WvuwVGoDYAmYwYpQNE1Nd1GMIAoaNBRh+IQQCMRqqu"
    "BRkAPBQ6KWMNZwT+IAKX6N7At7hX5sC43ELNKjBgg6ZMhpSpH0MuOAIAMAhITn1PiLdF+mpoIir+"
    "lHtbznTM1Nw4VX6JgGMoU4Jv6axjRVGBkl+z0JcoXN0gXVrva8Hx0dC6kguawgA5pg6GFBKWS21t"
    "A5ZLMPlSCoDzE6Gb4LLdAjmKQsWl949IofBigh7NXQpAnyNjw2FA0ReEvmHyWkAk67ZkSBnMwoRP"
    "X0cFQBDS+8LANddmoQC8LFsdIEZXRYoJx1YnLv44GvFVV8hTqaWkQwYEfAkCq2C9oi2UzIT8gai2"
    "WDKTdKthwJgMHyPFQWDBYakAshzZtrRZYduBN0oJnZ08OTIABVOAb1qRFx+JJfxFAocLQplSThuT"
    "YX1+0s8AGIJAJmI15iJCNzRhJX5iUR7GwxPdbnJ0hSd6AkTIyjgXZr1C0kckruRCT9HUG+gnp9nq"
    "6EKKLLU5AtUCAPEd8soUTe6FI2v34kc8mQrMLe5ZpZo8Llcovd1X8DibDHGQjLPBgCZN6O02zqQ+"
    "C8m9TxBB5mQzABGUn077Ce4jbf/iXBFemFpbWtwqXhy144smfFLp3R4tTYahz3EKwBAF7xadFrfk"
    "iGwRoWg3stgXoeKzLIA8TgAs9EBIcCwtGH+UvMZy35Ijpy4zgBElCkrajLDDjHVLlvtwIzGnP5dC"
    "6os4Xp5RVr8ctcg8b3YHPPtaSL4c2zp9D6qDP9dKzR74jf3BEdJLZwULoyHX2myiKf5kZFuI7qQu"
    "JIvSU2HHyzenjkb4ih0kbfIW88/slmNPjVq+wsxP37WSAPTTQ70UQFA3J5Jp02lPVJ6TJZKxUQAe"
    "LYtG5X+5k6Xl5IdYcBBKIFO+rTC7b8Ctz3Ey1pEAR795M4CeQhoAWVBSH1M4m0RCOC8uhEIu9pHi"
    "Hij/5/GGHP6IAn8NH8uGVju3HOgPe/TOX7Bb+uUO4yKIXmLKg0SbEuyigYAEGsBxAwhghwiuq1cR"
    "AJ9wODxfuykK/JE5PL7G96MadmbCW9cFU8i3Uk/zuCjzjIVZMcgCGADQ+z4StdkBwI7dniTC1R5U"
    "swXZEbroPjLpyf72yuMkVsecwxQVfTtSImHOFXwVAETb2pirg2ZP0jM0JFxetE6EHgFPZ5E9Fx+D"
    "2fO1+wIRELxtQpBsMyzsUgEU7wfRA7C1XVMBXIfMOQSW5Hd6/IQXibg09/LFmSOUmj+g0ggXQ3Kf"
    "PilM4r5B3twZKAIAmbC2PnLAZmMd5x1cTiE5dzwi8btc9MeZFTIlkB8R0y+hCuR6IVuTbHjrq2n7"
    "eCkAwUIqbWcaYG/qAQAe0ICrDEBSPrSgp06J042GhwtyitOsQET195n6BZYA9ANiIeXYiY5g0EfE"
    "niCEFlyfRsiKLP1wo36VfiMqaxInuWDQtLSPSE3G/jAxjwgGzKsB1R6RLJIjdP6HyCFVOFPTb28y"
    "L6mqCIBvsnMWW/NWI9KHQn50A2tLZX5eEQA9PqsoUIqRhXLjcD9KBew0UWYVTdRuBcCweGids3vM"
    "WaScJB8O8RmBvcRBAEDi41SW12hdqyXyYRGf9Q+WSm6w9XFNRgC9GAVMSyixd+gKSuriVugTucmH"
    "R350A7E5vjoAtDfIt5gAEDHo8thx6YO/xycSXl4xTHTyHwIC90sNiAQAgGjuDhcBwEFeHy6zcKOw"
    "20sfpvZn+ZUwV2JcNAgADN1hHBJz2e3rpT9OlKUPGQBMM9f6qgIwQgdFzSsojSWT/LDJT/tVW9Z+"
    "0M/Z9SNCbFTYvIzaGDdk4UMHABGsWScDpq1D43RiBAB4SsoIfcCjlH8q/2P80RCwvJcU/Z1e20/T"
    "qbEgV/rkwKidPyzH5LX6pIXL4VeUa6IGG2lpbf1VQi7Mzs6eO3f+H03vd/gEVMAyEJgmRtjcYIAr"
    "fXBUKFujAvDeQShevbSzIFZ9ff3xMxZvT4Rlh2OLjmt3H1fKFULOq4/5/QLg+ZBF55W3Nz0dNAA4"
    "RoeJPFyJ1Emy19AF5rvPn2msZxWvb2ydPX+B3aPeqAjTavE7n4jQTZ+4psEKQD2/b40jKxZznCIA"
    "0M8NsvUBEgAocTRHsnoPMHjufx8vKq3ngEGr8sRKAxZw6y/HtSUOGQBUW7SwAYlretpnBNBLz8/l"
    "gtZptafaU0X5c8XS19czHVYB/AfLcYY5uqxXOmwAuMxUsEoEn9ZnwsoiqZDdehSEdFyvUgG6649b"
    "lfrj50h5DQjQG9uv8eQIAKz5KuZByjI5V6lEYKfKQ/Wmjx8vAWCwAoBLuB+TfYsGYPqQAIjF1yJA"
    "X18v6WlloaTffNyWajEvV6cA3SXlpzKX1QCHdmTDIQOAqq9YpAGcPg3oV5bK4olrVjNpQV9VAPgS"
    "+g8+YLoSAOGSSKoEgHtO+dpswCyU2dtNKIulo+ZTB5VytboYeN7g989AaVWiIat/OQBWemQF4MI5"
    "/Mz6+sYz55TgWgUAyVcUBIynpavL5UXrMCD1VGcBjQXptcrxg9PnWqkLLAJwgTKihSfnIeHDMl0W"
    "wJVGg26dma5OE4SOoiBgOGe3V90wwduNpqHGgOpOlh4sVMz8E94CQOHtxy8QUl/4WUkA3tZi87pS"
    "VdU6ivuC+iAwrm2ZcZnPnaSlR6wxBHRbv8EAwFtwGF/Sac9saQB8o4WDuVKVDXQI5p6AKQiom6Ys"
    "vaBY5cnCV7RazVYGoJPmCqkM4P8AgFkrB1uVcyY+o1BiU9PTfoMPVLfN+TiLqxR8vloBHG883y2W"
    "B3BGe+95UgWARl5vMsdLGlt1XjBqToS1jZOi1V0KHVWu/btgbJtGrRNkAeCcWVsqAyj8SiOEl3rt"
    "LdUU0VeUB4oGH6htnQ1xRbfp8B1VBl2vRQs1zk57LQBcKWrCygDO6F7G6HLhHPxOtZHwoikNMiwR"
    "G9dtnsZDuE3K675YbcYxa50Hnpk2AZgtZIytfHUAXuO1367X6dyVaqtmCAOCyQX067bPB4qdQGfV"
    "p8uDY7fOBRsvGAA0au9q5EklAOy9n0UA9eYko/riM7kAzuQCtAMURK7ICfiqHwoZrC/RGWCeriiM"
    "13tJaQD1BQD1SGpWR7dx9kp3Tb0DgxD+YhdQOEIDnIDdpAE1fJP3TCkCVywA1HcTawD1GoBzBQDT"
    "KoB6Jb0+c6H6ikmicUDU7AIKh6hc40yXMQidNela95kSWjBoBlCvBEBrAEoP6hyKW08BQOZQX68x"
    "oI8aq0agX8UucqbxQMMxOtBNMJ6UJdS6AN57xYIBHRExAzhepAH1CgBaVAD1DACaBqVRz5SC/nu+"
    "ykqJukbtME0MGw9S4u2mQLifHRB8N/SAFD1WpW1EIevVwuQw+ID6SgAw0VB/XX10vMo4oNdjyPed"
    "RD8aZDxKK2myAfe+x2MHp2frWUvRKnvRjxekpw9a9QCorpcDQLyzBdHVUl1E4Dt1A8LGOeDTpsPU"
    "IBu26ZeYH2gLCD97XFdTBYBOgkKvQdGO8gAK9lX4hCpVQNJZgN1wVJj5OD2BM8aBGi6Z8hYnph8r"
    "VPWXNQBnpo8X1b9KANS+rsy2ahRLdbxKA4AYoJ8WHSk6UHHdhmvjta+rwQWcOd5qHqG4oInaSgoA"
    "QK5G9fUL1QCobzR97qCmWq1VhgG+MCViYQH6IzV9Nk53HnUNa4KmMcWr1yf/3iuqmI31GAWUh5D/"
    "n6lv/OwT9U80NjZ+lr1d/VkBwGeP/y0jgO7G87prF+trA6BtIAw+bREDDIeqYhzgtHavXgG8UOd6"
    "zHLrG8/Mnjt//jwGgka1YNLTWs8ezuJwQL36A9Yd0P2sW/ktVI5z7DEFAF2N+lboYdJNkxQt/uRM"
    "lWFAPeaixbhXZsTiWN2ETbe4vHoA0KiNn30N25Q6/XqlhoowWM9W5cksnUHRfkStuPUJ9uRc4UcI"
    "4Lz6NkyE4C2Ub2trq/bR9edrA+DjTBsGLQ5WlgBApmaHP12Q1qqg8p5pbMXKUwDwfnwITFrpuB6D"
    "09pIAdAnrXoAoCb6L9AetjZ2VxmPBDUJMEwJEcujtUMGN1ilATS2WkveinIyV3eGPlEAkPPsGb6A"
    "5qH8DAEoP2ikANjDM9AZKkjdWpB/trZqQhLQ5LewAOPh6gGb5cbxCuNhSr1UoTTxFFGKANDlAoo8"
    "g0T5VUUDCgCUjzkDLsb4Bcq31NgzBhdoSPP6LY/X5/EMplovmYReUH2rVQGbV5w3a+X/1npOUZrZ"
    "2X/PJgP+xRVybvbcudnZc7NgDt2tZ86oAM7V03ZubCX8OaPsrHTXVkmhybRdsMQFCwmHzVHzPeOk"
    "+1xrY1ElG1tntS4bXTBS1ZYQepUMuvvBCxcuTE9fOY+uznu+tV75+J/9WfrR52odGQlyymGQJhdo"
    "vmJDxNtC9nHPKN99frZVM0/4c+bcdOU68gPVf/4V5fPRKs7XfBkzXjpnOj+oxCUrSVCB7f32gbq/"
    "dAXL9IXuwWqyKPGVwokM4l5fkq/4+aAVF/6ydx91C5iu2xovec0OnhIgP6aNMQsRPKpIXLt/i5CB"
    "iEM+wr2ITabp/4nSFy31OeRI4vEAEJfQ3+ydvbyH9yLJ3NEBMN+3NlLmqq0BPKxNJI8JAfy5H8az"
    "WUDzjk4D0AMYkqD+cpet9UUckb6jqIZ0d2mJx70XS+D7Eq+8koguLe2JW3g3xNICeF8umuQyK49D"
    "AXrLXrcn4kFyA0fRDuBe8IQbOQJSvhKJRNfORpbEML2nLCHYOE6GP44jMD+RM3mA0+UvXNyO4IkZ"
    "FToY6vFhhuKWdCXKyi0sa3QtbJ/NtkIWbJwcQkOTyVrEkRHp5Ri2FZHd1QJ/UfO7tbCwsAblFiur"
    "UKJR7aMHaDF/e8lNjevlFMDiyk0B785bKye/3+qGEfUoz8J9NPRGPnb/ZUSkibatjyTxd/k1h6OP"
    "BByOLcL3ORwQABFAQgzCZ9CZG8dZWi7jlY5YwuyGRV1R7yLEy/jUYr3WE7p4XBNfwgNYXrqaCDvC"
    "i+VCYTRoKteu+Q3lelIpfWqhXXmOs4sZelXJdRsIGnDIGdyQi4fT4EXpPF4Oyaau+t7se/OpQtmj"
    "n5E0luvX6V9QrmFJXPNb++6MzbiDvLfytbtyOHz2/hF4ARdnv2bnVuxcMsTZedSIEODm8OhpkZlp"
    "yM75DvlLE22m4f7+yhcvr+E1qkcQCgP0+Fdhh2OLEQK0Zn49ANehAxBlUxd/pJqrt5fOhs9uHYE7"
    "tts99h288ceDcvo4vP3Kb7eHfKJo9+DidpfHfsgA+to423oZBbC+fF0EDTi7dvgEdjx4natkD4Xw"
    "PiufHWiQDi7ksXcI9pCLtwAw+Jv/9XcPUpEonsArlFGAYgD0jNXE2cXyflDrz4ksJBleZWFqIFb0"
    "Adj28FblqguwCBceeWt32jtAA/Bsl5AJwC0MA5f3LL97FUOtFC1rqvxdkwfU9wJKAGDnLC+FF8N7"
    "1fRnWKx70yA/i3wWjlQI0HVXvkAAp53EjgA9lsbX0eHm2WP4iV4g/tnLYbzV2UoHBiA0hsORL5bN"
    "nLYd1NFadgNLAjjGPn5xMVxZ9y610QvoHIbceUC9iPcTBzWZW1T+8NmnrACwvKBszw0NwFbiqs0y"
    "AKgf3AYClfvFlgCkwwNwlgIIWwGQwpUB3AX5g+U8oDUAduvQ0qLs2KsGAF54ZwkgcmAAA1R8h+U9"
    "q1UASJoNYORYdQCoHxxYdMiLC9UBaLM0gYMDIHtnI4uOiEPYlwkEigxgokoA7KzlhUXafdsPAHYv"
    "d8SIb18nRN13hB1bomnYVI+5NAAc3zSejXn6WLUA2KUbew7ZsbQvAPRaZlkDIC5sv7n0yiuvLD11"
    "f1UVI0p7d3i7oriw99RT2olXq/ch9V8Y0AdavVfbXnpFXspsS6qhlRm+CsmcbKhX77HqAUywDjwQ"
    "SO4LQBu9AZMC4BeWHEpPDsJWeOmWPlSeXYDeN41n4d9DoW+9ovT+fp+JPbBKMwpFeVaXtC7hm6JI"
    "9az0KH5C5mzGUbaJGgAwI4iiFGs1A4gq91RSAAk5gvchaDfDRlh6oSrw9puqSJFIFGDgMxr6w6gr"
    "/CJ1gspdy/fhp+pN321cgl2F3lbiJu4oyC9LFQ2gJAAWCRK4qbGcG7hEb7fhDNdcK9c0AgCs2902"
    "02XljrN7Okepv75e7isoCuuN8Q76CgPwlQi7W0JFoPxzqcQokMw5VipFgHIA2FX0fUBgTigLgI6E"
    "ZAKBS8HgtURiezvZl7Hp6qbqSFtBUkywLADoUNBm30MjjGiOLhGxGQDYygLI2EwOoIQBlAbA0iF+"
    "DlQgVBGAaTBIrVtA8cW2Nlnm5mR6NaKD3dwgoXXJhSuTrQoeXqJ5+gH4ZW2oqa0SgCQ4QKMD6D9W"
    "KwDWJxgADZATlQFYDI0pvZCMg0sGBgSeF6MZRgCDq2Ymjrt9eGcqsKA/u9u3pDmFW3oA2hXIjtCl"
    "QFC7EZqzWQFYcEAdpPJ9gMoAWCwMyHNz8lptAAx31AYChZa467DJLDpL+nE85XZfaGJcxfYJFcCK"
    "AgBPtBa1i5jZQrcAu/GaswQQlcEAApUjYCUAE0o4AQLR/QNg3UB2KYwiaduKCqCN+ak+nddkjS1T"
    "sXmm9vBIvQFZa9eA8s0WAEQgY4qOE/sCoFxInwQjKHUmDU46VgIgXurLgEZydzOJbdaIFIC++gHl"
    "qjT2Cz+hYEqw9Qr0UbLNZgo3fbYSAPhiB9h/bH8AmBsgGSDACWVG+YwQbEYAQQxYzDMoD/D6YhUA"
    "EzlqY+rMng0o2nFNAYDvDym3fxeUKlAKQAjkz/DVOYBKAFg2IIAGmD7SBIDdcwX/Z/Dut5AOADZH"
    "sWqYARifDSjujQJQ3q9+jGQY7sdingxIFh0uP3Js/wCYIxS5Oc46GKoaEKIzM0o3RVLvqA1oisrZ"
    "9PfVVwTAniEA9f0ZzgwgatO+xJAB2wzvKu8AqwDACKBIstWM6SUFgGGzTZRdBIgj3FHFR9g7JFGU"
    "AusFAJzJBKwBZNT3h4pcXlD5aiOAoE27Ir46+SsCmNCayOq2V9UEjABUu/DRaTk0EKVJJMoDZ+ok"
    "Tt9+lQGsK+/PFKa8rQAEbUUHCU8cEIBCwGdNwBKAVACQYQ9V8+lTKh2kKArVxwOsC88UAPAuCoC+"
    "P2CzG3VtXf0SvbjoGI1jYBXlrwxACYb0s5PFADx2j/lScxWA3UdCyiPqlMQ+tdJB9T1K9Y3PBjRM"
    "PAMIj0Tt5uM+iSd8NKQ9D5SVv//YwQGwrrE1gQCI73SGTADsTqcHsfjopnQsLQHfpfXCLe0dGiQr"
    "AKIGgAGkx/qvwz/qh7UgF3rdN3yJMTCaLsE4fewwAJQhELDj9aMtHiOAJryI04P39+FMCMJw2hWT"
    "tVMyAMBQfYlD6TxGAHYKQHk/EZsoVPgo+uF2u7PJjtcAFgDQ+l2vVf6qAOgJ7JgAuPAmviIA9HZK"
    "pw9vZVDuJm0JhTxMfE8IKi3ZqSwqALv6umYCHo8GIEQvdgg0taC2sdtOPXj3H32mXQ4T3J/81QFQ"
    "CPjQDxsO6Ap42DWMPWYA9FWJHtLlUi9p9YQCLU5MlDw4PwjV94ScbCIsqgBgzwao1CEP+IAQ/Btq"
    "8bCU0h5i114yBi52C6RTAYDbHmvX/6oBKASiNBLp0qyAk11EafA8kvKiEzdsRUMgDFQaWs8v8LTd"
    "UTUkLqSgYBpAnykAJOrx8ahjnuqMus4/YHdq1706g8q3tLDfSXKmO2Cqlb9aAAoBCQnoDp4LOOnt"
    "0q4esxOkKkDfx/v8Oy7XznoHcpPc6mIedmEcXxjr5rX7Sni2xgjPMw/g+hO/X5kwFYMu5fpbeEWi"
    "d6G6qA7xIUwwgvuRv2oACgHRjl+lOZ6OJhfVSsMmdZ7eiKrvO/CHdiq91BHsCdJzMYSODkoHMIkh"
    "Q6Vqkr96AAoBASMwp+4vFKO1Xf96JCWKMdMe3Z/8NQBQckJmbjuH0Ka8OBANXFpJJLaTbAnUduLa"
    "pUBUGhBrItpBO6JibfnfvgAcm+jVuiGcXdq34ILku3StL3PXciSV3SBvuCywPMXrxe3RW4P8NQFQ"
    "+oYsHJY4gLD8IqFo4Foog2MjVmsL1Wu01dc5LrN+SSqvahJkCuZDsHprEqk2AMoYkRtzUW69lsM2"
    "Rd+1n8oYx0Xw7uzkOrspHCcK2dpPdf0pvOCDIHAtGCijax3wGXbTsqLxY0cJQCHAU0dQ5YouIRrU"
    "yQ65/DpKJR38niqRdi9C4kHkrxmA0jmkrsfOXa+kBHz0WgtTZ66pZd3f4ZPEQ4sZAdr8JkvsP3bU"
    "AFRXKIUqKoEYWKfC21tMt5UfyqJD6B+G7KboV5P72y8A1QzYoBS3XsJZC4EQyr5++KJTzQpC83vs"
    "Jg0c34cw+wGgmgEqAXTxghZKHe3juFAwelRbT3whcKD2kO+A6r9vAMcmRrR28NiLKkKi2+uBI9x2"
    "4/aD9nvsPcbmH5k49vgAaGYguSgClzFUHemeI6EHO8vmr9yX+h8EgOoLSQBHBe12v0QeSxE6nDhW"
    "EDJNB/ROHHvcANTeERGCdPzGvi49DvFbPDs7Hk/Q5FdP71+KAwBQPQHa5GNBIHS4PC2ukMdvOuBm"
    "ZOLYDweAFg6IBDlZqMVjd/mOrmssBlucLpfTU2Rs/QcS4WAANGeI3hBt094SPBoPKOG9qK6WYvHH"
    "DyjAQQFodgBVBENocdqd64euBmKHCwfZnM4i8Q+k/YcDAOyggMCDARrUoEc6PAa8jza+y+nqKRK/"
    "/+C1PwQAgKC3YKc4E4DJUfBQGPBSD218MP8Os2319h9G3Q8FAITE3kJ7sVF9D7SY72C9AMHHpHfh"
    "MLAZZ+/pw6n5IQHQIaAW60GPpb+yrfZxsw78AJTeebWo8Q9N/EMEoPMF4A3oCD6tPULw1XY2oSh1"
    "+F1sbgGlLz7WbqT/8Gp9iAAgIozr4laHwsCFs5qhnWAgKgqV290XRNkV4VuspCfjE4dZ50MFYLAE"
    "PNa5h0HYcblwkhf847o/iAOAA6LIa0UUB6Ro4NK15A6bDWfCowuxSCkOT/ePCABYwrjBiwcQgodK"
    "5cIQqS2qs8mytlRYZqPhEERbnNR/9Pgsz3Mc7z/06h4+AFSDEaNN+9CmPVphEGx0k0AYlwbLbLQU"
    "mx8avqOE3xw5fRR1PRIAxQzQs6F5h1QVoBsIImF6NgBqAGfP7PjLeMujkf4IAVgxYKuGJZ8vEEwk"
    "2OkCe3vb24mFQFQq6yCPTPqjBUD9Qe9Bc8HeI7D7xwfggBCOWvjHA4AmCKdrpdA7fnrisVTt8QBg"
    "FPpPj4xUFn1k5HT/xOOr1WMEoJpE/+nx8ZHeXoNKwNOR8fHT/f2PvTr/H8DZhX5T0b/YAAAAAElF"
    "TkSuQmCC"
)


# ---------------------------------------------------------------------------
# GUI (tkinter, clean WHITE theme, black text, creative icons)
# ---------------------------------------------------------------------------

BG = "#f4f6fb"          # soft white-blue page background
WHITE = "#ffffff"
INK = "#111827"         # black text
MUTED = "#6b7280"
BORDER = "#e2e8f0"
ACCENT = "#f59e0b"      # warm gold accent
ACCENT_DARK = "#b45309"
TEAL = "#0d9488"
GREEN = "#16a34a"
GREEN_BG = "#dcfce7"
RED = "#dc2626"
RED_BG = "#fee2e2"
BLUE = "#2563eb"
FIELD_BG = "#ffffff"
SIDEBAR_BG = "#ffffff"
NAV_ACTIVE_BG = "#111827"
NAV_ACTIVE_FG = "#ffffff"

FONT = "Segoe UI"
F_TITLE = (FONT, 20, "bold")
F_H = (FONT, 13, "bold")
F_BODY = (FONT, 11)
F_SMALL = (FONT, 9)
F_SMALL_B = (FONT, 9, "bold")
F_BIG_NUM = (FONT, 22, "bold")


def build_gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    data = load_data()
    today = date.today()
    today_iso = today.isoformat()
    if ensure_auto_tasks(data, today_iso):
        save_data(data)

    try:  # crisp text/icons on high-DPI Windows displays
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    root.title(f"{config.APP_NAME} v{config.VERSION} - {config.BRAND}")
    root.geometry("1280x820")
    root.minsize(1024, 680)
    root.configure(bg=BG)

    state = {
        "view": "dashboard",
        "planner_year": today.year,
        "planner_month": today.month,
        "selected_day": today,
        "selected_client_id": data["clients"][0]["id"] if data["clients"] else None,
        "update_release": None,
    }

    # ---------- small widget helpers ----------
    def card(parent, **kw):
        return tk.Frame(parent, bg=WHITE, highlightbackground=BORDER,
                        highlightthickness=1, **kw)

    def label(parent, text, font=F_BODY, fg=INK, bg=WHITE, **kw):
        return tk.Label(parent, text=text, font=font, fg=fg, bg=bg, **kw)

    def _shade(hex_colour, factor):
        """Lighten (factor>1) or darken a #rrggbb colour for hover states."""
        h = hex_colour.lstrip("#")
        rgb = [min(255, max(0, int(int(h[i:i + 2], 16) * factor)))
               for i in (0, 2, 4)]
        return "#%02x%02x%02x" % tuple(rgb)

    def _hover(btn, normal_bg, hover_bg):
        btn.bind("<Enter>", lambda e: btn.configure(bg=hover_bg))
        btn.bind("<Leave>", lambda e: btn.configure(bg=normal_bg))

    def big_button(parent, text, command, bg=INK, fg=WHITE, font=(FONT, 11, "bold")):
        hover = _shade(bg, 1.18)
        b = tk.Button(parent, text=text, command=command, bg=bg, fg=fg,
                      font=font, relief="flat", padx=20, pady=11,
                      activebackground=hover, activeforeground=fg,
                      cursor="hand2", bd=0)
        _hover(b, bg, hover)
        return b

    def ghost_button(parent, text, command, fg=INK, pady=8):
        b = tk.Button(parent, text=text, command=command, bg=WHITE, fg=fg,
                      font=(FONT, 10, "bold"), relief="flat", padx=14, pady=pady,
                      highlightbackground=BORDER, highlightthickness=1,
                      activebackground="#eef2ff", cursor="hand2", bd=0)
        _hover(b, WHITE, "#eef2ff")
        return b

    def check_square(parent, var, command=None, bg=WHITE, size=28):
        """Big creative checkbox: rounded square, green fill + white tick."""
        c = tk.Canvas(parent, width=size, height=size, bg=bg,
                      highlightthickness=0, cursor="hand2")

        def draw():
            c.delete("all")
            done = bool(var.get())
            fill = GREEN if done else WHITE
            outline = GREEN if done else "#cbd5e1"
            r, pad = 8, 2
            # rounded rectangle via smooth polygon
            pts = [pad + r, pad, size - pad - r, pad, size - pad, pad,
                   size - pad, pad + r, size - pad, size - pad - r,
                   size - pad, size - pad, size - pad - r, size - pad,
                   pad + r, size - pad, pad, size - pad, pad, size - pad - r,
                   pad, pad + r, pad, pad]
            c.create_polygon(pts, smooth=True, fill=fill, outline=outline,
                             width=2)
            if done:
                c.create_line(size * 0.28, size * 0.54, size * 0.44,
                              size * 0.70, size * 0.74, size * 0.32,
                              fill=WHITE, width=3, capstyle="round",
                              joinstyle="round")

        def click(_event=None):
            var.set(not var.get())
            draw()
            if command:
                command()

        c.bind("<Button-1>", click)
        var.trace_add("write", lambda *a: draw())
        draw()
        return c

    def entry(parent, width=30):
        return tk.Entry(parent, width=width, font=F_BODY, bg=FIELD_BG, fg=INK,
                        relief="flat", highlightbackground=BORDER,
                        highlightthickness=1, highlightcolor=ACCENT,
                        insertbackground=INK)

    def _rounded_rect(c, x1, y1, x2, y2, r, **kw):
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r,
               x2, y2, x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r,
               x1, y1 + r, x1, y1]
        return c.create_polygon(pts, smooth=True, **kw)

    def platform_icon(parent, key, filled, size=36, bg=WHITE):
        """Creative brand-style platform icon drawn on a canvas.

        Filled brand colour when the client has that link, soft grey
        when missing.
        """
        colour = next(p[3] for p in PLATFORMS if p[0] == key)
        c = tk.Canvas(parent, width=size, height=size, bg=bg,
                      highlightthickness=0)
        base = colour if filled else "#e8ecf3"
        glyph = WHITE if filled else "#a3adbd"
        pad, r = 2, size * 0.30
        if key == "instagram" and filled:
            # warm gradient feel: pink base + orange corner glow
            _rounded_rect(c, pad, pad, size - pad, size - pad, r,
                          fill="#e1306c", outline="")
            c.create_oval(size * 0.45, -size * 0.35, size * 1.25,
                          size * 0.45, fill="#f77737", outline="")
            _rounded_rect(c, pad, pad, size - pad, size - pad, r,
                          fill="", outline="")
        else:
            _rounded_rect(c, pad, pad, size - pad, size - pad, r,
                          fill=base, outline="")
        cx = cy = size / 2
        if key == "facebook":
            c.create_text(cx, cy + size * 0.06, text="f", fill=glyph,
                          font=(FONT, int(size * 0.62), "bold"))
        elif key == "instagram":
            m = size * 0.24
            _rounded_rect(c, m, m, size - m, size - m, size * 0.16,
                          fill="", outline=glyph, width=2)
            c.create_oval(cx - size * 0.13, cy - size * 0.13,
                          cx + size * 0.13, cy + size * 0.13,
                          outline=glyph, width=2)
            d = size * 0.045
            c.create_oval(size - m - d * 2.4, m + d * 0.8,
                          size - m - d * 0.4, m + d * 2.8,
                          fill=glyph, outline="")
        elif key == "tiktok":
            # music note with cyan/red offset shadows
            for dx, col in ((-1.6, "#25f4ee" if filled else glyph),
                            (1.6, "#fe2c55" if filled else glyph),
                            (0, glyph)):
                x = cx + dx
                c.create_line(x + size * 0.10, size * 0.22,
                              x + size * 0.10, size * 0.66,
                              fill=col, width=max(2, int(size * 0.09)),
                              capstyle="round")
                c.create_arc(x - size * 0.02, size * 0.16,
                             x + size * 0.30, size * 0.44,
                             start=300, extent=140, style="arc",
                             outline=col, width=max(2, int(size * 0.08)))
                c.create_oval(x - size * 0.20, size * 0.58,
                              x + size * 0.08, size * 0.82,
                              fill=col, outline="")
        elif key == "youtube":
            c.create_polygon(cx - size * 0.12, cy - size * 0.17,
                             cx - size * 0.12, cy + size * 0.17,
                             cx + size * 0.20, cy, fill=glyph, outline="")
        elif key == "linkedin":
            c.create_text(cx, cy + 1, text="in", fill=glyph,
                          font=(FONT, int(size * 0.42), "bold"))
        return c

    def platform_badges(parent, client, bg=WHITE):
        """Creative platform icons; grey when that link is missing."""
        row = tk.Frame(parent, bg=bg)
        for key, _short, _full, _colour, _main in PLATFORMS:
            filled = bool(str(client.get(key, "")).strip())
            platform_icon(row, key, filled, size=36, bg=bg).pack(
                side="left", padx=3)
        return row

    def completeness_bar(parent, client, width=170):
        percent, _filled = profile_completeness(client)
        wrap = tk.Frame(parent, bg=WHITE)
        label(wrap, f"Profile {percent}% complete", font=F_SMALL_B,
              fg=GREEN if percent == 100 else ACCENT_DARK).pack(anchor="w")
        bar = tk.Canvas(wrap, width=width, height=10, bg="#e5e7eb",
                        highlightthickness=0)
        bar.create_rectangle(0, 0, width, 10, fill="#e5e7eb", outline="")
        if percent:
            bar.create_rectangle(0, 0, width * percent / 100, 10,
                                 fill=GREEN if percent == 100 else ACCENT,
                                 outline="")
        bar.pack(anchor="w", pady=(2, 0))
        return wrap

    def status_badge(parent, status):
        if status == "green":
            return tk.Label(parent, text="  ✓ Uploading done  ", font=F_SMALL_B,
                            bg=GREEN_BG, fg=GREEN, padx=6, pady=3)
        return tk.Label(parent, text="  ! Uploading pending  ", font=F_SMALL_B,
                        bg=RED_BG, fg=RED, padx=6, pady=3)

    # ---------- calendar popup (white) ----------
    def open_calendar(parent_entry, initial=None, on_pick=None):
        try:
            cur = date.fromisoformat(parent_entry.get().strip())
        except (ValueError, AttributeError):
            cur = initial or date.today()
        win = tk.Toplevel(root)
        win.title("Select date")
        win.configure(bg=WHITE)
        win.resizable(False, False)
        win.transient(root)
        win.grab_set()
        view = {"year": cur.year, "month": cur.month}
        CELL, CH = 46, 42

        def render():
            for w in win.winfo_children():
                w.destroy()
            head = tk.Frame(win, bg=WHITE)
            head.pack(fill="x", padx=14, pady=(14, 4))
            ghost_button(head, "‹", lambda: shift(-1)).pack(side="left")
            label(head, f"{calendar_mod.month_name[view['month']]} {view['year']}",
                  font=(FONT, 14, "bold")).pack(side="left", expand=True)
            ghost_button(head, "›", lambda: shift(1)).pack(side="right")
            grid = tk.Canvas(win, width=CELL * 7, height=CH * 7, bg=WHITE,
                             highlightthickness=0)
            grid.pack(padx=14, pady=6)
            for i, dn in enumerate(["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]):
                grid.create_text(i * CELL + CELL / 2, 14, text=dn,
                                 fill=MUTED, font=F_SMALL_B)
            first_wd, ndays = calendar_mod.monthrange(view["year"],
                                                      view["month"])
            for dnum in range(1, ndays + 1):
                d = date(view["year"], view["month"], dnum)
                pos = first_wd + dnum - 1
                x = (pos % 7) * CELL + CELL / 2
                y = 30 + (pos // 7) * CH + CH / 2
                is_today, is_sel = d == date.today(), d == cur
                if is_sel:
                    grid.create_oval(x - 17, y - 17, x + 17, y + 17,
                                     fill=ACCENT, outline="")
                elif is_today:
                    grid.create_oval(x - 17, y - 17, x + 17, y + 17,
                                     fill="", outline=TEAL, width=2)
                txt = grid.create_text(
                    x, y, text=str(dnum),
                    fill=WHITE if is_sel else (TEAL if is_today else INK),
                    font=(FONT, 12, "bold" if (is_sel or is_today)
                          else "normal"))
                for item in (txt,):
                    grid.tag_bind(item, "<Button-1>",
                                  lambda e, dd=d: pick(dd))
                    grid.tag_bind(item, "<Enter>",
                                  lambda e: grid.configure(cursor="hand2"))
                # invisible larger hit area
                hit = grid.create_rectangle(x - CELL / 2, y - CH / 2,
                                            x + CELL / 2, y + CH / 2,
                                            fill="", outline="")
                grid.tag_bind(hit, "<Button-1>", lambda e, dd=d: pick(dd))
                grid.tag_raise(txt)
            big_button(win, "Today", lambda: pick(date.today()),
                       bg=TEAL).pack(pady=(2, 14))

        def shift(delta):
            m = view["month"] + delta
            y = view["year"] + (m - 1) // 12
            view["month"] = (m - 1) % 12 + 1
            view["year"] = y
            render()

        def pick(d):
            if parent_entry is not None:
                parent_entry.delete(0, "end")
                parent_entry.insert(0, d.isoformat())
            win.destroy()
            if on_pick:
                on_pick(d)

        render()
        win.update_idletasks()
        x = root.winfo_rootx() + (root.winfo_width() - win.winfo_width()) // 2
        y = root.winfo_rooty() + 110
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    # ---------- layout: sidebar + content ----------
    sidebar = tk.Frame(root, bg=SIDEBAR_BG, width=230,
                       highlightbackground=BORDER, highlightthickness=1)
    sidebar.pack(side="left", fill="y")
    sidebar.pack_propagate(False)

    try:
        logo_img = tk.PhotoImage(data=LOGO_B64).subsample(2, 2)  # 128x128
        tk.Label(sidebar, image=logo_img, bg=SIDEBAR_BG).pack(pady=(10, 2))
        root._logo_img = logo_img
    except tk.TclError:
        pass
    label(sidebar, config.APP_NAME, font=(FONT, 14, "bold"), bg=SIDEBAR_BG).pack()
    label(sidebar, config.BRAND, font=F_SMALL, fg=MUTED, bg=SIDEBAR_BG).pack(pady=(0, 8))

    nav_buttons = {}
    NAV = [("dashboard", "▦  Dashboard"), ("planner", "✓  To-Do Planner"),
           ("clients", "◉  Clients"), ("reports", "▤  Reports")]
    for key, text in NAV:
        b = tk.Button(sidebar, text=text, font=(FONT, 12, "bold"), relief="flat",
                      bd=0, cursor="hand2", anchor="w", padx=22, pady=10,
                      command=lambda k=key: show_view(k))
        b.pack(fill="x", padx=12, pady=3)
        nav_buttons[key] = b

    tk.Frame(sidebar, bg=SIDEBAR_BG).pack(expand=True, fill="both")

    def open_data_menu():
        """Compact popup for backup/restore/export/import (minimized)."""
        win = tk.Toplevel(root)
        win.title("Your Data")
        win.configure(bg=WHITE)
        win.resizable(False, False)
        win.transient(root)
        win.grab_set()
        label(win, "Your Data", font=F_H).pack(anchor="w", padx=18, pady=(16, 2))
        label(win, "Saved safely in AppData — updates never delete it.\n"
                   "One automatic backup is made every day.",
              font=F_SMALL, fg=MUTED).pack(anchor="w", padx=18, pady=(0, 10))
        options = [
            ("⛁  Backup Data", do_backup),
            ("↩  Restore Backup", do_restore),
            ("⇪  Export Backup File", do_export_backup),
            ("⇩  Import Backup File", do_import_backup),
            ("▦  Open Data Folder", do_open_data_folder),
        ]
        for text, cmd in options:
            ghost_button(win, text, lambda c=cmd: (win.destroy(), c()),
                         pady=9).pack(fill="x", padx=18, pady=3)
        ghost_button(win, "Close", win.destroy).pack(fill="x", padx=18,
                                                     pady=(8, 16))
        win.update_idletasks()
        x = root.winfo_rootx() + 24
        y = root.winfo_rooty() + root.winfo_height() - win.winfo_height() - 90
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    ghost_button(sidebar, "⛁  Your Data  ›", open_data_menu).pack(
        fill="x", padx=12, pady=4)
    ghost_button(sidebar, "⟳  Check for Updates",
                 lambda: check_updates(manual=True)).pack(fill="x", padx=12, pady=4)
    # crisp contact footer card
    foot = tk.Frame(sidebar, bg="#f8fafc", highlightbackground=BORDER,
                    highlightthickness=1)
    foot.pack(fill="x", padx=12, pady=(10, 14))
    label(foot, config.CONTACT_NAME, font=(FONT, 12, "bold"),
          bg="#f8fafc").pack(pady=(10, 0))
    label(foot, config.CONTACT_PHONE, font=(FONT, 12, "bold"), fg=TEAL,
          bg="#f8fafc").pack()
    label(foot, f"{config.BRAND}  •  v{config.VERSION}", font=F_SMALL,
          fg=MUTED, bg="#f8fafc").pack(pady=(2, 10))

    main = tk.Frame(root, bg=BG)
    main.pack(side="left", expand=True, fill="both")

    banner = tk.Frame(main, bg=ACCENT)
    banner_label = tk.Label(banner, text="", font=(FONT, 11, "bold"),
                            bg=ACCENT, fg=WHITE)
    banner_label.pack(side="left", padx=16, pady=10)
    banner_btn = tk.Button(banner, text="Update Now", font=(FONT, 11, "bold"),
                           bg=INK, fg=WHITE, relief="flat", bd=0, padx=16,
                           pady=6, cursor="hand2",
                           command=lambda: start_update_download())
    banner_btn.pack(side="right", padx=(0, 8), pady=6)
    tk.Button(banner, text="✕", font=F_BODY, bg=ACCENT, fg=WHITE, relief="flat",
              bd=0, cursor="hand2", command=banner.pack_forget).pack(
                  side="right", padx=(0, 4))

    content = tk.Frame(main, bg=BG)
    content.pack(expand=True, fill="both")

    status_bar = tk.Label(main, text="Ready.", font=F_SMALL, fg=MUTED, bg=BG,
                          anchor="w")
    status_bar.pack(fill="x", padx=18, pady=(0, 8))

    def set_status(text):
        status_bar.configure(text=text)

    def clear_content():
        for w in content.winfo_children():
            w.destroy()

    def page_title(text, subtitle=""):
        head = tk.Frame(content, bg=BG)
        head.pack(fill="x", padx=22, pady=(18, 6))
        tk.Label(head, text=text, font=F_TITLE, fg=INK, bg=BG).pack(anchor="w")
        if subtitle:
            tk.Label(head, text=subtitle, font=F_BODY, fg=MUTED, bg=BG).pack(anchor="w")
        return head

    def scrollable(parent):
        canvas = tk.Canvas(parent, bg=BG, highlightthickness=0)
        vsb = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=BG)
        inner.bind("<Configure>",
                   lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind("<Configure>",
                    lambda e: canvas.itemconfigure(win_id, width=e.width))
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side="left", expand=True, fill="both")
        vsb.pack(side="right", fill="y")
        canvas.bind_all("<MouseWheel>",
                        lambda e: canvas.yview_scroll(int(-e.delta / 120), "units"))
        return inner

    # ---------- Dashboard ----------
    def view_dashboard():
        ensure_auto_tasks(data, today_iso)
        page_title("Dashboard", f"Today: {today.strftime('%A, %d %B %Y')}")
        body = scrollable(content)

        uploads_today = sum(
            day_counts(get_day_work(data, today_iso, c["id"]))["uploads"]
            for c in data["clients"])
        alerts = sum(1 for c in data["clients"]
                     if client_status(data, c["id"], today_iso) == "red")
        tasks_today = tasks_for_day(data, today_iso)
        tasks_done = sum(1 for t in tasks_today if t.get("done"))

        stats = tk.Frame(body, bg=BG)
        stats.pack(fill="x", padx=22, pady=10)
        stat_defs = [
            ("Total Clients", len(data["clients"]), BLUE),
            ("Uploads Today", uploads_today, TEAL),
            ("Tasks Done Today", f"{tasks_done}/{len(tasks_today)}", ACCENT_DARK),
            ("Pending Alerts", alerts, RED if alerts else GREEN),
        ]
        for i, (title, value, colour) in enumerate(stat_defs):
            c = card(stats)
            c.grid(row=0, column=i, sticky="nsew", padx=6)
            stats.columnconfigure(i, weight=1)
            tk.Frame(c, bg=colour, height=5).pack(fill="x")
            label(c, str(value), font=F_BIG_NUM, fg=colour).pack(pady=(10, 0))
            label(c, title, font=F_SMALL_B, fg=MUTED).pack(pady=(0, 12))

        if alerts:
            alert_bar = tk.Frame(body, bg=RED_BG, highlightbackground=RED,
                                 highlightthickness=1)
            alert_bar.pack(fill="x", padx=28, pady=(4, 8))
            tk.Label(alert_bar,
                     text=f"⚠  {alerts} client(s) uploading pending today — "
                          "open To-Do Planner and complete the upload task.",
                     font=(FONT, 11, "bold"), bg=RED_BG, fg=RED).pack(
                         anchor="w", padx=14, pady=10)

        label(body, "Your Clients", font=F_H, bg=BG).pack(
            anchor="w", padx=28, pady=(8, 6))
        if not data["clients"]:
            label(body, "No clients yet. Go to Clients and add your first client.",
                  fg=MUTED, bg=BG).pack(anchor="w", padx=28)
        grid = tk.Frame(body, bg=BG)
        grid.pack(fill="x", padx=22, pady=(0, 20))
        for i, client in enumerate(data["clients"]):
            status = client_status(data, client["id"], today_iso)
            c = tk.Frame(grid, bg=WHITE,
                         highlightbackground=RED if status == "red" else GREEN,
                         highlightthickness=2)
            c.grid(row=i // 2, column=i % 2, sticky="nsew", padx=6, pady=6)
            grid.columnconfigure(i % 2, weight=1)
            top = tk.Frame(c, bg=WHITE)
            top.pack(fill="x", padx=16, pady=(14, 2))
            label(top, client.get("name", ""), font=(FONT, 15, "bold")).pack(side="left")
            status_badge(top, status).pack(side="right")
            sub = client.get("package", "") or "Social Media"
            if client.get("whatsapp"):
                sub += f"   •   WhatsApp {client['whatsapp']}"
            label(c, sub, font=F_SMALL, fg=MUTED).pack(anchor="w", padx=16)
            platform_badges(c, client).pack(anchor="w", padx=14, pady=8)
            completeness_bar(c, client).pack(anchor="w", padx=16)
            ctasks = tasks_for_day(data, today_iso, client["id"])
            cdone = sum(1 for t in ctasks if t.get("done"))
            w = get_day_work(data, today_iso, client["id"])
            dc = day_counts(w)
            label(c, f"Today: {cdone}/{len(ctasks)} tasks done  •  "
                     f"{dc['uploads']} uploads ({dc['reels']} reels, "
                     f"{dc['images']} images, {dc['carousels']} carousels)"
                     + ("  •  Ad running" if w["ad_run"] else ""),
                  font=F_SMALL, fg=MUTED).pack(anchor="w", padx=16, pady=(8, 4))
            ghost_button(c, "Open Today's Tasks →",
                         lambda cid=client["id"]: open_planner_day(today, cid)
                         ).pack(anchor="w", padx=16, pady=(2, 14))

    def open_planner_day(day, client_id=None):
        state["selected_day"] = day
        state["planner_year"] = day.year
        state["planner_month"] = day.month
        if client_id is not None:
            state["selected_client_id"] = client_id
        show_view("planner")

    # ---------- To-Do Planner (30-day) ----------
    def view_planner():
        ensure_auto_tasks(data, today_iso)
        page_title("To-Do Planner",
                   "Click any day to see and add tasks. Tick a task when it is done.")
        body = scrollable(content)

        # month navigation
        nav = tk.Frame(body, bg=BG)
        nav.pack(fill="x", padx=28, pady=(6, 8))
        ghost_button(nav, "◀  Previous Month",
                     lambda: shift_month(-1)).pack(side="left")
        tk.Label(nav, text=f"{calendar_mod.month_name[state['planner_month']]} "
                           f"{state['planner_year']}",
                 font=(FONT, 15, "bold"), fg=INK, bg=BG).pack(
                     side="left", expand=True)
        ghost_button(nav, "This Month",
                     lambda: open_planner_day(today)).pack(side="right", padx=(0, 8))
        ghost_button(nav, "Next Month  ▶",
                     lambda: shift_month(1)).pack(side="right")

        # calendar grid (modern canvas month view)
        cal_card = card(body)
        cal_card.pack(fill="x", padx=28, pady=(0, 12))
        month_days = planner_month(data, state["planner_year"],
                                   state["planner_month"])
        first_wd = month_days[0]["date"].weekday()
        weeks = (first_wd + len(month_days) + 6) // 7
        CW, CHH, HEAD = 132, 66, 30
        cal = tk.Canvas(cal_card, width=CW * 7, height=HEAD + CHH * weeks,
                        bg=WHITE, highlightthickness=0)
        cal.pack(padx=10, pady=10)
        for i, dn in enumerate(["Monday", "Tuesday", "Wednesday", "Thursday",
                                "Friday", "Saturday", "Sunday"]):
            cal.create_text(i * CW + CW / 2, 15, text=dn.upper(),
                            fill=MUTED, font=(FONT, 8, "bold"))
        for idx, info in enumerate(month_days):
            pos = first_wd + idx
            x = (pos % 7) * CW
            y = HEAD + (pos // 7) * CHH
            d = info["date"]
            is_today, is_sel = d == today, d == state["selected_day"]
            weekend = d.weekday() >= 5
            fill = INK if is_sel else ("#fff7e6" if is_today
                                       else "#f8fafc" if weekend else WHITE)
            cell = _rounded_rect(cal, x + 4, y + 4, x + CW - 4, y + CHH - 4,
                                 12, fill=fill,
                                 outline=ACCENT if is_today and not is_sel
                                 else BORDER, width=2 if is_today else 1)
            num = cal.create_text(
                x + 18, y + 20, text=str(d.day), anchor="w",
                fill=WHITE if is_sel else INK, font=(FONT, 14, "bold"))
            if is_today:
                cal.create_text(x + CW - 14, y + 20, text="TODAY", anchor="e",
                                fill=WHITE if is_sel else ACCENT_DARK,
                                font=(FONT, 7, "bold"))
            # status dots + tiny label
            if info["tasks_total"] and info["tasks_done"] == info["tasks_total"]:
                dot_c, txt = GREEN, "all done"
            elif info["tasks_total"]:
                dot_c = RED
                txt = f"{info['tasks_done']}/{info['tasks_total']} tasks"
            elif info["uploads"]:
                dot_c, txt = TEAL, f"{info['uploads']} uploads"
            else:
                dot_c, txt = "#d5dbe7", ""
            cal.create_oval(x + 14, y + CHH - 22, x + 24, y + CHH - 12,
                            fill=dot_c, outline="")
            if txt:
                cal.create_text(x + 30, y + CHH - 17, text=txt, anchor="w",
                                fill="#cbd5e1" if is_sel else MUTED,
                                font=(FONT, 8, "bold"))
            if info["uploads"] and info["tasks_total"]:
                cal.create_text(x + CW - 14, y + CHH - 17,
                                text=f"⬆{info['uploads']}", anchor="e",
                                fill=WHITE if is_sel else TEAL,
                                font=(FONT, 8, "bold"))
            for item in (cell, num):
                cal.tag_bind(item, "<Button-1>",
                             lambda e, dd=d: open_planner_day(dd))
                cal.tag_bind(item, "<Enter>",
                             lambda e: cal.configure(cursor="hand2"))

        # selected day panel
        sel = state["selected_day"]
        sel_iso = sel.isoformat()
        label(body, f"Tasks — {sel.strftime('%A, %d %B %Y')}"
              + ("  (Today)" if sel == today else ""),
              font=F_H, bg=BG).pack(anchor="w", padx=28, pady=(4, 6))

        # add task row
        add_card = card(body)
        add_card.pack(fill="x", padx=28, pady=(0, 10))
        add_row = tk.Frame(add_card, bg=WHITE)
        add_row.pack(fill="x", padx=14, pady=12)
        label(add_row, "Add task:", font=F_SMALL_B).pack(side="left")
        client_names = [c.get("name", "") for c in data["clients"]] or ["—"]
        client_var = tk.StringVar(value=client_names[0])
        if state["selected_client_id"] is not None:
            sc = get_client(data, state["selected_client_id"])
            if sc:
                client_var.set(sc.get("name", client_names[0]))
        combo = ttk.Combobox(add_row, textvariable=client_var,
                             values=client_names, state="readonly", width=20,
                             font=F_BODY)
        combo.pack(side="left", padx=8)
        title_entry = entry(add_row, width=42)
        title_entry.insert(0, AUTO_TASK_TITLE)
        title_entry.pack(side="left", padx=4, expand=True, fill="x")

        def do_add_task():
            name = client_var.get()
            client = next((c for c in data["clients"]
                           if c.get("name") == name), None)
            if not client:
                messagebox.showinfo("No client", "Add a client first.")
                return
            add_task(data, client["id"], sel_iso, title_entry.get())
            save_data(data)
            set_status(f"Task added for {name} on {sel_iso}.")
            show_view("planner")

        big_button(add_row, "+ Add Task", do_add_task, bg=TEAL).pack(
            side="left", padx=(8, 0))

        # task list grouped by client + daily counts
        day_tasks = tasks_for_day(data, sel_iso)
        for client in data["clients"]:
            status = client_status(data, client["id"], sel_iso) \
                if sel == today else None
            c = tk.Frame(body, bg=WHITE,
                         highlightbackground=(RED if status == "red"
                                              else GREEN if status == "green"
                                              else BORDER),
                         highlightthickness=2 if status else 1)
            c.pack(fill="x", padx=28, pady=5)
            top = tk.Frame(c, bg=WHITE)
            top.pack(fill="x", padx=16, pady=(12, 2))
            label(top, client.get("name", ""), font=(FONT, 13, "bold")).pack(side="left")
            if status:
                status_badge(top, status).pack(side="right")
            ctasks = [t for t in day_tasks if t.get("client_id") == client["id"]]
            if not ctasks:
                label(c, "No tasks for this day.", font=F_SMALL, fg=MUTED).pack(
                    anchor="w", padx=16, pady=(2, 6))
            for t in ctasks:
                row = tk.Frame(c, bg=WHITE)
                row.pack(fill="x", padx=16, pady=2)
                var = tk.BooleanVar(value=bool(t.get("done")))

                def toggle(task=t, v=var):
                    set_task_done(data, task["id"], v.get())
                    # ticking an upload task also records 1 post if none yet
                    if v.get() and "upload" in task.get("title", "").lower():
                        w = get_day_work(data, sel_iso, task["client_id"])
                        if w["posts"] == 0 and w["reels"] == 0:
                            set_day_work(data, sel_iso, task["client_id"], 1,
                                         w["reels"], w["ad_run"],
                                         w["report_sent"], w["notes"])
                    save_data(data)
                    show_view("planner")

                check_square(row, var, command=toggle).pack(side="left")
                label(row, t.get("title", "") + ("  (auto)" if t.get("auto") else ""),
                      font=(FONT, 11, "overstrike" if t.get("done") else "normal"),
                      fg=MUTED if t.get("done") else INK).pack(side="left", padx=4)
                ghost_button(row, "Delete",
                             lambda tid=t["id"]: (delete_task(data, tid),
                                                  save_data(data),
                                                  show_view("planner")),
                             fg=RED).pack(side="right")
            # platform-wise posting ticks: platforms x Reel/Image/Carousel
            w = get_day_work(data, sel_iso, client["id"])
            panel = tk.Frame(c, bg="#f8fafc", highlightbackground=BORDER,
                             highlightthickness=1)
            panel.pack(fill="x", padx=16, pady=(8, 14))
            label(panel, "Posting today — tick what you uploaded",
                  font=F_SMALL_B, bg="#f8fafc").pack(
                      anchor="w", padx=14, pady=(10, 4))
            grid = tk.Frame(panel, bg="#f8fafc")
            grid.pack(fill="x", padx=14)
            label(grid, "Platform", font=F_SMALL_B, fg=MUTED,
                  bg="#f8fafc").grid(row=0, column=0, sticky="w", pady=2)
            for j, (_ck, clabel) in enumerate(CONTENT_TYPES):
                label(grid, clabel, font=F_SMALL_B, fg=MUTED,
                      bg="#f8fafc").grid(row=0, column=j + 1, padx=16, pady=2)
            grid.columnconfigure(0, weight=1)
            badge_ref = {"w": None}
            for child in top.winfo_children():
                if isinstance(child, tk.Label) and "Uploading" in str(
                        child.cget("text")):
                    badge_ref["w"] = child

            def refresh_status(client=client, card_frame=c, badge=badge_ref):
                if sel != today:
                    return
                st = client_status(data, client["id"], sel_iso)
                card_frame.configure(
                    highlightbackground=RED if st == "red" else GREEN)
                if badge["w"] is not None:
                    if st == "green":
                        badge["w"].configure(text="  ✓ Uploading done  ",
                                             bg=GREEN_BG, fg=GREEN)
                    else:
                        badge["w"].configure(text="  ! Uploading pending  ",
                                             bg=RED_BG, fg=RED)

            for i, (pkey, _short, full, _colour, _main) in enumerate(PLATFORMS):
                has_link = bool(str(client.get(pkey, "")).strip())
                prow = tk.Frame(grid, bg="#f8fafc")
                prow.grid(row=i + 1, column=0, sticky="w", pady=3)
                platform_icon(prow, pkey, has_link, size=34,
                              bg="#f8fafc").pack(side="left")
                label(prow, full, font=(FONT, 11, "bold"),
                      fg=INK if has_link else "#9ca3af",
                      bg="#f8fafc").pack(side="left", padx=8)
                if not has_link:
                    label(prow, "(no link)", font=F_SMALL, fg="#b6bfce",
                          bg="#f8fafc").pack(side="left")
                for j, (ckey, _clabel) in enumerate(CONTENT_TYPES):
                    var = tk.BooleanVar(
                        value=bool(w["platforms"][pkey][ckey]))

                    def tick(v=var, pk=pkey, ck=ckey, client=client):
                        set_platform_tick(data, sel_iso, client["id"],
                                          pk, ck, v.get())
                        save_data(data)
                        refresh_status()
                        dc = day_counts(get_day_work(
                            data, sel_iso, client["id"]))
                        set_status(
                            f"{client.get('name','')} {sel_iso}: "
                            f"{dc['uploads']} upload(s) ticked.")

                    cellf = tk.Frame(grid, bg="#f8fafc")
                    cellf.grid(row=i + 1, column=j + 1, padx=16, pady=3)
                    check_square(cellf, var, command=tick,
                                 bg="#f8fafc", size=30).pack()
            # ad / report / notes row
            extra = tk.Frame(panel, bg="#f8fafc")
            extra.pack(fill="x", padx=14, pady=(8, 12))
            ad_var = tk.BooleanVar(value=bool(w["ad_run"]))
            rep_var = tk.BooleanVar(value=bool(w["report_sent"]))
            notes_entry = entry(extra, width=34)
            notes_entry.insert(0, w["notes"])

            def save_extra(client=client, av=ad_var, rpv=rep_var,
                           ne=notes_entry):
                old = get_day_work(data, sel_iso, client["id"])
                set_day_work(data, sel_iso, client["id"], old["posts"],
                             old["reels"], av.get(), rpv.get(), ne.get())
                save_data(data)
                set_status(f"Saved {client.get('name','')} for {sel_iso}.")
                refresh_status()

            check_square(extra, ad_var, bg="#f8fafc").pack(
                side="left", padx=(0, 4))
            label(extra, "Ad running", bg="#f8fafc").pack(side="left")
            check_square(extra, rep_var, bg="#f8fafc").pack(
                side="left", padx=(16, 4))
            label(extra, "Report sent", bg="#f8fafc").pack(side="left")
            label(extra, "Notes:", font=F_SMALL_B, bg="#f8fafc").pack(
                side="left", padx=(16, 4))
            notes_entry.pack(side="left", expand=True, fill="x")
            big_button(extra, "Save", save_extra, bg=INK).pack(
                side="left", padx=(10, 0))
            if w["posts"] or w["reels"]:
                label(panel, f"Old counts on this day: {w['posts']} posts, "
                             f"{w['reels']} reels (used only when no "
                             "platform ticks).",
                      font=F_SMALL, fg=MUTED, bg="#f8fafc").pack(
                          anchor="w", padx=14, pady=(0, 10))
        tk.Frame(body, bg=BG, height=16).pack()

    def shift_month(delta):
        m = state["planner_month"] + delta
        y = state["planner_year"] + (m - 1) // 12
        state["planner_month"] = (m - 1) % 12 + 1
        state["planner_year"] = y
        show_view("planner")

    # ---------- Clients ----------
    def view_clients():
        page_title("Clients", "Add and edit client profiles. Fill Facebook, "
                              "Instagram and TikTok links to reach 100%.")
        body = scrollable(content)
        form_vars = {}
        selected = {"id": state["selected_client_id"]}

        # client cards list
        grid = tk.Frame(body, bg=BG)
        grid.pack(fill="x", padx=22, pady=8)
        for i, client in enumerate(data["clients"]):
            status = client_status(data, client["id"], today_iso)
            is_sel = client["id"] == selected["id"]
            c = tk.Frame(grid, bg=WHITE,
                         highlightbackground=ACCENT if is_sel else BORDER,
                         highlightthickness=2 if is_sel else 1)
            c.grid(row=i // 2, column=i % 2, sticky="nsew", padx=6, pady=6)
            grid.columnconfigure(i % 2, weight=1)
            top = tk.Frame(c, bg=WHITE)
            top.pack(fill="x", padx=16, pady=(12, 2))
            label(top, client.get("name", ""), font=(FONT, 14, "bold")).pack(side="left")
            status_badge(top, status).pack(side="right")
            label(c, (client.get("package", "") or "Social Media")
                  + (f"  •  Rs {client['monthly_fee']}/month"
                     if client.get("monthly_fee") else ""),
                  font=F_SMALL, fg=MUTED).pack(anchor="w", padx=16)
            platform_badges(c, client).pack(anchor="w", padx=14, pady=8)
            completeness_bar(c, client).pack(anchor="w", padx=16, pady=(0, 12))
            c.bind("<Button-1>", lambda e, cid=client["id"]: select_client(cid))
            for child in c.winfo_children():
                child.bind("<Button-1>",
                           lambda e, cid=client["id"]: select_client(cid))

        def select_client(cid):
            state["selected_client_id"] = cid
            show_view("clients")

        # form
        form = card(body)
        form.pack(fill="x", padx=28, pady=(10, 20))
        label(form, "Client Details", font=F_H).pack(anchor="w", padx=18, pady=(14, 8))
        current = get_client(data, selected["id"]) if selected["id"] else None
        fields_frame = tk.Frame(form, bg=WHITE)
        fields_frame.pack(fill="x", padx=18)
        for idx, (key, text) in enumerate(CLIENT_FIELDS):
            r, col = idx // 2, idx % 2
            cell = tk.Frame(fields_frame, bg=WHITE)
            cell.grid(row=r, column=col, sticky="ew", padx=8, pady=5)
            fields_frame.columnconfigure(col, weight=1)
            label(cell, text, font=F_SMALL_B, fg=MUTED).pack(anchor="w")
            row = tk.Frame(cell, bg=WHITE)
            row.pack(fill="x")
            e = entry(row)
            e.pack(side="left", expand=True, fill="x")
            if current:
                e.insert(0, str(current.get(key, "")))
            form_vars[key] = e
            if key == "start_date":
                ghost_button(row, "📅", lambda ee=e: open_calendar(ee)).pack(
                    side="left", padx=(6, 0))

        btns = tk.Frame(form, bg=WHITE)
        btns.pack(fill="x", padx=18, pady=(12, 16))

        def collect():
            return {k: v.get() for k, v in form_vars.items()}

        def do_save():
            fields = collect()
            if not fields["name"].strip():
                messagebox.showinfo("Client name", "Please write the client name.")
                return
            if selected["id"] and get_client(data, selected["id"]):
                update_client(data, selected["id"], fields)
                set_status(f"Client saved: {fields['name']}")
            else:
                client = add_client(data, fields)
                state["selected_client_id"] = client["id"]
                set_status(f"New client added: {fields['name']}")
            ensure_auto_tasks(data, today_iso)
            save_data(data)
            show_view("clients")

        def do_new():
            state["selected_client_id"] = None
            show_view("clients")

        def do_delete():
            if not selected["id"]:
                return
            client = get_client(data, selected["id"])
            if client and messagebox.askyesno(
                    "Delete client",
                    f"Delete {client.get('name','')} and all its work data?"):
                delete_client(data, selected["id"])
                state["selected_client_id"] = (
                    data["clients"][0]["id"] if data["clients"] else None)
                save_data(data)
                show_view("clients")

        big_button(btns, "Save Client", do_save, bg=TEAL).pack(side="left")
        ghost_button(btns, "+ New Client", do_new).pack(side="left", padx=10)
        ghost_button(btns, "Delete Client", do_delete, fg=RED).pack(side="left")
        label(btns, "Click a client card above to edit it.",
              font=F_SMALL, fg=MUTED).pack(side="left", padx=14)

    # ---------- Reports ----------
    def view_reports():
        page_title("Reports", "Weekly and monthly work report for any client. "
                              "Copy and send it on WhatsApp.")
        body = scrollable(content)
        controls = card(body)
        controls.pack(fill="x", padx=28, pady=10)
        row = tk.Frame(controls, bg=WHITE)
        row.pack(fill="x", padx=16, pady=14)
        label(row, "Client:", font=F_SMALL_B).pack(side="left")
        names = [c.get("name", "") for c in data["clients"]] or ["—"]
        client_var = tk.StringVar(value=names[0])
        ttk.Combobox(row, textvariable=client_var, values=names,
                     state="readonly", width=22, font=F_BODY).pack(
                         side="left", padx=8)
        kind_var = tk.StringVar(value="weekly")
        for val, text in (("weekly", "Weekly"), ("monthly", "Monthly")):
            tk.Radiobutton(row, text=text, variable=kind_var, value=val,
                           bg=WHITE, font=F_BODY, cursor="hand2",
                           selectcolor=GREEN_BG).pack(side="left", padx=6)
        label(row, "Date:", font=F_SMALL_B).pack(side="left", padx=(16, 0))
        date_entry = entry(row, width=13)
        date_entry.insert(0, today_iso)
        date_entry.pack(side="left", padx=6)
        ghost_button(row, "📅", lambda: open_calendar(date_entry)).pack(side="left")

        result = card(body)
        result.pack(fill="x", padx=28, pady=(0, 10))
        summary_box = tk.Text(body, height=13, font=(FONT, 11), bg=WHITE, fg=INK,
                              relief="flat", highlightbackground=BORDER,
                              highlightthickness=1, padx=14, pady=12)
        summary_box.pack(fill="x", padx=28, pady=(0, 10))

        def generate():
            client = next((c for c in data["clients"]
                           if c.get("name") == client_var.get()), None)
            if not client:
                messagebox.showinfo("No client", "Add a client first.")
                return
            try:
                anchor = date.fromisoformat(date_entry.get().strip())
            except ValueError:
                anchor = today
            report = build_report(data, client["id"], kind_var.get(), anchor)
            for w in result.winfo_children():
                w.destroy()
            t = report["totals"]
            label(result, f"{client.get('name','')} — "
                          f"{report['start'].strftime('%d %b %Y')} to "
                          f"{report['end'].strftime('%d %b %Y')}",
                  font=F_H).pack(anchor="w", padx=16, pady=(12, 6))
            stats = tk.Frame(result, bg=WHITE)
            stats.pack(fill="x", padx=16, pady=(0, 12))
            for i, (title, value, colour) in enumerate([
                    ("Total Uploads", t.get("uploads", 0), BLUE),
                    ("Reels", t["reels"], TEAL),
                    ("Images", t.get("images", 0), "#e1306c"),
                    ("Carousels", t.get("carousels", 0), "#7c3aed"),
                    ("Ad Days", t["ad_days"], ACCENT_DARK),
                    ("Work Days", t["work_days"], GREEN)]):
                cell = tk.Frame(stats, bg="#f8fafc", highlightbackground=BORDER,
                                highlightthickness=1)
                cell.grid(row=0, column=i, sticky="nsew", padx=5)
                stats.columnconfigure(i, weight=1)
                label(cell, str(value), font=F_BIG_NUM, fg=colour,
                      bg="#f8fafc").pack(pady=(8, 0))
                label(cell, title, font=F_SMALL_B, fg=MUTED,
                      bg="#f8fafc").pack(pady=(0, 10))
            summary_box.delete("1.0", "end")
            summary_box.insert("1.0", summary_text(client.get("name", ""),
                                                   kind_var.get(), report))

        big_button(row, "Generate Report", generate, bg=INK).pack(
            side="right")

        actions = tk.Frame(body, bg=BG)
        actions.pack(fill="x", padx=28, pady=(0, 20))

        def do_copy():
            text = summary_box.get("1.0", "end").strip()
            if text:
                root.clipboard_clear()
                root.clipboard_append(text)
                set_status("Report summary copied. Paste it in WhatsApp.")

        def do_export():
            paths = export_csv(data)
            set_status("CSV exported: " + ", ".join(
                os.path.basename(p) for p in paths)
                + " (exports folder) — upload to your Google Sheet.")

        big_button(actions, "Copy Summary", do_copy, bg=TEAL).pack(side="left")
        ghost_button(actions, "Export CSV for Google Sheet",
                     do_export).pack(side="left", padx=10)
        ghost_button(actions, "Open Google Sheet",
                     lambda: webbrowser.open(config.GOOGLE_SHEET_URL)).pack(
                         side="left")
        generate()

    # ---------- view switching ----------
    VIEWS = {"dashboard": view_dashboard, "planner": view_planner,
             "clients": view_clients, "reports": view_reports}

    def show_view(key):
        state["view"] = key
        for k, b in nav_buttons.items():
            if k == key:
                b.configure(bg=NAV_ACTIVE_BG, fg=NAV_ACTIVE_FG)
            else:
                b.configure(bg=SIDEBAR_BG, fg=INK)
        clear_content()
        VIEWS[key]()

    # ---------- data safety (backup / restore / move) ----------
    def _replace_data(new_data):
        data.clear()
        data.update(new_data)
        ensure_auto_tasks(data, today_iso)
        save_data(data)
        state["selected_client_id"] = (data["clients"][0]["id"]
                                       if data["clients"] else None)
        show_view("dashboard")

    def do_backup():
        path = make_backup(data)
        set_status(f"Backup saved: {os.path.basename(path)}")
        messagebox.showinfo(
            "Backup saved",
            "Your data backup is saved in:\n" + BACKUP_DIR +
            "\n\nThe app also makes one automatic backup every day "
            "(last 10 are kept).")

    def do_restore():
        os.makedirs(BACKUP_DIR, exist_ok=True)
        src = filedialog.askopenfilename(
            title="Choose a backup to restore", initialdir=BACKUP_DIR,
            filetypes=[("Backup JSON", "*.json"), ("All files", "*.*")])
        if not src:
            return
        if not messagebox.askyesno(
                "Restore backup?",
                "Current data will be replaced by this backup.\n"
                "(A safety backup of current data is made first.)"):
            return
        try:
            _replace_data(restore_backup(src))
            set_status("Backup restored.")
        except Exception as exc:
            messagebox.showerror("Restore failed", str(exc))

    def do_export_backup():
        dest = filedialog.asksaveasfilename(
            title="Export backup file", defaultextension=".json",
            initialfile="client_work_manager_backup.json",
            filetypes=[("Backup JSON", "*.json")])
        if not dest:
            return
        export_backup_file(data, dest)
        set_status(f"Backup exported: {dest}")
        messagebox.showinfo(
            "Backup exported",
            "One file with all your data:\n" + dest +
            "\n\nKeep it in Google Drive or USB. On another PC, use "
            "'Import Backup File' to load it.")

    def do_import_backup():
        src = filedialog.askopenfilename(
            title="Choose backup file to import",
            filetypes=[("Backup JSON", "*.json"), ("All files", "*.*")])
        if not src:
            return
        if not messagebox.askyesno(
                "Import backup?",
                "Current data will be replaced by this file.\n"
                "(A safety backup of current data is made first.)"):
            return
        try:
            new_data = import_backup_file(src)
            make_backup(data)
            _replace_data(new_data)
            set_status("Backup imported.")
        except Exception as exc:
            messagebox.showerror("Import failed", str(exc))

    def do_open_data_folder():
        os.makedirs(DATA_DIR, exist_ok=True)
        try:
            if sys.platform.startswith("win"):
                os.startfile(DATA_DIR)  # noqa: S606 - user's own folder
            elif sys.platform == "darwin":
                os.system(f'open "{DATA_DIR}"')
            else:
                os.system(f'xdg-open "{DATA_DIR}"')
        except OSError:
            messagebox.showinfo("Data folder", DATA_DIR)

    # ---------- auto-update ----------
    def show_update_banner(release):
        state["update_release"] = release
        tag = release.get("tag_name", "")
        banner_label.configure(
            text=f"⬆  New version {tag} is available!  "
                 f"(You are on v{config.VERSION})")
        banner_btn.configure(text=f"Update to {tag}")
        banner.pack(fill="x", before=content)

    def check_updates(manual=False):
        def worker():
            release = fetch_latest_release()
            def done():
                if release and is_newer(release.get("tag_name", ""),
                                        config.VERSION):
                    show_update_banner(release)
                    if manual:
                        set_status("New version available — use the Update "
                                   "button at the top.")
                elif manual:
                    if release:
                        messagebox.showinfo(
                            "Up to date",
                            f"You are on the latest version (v{config.VERSION}).")
                    else:
                        messagebox.showerror(
                            "Update check failed",
                            "Could not reach GitHub. Check your internet "
                            "and try again.")
            root.after(0, done)
        threading.Thread(target=worker, daemon=True).start()

    def start_update_download():
        release = state.get("update_release")
        if not release:
            check_updates(manual=True)
            return
        asset = pick_asset(release)
        tag = release.get("tag_name", "")
        if not asset:
            webbrowser.open(release.get(
                "html_url", f"https://github.com/{config.GITHUB_REPO}/releases"))
            return
        banner_btn.configure(state="disabled", text="Downloading...")
        set_status(f"Downloading {tag}...")

        def worker():
            try:
                path = download_asset(asset, version=tag)
                error = None
            except Exception as exc:  # show real reason + browser fallback
                path, error = None, exc

            def done():
                banner_btn.configure(state="normal", text=f"Update to {tag}")
                if path:
                    set_status(f"Downloaded: {os.path.basename(path)}")
                    messagebox.showinfo(
                        "Update downloaded",
                        f"New version saved as:\n{path}\n\n"
                        "Close this app and run the new file. "
                        "Your data is saved safely in your AppData "
                        "folder, so the new version will show all "
                        "your clients automatically.")
                else:
                    set_status("Update download failed.")
                    if messagebox.askyesno(
                            "Download failed",
                            f"Update could not be downloaded.\nReason: {error}\n\n"
                            "Download in browser instead?"):
                        webbrowser.open(asset["browser_download_url"])
            root.after(0, done)
        threading.Thread(target=worker, daemon=True).start()

    show_view("dashboard")
    if MIGRATED_FROM:
        set_status("Your existing data was moved to the safe AppData "
                   "folder - updates will never delete it now.")
    root.after(1500, lambda: check_updates(manual=False))
    return root


def main():
    root = build_gui()
    root.mainloop()


if __name__ == "__main__":
    main()
