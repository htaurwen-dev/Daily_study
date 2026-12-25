#!/usr/bin/env python3
"""Send daily EN/JP study digest via Resend API."""
import json
import os
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LATEST_PATH = ROOT / "data" / "latest_email.json"


def main() -> None:
    api_key = os.environ.get("RESEND_API_KEY", "").strip()
    recipient = os.environ.get("RECIPIENT_EMAIL", "").strip()
    sender = os.environ.get("EMAIL_FROM", "onboarding@resend.dev").strip()
    if not api_key or not recipient or not LATEST_PATH.exists():
        return

    payload = json.loads(LATEST_PATH.read_text(encoding="utf-8"))
    cta = (
        f'<p><a href="{payload["lesson_url"]}" style="display:inline-block;padding:12px 18px;'
        f'background:#2563eb;color:#fff;text-decoration:none;border-radius:8px;">開啟網頁作答與朗讀</a></p>'
        if payload.get("lesson_url")
        else ""
    )
    html = f"""
    <div style="font-family:system-ui,-apple-system,'Noto Sans TC',sans-serif;max-width:600px;margin:0 auto;">
      <h2>{payload["subject"]}</h2>
      <p style="font-size:20px;font-weight:700;">{payload["jp_sentence"]}</p>
      <p style="color:#555;">{payload.get("jp_reading", "")}</p>
      <p style="font-size:17px;color:#1e3a8a;">{payload["en_sentence"]}</p>
      <p><strong>中文：</strong>{payload["zh_translation"]}</p>
      <p><strong>語感對照：</strong>{payload.get("nuance_note", "")}</p>
      {cta}
    </div>
    """
    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=json.dumps(
            {
                "from": sender,
                "to": [recipient],
                "subject": payload["subject"],
                "html": html,
            }
        ).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        print("Resend status:", resp.status)


if __name__ == "__main__":
    main()
