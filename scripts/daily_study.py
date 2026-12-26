#!/usr/bin/env python3
"""Generate daily EN/JP study lessons (default 3/day) with v1.2 progression, SRS, and static HTML pages."""
import datetime
import hashlib
import json
import os
import re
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


def get_level_config_(profile: dict) -> dict:
    target = 150
    raw_target = profile.get("level_up_target")
    if raw_target is not None and str(raw_target).strip() != "":
        try:
            parsed = int(raw_target)
            if parsed >= 5:
                target = parsed
        except (TypeError, ValueError):
            pass

    topic_rotate = 21
    raw_rotate = profile.get("topic_rotate_count")
    if raw_rotate is not None and str(raw_rotate).strip() != "":
        try:
            parsed_t = int(raw_rotate)
            if parsed_t >= 1:
                topic_rotate = parsed_t
        except (TypeError, ValueError):
            pass

    auto_enabled = profile.get("auto_level_enabled", True)
    if isinstance(auto_enabled, str):
        auto_enabled = auto_enabled.strip().upper() not in ("FALSE", "NO", "OFF", "0", "")
    else:
        auto_enabled = bool(auto_enabled)

    return {
        "target": target,
        "topic_rotate": topic_rotate,
        "wrong_streak_limit": 3,
        "downgrade_keep_progress": max(0, round(target * 0.7)),
        "auto_level_enabled": auto_enabled,
        "ladders": {
            "JP": ["N5", "N4", "N3", "N2", "N1"],
            "EN": ["A1", "A2", "B1", "B2", "C1"],
        },
    }


def normalize_level_(lang_key: str, raw_level, ladders: dict) -> dict:
    ladder = ladders.get(lang_key, [])
    upper = str(raw_level or "").strip().upper()
    for i, code in enumerate(ladder):
        if upper == code:
            return {"code": code, "index": i}
    pattern = r"\b(N[1-5])\b" if lang_key == "JP" else r"\b([ABC][12])\b"
    match = re.search(pattern, upper)
    if match:
        code = match.group(1)
        if code in ladder:
            return {"code": code, "index": ladder.index(code)}
    return {"code": str(raw_level or "").strip(), "index": -1}


def get_difficulty_stage_hint_(lang_key: str, raw_level, progress: int, config: dict) -> str:
    label = "日文" if lang_key == "JP" else "英文"
    target = config["target"]
    safe_progress = max(0, int(progress or 0))
    info = normalize_level_(lang_key, raw_level, config["ladders"])
    ladder = config["ladders"].get(lang_key, [])
    next_level = ladder[info["index"] + 1] if 0 <= info["index"] < len(ladder) - 1 else ""
    ratio = (safe_progress / target) if target > 0 else 0.0

    if ratio < 0.32:
        return (
            f"{label}目前在 {info['code']} 適應期（{safe_progress}/{target}），"
            "請以基礎高頻核心句型與簡潔短句為主，建立穩定語感。"
        )
    if ratio < 0.72:
        return (
            f"{label}目前在 {info['code']} 穩定期（{safe_progress}/{target}），"
            "請使用標準複合句並適度加入常見口語或禮貌變化。"
        )
    next_hint = f"，並自然融入少量 {next_level} 常見詞彙或句型作為升級預熱" if next_level else ""
    return (
        f"{label}目前在 {info['code']} 衝刺銜接期（{safe_progress}/{target}），"
        f"請使用進階自然表達{next_hint}。"
    )


def ensure_profile_defaults_(profile: dict, config: dict) -> dict:
    current_topic = str(profile.get("current_topic") or "Daily Life & Work").strip()
    profile.setdefault("jp_level", "N5")
    profile.setdefault("en_level", "A1")
    profile["current_topic"] = current_topic
    profile.setdefault(
        "topics",
        [
            "Daily Life & Work",
            "Travel & Transit",
            "Dining & Shopping",
            "Meetings & Collaboration",
            "Health & Fitness",
            "Tech & Productivity",
            "Culture & Hobbies",
        ],
    )
    profile.setdefault("level_up_target", config["target"])
    profile.setdefault("topic_rotate_count", config["topic_rotate"])
    profile.setdefault("auto_level_enabled", config["auto_level_enabled"])
    profile.setdefault("jp_progress", 0)
    profile.setdefault("en_progress", 0)
    profile.setdefault("jp_wrong_streak", 0)
    profile.setdefault("en_wrong_streak", 0)
    profile.setdefault("topic_progress", 0)
    profile.setdefault("last_seen_topic", current_topic)
    return profile


