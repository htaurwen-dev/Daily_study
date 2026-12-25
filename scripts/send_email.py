#!/usr/bin/env python3
"""Send daily EN/JP study digest (supports multi-sentence items) via Resend API."""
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
    items = payload.get("items") or [payload]

    blocks = []
    for idx, item in enumerate(items, start=1):
        cta = (
            f'<p><a href="{item["lesson_url"]}" style="display:inline-block;padding:8px 14px;'
            f'background:#2563eb;color:#fff;text-decoration:none;border-radius:8px;font-size:14px;">開啟第 {idx} 句作答與朗讀</a></p>'
            if item.get("lesson_url")
            else ""
        )
        blocks.append(
            f"""
            <div style="border:1px solid #e2e8f0;border-radius:12px;padding:16px;margin-bottom:14px;">
              <div style="font-size:13px;color:#64748b;">第 {idx} 句</div>
              <p style="font-size:20px;font-weight:700;margin:6px 0 2px;">{item["jp_sentence"]}</p>
              <p style="color:#555;margin:0 0 8px;">{item.get("jp_reading", "")}</p>
              <p style="font-size:17px;color:#1e3a8a;margin:0 0 6px;">{item["en_sentence"]}</p>
              <p style="margin:4px 0;"><strong>中文：</strong>{item["zh_translation"]}</p>
              <p style="margin:4px 0;"><strong>語感對照：</strong>{item.get("nuance_note", "")}</p>
              {cta}
            </div>
            """
        )

    html = f"""
    <div style="font-family:system-ui,-apple-system,'Noto Sans TC',sans-serif;max-width:640px;margin:0 auto;">
      <h2>{payload["subject"]}</h2>
      {''.join(blocks)}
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
