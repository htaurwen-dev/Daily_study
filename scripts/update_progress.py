#!/usr/bin/env python3
"""Update JP/EN progression (v1.2 rules) and rebuild static HTML page."""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
sys.path.insert(0, str(Path(__file__).resolve().parent))

from daily_study import (  # noqa: E402
    DOCS_DIR,
    build_html,
    get_level_config_,
    load_json,
    normalize_level_,
    save_json,
)


def update_language_progression_(profile: dict, lang_key: str, is_correct: bool, config: dict) -> str:
    lang_upper = lang_key.upper()
    level_key = "jp_level" if lang_upper == "JP" else "en_level"
    progress_key = "jp_progress" if lang_upper == "JP" else "en_progress"
    wrong_key = "jp_wrong_streak" if lang_upper == "JP" else "en_wrong_streak"
    label = "日文" if lang_upper == "JP" else "英文"

    raw_level = profile.get(level_key, "")
    info = normalize_level_(lang_upper, raw_level, config["ladders"])
    ladder = config["ladders"][lang_upper]

    progress = max(0, int(profile.get(progress_key, 0) or 0))
    wrong_streak = max(0, int(profile.get(wrong_key, 0) or 0))
    target = config["target"]

    if is_correct:
        wrong_streak = 0
        progress += 1
        msg = f"{label}答對 +1（{progress}/{target}）"
        if config["auto_level_enabled"] and info["index"] >= 0 and progress >= target:
            if info["index"] < len(ladder) - 1:
                next_level = ladder[info["index"] + 1]
                profile[level_key] = next_level
                progress = 0
                wrong_streak = 0
                msg = f"{label}累積 {target} 句，自動升級為 {next_level}！"
            else:
                msg = f"{label}已達最高階 {info['code']}（{progress}/{target}）"
        profile[progress_key] = progress
        profile[wrong_key] = wrong_streak
        return msg

    wrong_streak += 1
    msg = f"{label}連錯 {wrong_streak}/{config['wrong_streak_limit']}"
    if config["auto_level_enabled"] and info["index"] > 0 and wrong_streak >= config["wrong_streak_limit"]:
        prev_level = ladder[info["index"] - 1]
        kept = config["downgrade_keep_progress"]
        profile[level_key] = prev_level
        progress = kept
        wrong_streak = 0
        msg = f"{label}連錯保護：調回 {prev_level}，保留進度 {kept}/{target}"
    elif wrong_streak >= config["wrong_streak_limit"] and info["index"] <= 0:
        wrong_streak = 0
    profile[progress_key] = progress
    profile[wrong_key] = wrong_streak
    return msg


def main() -> None:
    parser = argparse.ArgumentParser(description="Update JP/EN level progress.")
    parser.add_argument("--lang", choices=["JP", "EN", "BOTH"], required=True)
    parser.add_argument("--result", choices=["correct", "wrong"], required=True)
    args = parser.parse_args()

    profile_path = DATA_DIR / "profile.json"
    lessons_path = DATA_DIR / "lessons.json"
    profile = load_json(profile_path, {})
    config = get_level_config_(profile)
    is_correct = args.result == "correct"

    msgs = []
    langs = ["JP", "EN"] if args.lang == "BOTH" else [args.lang]
    for lang in langs:
        msgs.append(update_language_progression_(profile, lang, is_correct, config))

    save_json(profile_path, profile)
    lessons = load_json(lessons_path, [])
    site_url = os.environ.get("SITE_URL", "").strip()
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    (DOCS_DIR / "index.html").write_text(build_html(profile, lessons, site_url), encoding="utf-8")
    print(" | ".join(msgs))


if __name__ == "__main__":
    main()
