#!/usr/bin/env python3
"""
Client Work Manager - Skills with Hamid
PC app for managing social media clients: client profiles, daily work
checklist (posts, reels, ad, report), weekly/monthly reports with a
copy-paste Roman Urdu summary, and CSV export for Google Sheets.

Data is saved locally in client_data.json next to this file.
No internet, no login, no third-party CRM - data stays on your PC.
"""

import csv
import json
import os
import sys
import threading
import urllib.error
import urllib.request
import webbrowser
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(BASE_DIR, config.DATA_FILE)

CLIENT_FIELDS = [
    ("name", "Client Name"),
    ("whatsapp", "WhatsApp Number"),
    ("facebook", "Facebook Link"),
    ("instagram", "Instagram Link"),
    ("tiktok", "TikTok Link"),
    ("youtube", "YouTube Link"),
    ("package", "Package"),
    ("monthly_fee", "Monthly Fee (Rs)"),
    ("start_date", "Start Date (YYYY-MM-DD)"),
    ("notes", "Notes"),
]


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
                "package": "Social Media Management",
                "monthly_fee": "",
                "start_date": "",
                "notes": "Daily uploading",
            }
        ],
        # daily_work: {"2026-12-19": {"1": {"posts": 1, "reels": 2,
        #              "ad_run": true, "report_sent": false, "notes": ""}}}
        "daily_work": {},
        "next_client_id": 2,
    }


def load_data(path=DATA_PATH):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            data.setdefault("clients", [])
            data.setdefault("daily_work", {})
            if "next_client_id" not in data:
                ids = [c.get("id", 0) for c in data["clients"]]
                data["next_client_id"] = (max(ids) + 1) if ids else 1
            return data
        except (json.JSONDecodeError, OSError):
            pass
    return default_data()


def save_data(data, path=DATA_PATH):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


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


def get_day_work(data, day_iso, client_id):
    return data["daily_work"].get(day_iso, {}).get(
        str(client_id),
        {"posts": 0, "reels": 0, "ad_run": False, "report_sent": False, "notes": ""},
    )


def set_day_work(data, day_iso, client_id, posts, reels, ad_run, report_sent, notes):
    day = data["daily_work"].setdefault(day_iso, {})
    day[str(client_id)] = {
        "posts": max(0, int(posts)),
        "reels": max(0, int(reels)),
        "ad_run": bool(ad_run),
        "report_sent": bool(report_sent),
        "notes": str(notes).strip(),
    }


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
    totals = {"posts": 0, "reels": 0, "ad_days": 0, "report_days": 0, "work_days": 0}
    days = []
    d = start
    while d <= end:
        w = get_day_work(data, d.isoformat(), client_id)
        worked = w["posts"] > 0 or w["reels"] > 0 or w["ad_run"]
        totals["posts"] += w["posts"]
        totals["reels"] += w["reels"]
        totals["ad_days"] += 1 if w["ad_run"] else 0
        totals["report_days"] += 1 if w["report_sent"] else 0
        totals["work_days"] += 1 if worked else 0
        days.append({"date": d, "work": w, "worked": worked})
        d += timedelta(days=1)
    return {"start": start, "end": end, "totals": totals, "days": days}


def summary_text(client_name, kind, report):
    t = report["totals"]
    period_ur = "is week" if kind == "weekly" else "is month"
    lines = [
        "Assalam o Alaikum,",
        "",
        f"{period_ur.capitalize()} {client_name} ke liye kaam ki report:",
        f"- Posts upload: {t['posts']}",
        f"- Reels upload: {t['reels']}",
        f"- Ad chala: {t['ad_days']} din",
        f"- Kaam walay din: {t['work_days']} din",
        "",
        f"Period: {report['start'].strftime('%d %b %Y')} se {report['end'].strftime('%d %b %Y')} tak",
        "",
        "Shukriya,",
        f"{config.CONTACT_NAME} ({config.BRAND})",
        config.CONTACT_PHONE,
    ]
    return "\n".join(lines)


