#!/usr/bin/env python3
"""
Client Work Manager - Skills with Hamid
PC app for managing social media clients: client profiles, daily work
checklist (posts, reels, ad, report), weekly/monthly reports with a
copy-paste Roman Urdu summary, and CSV export for Google Sheets.

Data is saved locally in client_data.json next to this file.
No internet, no login, no third-party CRM - data stays on your PC.
"""

import calendar as calendar_mod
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


def week_dates(anchor):
    """Monday..Sunday dates of the week containing anchor."""
    monday = anchor - timedelta(days=anchor.weekday())
    return [monday + timedelta(days=i) for i in range(7)]


def day_status(data, day_iso):
    """'done' if every client worked that day, 'partial' if some, else 'none'."""
    if not data["clients"]:
        return "none"
    worked = 0
    for c in data["clients"]:
        w = get_day_work(data, day_iso, c["id"])
        if w["posts"] > 0 or w["reels"] > 0 or w["ad_run"]:
            worked += 1
    if worked == 0:
        return "none"
    return "done" if worked == len(data["clients"]) else "partial"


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


# ---------------------------------------------------------------------------
# GUI (tkinter, black / gold dashboard - Skills with Hamid branding)
# ---------------------------------------------------------------------------

# Shining premium palette: deep navy base, vibrant gold + jewel accents
BG = "#0b1026"
SIDEBAR_BG = "#131c42"
CARD = "#1a2450"
CARD_BORDER = "#3b4c96"
PANEL = "#26336b"
GOLD = "#ffc93c"
GOLD_BRIGHT = "#ffe873"
GOLD_DARK = "#c9930a"
TEXT = "#ffffff"
MUTED = "#b9c6f2"
FIELD_BG = "#101736"
GREEN = "#2ee6a8"
RED = "#ff6b81"
TEAL = "#22d3ee"
VIOLET = "#a78bfa"
CORAL = "#ff7a59"
ACCENTS = [GOLD, TEAL, VIOLET, CORAL, GREEN]

# Skills with Hamid logo (circular badge, 256x256 PNG, base64) - embedded so
# the single-file EXE needs no extra files.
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


