"""Optional AI explanation via Gemini. Falls back to template text."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

MAX_CHARS = 600
TIMEOUT_SECONDS = 10


def template_explanation(analysis: dict[str, Any], plan: dict[str, Any] | None = None) -> str:
    totals = analysis["totals"]
    overdue = [p for p in analysis["priorities"] if p["factors"]["days_left"] < 0]
    lines = []
    if totals["pending_tasks"] == 0:
        lines.append("You have no pending work. Keep it that way.")
    else:
        lines.append(
            f"You have {totals['pending_tasks']} pending tasks needing {totals['pending_hours']} hours. "
            f"Capacity in the next period is {totals['capacity_hours']} hours. "
            f"Load is {totals['load_level']}."
        )
    if totals["load_level"] == "Overloaded":
        lines.append("The work does not fit your free time. Ask for a deadline extension or lower effort on low-priority tasks.")
    if overdue:
        lines.append(f"{len(overdue)} task(s) are overdue. Start with the top one today.")
    top = analysis["priorities"][:3]
    if top:
        lines.append("Start with: " + ", ".join(f"{p['title']} ({p['band']})" for p in top) + ".")
    if analysis["conflicts"]:
        lines.append(f"{len(analysis['conflicts'])} deadline conflict group(s) need attention.")
    if plan and plan.get("total_unscheduled", 0) > 0:
        lines.append(f"{plan['total_unscheduled']} hours do not fit and are unscheduled.")
    return " ".join(lines)[:MAX_CHARS]


def _build_prompt(analysis: dict[str, Any], plan: dict[str, Any] | None) -> str:
    compact = {
        "load_level": analysis["totals"]["load_level"],
        "pending_hours": analysis["totals"]["pending_hours"],
        "capacity_hours": analysis["totals"]["capacity_hours"],
        "priorities": [
            {
                "subject": p["subject"],
                "type": None,
                "days_left": p["factors"]["days_left"],
                "band": p["band"],
                "reason": p["reason"],
                "remaining_hours": p["remaining_hours"],
            }
            for p in analysis["priorities"][:5]
        ],
        "overloaded_days": [d["date"] for d in analysis["days"] if d["overloaded"]],
        "conflict_groups": len(analysis["conflicts"]),
        "unscheduled_hours": (plan or {}).get("total_unscheduled", 0),
    }
    return (
        "You are a study coach. Use only the JSON data below. Do not invent tasks or numbers. "
        "Write a 3-sentence summary and 3 to 5 short study tips. Keep the total under 600 characters. "
        "Return plain text only.\n\n" + json.dumps(compact, indent=1)
    )


def _call_gemini(prompt: str, api_key: str) -> str:
    model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        f"?key={api_key}"
    )
    body = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": 300, "temperature": 0.3},
        }
    ).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    text = (
        data.get("candidates", [{}])[0]
        .get("content", {})
        .get("parts", [{}])[0]
        .get("text", "")
        .strip()
    )
    if not text:
        raise ValueError("Empty AI response")
    return text[:MAX_CHARS]


def generate_explanation(analysis: dict[str, Any], plan: dict[str, Any] | None = None) -> dict[str, str]:
    """Return {'text': ..., 'source': 'ai'|'template'}."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    ai_enabled = os.environ.get("AI_ENABLED", "true").lower() not in ("0", "false", "no")
    if api_key and ai_enabled:
        prompt = _build_prompt(analysis, plan)
        for _ in range(2):
            try:
                return {"text": _call_gemini(prompt, api_key), "source": "ai"}
            except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError, json.JSONDecodeError):
                continue
    return {"text": template_explanation(analysis, plan), "source": "template"}
