#!/usr/bin/env python3
"""Generate daily EN/JP study lesson with SRS, Saturday review, and static HTML pages."""
import datetime
import hashlib
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DOCS_DIR = ROOT / "docs"

SRS_INTERVALS = [3, 7, 14, 30]


def load_json(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def append_github_env(key: str, value: str) -> None:
    env_file = os.environ.get("GITHUB_ENV")
    if env_file:
        with open(env_file, "a", encoding="utf-8") as f:
            f.write(f"{key}={value}\n")


def detect_gemini_models(api_key: str) -> list[str]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
    try:
        with urllib.request.urlopen(url, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        names = []
        for m in payload.get("models", []):
            methods = m.get("supportedGenerationMethods", [])
            if "generateContent" in methods:
                name = m.get("name", "").replace("models/", "")
                if "gemini" in name and "embedding" not in name:
                    names.append(name)
        preferred = sorted(
            names,
            key=lambda n: (
                0 if "flash" in n else 1,
                0 if "2.5" in n or "2.0" in n else 1,
                n,
            ),
        )
        return preferred[:6] if preferred else ["gemini-2.5-flash"]
    except Exception:
        return ["gemini-2.5-flash", "gemini-2.0-flash"]


def call_gemini(api_key: str, prompt: str) -> dict:
    models = detect_gemini_models(api_key)
    last_err = None
    for model in models:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={api_key}"
        )
        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json"},
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
            cleaned = re.sub(r"^```json\s*|\s*```$", "", raw_text.strip())
            return json.loads(cleaned)
        except Exception as err:
            last_err = err
            continue
    raise RuntimeError(f"All Gemini models failed: {last_err}")


def fallback_lesson(date_str: str, is_saturday: bool, profile: dict) -> dict:
    return {
        "id": hashlib.sha1(date_str.encode()).hexdigest()[:10],
        "date": date_str,
        "topic": profile.get("current_topic", "Daily Life & Work"),
        "is_saturday_review": is_saturday,
        "status": "Pending",
        "review_count": 0,
        "next_review_date": date_str,
        "jp_sentence": "今日の会議は少し長くなりそうです。",
        "jp_reading": "きょうのかいぎはすこしながくなりそうです。",
        "en_sentence": "Today's meeting looks like it might run a bit long.",
        "en_ipa": "/təˈdeɪz ˈmiːtɪŋ lʊks laɪk ɪt maɪt rʌn ə bɪt lɔːŋ/",
        "zh_translation": "今天的會議看起來可能會拖得有點久。",
        "nuance_note": "「〜そうです（樣態）」對應英文 looks like it might...，都保留推測語氣。",
        "grammar_notes": [
            "形容詞去い＋そうです：表示外觀或情勢判斷的「看起來好像要……」",
            "run long：口語中指會議或活動超時、拖長"
        ],
        "vocabulary": [
            {"term": "会議（かいぎ）", "meaning": "會議"},
            {"term": "run a bit long", "meaning": "稍微超時"}
        ],
        "quiz": {
            "question": "「今日の会議は長くなりそうです」最貼近哪種語氣？",
            "options": [
                "A. 已經確定會開三小時",
                "B. 依目前狀況推測可能會超時",
                "C. 會議已經取消了",
                "D. 請大家準時提早離開"
            ],
            "answer_index": 1,
            "explanation": "樣態助動詞「そうです」表示根據眼前線索做的推測。"
        },
        "saturday_questions": [
            {
                "type": "grammar",
                "question": "本週複習：哪個表達最適合用來委婉說「可能有點晚」？",
                "options": ["A. 絶対遅れる", "B. 遅れそうです", "C. 遅れたはずがない", "D. 遅れなさい"],
                "answer_index": 1
            },
            {
                "type": "vocab",
                "question": "本週複習：'run a bit long' 在職場最常指？",
                "options": ["A. 跑得很快", "B. 會議超時", "C. 路程很遠", "D. 專案延期"],
                "answer_index": 1
            }
        ] if is_saturday else []
    }


def next_srs_date(today: datetime.date, review_count: int, is_correct: bool) -> tuple[int, str]:
    if not is_correct:
        return 0, (today + datetime.timedelta(days=1)).isoformat()
    if review_count >= len(SRS_INTERVALS):
        return review_count + 1, "Mastered"
    days = SRS_INTERVALS[review_count]
    return review_count + 1, (today + datetime.timedelta(days=days)).isoformat()


def build_html(profile: dict, lessons: list[dict], site_url: str) -> str:
    payload = json.dumps(
        {
            "profile": profile,
            "lessons": lessons[: profile.get("history_limit", 60)],
            "site_url": site_url,
        },
        ensure_ascii=False,
    )
    return f"""<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>英日文每日一句｜GitHub Pages 學習站</title>
  <style>
    :root {{ --bg:#f6f7fb; --card:#fff; --ink:#172033; --muted:#5b677d; --accent:#2563eb; --ok:#15803d; --bad:#b91c1c; }}
    body {{ margin:0; font-family: system-ui, -apple-system, "Noto Sans TC", sans-serif; background:var(--bg); color:var(--ink); }}
    .wrap {{ max-width:780px; margin:0 auto; padding:24px 16px 64px; }}
    .card {{ background:var(--card); border-radius:16px; padding:20px; box-shadow:0 8px 24px rgba(15,23,42,.06); margin-bottom:16px; }}
    .meta {{ color:var(--muted); font-size:14px; display:flex; gap:12px; flex-wrap:wrap; }}
    .jp {{ font-size:24px; font-weight:700; margin:12px 0 4px; }}
    .en {{ font-size:18px; color:#1e3a8a; margin:4px 0; }}
    .btn {{ display:block; width:100%; text-align:left; padding:14px 16px; margin:8px 0; border:1px solid #cbd5e1; border-radius:12px; background:#fff; font-size:16px; cursor:pointer; }}
    .btn:hover {{ border-color:var(--accent); background:#eff6ff; }}
    .btn-row {{ display:flex; gap:8px; flex-wrap:wrap; margin-top:12px; }}
    .pill-btn {{ padding:8px 14px; border-radius:999px; border:1px solid #cbd5e1; background:#f8fafc; cursor:pointer; font-size:14px; }}
    .feedback {{ margin-top:12px; padding:12px 14px; border-radius:12px; font-weight:600; }}
    .ok {{ background:#dcfce7; color:var(--ok); }}
    .bad {{ background:#fee2e2; color:var(--bad); }}
    .history-item {{ border-top:1px solid #e2e8f0; padding:12px 0; font-size:14px; }}
    code {{ background:#f1f5f9; padding:2px 6px; border-radius:6px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <h1 style="margin:0 0 6px;">英日文每日一句</h1>
      <div class="meta" id="meta"></div>
      <div class="btn-row">
        <button class="pill-btn" onclick="speak('ja-JP', 1.0)">🇯🇵 日語正常</button>
        <button class="pill-btn" onclick="speak('ja-JP', 0.6)">🇯🇵 日語慢速</button>
        <button class="pill-btn" onclick="speak('en-US', 0.95)">🇺🇸 英文朗讀</button>
      </div>
    </div>

    <div class="card" id="lesson-card"></div>
    <div class="card" id="quiz-card"></div>
    <div class="card">
      <h2 style="margin:0 0 8px; font-size:18px;">歷史與錯題回顧</h2>
      <div id="history"></div>
    </div>
  </div>

  <script>
    const STATE = {payload};
    const STORAGE_KEY = "daily_en_jp_answers_v1";
    const answers = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{{}}");

    function currentLesson() {{
      const params = new URLSearchParams(location.search);
      const id = params.get("lesson");
      return STATE.lessons.find(x => x.id === id) || STATE.lessons[0];
    }}

    function speak(lang, rate) {{
      const lesson = currentLesson();
      if (!lesson || !("speechSynthesis" in window)) return;
      const text = lang.startsWith("ja") ? lesson.jp_sentence : lesson.en_sentence;
      const u = new SpeechSynthesisUtterance(text);
      u.lang = lang;
      u.rate = rate;
      speechSynthesis.cancel();
      speechSynthesis.speak(u);
    }}

    function render() {{
      const lesson = currentLesson();
      const meta = document.getElementById("meta");
      const lCard = document.getElementById("lesson-card");
      const qCard = document.getElementById("quiz-card");
      const hist = document.getElementById("history");

      if (!lesson) {{
        lCard.innerHTML = "<p>尚無課程資料，請先執行一次 GitHub Actions 工作流程。</p>";
        return;
      }}

      meta.innerHTML = `
        <span>日期：<strong>${{lesson.date}}</strong></span>
        <span>主題：<strong>${{lesson.topic}}</strong></span>
        <span>程度：${{STATE.profile.jp_level}} / ${{STATE.profile.en_level}}</span>
        <span>SRS：${{lesson.next_review_date}}</span>
      `;

      const vocabHtml = (lesson.vocabulary || []).map(v => `<li><strong>${{v.term}}</strong> — ${{v.meaning}}</li>`).join("");
      const gramHtml = (lesson.grammar_notes || []).map(g => `<li>${{g}}</li>`).join("");
      lCard.innerHTML = `
        <div class="jp">${{lesson.jp_sentence}}</div>
        <div style="color:#5b677d; font-size:14px;">${{lesson.jp_reading || ""}}</div>
        <div class="en">${{lesson.en_sentence}}</div>
        <div style="color:#5b677d; font-size:14px;">${{lesson.en_ipa || ""}}</div>
        <p style="margin:10px 0;"><strong>中文：</strong>${{lesson.zh_translation}}</p>
        <p style="margin:8px 0; color:#334155;"><strong>語感對照：</strong>${{lesson.nuance_note || ""}}</p>
        <details style="margin-top:10px;">
          <summary style="cursor:pointer; font-weight:600;">文法拆解與核心單字</summary>
          <ul>${{gramHtml}}</ul>
          <ul>${{vocabHtml}}</ul>
        </details>
      `;

      const q = lesson.quiz || {{}};
      const saved = answers[lesson.id];
      const optsHtml = (q.options || []).map((opt, idx) =>
        `<button class="btn" onclick="choose(${{idx}})">${{opt}}</button>`
      ).join("");
      let fb = "";
      if (saved !== undefined) {{
        const ok = saved === q.answer_index;
        fb = `<div class="feedback ${{ok ? "ok" : "bad"}}">${{ok ? "答對了！" : "再接再厲，正確選項為 #" + (q.answer_index + 1)}} ${{q.explanation || ""}}</div>`;
      }}
      qCard.innerHTML = `<h2 style="margin:0 0 8px; font-size:18px;">今日小測驗</h2><p>${{q.question || ""}}</p>${{optsHtml}}${{fb}}`;

      hist.innerHTML = STATE.lessons.map(item => {{
        const ans = answers[item.id];
        const badge = ans === undefined ? "未作答" : (ans === item.quiz?.answer_index ? "✓ 已答對" : "✕ 需複習");
        return `<div class="history-item"><a href="?lesson=${{item.id}}"><strong>${{item.date}}</strong></a> — ${{item.jp_sentence}} <span style="float:right;">${{badge}}</span></div>`;
      }}).join("");
    }}

    function choose(idx) {{
      const lesson = currentLesson();
      if (!lesson) return;
      answers[lesson.id] = idx;
      localStorage.setItem(STORAGE_KEY, JSON.stringify(answers));
      render();
    }}

    render();
  </script>
</body>
</html>
"""


def main() -> None:
    tz = datetime.timezone(datetime.timedelta(hours=8))
    now = datetime.datetime.now(tz)
    today_str = now.date().isoformat()
    is_saturday = now.weekday() == 5

    profile = load_json(DATA_DIR / "profile.json", {})
    lessons = load_json(DATA_DIR / "lessons.json", [])
    force_send = os.environ.get("FORCE_SEND", "false").lower() == "true"
    pause_if_pending = bool(profile.get("pause_if_pending", True))

    has_pending = bool(lessons) and lessons[0].get("status") == "Pending"
    already_today = bool(lessons) and lessons[0].get("date") == today_str

    skipped = False
    if already_today and not force_send:
        skipped = True
    elif has_pending and pause_if_pending and not force_send:
        skipped = True
    else:
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if api_key:
            prompt = (
                f"Generate today's EN/JP study lesson as strict JSON for date {today_str}, "
                f"JP level {profile.get('jp_level', 'N4')}, EN level {profile.get('en_level', 'B1')}, "
                f"topic {profile.get('current_topic', 'Daily Life & Work')}, is_saturday_review={is_saturday}. "
                "Keys: jp_sentence, jp_reading, en_sentence, en_ipa, zh_translation, nuance_note, "
                "grammar_notes (array of strings), vocabulary (array of {term, meaning}), "
                "quiz ({question, options: array of 4 strings, answer_index: 0..3, explanation}). "
                "Use Traditional Chinese (zh-Hant) for explanations."
            )
            try:
                gen = call_gemini(api_key, prompt)
            except Exception:
                gen = fallback_lesson(today_str, is_saturday, profile)
        else:
            gen = fallback_lesson(today_str, is_saturday, profile)

        prev_count = lessons[0].get("review_count", 0) if lessons else 0
        new_count, next_date = next_srs_date(now.date(), prev_count, is_correct=True)
        lesson = {
            "id": hashlib.sha1(f"{today_str}-{len(lessons)}".encode()).hexdigest()[:10],
            "date": today_str,
            "topic": profile.get("current_topic", "Daily Life & Work"),
            "is_saturday_review": is_saturday,
            "status": "Pending",
            "review_count": new_count,
            "next_review_date": next_date,
            **gen,
        }
        lessons.insert(0, lesson)
        limit = int(profile.get("history_limit", 60))
        lessons = lessons[:limit]
        save_json(DATA_DIR / "lessons.json", lessons)

    site_url = os.environ.get("SITE_URL", "").strip()
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    (DOCS_DIR / "index.html").write_text(build_html(profile, lessons, site_url), encoding="utf-8")

    latest_file = DATA_DIR / "latest_email.json"
    if lessons:
        latest = lessons[0]
        lesson_url = f"{site_url.rstrip('/')}?lesson={latest['id']}" if site_url else ""
        save_json(
            latest_file,
            {
                "subject": f"[每日英日文] {latest['date']}｜{latest['topic']}",
                "lesson_url": lesson_url,
                "jp_sentence": latest["jp_sentence"],
                "jp_reading": latest.get("jp_reading", ""),
                "en_sentence": latest["en_sentence"],
                "zh_translation": latest["zh_translation"],
                "nuance_note": latest.get("nuance_note", ""),
            },
        )

    append_github_env("LESSON_SKIPPED", "true" if skipped else "false")


if __name__ == "__main__":
    main()