def update_topic_rotation_(profile: dict, lessons_added: int, config: dict) -> None:
    current_topic = str(profile.get("current_topic") or "Daily Life & Work").strip()
    last_seen = str(profile.get("last_seen_topic") or current_topic).strip()
    if current_topic != last_seen:
        profile["topic_progress"] = 0
        profile["last_seen_topic"] = current_topic
        return

    topic_progress = max(0, int(profile.get("topic_progress", 0) or 0)) + max(0, int(lessons_added))
    rotate_count = config["topic_rotate"]
    topics = [str(t).strip() for t in (profile.get("topics") or []) if str(t).strip()]

    if topic_progress >= rotate_count and topics:
        if current_topic in topics:
            next_idx = (topics.index(current_topic) + 1) % len(topics)
        else:
            next_idx = 0
        next_topic = topics[next_idx]
        profile["current_topic"] = next_topic
        profile["last_seen_topic"] = next_topic
        profile["topic_progress"] = 0
    else:
        profile["topic_progress"] = topic_progress
        profile["last_seen_topic"] = current_topic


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


def call_gemini(api_key: str, prompt: str):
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


def fallback_lesson(date_str: str, slot: int, total_slots: int, is_saturday: bool, profile: dict) -> dict:
    samples = [
        (
            "今日の会議は少し長くなりそうです。",
            "きょうのかいぎはすこしながくなりそうです。",
            "Today's meeting looks like it might run a bit long.",
            "/təˈdeɪz ˈmiːtɪŋ lʊks laɪk ɪt maɪt rʌn ə bɪt lɔːŋ/",
            "今天的會議看起來可能會拖得有點久。",
            "「〜そうです（樣態）」對應英文 looks like it might...，都保留推測語氣。",
        ),
        (
            "資料を先に共有しておきますね。",
            "しりょうをさきにきょうゆうしておきますね。",
            "I'll share the deck ahead of time so you can review it.",
            "/aɪl ʃɛər ðə dɛk əˈhɛd əv taɪm soʊ juː kæn rɪˈvjuː ɪt/",
            "我先把簡報分享給你，方便你先看過。",
            "「〜ておく」強調事先準備，對應 ahead of time。",
        ),
        (
            "念のため、締切を確認させてください。",
            "ねんのため、しめきりをかくにんさせてください。",
            "Just to be safe, could I double-check the deadline?",
            "/dʒʌst tuː bi seɪf kʊd aɪ ˈdʌbəl tʃɛk ðə ˈdɛdˌlaɪn/",
            "為了保險起見，讓我再確認一下截止時間。",
            "「念のため」對應口語 Just to be safe / Just in case。",
        ),
    ]
    jp, reading, en, ipa, zh, nuance = samples[(slot - 1) % len(samples)]
    return {
        "slot": slot,
        "total_slots": total_slots,
        "is_saturday_review": is_saturday,
        "jp_sentence": jp,
        "jp_reading": reading,
        "en_sentence": en,
        "en_ipa": ipa,
        "zh_translation": zh,
        "nuance_note": nuance,
        "grammar_notes": [
            f"第 {slot}/{total_slots} 句重點：依情境搭配對應語氣與助詞。"
        ],
        "vocabulary": [
            {"term": "確認", "reading": "かくにん", "meaning": "確認"},
            {"term": "double-check", "reading": "/ˌdʌbəl ˈtʃɛk/", "meaning": "再三核對"},
        ],
        "quiz": {
            "question": f"第 {slot} 句「{jp}」最貼近哪種語氣？",
            "options": [
                "A. 語氣生硬且已確定",
                "B. 貼近情境的推測或確認",
                "C. 拒絕合作",
                "D. 已經取消",
            ],
            "answer_index": 1,
            "explanation": "依例句語氣選擇最符合脈絡的選項。",
        },
    }


def next_srs_date(today: datetime.date, review_count: int, is_correct: bool) -> tuple[int, str]:
    if not is_correct:
        return 0, (today + datetime.timedelta(days=1)).isoformat()
    if review_count >= len(SRS_INTERVALS):
        return review_count + 1, "Mastered"
    days = SRS_INTERVALS[review_count]
    return review_count + 1, (today + datetime.timedelta(days=days)).isoformat()


