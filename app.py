import json
import os
import tempfile
import threading
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = Path(os.environ.get("WISH_FILE", BASE_DIR / "wishes.json"))
MAX_WISH_LEN = 1000
MAX_BODY_BYTES = 16 * 1024
LOCK = threading.Lock()
VN_TZ = timezone(timedelta(hours=7))

EMPTY_STORE = {"sealed": False, "wish": None}


def now_iso() -> str:
    return datetime.now(VN_TZ).isoformat(timespec="seconds")


def load_store() -> dict:
    if not DATA_FILE.exists():
        return {"sealed": False, "wish": None}
    raw = DATA_FILE.read_text(encoding="utf-8").strip()
    if not raw:
        return {"sealed": False, "wish": None}
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            return {"sealed": False, "wish": None}
        wish = data.get("wish")
        sealed = bool(data.get("sealed") and isinstance(wish, dict))
        return {"sealed": sealed, "wish": wish if sealed else None}
    except json.JSONDecodeError:
        return {"sealed": False, "wish": None}


def save_store(data: dict) -> None:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=str(DATA_FILE.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, DATA_FILE)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


def init_store() -> None:
    with LOCK:
        if not DATA_FILE.exists():
            save_store(dict(EMPTY_STORE))


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>__PAGE_TITLE__</title>
  <style>
    :root {
      --bg-1: #070b14;
      --bg-2: #0f1a2f;
      --bg-3: #1b1324;
      --glass: rgba(255, 255, 255, 0.06);
      --glass-strong: rgba(255, 255, 255, 0.10);
      --border: rgba(255, 255, 255, 0.13);
      --text: #f5f7fb;
      --muted: rgba(235, 240, 250, 0.68);
      --gold: #f5c96b;
      --gold-soft: rgba(245, 201, 107, 0.16);
      --crimson: #df4f5e;
      --crimson-soft: rgba(223, 79, 94, 0.18);
      --green: #4ade80;
      --radius: 24px;
    }

    * { box-sizing: border-box; margin: 0; padding: 0; }

    body {
      min-height: 100dvh;
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", Roboto, sans-serif;
      color: var(--text);
      background:
        radial-gradient(900px 520px at 15% 10%, rgba(245, 201, 107, 0.10), transparent 60%),
        radial-gradient(780px 520px at 88% 18%, rgba(223, 79, 94, 0.14), transparent 60%),
        linear-gradient(160deg, var(--bg-1), var(--bg-2) 52%, var(--bg-3));
      overflow-x: hidden;
      -webkit-font-smoothing: antialiased;
    }

    #snowCanvas {
      position: fixed;
      inset: 0;
      pointer-events: none;
      z-index: 0;
    }

    #burstLayer {
      position: fixed;
      inset: 0;
      pointer-events: none;
      z-index: 40;
      overflow: hidden;
    }

    .spark {
      position: absolute;
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: var(--gold);
      box-shadow: 0 0 14px var(--gold);
      animation: burst 1.2s cubic-bezier(0.16, 1, 0.3, 1) forwards;
    }

    @keyframes burst {
      from { transform: translate(0, 0) scale(1); opacity: 1; }
      to { transform: translate(var(--dx), var(--dy)) scale(0.15); opacity: 0; }
    }

    .wrap {
      position: relative;
      z-index: 2;
      max-width: 720px;
      margin: 0 auto;
      padding: 40px 20px 64px;
      min-height: 100dvh;
      display: flex;
      flex-direction: column;
      justify-content: center;
    }

    .hidden { display: none !important; }

    .badge {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      font-size: 12px;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--gold);
      background: var(--gold-soft);
      border: 1px solid rgba(245, 201, 107, 0.28);
      padding: 6px 12px;
      border-radius: 999px;
      margin-bottom: 16px;
    }

    h1 {
      font-size: clamp(28px, 5vw, 40px);
      font-weight: 700;
      letter-spacing: -0.025em;
      line-height: 1.15;
      margin-bottom: 10px;
    }

    .subtitle {
      font-size: 15px;
      line-height: 1.6;
      color: var(--muted);
      margin-bottom: 28px;
    }

    .card {
      background: var(--glass);
      border: 1px solid var(--border);
      backdrop-filter: blur(22px);
      -webkit-backdrop-filter: blur(22px);
      border-radius: var(--radius);
      padding: 28px;
      box-shadow: 0 24px 60px rgba(0, 0, 0, 0.42);
    }

    .grid-2 {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      gap: 16px;
    }

    .hub-card {
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 18px;
      padding: 22px;
      border-radius: 20px;
      background: rgba(255, 255, 255, 0.045);
      border: 1px solid rgba(255, 255, 255, 0.11);
    }

    .hub-card h2 {
      font-size: 18px;
      margin-bottom: 6px;
    }

    .hub-card p {
      font-size: 13.5px;
      color: var(--muted);
      line-height: 1.5;
    }

    .url-pill {
      margin-top: 10px;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 12px;
      color: var(--gold);
      background: rgba(0, 0, 0, 0.28);
      padding: 8px 10px;
      border-radius: 10px;
      word-break: break-all;
      border: 1px solid rgba(255, 255, 255, 0.07);
    }

    .row {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
    }

    .btn {
      appearance: none;
      border: 1px solid transparent;
      border-radius: 14px;
      padding: 12px 18px;
      min-height: 44px;
      font-size: 14.5px;
      font-weight: 600;
      cursor: pointer;
      text-decoration: none;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      transition: transform 0.15s ease, opacity 0.15s ease, background 0.15s ease;
      color: var(--text);
    }

    .btn:active { transform: scale(0.98); }
    .btn:disabled { opacity: 0.45; cursor: not-allowed; }

    .btn-gold {
      background: linear-gradient(135deg, #f7d683, #e6a947);
      color: #1c1305;
      box-shadow: 0 10px 26px rgba(230, 169, 71, 0.28);
    }

    .btn-ghost {
      background: var(--glass-strong);
      border-color: var(--border);
    }

    .btn-danger {
      background: var(--crimson-soft);
      border-color: rgba(223, 79, 94, 0.35);
      color: #ff9ba5;
    }

    .btn-full { width: 100%; }

    label {
      display: block;
      font-size: 13px;
      font-weight: 600;
      color: var(--muted);
      margin-bottom: 8px;
    }

    .field { margin-bottom: 20px; }

    input[type="text"], textarea {
      width: 100%;
      background: rgba(5, 10, 20, 0.48);
      border: 1px solid rgba(255, 255, 255, 0.14);
      border-radius: 16px;
      padding: 14px 16px;
      color: var(--text);
      font: inherit;
      font-size: 15px;
      line-height: 1.55;
      outline: none;
      transition: border-color 0.2s ease, box-shadow 0.2s ease;
    }

    input[type="text"]:focus, textarea:focus {
      border-color: rgba(245, 201, 107, 0.65);
      box-shadow: 0 0 0 3px rgba(245, 201, 107, 0.14);
    }

    textarea {
      min-height: 150px;
      resize: vertical;
    }

    .chips {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }

    .chip {
      border: 1px solid rgba(255, 255, 255, 0.14);
      background: rgba(255, 255, 255, 0.05);
      color: var(--muted);
      padding: 8px 13px;
      border-radius: 999px;
      font-size: 13px;
      cursor: pointer;
      transition: all 0.15s ease;
    }

    .chip.active {
      color: #1c1305;
      background: var(--gold);
      border-color: var(--gold);
      font-weight: 600;
    }

    .meta-row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-top: 8px;
      font-size: 12.5px;
      color: var(--muted);
    }

    .error {
      color: #ff9ba5;
      font-size: 13.5px;
      margin-bottom: 14px;
    }

    .seal-box {
      text-align: center;
      padding: 20px 8px;
    }

    .wax-seal {
      width: 92px;
      height: 92px;
      margin: 0 auto 20px;
      border-radius: 50%;
      background: radial-gradient(circle at 32% 30%, #f06d7a, #b8293a 65%, #7c1824);
      border: 2px solid rgba(255, 215, 130, 0.5);
      box-shadow: 0 14px 36px rgba(184, 41, 58, 0.45), inset 0 2px 10px rgba(255, 255, 255, 0.25);
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 38px;
    }

    .seal-box h2 {
      font-size: 24px;
      margin-bottom: 10px;
    }

    .seal-box p {
      color: var(--muted);
      font-size: 15px;
      line-height: 1.65;
      max-width: 440px;
      margin: 0 auto;
    }

    .seal-meta {
      margin-top: 18px;
      display: inline-block;
      font-size: 12.5px;
      color: var(--gold);
      background: var(--gold-soft);
      border: 1px solid rgba(245, 201, 107, 0.26);
      padding: 7px 14px;
      border-radius: 999px;
    }

    .live-pill {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      font-size: 12.5px;
      color: var(--muted);
      background: rgba(255, 255, 255, 0.05);
      border: 1px solid rgba(255, 255, 255, 0.11);
      padding: 6px 12px;
      border-radius: 999px;
    }

    .dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--green);
      box-shadow: 0 0 10px var(--green);
      animation: pulse 1.8s infinite;
    }

    @keyframes pulse {
      0%, 100% { opacity: 1; }
      50% { opacity: 0.35; }
    }

    .wish-quote {
      margin: 20px 0;
      padding: 22px;
      border-radius: 18px;
      background: rgba(255, 255, 255, 0.05);
      border: 1px solid rgba(245, 201, 107, 0.24);
      font-size: 17px;
      line-height: 1.7;
      white-space: pre-wrap;
      word-break: break-word;
    }

    .status-tag {
      font-size: 12px;
      font-weight: 600;
      padding: 5px 11px;
      border-radius: 999px;
      border: 1px solid transparent;
    }

    .status-unread {
      color: var(--gold);
      background: var(--gold-soft);
      border-color: rgba(245, 201, 107, 0.3);
    }

    .status-read {
      color: #86efac;
      background: rgba(74, 222, 128, 0.14);
      border-color: rgba(74, 222, 128, 0.28);
    }

    .json-box {
      margin-top: 16px;
      background: rgba(0, 0, 0, 0.42);
      border: 1px solid rgba(255, 255, 255, 0.1);
      border-radius: 14px;
      padding: 14px;
      overflow-x: auto;
    }

    .json-box pre {
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 12.5px;
      line-height: 1.55;
      color: #cbd5e1;
      white-space: pre-wrap;
      word-break: break-word;
    }

    .empty-state {
      text-align: center;
      padding: 38px 16px;
      color: var(--muted);
      line-height: 1.6;
    }

    .modal-backdrop {
      position: fixed;
      inset: 0;
      z-index: 30;
      background: rgba(4, 7, 14, 0.72);
      backdrop-filter: blur(8px);
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 20px;
    }

    .modal {
      width: 100%;
      max-width: 420px;
      background: #121a2d;
      border: 1px solid rgba(255, 255, 255, 0.16);
      border-radius: 22px;
      padding: 24px;
      box-shadow: 0 24px 64px rgba(0, 0, 0, 0.6);
    }

    .modal h3 { font-size: 20px; margin-bottom: 10px; }
    .modal p { font-size: 14.5px; color: var(--muted); line-height: 1.6; margin-bottom: 20px; }

    #toast {
      position: fixed;
      bottom: 22px;
      left: 50%;
      transform: translateX(-50%) translateY(14px);
      z-index: 50;
      background: rgba(18, 26, 45, 0.94);
      border: 1px solid rgba(245, 201, 107, 0.36);
      color: var(--text);
      padding: 11px 18px;
      border-radius: 999px;
      font-size: 13.5px;
      opacity: 0;
      pointer-events: none;
      transition: opacity 0.2s ease, transform 0.2s ease;
      box-shadow: 0 10px 30px rgba(0, 0, 0, 0.45);
    }

    #toast.show {
      opacity: 1;
      transform: translateX(-50%) translateY(0);
    }

    .foot-note {
      margin-top: 18px;
      text-align: center;
      font-size: 12.5px;
      color: rgba(235, 240, 250, 0.45);
    }

    @media (max-width: 520px) {
      .wrap { padding: 24px 14px 48px; }
      .card { padding: 20px; }
    }
  </style>