def export_csv(data, export_dir=None):
    """Write clients.csv and daily_work.csv. Returns list of file paths."""
    export_dir = export_dir or os.path.join(BASE_DIR, config.EXPORT_DIR)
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
                         "Ad Check/Run", "Report Sent", "Notes"])
        for day_iso in sorted(data["daily_work"]):
            for cid, w in sorted(data["daily_work"][day_iso].items()):
                writer.writerow([
                    day_iso, names.get(cid, cid), w.get("posts", 0),
                    w.get("reels", 0), "Yes" if w.get("ad_run") else "No",
                    "Yes" if w.get("report_sent") else "No", w.get("notes", ""),
                ])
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


def download_asset(asset, dest_dir=None, timeout=120):
    """Download a release asset next to the app. Returns saved path."""
    dest_dir = dest_dir or app_dir()
    name = os.path.basename(str(asset.get("name") or "ClientWorkManager-update"))
    dest = os.path.join(dest_dir, name)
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


# ---------------------------------------------------------------------------
# GUI (tkinter, black / gold - Skills with Hamid branding)
# ---------------------------------------------------------------------------

BG = "#0d0d0d"
PANEL = "#1a1a1a"
GOLD = "#d4af37"
GOLD_DARK = "#8a6d1f"
TEXT = "#f5f0e1"
MUTED = "#b8b0a0"
FIELD_BG = "#262626"


