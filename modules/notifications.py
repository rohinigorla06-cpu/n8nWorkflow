"""Notifications to Telegram or Gmail with one-per-day de-duplication."""
from __future__ import annotations

import json
import os
import smtplib
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage
from typing import Any

from . import repository
from .timeutil import now_local, parse_dt

RETRIES = 2  # extra attempts after the first failure


class NotificationError(RuntimeError):
    pass


def channel() -> str:
    value = repository.get_setting("notify_channel", os.environ.get("NOTIFY_CHANNEL", "telegram"))
    return value.strip().lower()


def build_digest(student: dict[str, Any], analysis: dict[str, Any]) -> str:
    totals = analysis["totals"]
    now = now_local(student.get("timezone", "Asia/Kolkata"))
    lines = [
        f"SmartLoad AI daily digest for {student['name']}",
        f"Pending: {totals['pending_tasks']} task(s), {totals['pending_hours']} h | "
        f"Capacity: {totals['capacity_hours']} h | Load: {totals['load_level']}",
    ]
    overdue = [p for p in analysis["priorities"] if p["factors"]["days_left"] < 0]
    if overdue:
        lines.append("Overdue: " + ", ".join(f"{p['title']} ({p['remaining_hours']} h)" for p in overdue))
    due_24h = [
        p for p in analysis["priorities"]
        if 0 <= p["factors"]["days_left"] <= 1
    ]
    if due_24h:
        lines.append("Due in 24 h: " + ", ".join(p["title"] for p in due_24h))
    due_72h = [
        p for p in analysis["priorities"]
        if 1 < p["factors"]["days_left"] <= 3
    ]
    if due_72h:
        lines.append("Due in 72 h: " + ", ".join(p["title"] for p in due_72h))
    overloaded = [d for d in analysis["days"] if d["overloaded"]]
    if overloaded:
        lines.append(
            "Overloaded days: "
            + ", ".join(f"{d['date']} (+{d['excess']} h)" for d in overloaded[:5])
        )
    top = analysis["priorities"][:3]
    if top:
        lines.append("Top tasks:")
        for p in top:
            lines.append(f"- [{p['band']}] {p['title']} - {p['remaining_hours']} h ({p['reason']})")
    return "\n".join(lines)


def build_alert(student: dict[str, Any], analysis: dict[str, Any], kind: str) -> str:
    if kind == "Conflict":
        parts = []
        for g in analysis["conflicts"]:
            titles = ", ".join(g.get("titles", []))
            parts.append(f"{titles} (due by {g['window_end']}, short by {g['shortfall']} h)")
        return "SmartLoad AI deadline conflict:\n" + "\n".join(parts)
    if kind == "Overload":
        days = [d for d in analysis["days"] if d["overloaded"] and parse_dt(d["date"]).date() >= now_local().date()]
        return "SmartLoad AI overload warning:\n" + "\n".join(
            f"- {d['date']}: needs {d['demand']} h, capacity {d['capacity']} h" for d in days[:7]
        )
    if kind == "Deadline24h":
        due = [p for p in analysis["priorities"] if 0 <= p["factors"]["days_left"] <= 1]
        return "SmartLoad AI deadline in 24 h:\n" + "\n".join(
            f"- {p['title']} ({p['subject']}) due {p['deadline']}" for p in due
        )
    return build_digest(student, analysis)


def _send_telegram(text: str) -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise NotificationError("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is not set.")
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode("utf-8")
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    req = urllib.request.Request(url, data=data)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise NotificationError(f"Telegram send failed: {exc}") from exc
    if not body.get("ok"):
        raise NotificationError(f"Telegram send failed: {body.get('description', 'unknown error')}")


def _send_gmail(text: str) -> None:
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip()
    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASSWORD", "").strip()
    to_addr = os.environ.get("NOTIFY_EMAIL_TO", user).strip()
    if not user or not password or not to_addr:
        raise NotificationError("SMTP_USER, SMTP_PASSWORD, or NOTIFY_EMAIL_TO is not set.")
    msg = EmailMessage()
    msg["Subject"] = "SmartLoad AI update"
    msg["From"] = user
    msg["To"] = to_addr
    msg.set_content(text)
    try:
        with smtplib.SMTP(host, port, timeout=10) as server:
            server.starttls()
            server.login(user, password)
            server.send_message(msg)
    except Exception as exc:  # smtplib raises several error types
        raise NotificationError(f"Gmail send failed: {exc}") from exc


def send_text(text: str, chan: str | None = None) -> str:
    """Send text through the selected channel. Retry temporary failures."""
    chan = (chan or channel()).lower()
    last_error: NotificationError | None = None
    for attempt in range(RETRIES + 1):
        try:
            if chan == "gmail":
                _send_gmail(text)
            else:
                _send_telegram(text)
            return chan
        except NotificationError as exc:
            last_error = exc
            if attempt < RETRIES:
                time.sleep(0.5 * (attempt + 1))
    assert last_error is not None
    raise last_error


def notify_student(
    student_id: str,
    kind: str,
    analysis: dict[str, Any],
    dry_run: bool = False,
) -> dict[str, Any]:
    """Send one notification of a kind per student per day."""
    student = repository.get_student(student_id)
    if kind not in ("Digest", "Conflict", "Overload", "Deadline24h"):
        raise repository.ValidationError("kind must be Digest, Conflict, Overload, or Deadline24h.")
    if kind == "Conflict" and not analysis.get("conflicts"):
        return {"status": "skipped", "reason": "No conflict found."}
    if kind == "Overload" and not any(d["overloaded"] for d in analysis.get("days", [])):
        return {"status": "skipped", "reason": "No overloaded day found."}
    if kind == "Deadline24h" and not any(0 <= p["factors"]["days_left"] <= 1 for p in analysis.get("priorities", [])):
        return {"status": "skipped", "reason": "No task due in 24 h."}

    today = now_local(student.get("timezone", "Asia/Kolkata")).date().isoformat()
    dedupe_key = f"{kind}:{student_id}:{today}"
    existing = repository.get_notification(dedupe_key)
    if existing and existing["status"] == "Sent":
        return {"status": "already_sent", "dedupe_key": dedupe_key, "sent_at": existing["sent_at"]}

    text = build_digest(student, analysis) if kind == "Digest" else build_alert(student, analysis, kind)
    if dry_run:
        return {"status": "dry_run", "channel": channel(), "dedupe_key": dedupe_key, "text": text}

    chan = channel()
    try:
        chan = send_text(text, chan)
    except NotificationError as exc:
        repository.save_notification(student_id, kind, dedupe_key, chan, "Failed", str(exc))
        return {"status": "failed", "dedupe_key": dedupe_key, "error": str(exc)}
    repository.save_notification(student_id, kind, dedupe_key, chan, "Sent", None)
    return {"status": "sent", "dedupe_key": dedupe_key, "channel": chan, "text": text}