</head>
<body>
  <canvas id="snowCanvas"></canvas>
  <div id="burstLayer"></div>

  <main class="wrap">
    <!-- HUB (/) -->
    <section id="hubView" class="hidden">
      <div class="badge">✨ Giáng Sinh An Lành</div>
      <h1>Điều Ước Đêm Giáng Sinh</h1>
      <p class="subtitle">Hệ thống chạy từ 1 file <code>app.py</code> duy nhất, tự động lưu và đọc dữ liệu qua file JSON trên máy chủ — không dùng Firebase.</p>

      <div class="card">
        <div class="grid-2">
          <div class="hub-card">
            <div>
              <h2>Gửi điều ước (Vợ)</h2>
              <p>Trang ước nguyện với Ông già Noel. Chỉ gửi được duy nhất 1 lần rồi tự niêm phong phía server.</p>
              <div class="url-pill" id="creatUrlPreview"></div>
            </div>
            <div class="row">
              <a class="btn btn-gold" href="/creat">Mở /creat</a>
              <button class="btn btn-ghost" id="copyCreatBtn" type="button">Sao chép</button>
            </div>
          </div>

          <div class="hub-card">
            <div>
              <h2>Hộp thư nhận ước (Chồng)</h2>
              <p>Đọc trực tiếp từ file <code>__DATA_FILE_NAME__</code>, tự cập nhật mỗi 3 giây và có nút reset sau khi test.</p>
              <div class="url-pill" id="messUrlPreview"></div>
            </div>
            <div class="row">
              <a class="btn btn-gold" href="/mess">Mở /mess</a>
              <button class="btn btn-ghost" id="copyMessBtn" type="button">Sao chép</button>
            </div>
          </div>
        </div>
      </div>
      <p class="foot-note">File dữ liệu hiện tại: __DATA_FILE_NAME__</p>
    </section>

    <!-- CREAT (/creat) -->
    <section id="creatView" class="hidden">
      <div class="badge">🎄 Thư gửi Ông già Noel</div>
      <h1>Điều Ước Đêm Giáng Sinh</h1>
      <p class="subtitle">Mùa Giáng Sinh này em chỉ có một điều ước duy nhất. Hãy viết thật lòng để Ông già Noel gửi thẳng lời cầu nguyện ấy đi nhé.</p>

      <div class="card">
        <div id="creatFormWrap">
          <div class="field">
            <label for="senderInput">Tên người gửi</label>
            <input id="senderInput" type="text" maxlength="60" placeholder="Vợ yêu" value="Vợ yêu" />
          </div>

          <div class="field">
            <label>Chủ đề điều ước</label>
            <div class="chips" id="themeGroup">
              <button class="chip active" type="button" data-theme="Hạnh phúc & Bình an">Hạnh phúc & Bình an</button>
              <button class="chip" type="button" data-theme="Gia đình nhỏ">Gia đình nhỏ</button>
              <button class="chip" type="button" data-theme="Sức khỏe">Sức khỏe</button>
              <button class="chip" type="button" data-theme="Điều bí mật">Điều bí mật</button>
              <button class="chip" type="button" data-theme="Mơ ước năm mới">Mơ ước năm mới</button>
            </div>
          </div>

          <div class="field">
            <label for="wishInput">Lời cầu nguyện của em</label>
            <textarea id="wishInput" maxlength="1000" placeholder="Ông già Noel ơi, Giáng Sinh này em ước..."></textarea>
            <div class="meta-row">
              <span>Chỉ được gửi 1 lần duy nhất</span>
              <span id="charCount">0 / 1000</span>
            </div>
          </div>

          <div id="creatError" class="error hidden"></div>
          <button id="openConfirmBtn" class="btn btn-gold btn-full" type="button">Niêm phong &amp; gửi điều ước</button>
        </div>

        <div id="sealedWrap" class="seal-box hidden">
          <div class="wax-seal">🎅</div>
          <h2>Điều ước đã được niêm phong</h2>
          <p>Ông già Noel đã nhận được lời cầu nguyện duy nhất của em và cất giữ cẩn thận. Chúc em một đêm Giáng Sinh thật ấm áp và trọn vẹn.</p>
          <div id="sealedMeta" class="seal-meta"></div>
        </div>
      </div>
    </section>

    <!-- MESS (/mess) -->
    <section id="messView" class="hidden">
      <div class="row" style="justify-content: space-between; margin-bottom: 14px;">
        <div class="badge" style="margin-bottom: 0;">📩 Hộp thư /mess</div>
        <div class="live-pill"><span class="dot"></span><span id="liveText">Đang đọc __DATA_FILE_NAME__</span></div>
      </div>
      <h1>Điều Ước Đã Nhận</h1>
      <p class="subtitle">Mọi dữ liệu hiển thị ở đây được đọc trực tiếp từ API <code>GET /api/mess</code> trỏ vào file <code>__DATA_FILE_NAME__</code>.</p>

      <div class="card">
        <div id="messEmpty" class="empty-state">
          <div style="font-size: 36px; margin-bottom: 10px;">🕯️</div>
          <p>Chưa có điều ước nào trong file dữ liệu.<br />Trang này sẽ tự động cập nhật ngay khi vợ gửi từ <code>/creat</code>.</p>
        </div>

        <div id="messContentWrap" class="hidden">
          <div class="row" style="justify-content: space-between;">
            <div>
              <strong id="messSender" style="font-size: 16px;"></strong>
              <span style="color: var(--muted); font-size: 13.5px;"> · </span>
              <span id="messTheme" style="color: var(--gold); font-size: 13.5px;"></span>
            </div>
            <span id="messStatusBadge" class="status-tag status-unread">Chưa đọc</span>
          </div>
          <div id="messTime" style="font-size: 12.5px; color: var(--muted); margin-top: 6px;"></div>

          <div id="messBody" class="wish-quote"></div>

          <div class="row">
            <button id="markReadBtn" class="btn btn-gold" type="button">Đánh dấu đã đọc</button>
            <button id="copyWishBtn" class="btn btn-ghost" type="button">Sao chép lời ước</button>
            <button id="toggleJsonBtn" class="btn btn-ghost" type="button">Xem JSON file</button>
            <button id="resetBtn" class="btn btn-danger" type="button">Xóa để test lại</button>
          </div>

          <div id="jsonBox" class="json-box hidden">
            <pre id="jsonPre"></pre>
          </div>
        </div>
      </div>
      <p class="foot-note"><a href="/" style="color: inherit; text-decoration: none;">← Về cổng chính</a></p>
    </section>
  </main>

  <div id="confirmModal" class="modal-backdrop hidden">
    <div class="modal">
      <h3>Xác nhận gửi điều ước?</h3>
      <p>Sau khi gửi, thư sẽ được niêm phong ngay lập tức và <strong>không thể sửa hoặc gửi lại</strong>. Em đã sẵn sàng gửi tới Ông già Noel chưa?</p>
      <div class="row" style="justify-content: flex-end;">
        <button id="cancelConfirmBtn" class="btn btn-ghost" type="button">Xem lại</button>
        <button id="confirmSendBtn" class="btn btn-gold" type="button">Gửi ngay</button>
      </div>
    </div>
  </div>

  <div id="toast"></div>

  <script>
    const route = window.location.pathname.replace(/\/+$/, "") || "/";
    let selectedTheme = "Hạnh phúc & Bình an";
    let toastTimer = null;
    let resetArmTimer = null;
    let resetArmed = false;
    let lastWishId = null;
    let currentWish = null;

    function showToast(msg) {
      const el = document.getElementById("toast");
      el.textContent = msg;
      el.classList.add("show");
      clearTimeout(toastTimer);
      toastTimer = setTimeout(() => el.classList.remove("show"), 2600);
    }

    function formatTime(iso) {
      if (!iso) return "";
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return iso;
      return d.toLocaleString("vi-VN", { hour12: false });
    }

    async function copyText(text, successMsg) {
      try {
        await navigator.clipboard.writeText(text);
        showToast(successMsg);
      } catch {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
        showToast(successMsg);
      }
    }

    function triggerGoldBurst() {
      const layer = document.getElementById("burstLayer");
      const cx = window.innerWidth / 2;
      const cy = window.innerHeight / 2;
      for (let i = 0; i < 42; i++) {
        const dot = document.createElement("span");
        dot.className = "spark";
        const angle = (Math.PI * 2 * i) / 42 + Math.random() * 0.25;
        const dist = 90 + Math.random() * 240;
        dot.style.left = cx + "px";
        dot.style.top = cy + "px";
        dot.style.setProperty("--dx", Math.cos(angle) * dist + "px");
        dot.style.setProperty("--dy", Math.sin(angle) * dist + "px");
        layer.appendChild(dot);
        setTimeout(() => dot.remove(), 1250);
      }
    }

    function startSnow() {
      const canvas = document.getElementById("snowCanvas");
      const ctx = canvas.getContext("2d");
      let w = 0, h = 0;
      const flakes = [];

      function resize() {
        w = canvas.width = window.innerWidth;
        h = canvas.height = window.innerHeight;
      }
      resize();
      window.addEventListener("resize", resize);

      const count = Math.min(75, Math.floor(window.innerWidth / 16));
      for (let i = 0; i < count; i++) {
        flakes.push({
          x: Math.random() * w,
          y: Math.random() * h,
          r: 1 + Math.random() * 2.4,
          speed: 0.35 + Math.random() * 0.9,
          drift: (Math.random() - 0.5) * 0.45,
          alpha: 0.2 + Math.random() * 0.55
        });
      }

      function tick() {
        ctx.clearRect(0, 0, w, h);
        for (const f of flakes) {
          ctx.beginPath();
          ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
          ctx.fillStyle = `rgba(255,255,255,${f.alpha})`;
          ctx.fill();
          f.y += f.speed;
          f.x += f.drift;
          if (f.y > h + 6) { f.y = -6; f.x = Math.random() * w; }
          if (f.x > w + 6) f.x = -6;
          if (f.x < -6) f.x = w + 6;
        }
        requestAnimationFrame(tick);
      }
      tick();
    }

    function initHub() {
      document.getElementById("hubView").classList.remove("hidden");
      const origin = window.location.origin;
      const creatUrl = origin + "/creat";
      const messUrl = origin + "/mess";
      document.getElementById("creatUrlPreview").textContent = creatUrl;
      document.getElementById("messUrlPreview").textContent = messUrl;
      document.getElementById("copyCreatBtn").addEventListener("click", () => copyText(creatUrl, "Đã sao chép link /creat"));
      document.getElementById("copyMessBtn").addEventListener("click", () => copyText(messUrl, "Đã sao chép link /mess"));
    }

    function showSealed(theme, createdAt) {
      document.getElementById("creatFormWrap").classList.add("hidden");
      document.getElementById("sealedWrap").classList.remove("hidden");
      const parts = [];
      if (theme) parts.push(theme);
      if (createdAt) parts.push(formatTime(createdAt));
      document.getElementById("sealedMeta").textContent = parts.join(" · ") || "Đã lưu thành công";
    }

    async function initCreat() {
      document.getElementById("creatView").classList.remove("hidden");
      const wishInput = document.getElementById("wishInput");
      const charCount = document.getElementById("charCount");
      const errorBox = document.getElementById("creatError");
      const modal = document.getElementById("confirmModal");

      wishInput.addEventListener("input", () => {
        charCount.textContent = `${wishInput.value.length} / 1000`;
      });

      document.getElementById("themeGroup").addEventListener("click", (e) => {
        const btn = e.target.closest(".chip");
        if (!btn) return;
        document.querySelectorAll("#themeGroup .chip").forEach(c => c.classList.remove("active"));
        btn.classList.add("active");
        selectedTheme = btn.dataset.theme;
      });

      try {
        const res = await fetch("/api/status", { cache: "no-store" });
        if (res.ok) {
          const status = await res.json();
          if (status.sealed) {
            showSealed(status.theme, status.createdAt);
            return;
          }
        }
      } catch {
        errorBox.textContent = "Không kết nối được tới máy chủ. Vui lòng thử lại.";
        errorBox.classList.remove("hidden");
      }

      document.getElementById("openConfirmBtn").addEventListener("click", () => {
        errorBox.classList.add("hidden");
        const content = wishInput.value.trim();
        if (!content) {
          errorBox.textContent = "Em hãy viết điều ước trước khi gửi nhé.";
          errorBox.classList.remove("hidden");
          wishInput.focus();
          return;
        }
        modal.classList.remove("hidden");
      });

      document.getElementById("cancelConfirmBtn").addEventListener("click", () => modal.classList.add("hidden"));

      document.getElementById("confirmSendBtn").addEventListener("click", async () => {
        const sendBtn = document.getElementById("confirmSendBtn");
        sendBtn.disabled = true;
        try {
          const res = await fetch("/api/creat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              sender: document.getElementById("senderInput").value.trim() || "Vợ yêu",
              theme: selectedTheme,
              content: wishInput.value.trim()
            })
          });
          let data = {};
          try { data = await res.json(); } catch {}
          modal.classList.add("hidden");

          if (res.status === 201) {
            triggerGoldBurst();
            showSealed(data.theme, data.createdAt);
          } else if (res.status === 409) {
            showSealed(data.theme, data.createdAt);
            showToast("Điều ước đã được niêm phong trước đó.");
          } else {
            errorBox.textContent = data.error || "Có lỗi khi gửi điều ước.";
            errorBox.classList.remove("hidden");
          }
        } catch {
          modal.classList.add("hidden");
          errorBox.textContent = "Mất kết nối tới máy chủ. Vui lòng thử lại.";
          errorBox.classList.remove("hidden");
        } finally {
          sendBtn.disabled = false;
        }
      });
    }

    function renderMess(data) {
      document.getElementById("jsonPre").textContent = JSON.stringify(data, null, 2);
      const emptyEl = document.getElementById("messEmpty");
      const wrapEl = document.getElementById("messContentWrap");

      if (!data.sealed || !data.wish) {
        currentWish = null;
        lastWishId = null;
        emptyEl.classList.remove("hidden");
        wrapEl.classList.add("hidden");
        return;
      }

      const w = data.wish;
      if (lastWishId !== null && lastWishId !== w.id) {
        showToast("Có một điều ước mới vừa gửi tới!");
      }
      lastWishId = w.id;
      currentWish = w;

      emptyEl.classList.add("hidden");
      wrapEl.classList.remove("hidden");
      document.getElementById("messSender").textContent = w.sender || "Vợ yêu";
      document.getElementById("messTheme").textContent = w.theme || "";
      document.getElementById("messTime").textContent = "Gửi lúc: " + formatTime(w.createdAt);
      document.getElementById("messBody").textContent = w.content || "";

      const badge = document.getElementById("messStatusBadge");
      const markBtn = document.getElementById("markReadBtn");
      if (w.read) {
        badge.textContent = "Đã đọc";
        badge.className = "status-tag status-read";
        markBtn.disabled = true;
        markBtn.textContent = "Đã đánh dấu đọc";
      } else {
        badge.textContent = "Chưa đọc";
        badge.className = "status-tag status-unread";
        markBtn.disabled = false;
        markBtn.textContent = "Đánh dấu đã đọc";
      }
    }

    async function fetchMess() {
      try {
        const res = await fetch("/api/mess", { cache: "no-store" });
        if (!res.ok) return;
        const data = await res.json();
        renderMess(data);
        document.getElementById("liveText").textContent = "Đang đồng bộ " + (data.file || "wishes.json");
      } catch {
        document.getElementById("liveText").textContent = "Mất kết nối tạm thời";
      }
    }

    function initMess() {
      document.getElementById("messView").classList.remove("hidden");
      fetchMess();
      setInterval(fetchMess, 3000);

      document.getElementById("markReadBtn").addEventListener("click", async () => {
        const res = await fetch("/api/mess/read", { method: "POST" });
        if (res.ok) {
          const data = await res.json();
          renderMess(data);
          showToast("Đã cập nhật trạng thái đã đọc vào file.");
        }
      });

      document.getElementById("copyWishBtn").addEventListener("click", () => {
        if (!currentWish) return;
        copyText(currentWish.content || "", "Đã sao chép lời cầu nguyện");
      });

      document.getElementById("toggleJsonBtn").addEventListener("click", () => {
        document.getElementById("jsonBox").classList.toggle("hidden");
      });

      const resetBtn = document.getElementById("resetBtn");
      resetBtn.addEventListener("click", async () => {
        if (!resetArmed) {
          resetArmed = true;
          resetBtn.textContent = "Xác nhận xóa?";
          clearTimeout(resetArmTimer);
          resetArmTimer = setTimeout(() => {
            resetArmed = false;
            resetBtn.textContent = "Xóa để test lại";
          }, 4000);
          return;
        }
        clearTimeout(resetArmTimer);
        resetArmed = false;
        resetBtn.textContent = "Xóa để test lại";
        const res = await fetch("/api/mess", { method: "DELETE" });
        if (res.ok) {
          await fetchMess();
          showToast("Đã xóa file test và mở khóa lại /creat.");
        }
      });
    }

    startSnow();
    if (route === "/creat") initCreat();
    else if (route === "/mess") initMess();
    else initHub();
  </script>