def build_gui():
    import tkinter as tk
    from tkinter import messagebox, ttk

    data = load_data()
    root = tk.Tk()
    root.title(f"{config.APP_NAME} v{config.APP_VERSION} - {config.BRAND}")
    root.geometry("1180x760")
    root.minsize(940, 600)
    root.configure(bg=BG)

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=CARD)
    style.configure("Sidebar.TFrame", background=SIDEBAR_BG)
    style.configure("TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 10))
    style.configure("Card.TLabel", background=CARD, foreground=TEXT, font=("Segoe UI", 10))
    style.configure("Muted.TLabel", foreground=MUTED, font=("Segoe UI", 9))
    style.configure("CardMuted.TLabel", background=CARD, foreground=MUTED, font=("Segoe UI", 9))
    style.configure("Sidebar.TLabel", background=SIDEBAR_BG, foreground=TEXT,
                    font=("Segoe UI", 10))
    style.configure("SidebarMuted.TLabel", background=SIDEBAR_BG, foreground=MUTED,
                    font=("Segoe UI", 9))
    style.configure("H1.TLabel", foreground=TEXT, font=("Segoe UI", 20, "bold"))
    style.configure("H2.TLabel", foreground=TEAL, font=("Segoe UI", 13, "bold"))
    style.configure("CardH2.TLabel", background=CARD, foreground=TEAL,
                    font=("Segoe UI", 12, "bold"))
    style.configure("StatNum.TLabel", background=CARD, foreground=GOLD_BRIGHT,
                    font=("Segoe UI", 28, "bold"))
    style.configure("StatLabel.TLabel", background=CARD, foreground=MUTED,
                    font=("Segoe UI", 9, "bold"))
    style.configure("TButton", background=PANEL, foreground=GOLD,
                    font=("Segoe UI", 10, "bold"), padding=(14, 7), borderwidth=0)
    style.map("TButton", background=[("active", GOLD_DARK)],
              foreground=[("active", "#000000")])
    style.configure("Gold.TButton", background=GOLD, foreground="#000000",
                    font=("Segoe UI", 10, "bold"), padding=(16, 8))
    style.map("Gold.TButton", background=[("active", GOLD_BRIGHT)])
    style.configure("TEntry", fieldbackground=FIELD_BG, foreground=TEXT,
                    insertcolor=GOLD, font=("Segoe UI", 10), borderwidth=1, padding=5,
                    bordercolor=CARD_BORDER, lightcolor=CARD_BORDER,
                    darkcolor=CARD_BORDER)
    style.map("TEntry", bordercolor=[("focus", GOLD)])
    style.configure("TCheckbutton", background=CARD, foreground=TEXT,
                    font=("Segoe UI", 10))
    style.map("TCheckbutton", background=[("active", CARD)])
    style.configure("TRadiobutton", background=CARD, foreground=TEXT,
                    font=("Segoe UI", 10))
    style.map("TRadiobutton", background=[("active", CARD)])
    style.configure("TCombobox", fieldbackground=FIELD_BG, foreground=TEXT,
                    font=("Segoe UI", 10), padding=4)
    style.configure("Treeview", background=CARD, fieldbackground=CARD,
                    foreground=TEXT, font=("Segoe UI", 10), rowheight=30, borderwidth=0)
    style.configure("Treeview.Heading", background=SIDEBAR_BG, foreground=GOLD_BRIGHT,
                    font=("Segoe UI", 10, "bold"), padding=(8, 6))
    style.map("Treeview", background=[("selected", PANEL)],
              foreground=[("selected", GOLD_BRIGHT)])
    style.configure("Vertical.TScrollbar", background=PANEL, troughcolor=BG,
                    borderwidth=0, arrowcolor=GOLD)

    status = tk.StringVar(value="Tayyar hai. Aaj ka kaam tick kar ke Save dabao.")

    # ---------------- Layout: sidebar + main ----------------
    root.columnconfigure(1, weight=1)
    root.rowconfigure(0, weight=1)

    sidebar = tk.Frame(root, bg=SIDEBAR_BG, width=238)
    sidebar.grid(row=0, column=0, sticky="ns")
    sidebar.grid_propagate(False)
    sidebar.columnconfigure(0, weight=1)

    main = tk.Frame(root, bg=BG)
    main.grid(row=0, column=1, sticky="nsew")
    main.columnconfigure(0, weight=1)
    main.rowconfigure(1, weight=1)

    # Update banner (hidden until a newer version is found)
    banner = tk.Frame(main, bg=GOLD)
    banner_text = tk.Label(banner, bg=GOLD, fg="#000000",
                           font=("Segoe UI", 11, "bold"))
    banner_text.pack(side="left", padx=16, pady=9)
    banner_btn = tk.Button(banner, text="Update Karo", bg="#000000", fg=GOLD_BRIGHT,
                           font=("Segoe UI", 10, "bold"), relief="flat",
                           activebackground="#222222", activeforeground=GOLD_BRIGHT,
                           padx=16, pady=5, cursor="hand2", bd=0, highlightthickness=0)
    banner_btn.pack(side="right", padx=(6, 14), pady=6)
    banner_close = tk.Button(banner, text="✕", bg=GOLD, fg="#000000",
                             font=("Segoe UI", 10, "bold"), relief="flat",
                             activebackground=GOLD_BRIGHT, cursor="hand2", bd=0, highlightthickness=0,
                             command=lambda: banner.grid_remove())
    banner_close.pack(side="right", pady=6)

    content = tk.Frame(main, bg=BG)
    content.grid(row=1, column=0, sticky="nsew")
    content.columnconfigure(0, weight=1)
    content.rowconfigure(0, weight=1)

    status_bar = tk.Label(main, textvariable=status, bg=BG, fg=MUTED,
                          font=("Segoe UI", 9), anchor="w")
    status_bar.grid(row=2, column=0, sticky="we", padx=22, pady=(2, 10))

    views = {}
    nav_buttons = {}

    def show_view(name):
        for view_name, frame in views.items():
            if view_name == name:
                frame.grid(row=0, column=0, sticky="nsew")
            else:
                frame.grid_remove()
        for view_name, btn in nav_buttons.items():
            if view_name == name:
                btn.configure(bg=GOLD, fg="#000000", activebackground=GOLD_BRIGHT,
                              activeforeground="#000000")
            else:
                btn.configure(bg=SIDEBAR_BG, fg=TEXT, activebackground=PANEL,
                              activeforeground=GOLD_BRIGHT)
        if name == "dashboard":
            refresh_dashboard()
        if name == "today":
            refresh_week_strip()
            refresh_today()

    def make_card(parent, accent=None, **kw):
        outer = tk.Frame(parent, bg=accent or CARD_BORDER, **kw)
        inner = tk.Frame(outer, bg=CARD)
        pad = 2 if accent else 1
        inner.pack(fill="both", expand=True, padx=pad, pady=pad)
        return outer, inner

    # ---------------- Calendar date picker (stdlib only) ----------------
    def open_calendar(current_iso, on_pick):
        """Popup month calendar; clicking a date calls on_pick(date)."""
        try:
            start = date.fromisoformat(str(current_iso).strip())
        except (ValueError, AttributeError):
            start = date.today()
        state = {"year": start.year, "month": start.month}
        win = tk.Toplevel(root)
        win.title("Date Select Karo")
        win.configure(bg=BG)
        win.transient(root)
        win.resizable(False, False)
        win.grab_set()
        head = tk.Frame(win, bg=BG)
        head.pack(fill="x", padx=10, pady=(10, 4))
        prev_btn = tk.Button(head, text="◀", bg=PANEL, fg=GOLD_BRIGHT, relief="flat",
                             font=("Segoe UI", 11, "bold"), cursor="hand2", bd=0,
                             padx=10, pady=4, activebackground=GOLD, activeforeground="#000000")
        prev_btn.pack(side="left")
        title = tk.Label(head, bg=BG, fg=GOLD_BRIGHT, font=("Segoe UI", 12, "bold"))
        title.pack(side="left", expand=True)
        next_btn = tk.Button(head, text="▶", bg=PANEL, fg=GOLD_BRIGHT, relief="flat",
                             font=("Segoe UI", 11, "bold"), cursor="hand2", bd=0,
                             padx=10, pady=4, activebackground=GOLD, activeforeground="#000000")
        next_btn.pack(side="right")
        grid = tk.Frame(win, bg=BG)
        grid.pack(padx=10, pady=(2, 6))
        for i, dn in enumerate(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]):
            tk.Label(grid, text=dn, bg=BG, fg=TEAL, width=5,
                     font=("Segoe UI", 9, "bold")).grid(row=0, column=i, pady=2)
        body = tk.Frame(win, bg=BG)
        body.pack(padx=10, pady=(0, 4))
        tk.Button(win, text="Aaj (Today)", bg=GOLD, fg="#000000", relief="flat",
                  font=("Segoe UI", 10, "bold"), cursor="hand2", bd=0, padx=16, pady=6,
                  activebackground=GOLD_BRIGHT,
                  command=lambda: (on_pick(date.today()), win.destroy())).pack(pady=(2, 12))

        def render():
            for child in body.winfo_children():
                child.destroy()
            y, m = state["year"], state["month"]
            title.configure(text=f"{calendar_mod.month_name[m]} {y}")
            today = date.today()
            for r, week in enumerate(calendar_mod.monthcalendar(y, m)):
                for c, day_num in enumerate(week):
                    if day_num == 0:
                        tk.Label(body, text="", bg=BG, width=5).grid(row=r, column=c)
                        continue
                    d = date(y, m, day_num)
                    if d == start:
                        bgc, fgc = GOLD, "#000000"
                    elif d == today:
                        bgc, fgc = TEAL, "#000000"
                    else:
                        bgc, fgc = CARD, TEXT
                    tk.Button(body, text=str(day_num), bg=bgc, fg=fgc, relief="flat",
                              width=5, font=("Segoe UI", 10, "bold"), cursor="hand2", bd=0,
                              pady=5, activebackground=GOLD_BRIGHT, activeforeground="#000000",
                              command=lambda dd=d: (on_pick(dd), win.destroy())
                              ).grid(row=r, column=c, padx=2, pady=2)

        def shift(months):
            m = state["month"] + months
            state["year"] += (m - 1) // 12
            state["month"] = (m - 1) % 12 + 1
            render()

        prev_btn.configure(command=lambda: shift(-1))
        next_btn.configure(command=lambda: shift(1))
        render()
        win.update_idletasks()
        x = root.winfo_rootx() + (root.winfo_width() - win.winfo_width()) // 2
        y = root.winfo_rooty() + (root.winfo_height() - win.winfo_height()) // 2
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    def calendar_button(parent, get_iso, on_pick):
        return tk.Button(parent, text="📅", bg=PANEL, fg=GOLD_BRIGHT, relief="flat",
                         font=("Segoe UI", 11), cursor="hand2", bd=0, padx=8, pady=2,
                         activebackground=GOLD, activeforeground="#000000",
                         command=lambda: open_calendar(get_iso(), on_pick))

    # ---------------- Sidebar content ----------------
    logo_img = None
    try:
        logo_img = tk.PhotoImage(data=LOGO_B64).subsample(2, 2)  # 128x128
        tk.Label(sidebar, image=logo_img, bg=SIDEBAR_BG).grid(
            row=0, column=0, pady=(22, 6))
    except tk.TclError:
        logo_img = None
    tk.Label(sidebar, text=config.APP_NAME, bg=SIDEBAR_BG, fg=GOLD_BRIGHT,
             font=("Segoe UI", 14, "bold")).grid(row=1, column=0, padx=12)
    tk.Label(sidebar, text=config.BRAND, bg=SIDEBAR_BG, fg=MUTED,
             font=("Segoe UI", 9)).grid(row=2, column=0, pady=(0, 18))

    nav_items = [
        ("dashboard", "▦  Dashboard"),
        ("clients", "👥  Clients"),
        ("today", "📅  Week ka Kaam"),
        ("reports", "📊  Reports"),
    ]
    row = 3
    for view_name, label in nav_items:
        btn = tk.Button(sidebar, text=label, anchor="w", relief="flat",
                        bg=SIDEBAR_BG, fg=TEXT, font=("Segoe UI", 11, "bold"),
                        activebackground=PANEL, activeforeground=GOLD_BRIGHT,
                        padx=22, pady=11, cursor="hand2", bd=0, highlightthickness=0,
                        command=lambda n=view_name: show_view(n))
        btn.grid(row=row, column=0, sticky="we", padx=10, pady=3)
        nav_buttons[view_name] = btn
        row += 1

    sidebar.rowconfigure(row, weight=1)
    row += 1
    tk.Button(sidebar, text="⟳  Check for Updates", relief="flat",
              bg=PANEL, fg=GOLD, font=("Segoe UI", 10, "bold"),
              activebackground=GOLD_DARK, activeforeground="#000000",
              padx=14, pady=9, cursor="hand2", bd=0, highlightthickness=0,
              command=lambda: check_for_updates(manual=True)).grid(
        row=row, column=0, sticky="we", padx=14, pady=(6, 4))
    row += 1
    tk.Label(sidebar, text=f"v{config.VERSION}", bg=SIDEBAR_BG, fg=MUTED,
             font=("Segoe UI", 9)).grid(row=row, column=0)
    row += 1
    tk.Label(sidebar, text=f"{config.CONTACT_NAME}\n{config.CONTACT_PHONE}",
             bg=SIDEBAR_BG, fg=MUTED, font=("Segoe UI", 9),
             justify="center").grid(row=row, column=0, pady=(4, 16))

    # ---------------- Dashboard view ----------------
    dash = tk.Frame(content, bg=BG)
    views["dashboard"] = dash
    dash.columnconfigure(0, weight=1)

    dash_head = tk.Frame(dash, bg=BG)
    dash_head.grid(row=0, column=0, sticky="we", padx=24, pady=(20, 4))
    ttk.Label(dash_head, text="Dashboard", style="H1.TLabel").pack(side="left")
    dash_date = tk.Label(dash_head, bg=BG, fg=MUTED, font=("Segoe UI", 10))
    dash_date.pack(side="left", padx=14, pady=(10, 0))
    ttk.Label(dash, text="Aaj ka kaam, is week ki progress aur pending clients — sab ek nazar mein.",
              style="Muted.TLabel").grid(row=1, column=0, sticky="w", padx=24, pady=(0, 14))

    cards_row = tk.Frame(dash, bg=BG)
    cards_row.grid(row=2, column=0, sticky="we", padx=18)
    stat_vars = {}
    stat_defs = [
        ("clients", "TOTAL CLIENTS"),
        ("posts_today", "AAJ POSTS"),
        ("reels_today", "AAJ REELS"),
        ("ads_today", "ADS AAJ"),
        ("week_total", "IS WEEK POSTS+REELS"),
    ]
    for i, (key, label) in enumerate(stat_defs):
        cards_row.columnconfigure(i, weight=1, uniform="stat")
        accent = ACCENTS[i % len(ACCENTS)]
        outer, inner = make_card(cards_row, accent=accent)
        outer.grid(row=0, column=i, sticky="nsew", padx=6, pady=4)
        var = tk.StringVar(value="0")
        stat_vars[key] = var
        tk.Label(inner, textvariable=var, bg=CARD, fg=accent,
                 font=("Segoe UI", 28, "bold")).pack(pady=(14, 0))
        tk.Label(inner, text=label, bg=CARD, fg=MUTED,
                 font=("Segoe UI", 8, "bold")).pack(pady=(0, 14))
        # glowing top accent strip
        tk.Frame(inner, bg=accent, height=4).place(relx=0, rely=0, relwidth=1)

    pending_outer, pending_inner = make_card(dash, accent=CORAL)
    pending_outer.grid(row=3, column=0, sticky="we", padx=24, pady=(14, 6))
    ttk.Label(pending_inner, text="Aaj ka kaam baqi hai", style="CardH2.TLabel").pack(
        anchor="w", padx=16, pady=(12, 4))
    pending_label = tk.Label(pending_inner, bg=CARD, fg=TEXT, font=("Segoe UI", 10),
                             justify="left", anchor="w")
    pending_label.pack(anchor="w", padx=16, pady=(0, 14))

    actions_outer, actions_inner = make_card(dash, accent=TEAL)
    actions_outer.grid(row=4, column=0, sticky="we", padx=24, pady=6)
    ttk.Label(actions_inner, text="Quick Actions", style="CardH2.TLabel").pack(
        anchor="w", padx=16, pady=(12, 8))
    actions_row = tk.Frame(actions_inner, bg=CARD)
    actions_row.pack(anchor="w", padx=12, pady=(0, 14))
    ttk.Button(actions_row, text="📅 Week ka Kaam Tick Karo", style="Gold.TButton",
               command=lambda: show_view("today")).pack(side="left", padx=4)
    ttk.Button(actions_row, text="👥 Clients",
               command=lambda: show_view("clients")).pack(side="left", padx=4)
    ttk.Button(actions_row, text="📊 Weekly Report",
               command=lambda: show_view("reports")).pack(side="left", padx=4)
    ttk.Button(actions_row, text="Export CSV",
               command=lambda: do_export()).pack(side="left", padx=4)
    ttk.Button(actions_row, text="Open Google Sheet",
               command=lambda: webbrowser.open(config.GOOGLE_SHEET_URL)).pack(side="left", padx=4)

    def refresh_dashboard():
        today_iso = date.today().isoformat()
        dash_date.configure(text=date.today().strftime("%A, %d %B %Y"))
        posts = reels = ads = 0
        pending = []
        for c in data["clients"]:
            w = get_day_work(data, today_iso, c["id"])
            posts += w["posts"]
            reels += w["reels"]
            ads += 1 if w["ad_run"] else 0
            if w["posts"] == 0 and w["reels"] == 0 and not w["ad_run"]:
                pending.append(c.get("name", ""))
        week_posts = week_reels = 0
        for c in data["clients"]:
            rep = build_report(data, c["id"], "weekly", date.today())
            week_posts += rep["totals"]["posts"]
            week_reels += rep["totals"]["reels"]
        stat_vars["clients"].set(str(len(data["clients"])))
        stat_vars["posts_today"].set(str(posts))
        stat_vars["reels_today"].set(str(reels))
        stat_vars["ads_today"].set(str(ads))
        stat_vars["week_total"].set(str(week_posts + week_reels))
        if not data["clients"]:
            pending_label.configure(
                text="Abhi koi client nahi. Clients mein ja kar pehla client add karo.",
                fg=MUTED)
        elif pending:
            pending_label.configure(
                text="⏳  " + ", ".join(pending) +
                     "\nIn clients ka aaj ka kaam abhi tick nahi hua.",
                fg=TEXT)
        else:
            pending_label.configure(
                text="✅  Sab clients ka aaj ka kaam ho gaya hai. Zabardast!",
                fg=GREEN)

    # ---------------- Clients view ----------------
    clients_view = tk.Frame(content, bg=BG)
    views["clients"] = clients_view
    clients_view.columnconfigure(0, weight=1)
    clients_view.rowconfigure(1, weight=1)
    ttk.Label(clients_view, text="Clients", style="H1.TLabel").grid(
        row=0, column=0, sticky="w", padx=24, pady=(20, 10))

    tree_outer, tree_inner = make_card(clients_view)
    tree_outer.grid(row=1, column=0, sticky="nsew", padx=24, pady=(0, 10))
    tree = ttk.Treeview(tree_inner, columns=("name", "whatsapp", "package", "fee"),
                        show="headings", height=8)
    for col, label, width in [("name", "Client Name", 240), ("whatsapp", "WhatsApp", 180),
                              ("package", "Package", 300), ("fee", "Monthly Fee", 150)]:
        tree.heading(col, text=label)
        tree.column(col, width=width)
    tree.pack(fill="both", expand=True, padx=2, pady=2)

    form_outer, form_inner = make_card(clients_view)
    form_outer.grid(row=2, column=0, sticky="we", padx=24, pady=(0, 8))
    ttk.Label(form_inner, text="Client Details", style="CardH2.TLabel").grid(
        row=0, column=0, columnspan=4, sticky="w", padx=14, pady=(10, 4))
    entries = {}
    for i, (key, label) in enumerate(CLIENT_FIELDS):
        r, c = divmod(i, 2)
        tk.Label(form_inner, text=label, bg=CARD, fg=MUTED,
                 font=("Segoe UI", 9)).grid(row=r + 1, column=c * 2, sticky="e",
                                            padx=(14, 6), pady=4)
        e = ttk.Entry(form_inner, width=34)
        e.grid(row=r + 1, column=c * 2 + 1, sticky="we", padx=(0, 14), pady=4)
        entries[key] = e
    form_inner.columnconfigure(1, weight=1)
    form_inner.columnconfigure(3, weight=1)
    # Calendar picker for Start Date
    sd_old = entries["start_date"]
    sd_info = sd_old.grid_info()
    sd_old.destroy()
    sd_frame = tk.Frame(form_inner, bg=CARD)
    sd_frame.grid(row=sd_info["row"], column=sd_info["column"], sticky="we",
                  padx=(0, 14), pady=4)
    sd_entry = ttk.Entry(sd_frame)
    sd_entry.pack(side="left", fill="x", expand=True)
    entries["start_date"] = sd_entry

    def _pick_start_date(d):
        sd_entry.delete(0, "end")
        sd_entry.insert(0, d.isoformat())

    calendar_button(sd_frame, lambda: sd_entry.get(), _pick_start_date).pack(
        side="left", padx=(6, 0))

    selected_id = {"value": None}

    def refresh_clients():
        tree.delete(*tree.get_children())
        for c in data["clients"]:
            tree.insert("", "end", iid=str(c["id"]),
                        values=(c.get("name", ""), c.get("whatsapp", ""),
                                c.get("package", ""), c.get("monthly_fee", "")))
        refresh_today()
        refresh_report_clients()
        refresh_dashboard()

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

    btns = tk.Frame(clients_view, bg=BG)
    btns.grid(row=3, column=0, sticky="we", padx=24, pady=(2, 12))
    ttk.Button(btns, text="Save Client", style="Gold.TButton",
               command=save_client).pack(side="left", padx=(0, 6))
    ttk.Button(btns, text="New / Clear", command=clear_form).pack(side="left", padx=6)
    ttk.Button(btns, text="Delete Client", command=remove_client).pack(side="left", padx=6)
    ttk.Label(btns, text="List se client select kar ke edit karo, ya New dabaa kar naya add karo.",
              style="Muted.TLabel").pack(side="left", padx=12)

    # ---------------- Week view (daily work, week-wise) ----------------
    today_view = tk.Frame(content, bg=BG)
    views["today"] = today_view
    today_view.columnconfigure(0, weight=1)
    today_view.rowconfigure(4, weight=1)
    ttk.Label(today_view, text="Week ka Kaam", style="H1.TLabel").grid(
        row=0, column=0, sticky="w", padx=24, pady=(20, 2))
    ttk.Label(today_view,
              text="Din par click karo — us din ki uploading tick karo ya dekho ke kya upload hua tha.",
              style="Muted.TLabel").grid(row=1, column=0, sticky="w", padx=24, pady=(0, 10))

    week_state = {"monday": week_dates(date.today())[0], "selected": date.today()}
    date_var = tk.StringVar(value=date.today().isoformat())

    week_nav = tk.Frame(today_view, bg=BG)
    week_nav.grid(row=2, column=0, sticky="we", padx=24, pady=(0, 8))
    ttk.Button(week_nav, text="◀ Pichla Week",
               command=lambda: shift_week(-7)).pack(side="left", padx=(0, 6))
    week_label = tk.Label(week_nav, bg=BG, fg=GOLD_BRIGHT,
                          font=("Segoe UI", 12, "bold"))
    week_label.pack(side="left", padx=8)
    ttk.Button(week_nav, text="Agla Week ▶",
               command=lambda: shift_week(7)).pack(side="left", padx=6)
    ttk.Button(week_nav, text="Is Week", style="Gold.TButton",
               command=lambda: select_day(date.today())).pack(side="left", padx=6)
    calendar_button(week_nav, lambda: date_var.get(),
                    lambda d: select_day(d)).pack(side="left", padx=6)
    tk.Label(week_nav, text="Calendar se date select karo", bg=BG, fg=MUTED,
             font=("Segoe UI", 9)).pack(side="left", padx=2)
    ttk.Button(week_nav, text="💾 Save Kaam", style="Gold.TButton",
               command=lambda: save_today()).pack(side="right", padx=4)

    week_strip = tk.Frame(today_view, bg=BG)
    week_strip.grid(row=3, column=0, sticky="we", padx=18, pady=(0, 10))
    for i in range(7):
        week_strip.columnconfigure(i, weight=1, uniform="day")

    day_heading = tk.Label(today_view, bg=BG, fg=TEAL, font=("Segoe UI", 13, "bold"))
    # (gridded inside refresh_week_strip area below via canvas row offset)

    def select_day(d):
        week_state["selected"] = d
        week_state["monday"] = week_dates(d)[0]
        date_var.set(d.isoformat())
        refresh_week_strip()
        refresh_today()

    def shift_week(days):
        week_state["monday"] = week_state["monday"] + timedelta(days=days)
        # keep selection inside the shown week (same weekday)
        week_state["selected"] = week_state["selected"] + timedelta(days=days)
        date_var.set(week_state["selected"].isoformat())
        refresh_week_strip()
        refresh_today()

    def refresh_week_strip():
        for child in week_strip.winfo_children():
            child.destroy()
        monday = week_state["monday"]
        sunday = monday + timedelta(days=6)
        week_label.configure(
            text=f"{monday.strftime('%d %b')}  –  {sunday.strftime('%d %b %Y')}")
        today = date.today()
        for i, d in enumerate(week_dates(monday)):
            iso = d.isoformat()
            status_day = day_status(data, iso)
            selected = d == week_state["selected"]
            accent = GOLD if selected else (TEAL if d == today else CARD_BORDER)
            outer, inner = make_card(week_strip, accent=accent)
            outer.grid(row=0, column=i, sticky="nsew", padx=5, pady=3)
            inner.configure(bg=PANEL if selected else CARD)
            card_bg = PANEL if selected else CARD
            mark, mark_fg = {"done": ("✓ Ho gaya", GREEN),
                             "partial": ("● Kuch baqi", GOLD_BRIGHT),
                             "none": ("○ Baqi hai", MUTED)}[status_day]
            if d > today and status_day == "none":
                mark, mark_fg = "○ Aanay wala", MUTED
            widgets = [
                tk.Label(inner, text=d.strftime("%a").upper(), bg=card_bg,
                         fg=TEAL if d == today else MUTED,
                         font=("Segoe UI", 9, "bold")),
                tk.Label(inner, text=str(d.day), bg=card_bg,
                         fg=GOLD_BRIGHT if selected else TEXT,
                         font=("Segoe UI", 20, "bold")),
                tk.Label(inner, text="AAJ" if d == today else d.strftime("%b"),
                         bg=card_bg, fg=GOLD if d == today else MUTED,
                         font=("Segoe UI", 8, "bold")),
                tk.Label(inner, text=mark, bg=card_bg, fg=mark_fg,
                         font=("Segoe UI", 8, "bold")),
            ]
            for wdg in widgets:
                wdg.pack(pady=1)
                wdg.bind("<Button-1>", lambda e, dd=d: select_day(dd))
            inner.bind("<Button-1>", lambda e, dd=d: select_day(dd))
        sel = week_state["selected"]
        day_heading.configure(
            text=f"{sel.strftime('%A, %d %B %Y')}" +
                 ("  (Aaj)" if sel == today else "") + " ka kaam:")

    today_canvas = tk.Canvas(today_view, bg=BG, highlightthickness=0)
    today_scroll = ttk.Scrollbar(today_view, orient="vertical", command=today_canvas.yview)
    today_inner = tk.Frame(today_canvas, bg=BG)
    today_inner.bind("<Configure>",
                     lambda e: today_canvas.configure(scrollregion=today_canvas.bbox("all")))
    today_window = today_canvas.create_window((0, 0), window=today_inner, anchor="nw")
    today_canvas.bind("<Configure>",
                      lambda e: today_canvas.itemconfigure(today_window, width=e.width))
    today_canvas.configure(yscrollcommand=today_scroll.set)
    day_heading.grid(row=4, column=0, sticky="w", padx=24, pady=(0, 6))
    today_view.rowconfigure(4, weight=0)
    today_view.rowconfigure(5, weight=1)
    today_canvas.grid(row=5, column=0, sticky="nsew", padx=(18, 0), pady=(0, 12))
    today_scroll.grid(row=5, column=1, sticky="ns", pady=(0, 12), padx=(0, 8))
    today_canvas.bind_all("<MouseWheel>",
                          lambda e: today_canvas.yview_scroll(int(-e.delta / 120), "units"))

    today_widgets = {}

    def refresh_today():
        for child in today_inner.winfo_children():
            child.destroy()
        today_widgets.clear()
        today_inner.columnconfigure(0, weight=1)
        day_iso = date_var.get().strip()
        if not data["clients"]:
            ttk.Label(today_inner, text="Koi client nahi. Clients mein ja kar pehle client add karo.",
                      style="Muted.TLabel").grid(row=0, column=0, padx=14, pady=14, sticky="w")
            return
        for r, c in enumerate(data["clients"]):
            w = get_day_work(data, day_iso, c["id"])
            outer, inner = make_card(today_inner, accent=ACCENTS[r % len(ACCENTS)])
            outer.grid(row=r, column=0, sticky="we", padx=6, pady=5)
            tk.Label(inner, text=c.get("name", ""), bg=CARD,
                     fg=ACCENTS[r % len(ACCENTS)],
                     font=("Segoe UI", 12, "bold"), width=20, anchor="w").grid(
                row=0, column=0, padx=(14, 8), pady=12, sticky="w")
            tk.Label(inner, text="Posts", bg=CARD, fg=MUTED,
                     font=("Segoe UI", 9)).grid(row=0, column=1, padx=(8, 4))
            posts = tk.Spinbox(inner, from_=0, to=99, width=5,
                               bg=FIELD_BG, fg=TEXT, insertbackground=GOLD,
                               buttonbackground=PANEL, relief="flat",
                               font=("Segoe UI", 11))
            posts.delete(0, "end"); posts.insert(0, w["posts"])
            posts.grid(row=0, column=2, padx=(0, 10), pady=12)
            tk.Label(inner, text="Reels", bg=CARD, fg=MUTED,
                     font=("Segoe UI", 9)).grid(row=0, column=3, padx=(4, 4))
            reels = tk.Spinbox(inner, from_=0, to=99, width=5,
                               bg=FIELD_BG, fg=TEXT, insertbackground=GOLD,
                               buttonbackground=PANEL, relief="flat",
                               font=("Segoe UI", 11))
            reels.delete(0, "end"); reels.insert(0, w["reels"])
            reels.grid(row=0, column=4, padx=(0, 10), pady=12)
            ad = tk.BooleanVar(value=w["ad_run"])
            ttk.Checkbutton(inner, text="Ad Run", variable=ad).grid(
                row=0, column=5, padx=6, pady=12)
            rep = tk.BooleanVar(value=w["report_sent"])
            ttk.Checkbutton(inner, text="Report Sent", variable=rep).grid(
                row=0, column=6, padx=6, pady=12)
            notes = ttk.Entry(inner, width=26)
            notes.insert(0, w["notes"])
            notes.grid(row=0, column=7, padx=(8, 14), pady=12, sticky="we")
            inner.columnconfigure(7, weight=1)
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
        refresh_dashboard()
        refresh_week_strip()
        status.set(f"{day_iso} ka kaam save ho gaya.")

    # ---------------- Reports view ----------------
    reports_view = tk.Frame(content, bg=BG)
    views["reports"] = reports_view
    reports_view.columnconfigure(0, weight=1)
    reports_view.rowconfigure(2, weight=1)
    ttk.Label(reports_view, text="Reports", style="H1.TLabel").grid(
        row=0, column=0, sticky="w", padx=24, pady=(20, 10))

    rep_outer, rep_inner = make_card(reports_view)
    rep_outer.grid(row=1, column=0, sticky="we", padx=24, pady=(0, 10))
    rep_controls = tk.Frame(rep_inner, bg=CARD)
    rep_controls.pack(fill="x", padx=14, pady=12)
    tk.Label(rep_controls, text="Client:", bg=CARD, fg=TEXT,
             font=("Segoe UI", 10)).pack(side="left")
    report_client = ttk.Combobox(rep_controls, state="readonly", width=26)
    report_client.pack(side="left", padx=8)
    kind_var = tk.StringVar(value="weekly")
    ttk.Radiobutton(rep_controls, text="Weekly", variable=kind_var,
                    value="weekly").pack(side="left", padx=6)
    ttk.Radiobutton(rep_controls, text="Monthly", variable=kind_var,
                    value="monthly").pack(side="left", padx=6)
    tk.Label(rep_controls, text="Date (YYYY-MM-DD):", bg=CARD, fg=TEXT,
             font=("Segoe UI", 10)).pack(side="left", padx=(14, 0))
    report_date = tk.StringVar(value=date.today().isoformat())
    ttk.Entry(rep_controls, textvariable=report_date, width=14).pack(side="left", padx=8)
    calendar_button(rep_controls, lambda: report_date.get(),
                    lambda d: report_date.set(d.isoformat())).pack(side="left", padx=(0, 4))
    ttk.Button(rep_controls, text="Report Banao", style="Gold.TButton",
               command=lambda: make_report()).pack(side="left", padx=8)

    text_outer, text_inner = make_card(reports_view)
    text_outer.grid(row=2, column=0, sticky="nsew", padx=24, pady=(0, 10))
    report_text = tk.Text(text_inner, bg=CARD, fg=TEXT, insertbackground=GOLD,
                          font=("Consolas", 10), wrap="word", height=20,
                          relief="flat", padx=12, pady=10)
    report_text.pack(fill="both", expand=True)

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

    rep_btns = tk.Frame(reports_view, bg=BG)
    rep_btns.grid(row=3, column=0, sticky="we", padx=24, pady=(0, 12))
    ttk.Button(rep_btns, text="Copy Summary", style="Gold.TButton",
               command=copy_report).pack(side="left", padx=(0, 6))
    ttk.Button(rep_btns, text="Export CSV (Google Sheet ke liye)",
               command=lambda: do_export()).pack(side="left", padx=6)
    ttk.Button(rep_btns, text="Open Google Sheet",
               command=lambda: webbrowser.open(config.GOOGLE_SHEET_URL)).pack(side="left", padx=6)

    def do_export():
        paths = export_csv(data)
        status.set("CSV export ho gaya: " + ", ".join(os.path.basename(p) for p in paths))
        messagebox.showinfo(
            config.APP_NAME,
            "Export tayyar hai:\n" + "\n".join(paths) +
            "\n\nGoogle Sheet khol kar File > Import se ye CSV files upload kar do, "
            "ya data copy-paste kar do.")

    # ---------------- Auto-update ----------------
    pending_update = {"release": None, "version": None}

    def check_for_updates(manual=False):
        if manual:
            status.set("Update check ho raha hai...")

        def worker():
            release = fetch_latest_release()
            root.after(0, lambda: on_release_checked(release, manual))

        threading.Thread(target=worker, daemon=True).start()

    def on_release_checked(release, manual):
        if not release or not release.get("tag_name"):
            if manual:
                status.set("Update check nahi ho saka.")
                messagebox.showinfo(
                    config.APP_NAME,
                    "Update check nahi ho saka. Internet check kar ke dobara try karo.")
            return
        tag = str(release["tag_name"])
        if not is_newer(tag, config.VERSION):
            if manual:
                status.set("Tum pehle se latest version par ho.")
                messagebox.showinfo(
                    config.APP_NAME,
                    f"You are on the latest version (v{config.VERSION}).\n"
                    "Tum pehle se latest version par ho.")
            return
        new_version = tag.lstrip("vV")
        pending_update["release"] = release
        pending_update["version"] = new_version
        banner_text.configure(
            text=f"⬆  Naya version v{new_version} available hai! "
                 f"(tum abhi v{config.VERSION} par ho)")
        banner_btn.configure(text=f"Update Karo  v{new_version}",
                             command=start_update_download)
        banner.grid(row=0, column=0, sticky="we")
        status.set(f"Naya version v{new_version} available hai - upar Update Karo dabao.")

    def start_update_download():
        release = pending_update["release"]
        new_version = pending_update["version"]
        if release is None:
            return
        asset = pick_asset(release)
        if asset is None:
            webbrowser.open(release.get("html_url") or
                            f"https://github.com/{config.GITHUB_REPO}/releases")
            return
        banner_btn.configure(state="disabled", text="Download ho raha hai...")
        status.set(f"Update v{new_version} download ho raha hai...")

        def download_worker():
            try:
                saved = download_asset(asset, version=new_version)
                error = None
            except (urllib.error.URLError, OSError, KeyError) as exc:
                saved, error = None, exc
            root.after(0, lambda: on_download_done(saved, error, new_version, asset))

        threading.Thread(target=download_worker, daemon=True).start()

    def on_download_done(saved, error, new_version, asset=None):
        banner_btn.configure(state="normal", text=f"Update Karo  v{new_version}")
        if error is not None or not saved:
            status.set("Update download nahi ho saka.")
            reason = f"{type(error).__name__}: {error}" if error else "unknown error"
            open_browser = messagebox.askyesno(
                config.APP_NAME,
                "Update download nahi ho saka.\n\n"
                f"Wajah: {reason}\n\n"
                "Browser mein download karo? Yes dabao to download page "
                "browser mein khul jayega, wahan se nayi file download kar lo.")
            if open_browser:
                url = (asset or {}).get("browser_download_url") or \
                    f"https://github.com/{config.GITHUB_REPO}/releases/latest"
                webbrowser.open(url)
            return
        status.set(f"Update v{new_version} download ho gaya.")
        messagebox.showinfo(
            config.APP_NAME,
            f"Update download ho gaya hai:\n{saved}\n\n"
            "Ab ye app band karo aur nayi file chala lo.\n"
            "Apni client_data.json file nayi app ke sath wali jagah par "
            "rakhna, taake tumhara data mehfooz rahe.")

    refresh_clients()
    show_view("dashboard")
    # Startup par khamoshi se update check - naya version ho to gold banner aayega
    root.after(1500, lambda: check_for_updates(manual=False))
    root.mainloop()


def main():
    build_gui()


if __name__ == "__main__":
    main()