def build_gui():
    import tkinter as tk
    from tkinter import messagebox, ttk

    data = load_data()
    root = tk.Tk()
    root.title(f"{config.APP_NAME} v{config.APP_VERSION} - {config.BRAND}")
    root.geometry("980x680")
    root.minsize(860, 560)
    root.configure(bg=BG)

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure("TNotebook", background=BG, borderwidth=0)
    style.configure("TNotebook.Tab", background=PANEL, foreground=MUTED,
                    padding=(18, 8), font=("Segoe UI", 11, "bold"))
    style.map("TNotebook.Tab",
              background=[("selected", GOLD)], foreground=[("selected", "#000000")])
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 10))
    style.configure("Muted.TLabel", foreground=MUTED, font=("Segoe UI", 9))
    style.configure("Gold.TLabel", foreground=GOLD, font=("Segoe UI", 13, "bold"))
    style.configure("TButton", background=PANEL, foreground=GOLD,
                    font=("Segoe UI", 10, "bold"), padding=(12, 6), borderwidth=1)
    style.map("TButton", background=[("active", GOLD_DARK)],
              foreground=[("active", "#000000")])
    style.configure("Gold.TButton", background=GOLD, foreground="#000000")
    style.configure("TEntry", fieldbackground=FIELD_BG, foreground=TEXT,
                    insertcolor=GOLD, font=("Segoe UI", 10))
    style.configure("TCheckbutton", background=BG, foreground=TEXT,
                    font=("Segoe UI", 10))
    style.map("TCheckbutton", background=[("active", BG)])
    style.configure("TCombobox", fieldbackground=FIELD_BG, foreground=TEXT,
                    font=("Segoe UI", 10))
    style.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                    foreground=TEXT, font=("Segoe UI", 10), rowheight=26)
    style.configure("Treeview.Heading", background="#000000", foreground=GOLD,
                    font=("Segoe UI", 10, "bold"))
    style.map("Treeview", background=[("selected", GOLD_DARK)],
              foreground=[("selected", "#ffffff")])

    header = ttk.Frame(root)
    header.pack(fill="x", padx=16, pady=(12, 4))
    ttk.Label(header, text=config.APP_NAME, style="Gold.TLabel").pack(side="left")
    ttk.Label(header, text=f"  {config.BRAND}  |  {config.CONTACT_NAME} {config.CONTACT_PHONE}",
              style="Muted.TLabel").pack(side="left", pady=(4, 0))
    ttk.Label(header, text=f"  v{config.VERSION}",
              style="Muted.TLabel").pack(side="left", pady=(4, 0))
    ttk.Button(header, text="Check for Updates",
               command=lambda: check_for_updates(manual=True)).pack(side="right")

    notebook = ttk.Notebook(root)
    notebook.pack(fill="both", expand=True, padx=12, pady=8)

    # ---------------- Clients tab ----------------
    clients_tab = ttk.Frame(notebook)
    notebook.add(clients_tab, text="Clients")

    tree = ttk.Treeview(clients_tab, columns=("name", "whatsapp", "package", "fee"),
                        show="headings", height=10)
    for col, label, width in [("name", "Client Name", 220), ("whatsapp", "WhatsApp", 160),
                              ("package", "Package", 280), ("fee", "Monthly Fee", 140)]:
        tree.heading(col, text=label)
        tree.column(col, width=width)
    tree.pack(fill="both", expand=True, padx=8, pady=8)

    form = ttk.Frame(clients_tab)
    form.pack(fill="x", padx=8, pady=4)
    entries = {}
    for i, (key, label) in enumerate(CLIENT_FIELDS):
        r, c = divmod(i, 2)
        ttk.Label(form, text=label).grid(row=r, column=c * 2, sticky="e", padx=6, pady=3)
        e = ttk.Entry(form, width=34)
        e.grid(row=r, column=c * 2 + 1, sticky="we", padx=4, pady=3)
        entries[key] = e
    form.columnconfigure(1, weight=1)
    form.columnconfigure(3, weight=1)

    selected_id = {"value": None}

    def refresh_clients():
        tree.delete(*tree.get_children())
        for c in data["clients"]:
            tree.insert("", "end", iid=str(c["id"]),
                        values=(c.get("name", ""), c.get("whatsapp", ""),
                                c.get("package", ""), c.get("monthly_fee", "")))
        refresh_today()
        refresh_report_clients()

    def clear_form():
        selected_id["value"] = None
        for e in entries.values():
            e.delete(0, "end")

    def on_select(_event=None):
        sel = tree.selection()
        if not sel:
            return
        cid = int(sel[0])
        selected_id["value"] = cid
        for c in data["clients"]:
            if c["id"] == cid:
                for key, _l in CLIENT_FIELDS:
                    entries[key].delete(0, "end")
                    entries[key].insert(0, c.get(key, ""))

    tree.bind("<<TreeviewSelect>>", on_select)

    def save_client():
        fields = {k: e.get() for k, e in entries.items()}
        if not fields["name"].strip():
            messagebox.showwarning(config.APP_NAME, "Client ka naam lazmi hai.")
            return
        if selected_id["value"] is None:
            add_client(data, fields)
        else:
            update_client(data, selected_id["value"], fields)
        save_data(data)
        clear_form()
        refresh_clients()
        status.set("Client save ho gaya.")

    def remove_client():
        if selected_id["value"] is None:
            messagebox.showinfo(config.APP_NAME, "Pehle list se client select karo.")
            return
        if messagebox.askyesno(config.APP_NAME, "Ye client delete kar dun?"):
            delete_client(data, selected_id["value"])
            save_data(data)
            clear_form()
            refresh_clients()
            status.set("Client delete ho gaya.")

    btns = ttk.Frame(clients_tab)
    btns.pack(fill="x", padx=8, pady=6)
    ttk.Button(btns, text="Save Client", style="Gold.TButton",
               command=save_client).pack(side="left", padx=4)
    ttk.Button(btns, text="New / Clear", command=clear_form).pack(side="left", padx=4)
    ttk.Button(btns, text="Delete Client", command=remove_client).pack(side="left", padx=4)
    ttk.Label(btns, text="List se client select kar ke edit karo, ya New dabaa kar naya add karo.",
              style="Muted.TLabel").pack(side="left", padx=10)

    # ---------------- Today tab ----------------
    today_tab = ttk.Frame(notebook)
    notebook.add(today_tab, text="Aaj ka Kaam (Today)")

    date_row = ttk.Frame(today_tab)
    date_row.pack(fill="x", padx=8, pady=8)
    ttk.Label(date_row, text="Date (YYYY-MM-DD):").pack(side="left")
    date_var = tk.StringVar(value=date.today().isoformat())
    ttk.Entry(date_row, textvariable=date_var, width=14).pack(side="left", padx=6)
    ttk.Button(date_row, text="Aaj (Today)",
               command=lambda: (date_var.set(date.today().isoformat()), refresh_today())
               ).pack(side="left", padx=4)
    ttk.Button(date_row, text="Load Date", command=lambda: refresh_today()).pack(side="left", padx=4)
    ttk.Label(date_row, text="Roz ka kaam tick karo, phir Save dabao.",
              style="Muted.TLabel").pack(side="left", padx=10)

    today_canvas = tk.Canvas(today_tab, bg=BG, highlightthickness=0)
    today_scroll = ttk.Scrollbar(today_tab, orient="vertical", command=today_canvas.yview)
    today_inner = ttk.Frame(today_canvas)
    today_inner.bind("<Configure>",
                     lambda e: today_canvas.configure(scrollregion=today_canvas.bbox("all")))
    today_canvas.create_window((0, 0), window=today_inner, anchor="nw")
    today_canvas.configure(yscrollcommand=today_scroll.set)
    today_canvas.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=4)
    today_scroll.pack(side="right", fill="y", pady=4)

    today_widgets = {}

    def refresh_today():
        for child in today_inner.winfo_children():
            child.destroy()
        today_widgets.clear()
        day_iso = date_var.get().strip()
        headers = ["Client", "Posts", "Reels", "Ad Run", "Report Sent", "Notes"]
        for col, h in enumerate(headers):
            ttk.Label(today_inner, text=h, foreground=GOLD,
                      font=("Segoe UI", 10, "bold")).grid(row=0, column=col, padx=8, pady=4, sticky="w")
        if not data["clients"]:
            ttk.Label(today_inner, text="Koi client nahi. Clients tab se pehle client add karo.",
                      style="Muted.TLabel").grid(row=1, column=0, columnspan=6, padx=8, pady=8)
            return
        for r, c in enumerate(data["clients"], start=1):
            w = get_day_work(data, day_iso, c["id"])
            ttk.Label(today_inner, text=c.get("name", "")).grid(
                row=r, column=0, padx=8, pady=5, sticky="w")
            posts = tk.Spinbox(today_inner, from_=0, to=99, width=5,
                               bg=FIELD_BG, fg=TEXT, insertbackground=GOLD,
                               buttonbackground=PANEL)
            posts.delete(0, "end"); posts.insert(0, w["posts"])
            posts.grid(row=r, column=1, padx=8, pady=5)
            reels = tk.Spinbox(today_inner, from_=0, to=99, width=5,
                               bg=FIELD_BG, fg=TEXT, insertbackground=GOLD,
                               buttonbackground=PANEL)
            reels.delete(0, "end"); reels.insert(0, w["reels"])
            reels.grid(row=r, column=2, padx=8, pady=5)
            ad = tk.BooleanVar(value=w["ad_run"])
            ttk.Checkbutton(today_inner, variable=ad).grid(row=r, column=3, padx=8, pady=5)
            rep = tk.BooleanVar(value=w["report_sent"])
            ttk.Checkbutton(today_inner, variable=rep).grid(row=r, column=4, padx=8, pady=5)
            notes = ttk.Entry(today_inner, width=36)
            notes.insert(0, w["notes"])
            notes.grid(row=r, column=5, padx=8, pady=5, sticky="we")
            today_widgets[c["id"]] = (posts, reels, ad, rep, notes)

    def save_today():
        day_iso = date_var.get().strip()
        try:
            date.fromisoformat(day_iso)
        except ValueError:
            messagebox.showwarning(config.APP_NAME, "Date sahi likho: YYYY-MM-DD")
            return
        for cid, (posts, reels, ad, rep, notes) in today_widgets.items():
            try:
                p, rl = int(posts.get() or 0), int(reels.get() or 0)
            except ValueError:
                p, rl = 0, 0
            set_day_work(data, day_iso, cid, p, rl, ad.get(), rep.get(), notes.get())
        save_data(data)
        status.set(f"{day_iso} ka kaam save ho gaya.")

    save_row = ttk.Frame(today_tab)
    save_row.pack(fill="x", padx=8, pady=8)
    ttk.Button(save_row, text="Save Aaj ka Kaam", style="Gold.TButton",
               command=save_today).pack(side="left", padx=4)

    # ---------------- Reports tab ----------------
    reports_tab = ttk.Frame(notebook)
    notebook.add(reports_tab, text="Reports")

    rep_controls = ttk.Frame(reports_tab)
    rep_controls.pack(fill="x", padx=8, pady=8)
    ttk.Label(rep_controls, text="Client:").pack(side="left")
    report_client = ttk.Combobox(rep_controls, state="readonly", width=26)
    report_client.pack(side="left", padx=6)
    kind_var = tk.StringVar(value="weekly")
    ttk.Radiobutton(rep_controls, text="Weekly", variable=kind_var,
                    value="weekly").pack(side="left", padx=4)
    ttk.Radiobutton(rep_controls, text="Monthly", variable=kind_var,
                    value="monthly").pack(side="left", padx=4)
    ttk.Label(rep_controls, text="Date (YYYY-MM-DD):").pack(side="left", padx=(12, 0))
    report_date = tk.StringVar(value=date.today().isoformat())
    ttk.Entry(rep_controls, textvariable=report_date, width=14).pack(side="left", padx=6)
    ttk.Button(rep_controls, text="Report Banao", style="Gold.TButton",
               command=lambda: make_report()).pack(side="left", padx=6)

    report_text = tk.Text(reports_tab, bg=PANEL, fg=TEXT, insertbackground=GOLD,
                          font=("Consolas", 10), wrap="word", height=24)
    report_text.pack(fill="both", expand=True, padx=8, pady=6)

    def refresh_report_clients():
        names = [c.get("name", "") for c in data["clients"]]
        report_client["values"] = names
        if names and not report_client.get():
            report_client.current(0)

    def make_report():
        name = report_client.get()
        client = next((c for c in data["clients"] if c.get("name") == name), None)
        if client is None:
            messagebox.showinfo(config.APP_NAME, "Pehle client select karo.")
            return
        try:
            anchor = date.fromisoformat(report_date.get().strip())
        except ValueError:
            messagebox.showwarning(config.APP_NAME, "Date sahi likho: YYYY-MM-DD")
            return
        kind = kind_var.get()
        report = build_report(data, client["id"], kind, anchor)
        t = report["totals"]
        title = "WEEKLY REPORT" if kind == "weekly" else "MONTHLY REPORT"
        lines = [
            f"{title} - {name}",
            f"Period: {report['start'].isoformat()} se {report['end'].isoformat()} tak",
            "",
            f"Total Posts: {t['posts']}   Total Reels: {t['reels']}   "
            f"Ad walay din: {t['ad_days']}   Report walay din: {t['report_days']}   "
            f"Kaam walay din: {t['work_days']}",
            "",
            "Din ba din:",
        ]
        for d in report["days"]:
            w = d["work"]
            mark = "OK " if d["worked"] else "-- "
            lines.append(
                f"{mark}{d['date'].strftime('%a %d %b')}: posts {w['posts']}, "
                f"reels {w['reels']}, ad {'haan' if w['ad_run'] else 'nahi'}, "
                f"report {'bheji' if w['report_sent'] else 'nahi'}"
                + (f"  ({w['notes']})" if w["notes"] else ""))
        lines += ["", "-" * 50, "Client ko bhejne wali summary (Copy dabao):", "",
                  summary_text(name, kind, report)]
        report_text.delete("1.0", "end")
        report_text.insert("1.0", "\n".join(lines))
        status.set("Report tayyar hai.")

    def copy_report():
        text = report_text.get("1.0", "end").strip()
        marker = "Client ko bhejne wali summary (Copy dabao):"
        if marker in text:
            text = text.split(marker, 1)[1].strip()
        if not text:
            messagebox.showinfo(config.APP_NAME, "Pehle report banao.")
            return
        root.clipboard_clear()
        root.clipboard_append(text)
        status.set("Summary copy ho gayi - WhatsApp par paste kar do.")

    rep_btns = ttk.Frame(reports_tab)
    rep_btns.pack(fill="x", padx=8, pady=6)
    ttk.Button(rep_btns, text="Copy Summary", style="Gold.TButton",
               command=copy_report).pack(side="left", padx=4)
    ttk.Button(rep_btns, text="Export CSV (Google Sheet ke liye)",
               command=lambda: do_export()).pack(side="left", padx=4)
    ttk.Button(rep_btns, text="Open Google Sheet",
               command=lambda: webbrowser.open(config.GOOGLE_SHEET_URL)).pack(side="left", padx=4)

    def do_export():
        paths = export_csv(data)
        status.set("CSV export ho gaya: " + ", ".join(os.path.basename(p) for p in paths))
        messagebox.showinfo(
            config.APP_NAME,
            "Export tayyar hai:\n" + "\n".join(paths) +
            "\n\nGoogle Sheet khol kar File > Import se ye CSV files upload kar do, "
            "ya data copy-paste kar do.")

    status = tk.StringVar(value="Tayyar hai. Aaj ka kaam tick kar ke Save dabao.")
    ttk.Label(root, textvariable=status, style="Muted.TLabel").pack(
        fill="x", padx=16, pady=(0, 10))

    # ---------------- Auto-update ----------------
    def check_for_updates(manual=False):
        def worker():
            release = fetch_latest_release()
            root.after(0, lambda: on_release_checked(release, manual))

        threading.Thread(target=worker, daemon=True).start()

    def on_release_checked(release, manual):
        if not release or not release.get("tag_name"):
            if manual:
                messagebox.showinfo(
                    config.APP_NAME,
                    "Update check nahi ho saka. Internet check kar ke dobara try karo.")
            return
        tag = str(release["tag_name"])
        if not is_newer(tag, config.VERSION):
            if manual:
                messagebox.showinfo(
                    config.APP_NAME,
                    f"You are on the latest version (v{config.VERSION}).\n"
                    "Tum pehle se latest version par ho.")
            return
        new_version = tag.lstrip("vV")
        if not messagebox.askyesno(
                config.APP_NAME,
                f"New version {new_version} available. Update now?\n\n"
                f"Naya version {new_version} aa gaya hai. Abhi download karun?"):
            return
        asset = pick_asset(release)
        if asset is None:
            webbrowser.open(release.get("html_url") or
                            f"https://github.com/{config.GITHUB_REPO}/releases")
            return
        status.set(f"Update v{new_version} download ho raha hai...")

        def download_worker():
            try:
                saved = download_asset(asset)
                error = None
            except (urllib.error.URLError, OSError, KeyError) as exc:
                saved, error = None, exc
            root.after(0, lambda: on_download_done(saved, error, new_version))

        threading.Thread(target=download_worker, daemon=True).start()

    def on_download_done(saved, error, new_version):
        if error is not None or not saved:
            status.set("Update download nahi ho saka.")
            messagebox.showerror(
                config.APP_NAME,
                "Update download nahi ho saka. Internet check kar ke "
                "'Check for Updates' dobara dabao.")
            return
        status.set(f"Update v{new_version} download ho gaya.")
        messagebox.showinfo(
            config.APP_NAME,
            f"Update download ho gaya hai:\n{saved}\n\n"
            "Ab ye app band karo aur nayi file chala lo.\n"
            "Apni client_data.json file nayi app ke sath wali jagah par "
            "rakhna, taake tumhara data mehfooz rahe.")

    refresh_clients()
    # Startup par khamoshi se update check (naya version ho to hi dialog aayega)
    root.after(1500, lambda: check_for_updates(manual=False))
    root.mainloop()


def main():
    build_gui()


if __name__ == "__main__":
    main()