</body>
</html>
"""


def render_page(title: str) -> bytes:
    html = (
        HTML_TEMPLATE
        .replace("__PAGE_TITLE__", title)
        .replace("__DATA_FILE_NAME__", DATA_FILE.name)
    )
    return html.encode("utf-8")


class WishHandler(BaseHTTPRequestHandler):
    def _send_bytes(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self._send_bytes(status, "application/json; charset=utf-8", body)

    def _read_json(self) -> dict:
        raw_len = self.headers.get("Content-Length", "0")
        try:
            length = int(raw_len)
        except ValueError as exc:
            raise ValueError("Content-Length không hợp lệ.") from exc
        if length < 0 or length > MAX_BODY_BYTES:
            raise ValueError("Dữ liệu gửi lên vượt giới hạn cho phép.")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("JSON không hợp lệ.") from exc
        if not isinstance(data, dict):
            raise ValueError("Dữ liệu phải là một JSON object.")
        return data

    def do_GET(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path == "/":
            self._send_bytes(200, "text/html; charset=utf-8", render_page("Cổng Điều Ước Đêm Giáng Sinh"))
        elif path == "/creat":
            self._send_bytes(200, "text/html; charset=utf-8", render_page("Điều Ước Đêm Giáng Sinh"))
        elif path == "/mess":
            self._send_bytes(200, "text/html; charset=utf-8", render_page("Hộp Thư Điều Ước"))
        elif path == "/api/status":
            with LOCK:
                store = load_store()
            wish = store.get("wish") or {}
            self._send_json(200, {
                "sealed": bool(store.get("sealed")),
                "theme": wish.get("theme"),
                "createdAt": wish.get("createdAt"),
            })
        elif path == "/api/mess":
            with LOCK:
                store = load_store()
            self._send_json(200, {
                "sealed": bool(store.get("sealed")),
                "wish": store.get("wish"),
                "file": DATA_FILE.name,
            })
        elif path == "/health":
            self._send_json(200, {"ok": True, "file": DATA_FILE.name})
        else:
            self._send_json(404, {"error": "Không tìm thấy đường dẫn."})

    def do_POST(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path == "/api/creat":
            try:
                payload = self._read_json()
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return

            content = str(payload.get("content") or "").strip()
            if not content:
                self._send_json(400, {"error": "Điều ước không được để trống."})
                return
            if len(content) > MAX_WISH_LEN:
                self._send_json(400, {"error": f"Điều ước tối đa {MAX_WISH_LEN} ký tự."})
                return

            theme = str(payload.get("theme") or "Hạnh phúc & Bình an").strip()[:80]
            sender = str(payload.get("sender") or "Vợ yêu").strip()[:60] or "Vợ yêu"

            with LOCK:
                store = load_store()
                if store.get("sealed") and store.get("wish"):
                    existing = store["wish"]
                    self._send_json(409, {
                        "error": "Điều ước đã được niêm phong rồi.",
                        "theme": existing.get("theme"),
                        "createdAt": existing.get("createdAt"),
                    })
                    return

                wish = {
                    "id": str(uuid.uuid4()),
                    "sender": sender,
                    "theme": theme,
                    "content": content,
                    "createdAt": now_iso(),
                    "read": False,
                    "readAt": None,
                }
                save_store({"sealed": True, "wish": wish})

            self._send_json(201, {
                "ok": True,
                "sealed": True,
                "id": wish["id"],
                "theme": wish["theme"],
                "createdAt": wish["createdAt"],
            })
        elif path == "/api/mess/read":
            with LOCK:
                store = load_store()
                if not store.get("sealed") or not store.get("wish"):
                    self._send_json(404, {"error": "Chưa có điều ước để đánh dấu."})
                    return
                store["wish"]["read"] = True
                store["wish"]["readAt"] = store["wish"].get("readAt") or now_iso()
                save_store(store)
            self._send_json(200, {**store, "file": DATA_FILE.name})
        elif path == "/api/mess/reset":
            with LOCK:
                save_store(dict(EMPTY_STORE))
            self._send_json(200, {"ok": True, **EMPTY_STORE, "file": DATA_FILE.name})
        else:
            self._send_json(404, {"error": "Không tìm thấy đường dẫn."})

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path == "/api/mess":
            with LOCK:
                save_store(dict(EMPTY_STORE))
            self._send_json(200, {"ok": True, **EMPTY_STORE, "file": DATA_FILE.name})
        else:
            self._send_json(404, {"error": "Không tìm thấy đường dẫn."})


if __name__ == "__main__":
    init_store()
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), WishHandler)
    print(f"Đang chạy tại http://localhost:{port} | Lưu dữ liệu tại: {DATA_FILE}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐã dừng server.")
    finally:
        server.server_close()