def build_html(profile: dict, lessons: list[dict], site_url: str) -> str:
    config = get_level_config_(profile)
    payload = json.dumps(
        {
            "profile": profile,
            "config": {
                "target": config["target"],
                "topic_rotate": config["topic_rotate"],
            },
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
    .prog-strip {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:10px; margin-top:12px; }}
    .prog-box {{ background:#f8fafc; border:1px solid #e2e8f0; border-radius:10px; padding:8px 10px; font-size:12px; }}
    .prog-bar {{ height:6px; background:#e2e8f0; border-radius:999px; overflow:hidden; margin-top:5px; }}
    .prog-fill {{ height:100%; background:var(--accent); }}
    .jp {{ font-size:24px; font-weight:700; margin:12px 0 4px; }}
    .en {{ font-size:18px; color:#1e3a8a; margin:4px 0; }}
    .btn {{ display:block; width:100%; text-align:left; padding:14px 16px; margin:8px 0; border:1px solid #cbd5e1; border-radius:12px; background:#fff; font-size:16px; cursor:pointer; }}
    .btn:hover {{ border-color:var(--accent); background:#eff6ff; }}
    .btn-row {{ display:flex; gap:8px; flex-wrap:wrap; margin-top:12px; }}
    .pill-btn {{ padding:8px 14px; border-radius:999px; border:1px solid #cbd5e1; background:#f8fafc; cursor:pointer; font-size:14px; text-decoration:none; color:var(--ink); }}
    .pill-btn.active {{ background:var(--accent); color:#fff; border-color:var(--accent); }}
    .feedback {{ margin-top:12px; padding:12px 14px; border-radius:12px; font-weight:600; }}
    .ok {{ background:#dcfce7; color:var(--ok); }}
    .bad {{ background:#fee2e2; color:var(--bad); }}
    .history-item {{ border-top:1px solid #e2e8f0; padding:12px 0; font-size:14px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <h1 style="margin:0 0 6px;">英日文每日學習</h1>
      <div class="meta" id="meta"></div>
      <div class="prog-strip" id="progress-bars"></div>
      <div class="btn-row" id="day-tabs"></div>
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

    function speakText(text, lang, rate = 0.95) {{
      if (!text || !("speechSynthesis" in window)) return;
      const u = new SpeechSynthesisUtterance(text);
      u.lang = lang;
      u.rate = rate;
      speechSynthesis.cancel();
      speechSynthesis.speak(u);
    }}

    function speak(lang, rate) {{
      const lesson = currentLesson();
      if (!lesson) return;
      const text = lang.startsWith("ja") ? lesson.jp_sentence : lesson.en_sentence;
      speakText(text, lang, rate);
    }}

    function renderProgress() {{
      const p = STATE.profile || {{}};
      const target = Math.max(1, Number(STATE.config?.target || 150));
      const rotate = Math.max(1, Number(STATE.config?.topic_rotate || 21));
      const jpPct = Math.min(100, Math.round(((Number(p.jp_progress || 0)) / target) * 100));
      const enPct = Math.min(100, Math.round(((Number(p.en_progress || 0)) / target) * 100));
      const topPct = Math.min(100, Math.round(((Number(p.topic_progress || 0)) / rotate) * 100));
      document.getElementById("progress-bars").innerHTML = `
        <div class="prog-box">
          <div>JP ${{p.jp_level || "N5"}}：${{p.jp_progress || 0}}/${{target}} (${{jpPct}}%)</div>
          <div class="prog-bar"><div class="prog-fill" style="width:${{jpPct}}%;"></div></div>
        </div>
        <div class="prog-box">
          <div>EN ${{p.en_level || "A1"}}：${{p.en_progress || 0}}/${{target}} (${{enPct}}%)</div>
          <div class="prog-bar"><div class="prog-fill" style="width:${{enPct}}%;"></div></div>
        </div>
        <div class="prog-box">
          <div>領域：${{p.topic_progress || 0}}/${{rotate}} (${{topPct}}%)</div>
          <div class="prog-bar"><div class="prog-fill" style="width:${{topPct}}%;"></div></div>
        </div>
      `;
    }}

    function render() {{
      const lesson = currentLesson();
      const meta = document.getElementById("meta");
      const tabs = document.getElementById("day-tabs");
      const lCard = document.getElementById("lesson-card");
      const qCard = document.getElementById("quiz-card");
      const hist = document.getElementById("history");

      renderProgress();

      if (!lesson) {{
        lCard.innerHTML = "<p>尚無課程資料，請先執行一次 GitHub Actions 工作流程。</p>";
        return;
      }}

      const sameDay = STATE.lessons
        .filter(x => x.date === lesson.date)
        .sort((a, b) => (a.slot || 1) - (b.slot || 1));
      tabs.innerHTML = sameDay.map(item => {{
        const active = item.id === lesson.id ? "active" : "";
        return `<a class="pill-btn ${{active}}" href="?lesson=${{item.id}}">第 ${{item.slot || 1}} / ${{item.total_slots || sameDay.length}} 句</a>`;
      }}).join("");

      meta.innerHTML = `
        <span>日期：<strong>${{lesson.date}}</strong></span>
        <span>句數：<strong>${{lesson.slot || 1}} / ${{lesson.total_slots || 1}}</strong></span>
        <span>主題：<strong>${{lesson.topic}}</strong></span>
        <span>程度：${{STATE.profile.jp_level}} / ${{STATE.profile.en_level}}</span>
        <span>SRS：${{lesson.next_review_date}}</span>
      `;

      const vocabHtml = (lesson.vocabulary || []).map(v => {{
        const term = v.term || "";
        const reading = v.reading ? ` <span style="color:#5b677d;font-size:13px;">[${{v.reading}}]</span>` : "";
        const isJp = /[\u3040-\u30ff\u4e00-\u9fff]/.test(term);
        const lang = isJp ? "ja-JP" : "en-US";
        const speakTarget = (isJp && v.reading) ? v.reading : term;
        const safeText = encodeURIComponent(speakTarget);
        return `<li style="margin:6px 0;"><strong>${{term}}</strong>${{reading}} — ${{v.meaning || ""}} <button type="button" class="pill-btn" style="padding:2px 8px;font-size:12px;margin-left:6px;" onclick="speakText(decodeURIComponent('${{safeText}}'), '${{lang}}', ${{isJp ? 0.85 : 0.95}})">🔊</button></li>`;
      }}).join("");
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
        return `<div class="history-item"><a href="?lesson=${{item.id}}"><strong>${{item.date}} (#${{item.slot || 1}})</strong></a> — ${{item.jp_sentence}} <span style="float:right;">${{badge}}</span></div>`;
      }}).join("");
    }}

    function syncRepoUrl(lesson, isCorrect) {{
      const repoMatch = (STATE.site_url || "").match(/^https?:\/\/([^.]+)\.github\.io\/([^/]+)/);
      if (!repoMatch) return "";
      const owner = repoMatch[1];
      const repo = repoMatch[2];
      const res = isCorrect ? "correct" : "wrong";
      return `https://github.com/${{owner}}/${{repo}}/actions/workflows/daily-study.yml`;
    }}

    function choose(idx) {{
      const lesson = currentLesson();
      if (!lesson) return;
      answers[lesson.id] = idx;
      localStorage.setItem(STORAGE_KEY, JSON.stringify(answers));
      render();
      const q = lesson.quiz || {{}};
      const isCorrect = idx === q.answer_index;
      const wfUrl = syncRepoUrl(lesson, isCorrect);
      const qCard = document.getElementById("quiz-card");
      if (wfUrl && qCard) {{
        const note = document.createElement("div");
        note.style.marginTop = "10px";
        note.style.fontSize = "13px";
        note.style.color = "#475569";
        note.innerHTML = `若要回寫 repo 進度（ID: <code>${{lesson.id}}</code>，結果：<code>${{isCorrect ? "correct" : "wrong"}}</code>），請至 <a href="${{wfUrl}}" target="_blank" rel="noopener">Actions → Run workflow</a> 選 <code>mode=progress</code>。`;
        qCard.appendChild(note);
      }}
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

    profile_path = DATA_DIR / "profile.json"
    profile = load_json(profile_path, {})
    config = get_level_config_(profile)
    ensure_profile_defaults_(profile, config)

    lessons = load_json(DATA_DIR / "lessons.json", [])
    lessons_per_day = max(1, int(profile.get("lessons_per_day", 3)))
    force_send = os.environ.get("FORCE_SEND", "false").lower() == "true"
    pause_if_pending = bool(profile.get("pause_if_pending", True))

    today_lessons = [x for x in lessons if x.get("date") == today_str]
    previous_lessons = [x for x in lessons if x.get("date") != today_str]
    prev_has_pending = bool(previous_lessons) and previous_lessons[0].get("status") == "Pending"

    skipped = False
    if len(today_lessons) >= lessons_per_day and not force_send:
        skipped = True
    elif prev_has_pending and pause_if_pending and not force_send:
        skipped = True
    else:
        jp_hint = get_difficulty_stage_hint_(
            "JP", profile.get("jp_level"), profile.get("jp_progress", 0), config
        )
        en_hint = get_difficulty_stage_hint_(
            "EN", profile.get("en_level"), profile.get("en_progress", 0), config
        )
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        existing_jps = [x.get("jp_sentence", "") for x in lessons[:15] if x.get("jp_sentence")]
        new_items = []
        for slot in range(1, lessons_per_day + 1):
            if api_key:
                prompt = (
                    f"Generate EN/JP study lesson #{slot} of {lessons_per_day} as strict JSON for date {today_str}, "
                    f"JP level {profile.get('jp_level', 'N5')}, EN level {profile.get('en_level', 'A1')}, "
                    f"topic {profile.get('current_topic', 'Daily Life & Work')}, is_saturday_review={is_saturday}. "
                    f"Progression guidance: {jp_hint} {en_hint} "
                    f"Avoid repeating these recent JP sentences: {existing_jps}. "
                    "Keys: jp_sentence, jp_reading, en_sentence, en_ipa, zh_translation, nuance_note, "
                    "grammar_notes (array of strings), vocabulary (array of {term, reading, meaning}), "
                    "quiz ({question, options: array of 4 strings, answer_index: 0..3, explanation}). "
                    "Use Traditional Chinese (zh-Hant) for explanations."
                )
                try:
                    gen = call_gemini(api_key, prompt)
                    if isinstance(gen, list) and gen and isinstance(gen[0], dict):
                        gen = gen[0]
                    if not isinstance(gen, dict):
                        raise ValueError("Gemini output is not a JSON object")
                except Exception:
                    gen = fallback_lesson(today_str, slot, lessons_per_day, is_saturday, profile)
            else:
                gen = fallback_lesson(today_str, slot, lessons_per_day, is_saturday, profile)

            prev_count = lessons[0].get("review_count", 0) if lessons else 0
            new_count, next_date = next_srs_date(now.date(), prev_count, is_correct=True)
            item = {
                "id": hashlib.sha1(f"{today_str}-{slot}-{len(lessons)}".encode()).hexdigest()[:10],
                "date": today_str,
                "slot": slot,
                "total_slots": lessons_per_day,
                "topic": profile.get("current_topic", "Daily Life & Work"),
                "is_saturday_review": is_saturday,
                "status": "Pending",
                "review_count": new_count,
                "next_review_date": next_date,
                **gen,
            }
            new_items.append(item)
            existing_jps.append(item.get("jp_sentence", ""))

        lessons = list(reversed(new_items)) + lessons
        limit = int(profile.get("history_limit", 60))
        lessons = lessons[:limit]
        save_json(DATA_DIR / "lessons.json", lessons)

        update_topic_rotation_(profile, len(new_items), config)

    save_json(profile_path, profile)

    lessons.sort(key=lambda x: (x.get("date", ""), -(x.get("slot", 1))), reverse=True)
    site_url = os.environ.get("SITE_URL", "").strip()
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    (DOCS_DIR / "index.html").write_text(build_html(profile, lessons, site_url), encoding="utf-8")

    latest_day = [x for x in lessons if x.get("date") == today_str] or lessons[:lessons_per_day]
    latest_day.sort(key=lambda x: x.get("slot", 1))
    if latest_day:
        base = site_url.rstrip("/")
        items_payload = [
            {
                "slot": x.get("slot", i + 1),
                "total_slots": x.get("total_slots", len(latest_day)),
                "lesson_url": f"{base}?lesson={x['id']}" if base else "",
                "jp_sentence": x["jp_sentence"],
                "jp_reading": x.get("jp_reading", ""),
                "en_sentence": x["en_sentence"],
                "zh_translation": x["zh_translation"],
                "nuance_note": x.get("nuance_note", ""),
            }
            for i, x in enumerate(latest_day)
        ]
        first = latest_day[0]
        save_json(
            DATA_DIR / "latest_email.json",
            {
                "subject": f"[每日英日文] {first['date']}｜{len(items_payload)} 句精選｜{first['topic']}",
                "lesson_url": items_payload[0]["lesson_url"],
                "items": items_payload,
            },
        )

    append_github_env("LESSON_SKIPPED", "true" if skipped else "false")


if __name__ == "__main__":
    main()
