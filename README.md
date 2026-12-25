# GitHub 版英日文每日一句學習系統

移植自 `daily-en-jp-study` 的核心概念，改以 **GitHub Actions + GitHub Pages** 運作，免依賴 Google Apps Script 試算表：

- **網頁式學習（GitHub Pages）**：`scripts/daily_study.py` 每日產生 `docs/index.html`，支援瀏覽器語音朗讀（正常／慢速）、互動小測驗與本機作答紀錄。
- **每日學習郵件（選配 Resend）**：`scripts/send_email.py` 透過 Resend API 寄出每日摘要與網頁作答連結。
- **設定位置**：
  - Secrets：`GEMINI_API_KEY`（必填，生成每日一句）、`RESEND_API_KEY`、`RECIPIENT_EMAIL`、`EMAIL_FROM`（選配，寄信）
  - Variables：`SITE_URL`（例如 `https://<你的帳號>.github.io/<repo>/`）
  - 程度與主題：編輯 `data/profile.json`
