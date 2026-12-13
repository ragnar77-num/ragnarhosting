import os, sys, json, time, subprocess, threading, urllib.request, urllib.parse, shutil, zipfile, io, re, html, sqlite3
from datetime import datetime
from flask import Flask

# ================= AYARLAR =================
BOT_TOKEN = "9008293798:AAG2gQIWWJCpxLQ6dtDRYJv1mt1kJ9noSY0"
ADMIN_ID = 8813958289
HEALTH_URL = "https://ragnarhosting.onrender.com/health"
API = f"https://api.telegram.org/bot{BOT_TOKEN}"
DB_FILE = "ragnarhostingdb.db"
JSON_FILE = "ragnarhostingjson.json"
BOTS_DIR = "bots"
os.makedirs(BOTS_DIR, mode=0o755, exist_ok=True)
try:
    os.chmod(BOTS_DIR, 0o755)
except Exception:
    pass

# ================= PREMIUM EMOJI =================
PREMIUM_EMOJI_TABLE = """
💬 5334998226636390258
🟢 4987757216040747796
📞 5193178118759660952
✈️ 5330237710655306682
🎵 5327982530702359565
📦 5323289282499064033
📸 5319160079465857105
💳 5364111181415996352
👑 5956130804936482991
🌍 5465166522030764559
✅ 5296767301100513078
📊 6012529369119987828
👇 5231102735817918643
🔙 5469755973759413789
❗️ 5953910366973992653
🔗 5954218633956694461
🔄 5346269127059196142
📢 5888899482828938465
🔒 5429405838345265327
🚫 5956373513538378786
❌ 5954107450138304985
📡 5388704211397522006
📨 5253742260054409879
🎉 5863985154933919695
🕐 5388875421678841932
👤 5902335789798265487
➕ 5039891861246838069
📁 5298853345241358103
🗑 5262728675962397918
🔨 5071505715353356159
🔓 5197288647275071607
⚙️ 5954230964807803246
👥 5265155023246992098
📣 5298609030321691620
⚠️ 5039665997506675838
➖ 5224549719530812564
🚀 5296738580654221916
🤖 5864127571754489150
☎️ 5226479577185949100
🛒 6275859676668106463
🏳️ 6057687978120055286
🗺 6323305098055255968
🔷 5458849015980374803
📱 5395804191769763641
📋 5197269100878907942
🔑 5330115548900501467
🔐 6334666897165911599
📧 5208950673189653934
📍 5199754177546306546
🎯 5262812560968655454
🏠 5390820105561059869
⛔ 5247149163132493357
🔸 5273791330600902648
🔹 5357080315657473665
🧮 5837157590907227857
❓ 5954121181148748667
🍎 5307884768111631358
🔎 5454370584861384827
📘 5280815637944344694
🐦 5357203031463050136
🎮 5325612636467903082
👻 5330248916224983855
🪟 5370857634440170316
🚗 5298715455316303708
⚡ 5343587658717219067
🎬 5296258364655805333
💼 5346024520081751155
🟣 5098429426517935029
💚 5267388960291694083
🪙 5359584650958226302
🕹 5373144051690258848
🔻 5310263926590545944
🛍 4965220586335765637
"""
EMOJI_MAP = {}
for line in PREMIUM_EMOJI_TABLE.strip().splitlines():
    parts = line.strip().split()
    if len(parts) == 2:
        EMOJI_MAP[parts[0]] = parts[1]

def e(emoji):
    if emoji in EMOJI_MAP:
        return f'<tg-emoji emoji-id="{EMOJI_MAP[emoji]}">{emoji}</tg-emoji>'
    return ""

# ================= DOSYA VE İZİN YARDIMCILARI =================
_DB_IO_LOCK = threading.RLock()

def preserve_perms(path, is_dir=False):
    try:
        os.chmod(path, 0o755 if is_dir else 0o644)
    except Exception:
        pass

def _copy_if_missing_or_sync(src, dst, force=False):
    if not os.path.exists(src):
        return
    os.makedirs(os.path.dirname(dst) or ".", mode=0o755, exist_ok=True)
    preserve_perms(os.path.dirname(dst) or ".", is_dir=True)
    if force or not os.path.exists(dst):
        tmp = dst + ".tmp"
        shutil.copy2(src, tmp)
        preserve_perms(tmp, is_dir=False)
        os.replace(tmp, dst)
        preserve_perms(dst, is_dir=False)

def _merge_sqlite_from_file(candidate_db_path):
    if not os.path.exists(candidate_db_path) or os.path.abspath(candidate_db_path) == os.path.abspath(DB_FILE):
        return
    if os.path.getsize(candidate_db_path) < 16:
        return
    try:
        src_conn = sqlite3.connect(candidate_db_path, timeout=15)
        src_conn.row_factory = sqlite3.Row
        dst_conn = sqlite3.connect(DB_FILE, timeout=30)
        for r in src_conn.execute("SELECT uid, username, first_name FROM users").fetchall():
            dst_conn.execute(
                """INSERT INTO users (uid, username, first_name) VALUES (?, ?, ?)
                   ON CONFLICT(uid) DO UPDATE SET
                   username=CASE WHEN excluded.username!='' THEN excluded.username ELSE users.username END,
                   first_name=CASE WHEN excluded.first_name!='' THEN excluded.first_name ELSE users.first_name END""",
                (r["uid"], r["username"] or "", r["first_name"] or ""),
            )
        for r in src_conn.execute(
            "SELECT bid, name, token, admin_id, bot_username, running, uploaded_by, created FROM bots"
        ).fetchall():
            dst_conn.execute(
                """INSERT OR IGNORE INTO bots
                   (bid, name, token, admin_id, bot_username, running, uploaded_by, created)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    r["bid"], r["name"], r["token"], r["admin_id"],
                    r["bot_username"], r["running"], r["uploaded_by"], r["created"],
                ),
            )
        for r in src_conn.execute("SELECT uid FROM allowed").fetchall():
            dst_conn.execute("INSERT OR IGNORE INTO allowed (uid) VALUES (?)", (r["uid"],))
        for r in src_conn.execute("SELECT uid FROM admins").fetchall():
            dst_conn.execute("INSERT OR IGNORE INTO admins (uid) VALUES (?)", (r["uid"],))
        for r in src_conn.execute("SELECT owner_uid, filename, data, size, created FROM files").fetchall():
            exists = dst_conn.execute(
                "SELECT 1 FROM files WHERE owner_uid=? AND filename=? AND size=? AND created=?",
                (r["owner_uid"], r["filename"], r["size"], r["created"]),
            ).fetchone()
            if not exists:
                dst_conn.execute(
                    "INSERT INTO files (owner_uid, filename, data, size, created) VALUES (?, ?, ?, ?, ?)",
                    (r["owner_uid"], r["filename"], r["data"], r["size"], r["created"]),
                )
        dst_conn.commit()
        src_conn.close()
        dst_conn.close()
    except Exception as ex:
        print(f"[DB MERGE WARN] {candidate_db_path}: {ex}")

def recover_local_db_and_json():
    with _DB_IO_LOCK:
        if not os.path.exists(DB_FILE) and os.path.isdir(BOTS_DIR):
            for entry in sorted(os.listdir(BOTS_DIR)):
                cand = os.path.join(BOTS_DIR, entry, DB_FILE)
                if os.path.exists(cand) and os.path.getsize(cand) > 0:
                    _copy_if_missing_or_sync(cand, DB_FILE, force=True)
                    break
        if os.path.isdir(BOTS_DIR):
            for entry in sorted(os.listdir(BOTS_DIR)):
                cand = os.path.join(BOTS_DIR, entry, DB_FILE)
                if os.path.exists(cand) and os.path.exists(DB_FILE):
                    _merge_sqlite_from_file(cand)

def embed_db_and_json_to_all_hosts(force=True):
    with _DB_IO_LOCK:
        if not os.path.exists(DB_FILE):
            return
        if not os.path.exists(JSON_FILE):
            export_json_snapshot()
        preserve_perms(DB_FILE, is_dir=False)
        preserve_perms(JSON_FILE, is_dir=False)
        if not os.path.isdir(BOTS_DIR):
            return
        preserve_perms(BOTS_DIR, is_dir=True)
        for entry in os.listdir(BOTS_DIR):
            target_dir = os.path.join(BOTS_DIR, entry)
            if os.path.isdir(target_dir):
                preserve_perms(target_dir, is_dir=True)
                _copy_if_missing_or_sync(DB_FILE, os.path.join(target_dir, DB_FILE), force=force)
                _copy_if_missing_or_sync(JSON_FILE, os.path.join(target_dir, JSON_FILE), force=force)

# ================= SQLITE DB & JSON =================
def db_connect():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
    except Exception:
        pass
    return conn

def db_init():
    with _DB_IO_LOCK:
        recover_local_db_and_json()
        conn = db_connect()
        c = conn.cursor()
        c.execute("""CREATE TABLE IF NOT EXISTS users (
            uid TEXT PRIMARY KEY,
            username TEXT,
            first_name TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS bots (
            bid TEXT PRIMARY KEY,
            name TEXT,
            token TEXT,
            admin_id INTEGER,
            bot_username TEXT,
            running INTEGER DEFAULT 0,
            uploaded_by INTEGER,
            created TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS allowed (
            uid TEXT PRIMARY KEY
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS admins (
            uid INTEGER PRIMARY KEY
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS files (
            fid INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_uid INTEGER,
            filename TEXT,
            data BLOB,
            size INTEGER,
            created TEXT
        )""")
        c.execute("INSERT OR IGNORE INTO admins (uid) VALUES (?)", (ADMIN_ID,))
        conn.commit()
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        except Exception:
            pass
        conn.close()
        preserve_perms(DB_FILE, is_dir=False)
        if not os.path.exists(JSON_FILE):
            export_json_snapshot()
        embed_db_and_json_to_all_hosts(force=False)

def export_json_snapshot():
    with _DB_IO_LOCK:
        if not os.path.exists(DB_FILE):
            return
        conn = db_connect()
        users = [dict(r) for r in conn.execute("SELECT * FROM users").fetchall()]
        bots = [dict(r) for r in conn.execute("SELECT * FROM bots ORDER BY created ASC").fetchall()]
        allowed = [r["uid"] for r in conn.execute("SELECT uid FROM allowed").fetchall()]
        admins = [r["uid"] for r in conn.execute("SELECT uid FROM admins").fetchall()]
        files = [
            dict(r) for r in conn.execute(
                "SELECT fid, owner_uid, filename, size, created FROM files ORDER BY fid DESC"
            ).fetchall()
        ]
        conn.close()

        payload = {
            "updated_at": datetime.now().isoformat(),
            "db_file": DB_FILE,
            "json_file": JSON_FILE,
            "users": users,
            "bots": bots,
            "allowed": allowed,
            "admins": admins,
            "files": files,
        }
        tmp_json = JSON_FILE + ".tmp"
        with open(tmp_json, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        preserve_perms(tmp_json, is_dir=False)
        os.replace(tmp_json, JSON_FILE)
        preserve_perms(JSON_FILE, is_dir=False)

def sync_db_to_hosting():
    with _DB_IO_LOCK:
        if not os.path.exists(DB_FILE):
            db_init()
            return
        conn = db_connect()
        try:
            conn.commit()
            conn.execute("PRAGMA wal_checkpoint(FULL);")
        except Exception:
            pass
        finally:
            conn.close()
        preserve_perms(DB_FILE, is_dir=False)
        export_json_snapshot()
        embed_db_and_json_to_all_hosts(force=True)

def db_upsert_user(uid, username, first_name):
    conn = db_connect()
    conn.execute("""INSERT INTO users (uid, username, first_name) VALUES (?, ?, ?)
        ON CONFLICT(uid) DO UPDATE SET username=excluded.username, first_name=excluded.first_name""",
        (str(uid), username or "", first_name or ""))
    conn.commit(); conn.close()

def db_get_user(uid):
    conn = db_connect()
    r = conn.execute("SELECT * FROM users WHERE uid=?", (str(uid),)).fetchone()
    conn.close()
    return dict(r) if r else {}

def db_all_user_ids():
    conn = db_connect()
    rows = conn.execute("SELECT uid FROM users").fetchall()
    conn.close()
    return [int(r["uid"]) for r in rows]

def db_find_user(target):
    target = str(target).strip().lstrip("@")
    if not target: return None
    if target.isdigit(): return int(target)
    conn = db_connect()
    r = conn.execute("SELECT uid FROM users WHERE LOWER(username)=LOWER(?)", (target,)).fetchone()
    conn.close()
    return int(r["uid"]) if r else None

def db_allow(uid):
    conn = db_connect()
    conn.execute("INSERT OR IGNORE INTO allowed (uid) VALUES (?)", (str(uid),))
    conn.commit(); conn.close()

def db_revoke(uid):
    conn = db_connect()
    conn.execute("DELETE FROM allowed WHERE uid=?", (str(uid),))
    conn.commit(); conn.close()

def db_is_allowed(uid):
    conn = db_connect()
    r = conn.execute("SELECT 1 FROM allowed WHERE uid=?", (str(uid),)).fetchone()
    conn.close()
    return r is not None

def db_allow_all():
    conn = db_connect()
    conn.execute("INSERT OR IGNORE INTO allowed (uid) SELECT uid FROM users")
    conn.commit(); conn.close()

def db_revoke_all():
    conn = db_connect()
    conn.execute("DELETE FROM allowed")
    conn.commit(); conn.close()

def db_add_admin(uid):
    conn = db_connect()
    conn.execute("INSERT OR IGNORE INTO admins (uid) VALUES (?)", (int(uid),))
    conn.commit(); conn.close()

def db_remove_admin(uid):
    if int(uid) == ADMIN_ID: return
    conn = db_connect()
    conn.execute("DELETE FROM admins WHERE uid=?", (int(uid),))
    conn.commit(); conn.close()

def db_is_admin(uid):
    if int(uid) == ADMIN_ID: return True
    conn = db_connect()
    r = conn.execute("SELECT 1 FROM admins WHERE uid=?", (int(uid),)).fetchone()
    conn.close()
    return r is not None

def db_is_allowed_or_admin(uid):
    return db_is_admin(uid) or db_is_allowed(uid)

def db_add_bot(bid, name, token, admin_id, bot_username, uploaded_by):
    conn = db_connect()
    conn.execute("""INSERT OR REPLACE INTO bots
        (bid, name, token, admin_id, bot_username, running, uploaded_by, created)
        VALUES (?, ?, ?, ?, ?, 0, ?, ?)""",
        (str(bid), name, token or "", admin_id or 0, bot_username or "", uploaded_by, datetime.now().isoformat()))
    conn.commit(); conn.close()
    sync_db_to_hosting()

def db_get_bot(bid):
    conn = db_connect()
    r = conn.execute("SELECT * FROM bots WHERE bid=?", (str(bid),)).fetchone()
    conn.close()
    return dict(r) if r else None

def db_all_bots():
    conn = db_connect()
    rows = conn.execute("SELECT * FROM bots ORDER BY created ASC").fetchall()
    conn.close()
    return [dict(r) for r in rows]

def db_user_bots(uid):
    conn = db_connect()
    rows = conn.execute("SELECT * FROM bots WHERE uploaded_by=? ORDER BY created ASC", (int(uid),)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def db_set_bot_running(bid, running):
    conn = db_connect()
    conn.execute("UPDATE bots SET running=? WHERE bid=?", (1 if running else 0, str(bid)))
    conn.commit(); conn.close()

def db_update_bot_token(bid, token, name):
    conn = db_connect()
    conn.execute("UPDATE bots SET token=?, name=? WHERE bid=?", (token, name, str(bid)))
    conn.commit(); conn.close()
    sync_db_to_hosting()

def db_delete_bot(bid):
    conn = db_connect()
    conn.execute("DELETE FROM bots WHERE bid=?", (str(bid),))
    conn.commit(); conn.close()
    sync_db_to_hosting()

def db_bot_owner(bid):
    conn = db_connect()
    r = conn.execute("SELECT uploaded_by FROM bots WHERE bid=?", (str(bid),)).fetchone()
    conn.close()
    return int(r["uploaded_by"]) if r else None

def db_add_file(owner_uid, filename, data):
    conn = db_connect()
    c = conn.cursor()
    c.execute("""INSERT INTO files (owner_uid, filename, data, size, created)
        VALUES (?, ?, ?, ?, ?)""",
        (int(owner_uid), filename, data, len(data), datetime.now().isoformat()))
    fid = c.lastrowid
    conn.commit(); conn.close()
    sync_db_to_hosting()
    return fid

def db_user_files(uid):
    conn = db_connect()
    rows = conn.execute("SELECT fid, filename, size, created FROM files WHERE owner_uid=? ORDER BY fid DESC",
                        (int(uid),)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def db_get_file(fid):
    conn = db_connect()
    r = conn.execute("SELECT * FROM files WHERE fid=?", (int(fid),)).fetchone()
    conn.close()
    return dict(r) if r else None

def db_delete_file(fid, owner_uid=None):
    conn = db_connect()
    if owner_uid:
        conn.execute("DELETE FROM files WHERE fid=? AND owner_uid=?", (int(fid), int(owner_uid)))
    else:
        conn.execute("DELETE FROM files WHERE fid=?", (int(fid),))
    conn.commit(); conn.close()
    sync_db_to_hosting()

db_init()

# ================= TELEGRAM API =================
def tg(method, **params):
    try:
        data = urllib.parse.urlencode(params).encode()
        req = urllib.request.Request(f"{API}/{method}", data=data, method="POST")
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as he:
        try:
            body = he.read().decode()
            if '"error_code":409' not in body:
                print(f"[TG ERROR] {method}: {body}")
            try:
                return json.loads(body)
            except Exception:
                return {"ok": False, "error_code": he.code, "description": body}
        except Exception:
            return {"ok": False}
    except Exception as ex:
        print(f"[TG ERROR] {method}: {ex}")
        return {"ok": False}

def send_document(chat_id, filename, data, caption=None):
    boundary = "----WxBotBoundary" + str(int(time.time() * 1000))
    body = io.BytesIO()
    def part(name, value):
        body.write(f"--{boundary}\r\n".encode())
        body.write(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        body.write(str(value).encode())
        body.write(b"\r\n")
    part("chat_id", chat_id)
    if caption: part("caption", caption)
    body.write(f"--{boundary}\r\n".encode())
    body.write(f'Content-Disposition: form-data; name="document"; filename="{filename}"\r\n'.encode())
    body.write(b"Content-Type: application/octet-stream\r\n\r\n")
    body.write(data)
    body.write(b"\r\n")
    body.write(f"--{boundary}--\r\n".encode())
    payload = body.getvalue()
    try:
        req = urllib.request.Request(f"{API}/sendDocument", data=payload, method="POST")
        req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode())
    except Exception as ex:
        print(f"[SEND DOC ERROR] {ex}")
        return {"ok": False}

def _strip_icons(markup):
    try:
        m = json.loads(json.dumps(markup))
        for row in m.get("inline_keyboard", []):
            for b in row:
                b.pop("icon_custom_emoji_id", None)
        return m
    except Exception:
        return markup

def send(chat_id, text, kb=None, reply_markup=None, reply_to=None, _retry=True):
    params = {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    m = reply_markup or kb
    if m:
        params["reply_markup"] = json.dumps(m, ensure_ascii=False)
    if reply_to:
        params["reply_to_message_id"] = reply_to
    r = tg("sendMessage", **params)
    if not r.get("ok") and m and _retry:
        params["reply_markup"] = json.dumps(_strip_icons(m), ensure_ascii=False)
        r = tg("sendMessage", **params)
    return r

def edit(chat_id, msg_id, text, reply_markup=None, _retry=True):
    params = {"chat_id": chat_id, "message_id": msg_id, "text": text, "parse_mode": "HTML"}
    if reply_markup:
        params["reply_markup"] = json.dumps(reply_markup, ensure_ascii=False)
    r = tg("editMessageText", **params)
    if not r.get("ok") and reply_markup and _retry:
        params["reply_markup"] = json.dumps(_strip_icons(reply_markup), ensure_ascii=False)
        r = tg("editMessageText", **params)
    return r

def answer_cb(cb_id, text="", alert=False):
    tg("answerCallbackQuery", callback_query_id=cb_id, text=text, show_alert=alert)

def get_file(file_id):
    r = tg("getFile", file_id=file_id)
    if not r.get("ok"):
        return None
    path = r["result"]["file_path"]
    url = f"https://api.telegram.org/file/bot{BOT_TOKEN}/{path}"
    try:
        with urllib.request.urlopen(url, timeout=60) as resp:
            return resp.read()
    except Exception as ex:
        print(f"[FILE ERROR] {ex}")
        return None

# ================= BUTON HELPERS =================
def btn(text, data=None, url=None, style="primary", icon=None):
    b = {"text": text, "style": style}
    if icon:
        eid = EMOJI_MAP.get(icon)
        if eid:
            b["icon_custom_emoji_id"] = eid
    if data: b["callback_data"] = data
    if url: b["url"] = url
    return b

def inline(rows):
    return {"inline_keyboard": rows}

# ================= BOT YÖNETİMİ =================
PROCS = {}
LOGS = {}
MANUAL_STOP = set()

def bot_dir(bot_id):
    d = os.path.join(BOTS_DIR, str(bot_id))
    os.makedirs(d, mode=0o755, exist_ok=True)
    preserve_perms(d, is_dir=True)
    _copy_if_missing_or_sync(DB_FILE, os.path.join(d, DB_FILE), force=False)
    _copy_if_missing_or_sync(JSON_FILE, os.path.join(d, JSON_FILE), force=False)
    return d

def log_append(bot_id, line):
    LOGS.setdefault(bot_id, []).append(f"[{datetime.now().strftime('%H:%M:%S')}] {line}")
    if len(LOGS[bot_id]) > 300:
        LOGS[bot_id] = LOGS[bot_id][-300:]

def find_entry(folder):
    for name in ["main.py", "bot.py", "app.py", "run.py", "start.py"]:
        p = os.path.join(folder, name)
        if os.path.exists(p):
            return p
    for root, _, files in os.walk(folder):
        for f in files:
            if f.endswith(".py"):
                return os.path.join(root, f)
    return None

def parse_bot_meta(folder):
    token, admin_id, name = None, None, None
    entry = find_entry(folder)
    if not entry:
        return token, admin_id, name
    try:
        with open(entry, "r", encoding="utf-8", errors="ignore") as f:
            src = f.read()
        m = re.search(r'\bBOT_TOKEN\b\s*=\s*[\'"]([0-9]+:[A-Za-z0-9_\-]+)[\'"]', src)
        if m: token = m.group(1)
        m = re.search(r'\bADMIN_ID\b\s*=\s*(\d+)', src)
        if m: admin_id = int(m.group(1))
        m = re.search(r'\bBOT_NAME\b\s*=\s*[\'"]([^\'"]+)[\'"]', src)
        if m: name = m.group(1)
    except Exception:
        pass
    return token, admin_id, name

def get_me_from_token(token):
    if not token: return None
    try:
        url = f"https://api.telegram.org/bot{token}/getMe"
        with urllib.request.urlopen(url, timeout=15) as r:
            d = json.loads(r.read().decode())
            if d.get("ok"): return d["result"]
    except Exception as ex:
        print(f"[getMe ERROR] {ex}")
    return None

def get_bot_display_name(token, fallback):
    if token:
        me = get_me_from_token(token)
        if me:
            return me.get("first_name") or me.get("username") or fallback
    return fallback

def start_bot(bot_id):
    info = db_get_bot(bot_id)
    if not info:
        return False, "Bot bulunamadı"
    if bot_id in PROCS and PROCS[bot_id].poll() is None:
        return False, "Zaten çalışıyor"
    folder = bot_dir(bot_id)
    entry = find_entry(folder)
    if not entry:
        return False, "Çalıştırılacak .py dosyası yok"
    preserve_perms(entry, is_dir=False)
    embed_db_and_json_to_all_hosts(force=False)
    MANUAL_STOP.discard(bot_id)
    try:
        log_append(bot_id, "Başlatılıyor: " + os.path.basename(entry))
        proc = subprocess.Popen(
            [sys.executable, "-u", os.path.basename(entry)],
            cwd=os.path.dirname(entry) or folder,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1
        )
        PROCS[bot_id] = proc
        owner = info.get("uploaded_by")
        bot_name = info.get("name") or f"Bot-{bot_id}"

        def reader():
            last_lines = []
            try:
                for line in proc.stdout:
                    ln = line.rstrip()
                    log_append(bot_id, ln)
                    last_lines.append(ln)
                    if len(last_lines) > 30:
                        last_lines = last_lines[-30:]
            except Exception:
                pass
            rc = proc.poll()
            log_append(bot_id, f"Süreç sonlandı (kod: {rc})")
            db_set_bot_running(bot_id, False)
            if bot_id in MANUAL_STOP:
                MANUAL_STOP.discard(bot_id)
                return
            try:
                send_crash_report(bot_id, bot_name, owner, last_lines, rc)
            except Exception as ex:
                print("crash notify err", ex)

        threading.Thread(target=reader, daemon=True).start()
        db_set_bot_running(bot_id, True)
        return True, "Başlatıldı"
    except Exception as ex:
        log_append(bot_id, f"Hata: {ex}")
        return False, str(ex)

def send_crash_report(bot_id, bot_name, owner, last_lines, rc):
    if not owner: return
    tail = "\n".join(last_lines[-20:]) if last_lines else "(log yok)"
    safe = html.escape(tail)
    if len(safe) > 3000: safe = safe[-3000:]
    txt = (
        f"{e('⚠️')} <b>BOT ÇÖKTÜ!</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{e('🤖')} Bot: <b>{html.escape(bot_name)}</b>\n"
        f"{e('📁')} Klasör: <code>bots/{bot_id}</code>\n"
        f"{e('⛔')} Çıkış kodu: <code>{rc}</code>\n\n"
        f"{e('📊')} <b>Son loglar:</b>\n"
        f"<pre>{safe}</pre>"
    )
    kb = inline([
        [btn("Logları Gör", f"logs:{bot_id}", icon="📊")],
        [btn("Yeniden Başlat", f"restart:{bot_id}", style="success", icon="🔄")],
        [btn("Botlarım", "mybots", icon="📦")],
    ])
    send(owner, txt, reply_markup=kb)

def stop_bot(bot_id, manual=True):
    proc = PROCS.get(bot_id)
    if not proc or proc.poll() is None:
        db_set_bot_running(bot_id, False)
        return False, "Çalışmıyor"
    try:
        if manual:
            MANUAL_STOP.add(bot_id)
        proc.terminate()
        try: proc.wait(timeout=8)
        except: proc.kill()
        log_append(bot_id, "Durduruldu")
        db_set_bot_running(bot_id, False)
        return True, "Durduruldu"
    except Exception as ex:
        return False, str(ex)

def is_running(bot_id):
    p = PROCS.get(bot_id)
    return p is not None and p.poll() is None

# ================= YEDEKLEME (10 SAAT) & KAYIT (30 SN) =================
def _backup_loop():
    while True:
        time.sleep(10 * 60 * 60)
        try:
            sync_db_to_hosting()
            with open(DB_FILE, "rb") as f:
                data = f.read()
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            fname = f"ragnarhosting_backup_{ts}.db"
            send_document(
                ADMIN_ID, fname, data,
                caption=f"{e('📦')} Otomatik yedek (10s) - {datetime.now().strftime('%d.%m.%Y %H:%M')}"
            )
            print("[BACKUP] admin'e 10 saatlik yedek gönderildi")
        except Exception as ex:
            print(f"[BACKUP ERROR] {ex}")

def _hosting_sync_loop():
    while True:
        time.sleep(30)
        try:
            sync_db_to_hosting()
        except Exception as ex:
            print(f"[DB SYNC 30S ERROR] {ex}")

def start_backup_loop():
    threading.Thread(target=_backup_loop, daemon=True).start()
    threading.Thread(target=_hosting_sync_loop, daemon=True).start()

def send_backup_now():
    try:
        sync_db_to_hosting()
        with open(DB_FILE, "rb") as f:
            data = f.read()
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        fname = f"ragnarhosting_backup_{ts}.db"
        send_document(
            ADMIN_ID, fname, data,
            caption=f"{e('📦')} Manuel yedek - {datetime.now().strftime('%d.%m.%Y %H:%M')}"
        )
    except Exception as ex:
        print(f"[BACKUP NOW ERROR] {ex}")

# ================= MENÜLER =================
def main_menu_kb(uid):
    rows = [
        [btn("Bot Yükle", "upload", style="success", icon="➕")],
        [btn("Botlarım", "mybots", icon="📦"), btn("Profilim", "profile", icon="👤")],
        [btn("Pip Yükle", "pip", icon="📥"), btn("Dosyalarım", "files", icon="📁")],
    ]
    if db_is_admin(uid):
        rows.append([btn("Tüm Botlar (Admin)", "allbots", style="primary", icon="👥")])
        rows.append([btn("Admin Panel", "adminpanel", style="danger", icon="👑")])
    return inline(rows)

def main_menu_text(uid):
    u = db_get_user(uid)
    uname = u.get("username") or "kullanici"
    return (
        f"{e('🤖')} <b>HOSTING BOT</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{e('👤')} Hoş geldin, @{uname}\n\n"
        f"{e('📦')} Botlarını yönet, yeni bot yükle.\n"
        f"{e('⚡')} Alttaki menüden seçim yap."
    )

def admin_panel_text():
    return (
        f"{e('👑')} <b>ADMIN PANEL</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{e('⚙️')} Kullanıcı ve izin yönetimi\n"
        f"Tüm işlemler için kullanıcı ID veya @kullanıcıadı girebilirsin."
    )

def admin_panel_kb():
    return inline([
        [btn("Kullanıcıya giriş izni ver", "allow", style="success", icon="✅")],
        [btn("Kullanıcıdan giriş izni al", "revoke", style="danger", icon="🚫")],
        [btn("Herkese giriş izni ver", "allow_all", style="success", icon="👥")],
        [btn("Herkesten giriş izni al", "revoke_all", style="danger", icon="⛔")],
        [btn("Admin yap", "mkadmin", style="success", icon="👑"), btn("Admin çıkar", "rmadmin", style="danger", icon="➖")],
        [btn("Duyuru yap", "duyuru", style="📢")],
        [btn("Yedek Al (manuel)", "backup_now", icon="📦")],
        [btn("Geri", "main", style="danger", icon="🔙")],
    ])

# ================= FLASK + 5 DK /health HTTP İSTEĞİ =================
flask_app = Flask(__name__)
_health_stats = {"last_time": time.time(), "count": 0}

@flask_app.route("/")
def home():
    return {"status": "ok", "bot": "hosting", "url": HEALTH_URL, "time": datetime.now().isoformat()}

@flask_app.route("/health")
def health():
    _health_stats["last_time"] = time.time()
    _health_stats["count"] += 1
    bots = db_all_bots()
    running = sum(1 for b in bots if is_running(int(b["bid"])))
    return {
        "status": "ok",
        "health_pings": _health_stats["count"],
        "total_bots": len(bots),
        "running_bots": running,
        "time": datetime.now().isoformat()
    }

def _send_health_request():
    req = urllib.request.Request(
        HEALTH_URL,
        headers={"User-Agent": "RagnarHosting-HealthPing/1.0"},
        method="GET"
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        code = resp.getcode()
        body = resp.read().decode("utf-8", errors="ignore")
        print(f"[5M HEALTH GET] {HEALTH_URL} -> HTTP {code} | {body[:160]}")

def _health_ping_loop():
    time.sleep(5)
    while True:
        try:
            _send_health_request()
        except Exception as ex:
            print(f"[5M HEALTH GET ERR] {HEALTH_URL} -> {ex}")
        time.sleep(5 * 60)

def start_flask_and_health_loop():
    def run_server():
        port = int(os.environ.get("PORT", 8080))
        try:
            flask_app.run(
                host="0.0.0.0",
                port=port,
                threaded=True,
                use_reloader=False,
            )
        except OSError as ex:
            print(f"[FLASK WARN] port {port} kullanımda: {ex}")
    threading.Thread(target=run_server, daemon=True).start()
    threading.Thread(target=_health_ping_loop, daemon=True).start()

# ================= STATE =================
STATE = {}

# ================= HANDLERS =================
def handle_update(u):
    if "message" in u:
        msg = u["message"]
        uid = msg["from"]["id"]
        chat_id = msg["chat"]["id"]
        text = msg.get("text", "")
        db_upsert_user(uid, msg["from"].get("username", ""), msg["from"].get("first_name", ""))

        if not db_is_allowed_or_admin(uid):
            send(chat_id,
                f"{e('🚫')} <b>Erişim Reddedildi</b>\n\n"
                f"Siktir git orospu cocugu ben sadece adminime cevap veririm izin almak için @RagnarOwner Yaz Hade Uza",
                reply_to=msg["message_id"])
            return

        if text == "/start":
            STATE.pop(uid, None)
            send(chat_id, main_menu_text(uid), kb=main_menu_kb(uid))
            return
        if text == "/admin" and db_is_admin(uid):
            send(chat_id, admin_panel_text(), kb=admin_panel_kb())
            return

        state = STATE.get(uid)
        if state:
            handle_state(uid, chat_id, text, msg, state)
            return

    elif "callback_query" in u:
        cb = u["callback_query"]
        uid = cb["from"]["id"]
        chat_id = cb["message"]["chat"]["id"]
        msg_id = cb["message"]["message_id"]
        data = cb["data"]

        if not db_is_allowed_or_admin(uid):
            answer_cb(cb["id"], "Erişim yok", True)
            return

        route_callback(uid, chat_id, msg_id, data, cb["id"])

def route_callback(uid, chat_id, msg_id, data, cb_id):
    answer_cb(cb_id)

    if data == "upload":
        STATE[uid] = {"action": "upload"}
        edit(chat_id, msg_id,
            f"{e('📤')} <b>Bot Yükle</b>\n\n"
            f"{e('📁')} Bana <b>.py</b>, <b>.zip</b> dosyası veya <b>GitHub URL</b> gönder.\n"
            f"{e('🔙')} İptal için /start",
            inline([[btn("Geri", "main", style="danger", icon="🔙")]]))
        return

    if data == "mybots":
        bots = db_user_bots(uid)
        if not bots:
            edit(chat_id, msg_id, f"{e('📦')} Henüz bot yok.",
                 inline([[btn("Geri", "main", style="danger", icon="🔙")]]))
            return
        rows = []
        for info in bots:
            bid = info["bid"]
            name = info.get("name", f"Bot-{bid}")
            if is_running(int(bid)):
                rows.append([btn(f"{name} - Çalışıyor", f"bot:{bid}", style="success", icon="🟢")])
            else:
                rows.append([btn(f"{name} - Duruyor", f"bot:{bid}", style="danger", icon="🔻")])
        rows.append([btn("Geri", "main", style="danger", icon="🔙")])
        edit(chat_id, msg_id, f"{e('📦')} <b>Botlarım</b>\n\nBir bot seç:", inline(rows))
        return

    if data == "allbots":
        if not db_is_admin(uid): return
        bots = db_all_bots()
        if not bots:
            edit(chat_id, msg_id, f"{e('👥')} Sistemde bot yok.",
                 inline([[btn("Geri", "main", style="danger", icon="🔙")]]))
            return
        rows = []
        for info in bots:
            bid = info["bid"]
            name = info.get("name", f"Bot-{bid}")
            owner_id = info.get("uploaded_by", 0)
            if is_running(int(bid)):
                rows.append([btn(f"{name} [{owner_id}] - Çalışıyor", f"bot:{bid}", style="success", icon="🟢")])
            else:
                rows.append([btn(f"{name} [{owner_id}] - Duruyor", f"bot:{bid}", style="danger", icon="🔻")])
        rows.append([btn("Geri", "main", style="danger", icon="🔙")])
        edit(chat_id, msg_id,
             f"{e('👥')} <b>Tüm Botlar (Admin)</b>\n\nToplam: <b>{len(bots)}</b>\nBir bot seç:",
             inline(rows))
        return

    if data == "files":
        files = db_user_files(uid)
        rows = []
        if files:
            for f in files:
                sz = f["size"]
                sz_str = f"{sz/1024:.1f} KB" if sz < 1024*1024 else f"{sz/1024/1024:.2f} MB"
                rows.append([btn(f"{f['filename']} ({sz_str})", f"file:{f['fid']}", icon="📄")])
        rows.append([btn("Dosya Ekle", "file_add", style="success", icon="➕")])
        rows.append([btn("Geri", "main", style="danger", icon="🔙")])
        txt = (
            f"{e('📁')} <b>Dosyalarım</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"Yüklenen dosya sayısı: <b>{len(files)}</b>\n"
            f"Sadece sana ait dosyalar görünür."
        )
        edit(chat_id, msg_id, txt, inline(rows))
        return

    if data == "file_add":
        STATE[uid] = {"action": "file_add"}
        edit(chat_id, msg_id,
            f"{e('📁')} <b>Dosya Ekle</b>\n\n"
            f"Bana bir dosya gönder (<b>.db</b>, <b>.json</b>, <b>.txt</b>, <b>.py</b> vs.)\n"
            f"Dosya veritabanına kaydedilir.",
            inline([[btn("Geri", "files", style="danger", icon="🔙")]]))
        return

    if data.startswith("file:"):
        fid = data.split(":", 1)[1]
        f = db_get_file(fid)
        if not f or int(f["owner_uid"]) != int(uid):
            answer_cb(cb_id, "Dosya bulunamadı", True)
            return
        rows = [
            [btn("İndir", f"file_dl:{fid}", style="success", icon="📥")],
            [btn("Sil", f"file_del:{fid}", style="danger", icon="🗑")],
            [btn("Geri", "files", style="danger", icon="🔙")],
        ]
        sz = f["size"]
        sz_str = f"{sz/1024:.1f} KB" if sz < 1024*1024 else f"{sz/1024/1024:.2f} MB"
        edit(chat_id, msg_id,
            f"{e('📄')} <b>{html.escape(f['filename'])}</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"Boyut: {sz_str}\n"
            f"Yüklenme: {f['created'][:16]}",
            inline(rows))
        return

    if data.startswith("file_dl:"):
        fid = data.split(":", 1)[1]
        f = db_get_file(fid)
        if not f or int(f["owner_uid"]) != int(uid):
            answer_cb(cb_id, "Dosya bulunamadı", True)
            return
        send_document(chat_id, f["filename"], f["data"])
        return

    if data.startswith("file_del:"):
        fid = data.split(":", 1)[1]
        db_delete_file(fid, uid)
        edit(chat_id, msg_id, f"{e('🗑')} Dosya silindi.",
             inline([[btn("Geri", "files", style="danger", icon="🔙")]]))
        return

    if data == "profile":
        u = db_get_user(uid)
        bots = db_user_bots(uid)
        txt = (
            f"{e('👤')} <b>Profilim</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"{e('👤')} Ad: <b>{u.get('first_name','-')}</b>\n"
            f"{e('🔗')} Kullanıcı: @{u.get('username','-')}\n"
            f"{e('🪙')} ID: <code>{uid}</code>\n"
            f"{e('👑')} Admin: {'Evet' if db_is_admin(uid) else 'Hayır'}\n"
            f"{e('📦')} Bot sayısı: <b>{len(bots)}</b>"
        )
        edit(chat_id, msg_id, txt, inline([[btn("Geri", "main", style="danger", icon="🔙")]]))
        return

    if data == "pip":
        STATE[uid] = {"action": "pip"}
        edit(chat_id, msg_id,
            f"{e('📥')} <b>Pip Yükle</b>\n\nPaket adını yaz (örn: requests)\n"
            f"{e('🔙')} İptal için /start",
            inline([[btn("Geri", "main", style="danger", icon="🔙")]]))
        return

    if data == "main":
        STATE.pop(uid, None)
        edit(chat_id, msg_id, main_menu_text(uid), main_menu_kb(uid))
        return

    if data == "adminpanel":
        if not db_is_admin(uid): return
        STATE.pop(uid, None)
        edit(chat_id, msg_id, admin_panel_text(), admin_panel_kb())
        return

    if data.startswith("bot:"):
        bid = data.split(":", 1)[1]
        owner = db_bot_owner(bid)
        if not db_is_admin(uid) and owner != int(uid):
            answer_cb(cb_id, "Bu bot sana ait değil", True)
            return
        show_bot(uid, chat_id, msg_id, bid)
        return

    if data.startswith("start:"):
        bid = int(data.split(":", 1)[1])
        owner = db_bot_owner(str(bid))
        if not db_is_admin(uid) and owner != int(uid):
            answer_cb(cb_id, "Bu bot sana ait değil", True)
            return
        ok, msg = start_bot(bid)
        show_bot(uid, chat_id, msg_id, bid, extra=msg)
        return

    if data.startswith("stop:"):
        bid = int(data.split(":", 1)[1])
        owner = db_bot_owner(str(bid))
        if not db_is_admin(uid) and owner != int(uid):
            answer_cb(cb_id, "Bu bot sana ait değil", True)
            return
        ok, msg = stop_bot(bid, manual=True)
        show_bot(uid, chat_id, msg_id, bid, extra=msg)
        return

    if data.startswith("restart:"):
        bid = int(data.split(":", 1)[1])
        owner = db_bot_owner(str(bid))
        if not db_is_admin(uid) and owner != int(uid):
            answer_cb(cb_id, "Bu bot sana ait değil", True)
            return
        stop_bot(bid, manual=True)
        time.sleep(1)
        start_bot(bid)
        show_bot(uid, chat_id, msg_id, bid, extra="Yeniden başlatıldı")
        return

    if data.startswith("logs:"):
        bid = data.split(":", 1)[1]
        owner = db_bot_owner(bid)
        if not db_is_admin(uid) and owner != int(uid):
            answer_cb(cb_id, "Bu bot sana ait değil", True)
            return
        logs = LOGS.get(int(bid), [])
        raw = "\n".join(logs[-50:]) if logs else "(log yok)"
        if len(raw) > 3500: raw = raw[-3500:]
        safe = html.escape(raw)
        edit(chat_id, msg_id, f"{e('📊')} <b>Loglar</b>\n<pre>{safe}</pre>",
             inline([[btn("Geri", f"bot:{bid}", style="danger", icon="🔙")]]))
        return

    if data.startswith("pipbot:"):
        bid = data.split(":", 1)[1]
        owner = db_bot_owner(bid)
        if not db_is_admin(uid) and owner != int(uid):
            answer_cb(cb_id, "Bu bot sana ait değil", True)
            return
        STATE[uid] = {"action": "pipbot", "bid": bid}
        edit(chat_id, msg_id, f"{e('📥')} Bu bot için paket adı yaz:",
             inline([[btn("Geri", f"bot:{bid}", style="danger", icon="🔙")]]))
        return

    if data.startswith("chg_token:"):
        bid = data.split(":", 1)[1]
        owner = db_bot_owner(bid)
        if not db_is_admin(uid) and owner != int(uid):
            answer_cb(cb_id, "Bu bot sana ait değil", True)
            return
        STATE[uid] = {"action": "chg_token", "bid": bid}
        edit(chat_id, msg_id, f"{e('🔑')} Yeni token gir (örn: 123:ABC):",
             inline([[btn("Geri", f"bot:{bid}", style="danger", icon="🔙")]]))
        return

    if data.startswith("chg_file:"):
        bid = data.split(":", 1)[1]
        owner = db_bot_owner(bid)
        if not db_is_admin(uid) and owner != int(uid):
            answer_cb(cb_id, "Bu bot sana ait değil", True)
            return
        STATE[uid] = {"action": "chg_file", "bid": bid}
        edit(chat_id, msg_id, f"{e('📁')} Yeni .py dosyası gönder (bu botun klasörüne yazılacak):",
             inline([[btn("Geri", f"bot:{bid}", style="danger", icon="🔙")]]))
        return

    if data.startswith("del:"):
        bid = data.split(":", 1)[1]
        owner = db_bot_owner(bid)
        if not db_is_admin(uid) and owner != int(uid):
            answer_cb(cb_id, "Bu bot sana ait değil", True)
            return
        stop_bot(int(bid), manual=True)
        shutil.rmtree(bot_dir(bid), ignore_errors=True)
        db_delete_bot(bid)
        edit(chat_id, msg_id, f"{e('🗑')} Bot silindi.",
             inline([[btn("Geri", "mybots", style="danger", icon="🔙")]]))
        return

    if data == "allow":
        if not db_is_admin(uid): return
        STATE[uid] = {"action": "allow"}
        edit(chat_id, msg_id,
            f"{e('✅')} <b>Kullanıcıya giriş izni ver</b>\n\n"
            f"{e('👤')} Kullanıcı ID veya @kullanıcıadı yaz:",
            inline([[btn("Geri", "adminpanel", style="danger", icon="🔙")]]))
        return
    if data == "revoke":
        if not db_is_admin(uid): return
        STATE[uid] = {"action": "revoke"}
        edit(chat_id, msg_id,
            f"{e('🚫')} <b>Kullanıcıdan giriş izni al</b>\n\n"
            f"{e('👤')} Kullanıcı ID veya @kullanıcıadı yaz:",
            inline([[btn("Geri", "adminpanel", style="danger", icon="🔙")]]))
        return
    if data == "allow_all":
        if not db_is_admin(uid): return
        db_allow_all()
        count = len(db_all_user_ids())
        edit(chat_id, msg_id,
            f"{e('👥')} Herkese giriş izni verildi.\nToplam: <b>{count}</b> kişi",
            inline([[btn("Geri", "adminpanel", style="danger", icon="🔙")]]))
        return
    if data == "revoke_all":
        if not db_is_admin(uid): return
        db_revoke_all()
        edit(chat_id, msg_id,
            f"{e('⛔')} Herkesten giriş izni alındı. Sadece adminler girebilir.",
            inline([[btn("Geri", "adminpanel", style="danger", icon="🔙")]]))
        return
    if data == "mkadmin":
        if not db_is_admin(uid): return
        STATE[uid] = {"action": "mkadmin"}
        edit(chat_id, msg_id,
            f"{e('👑')} <b>Admin yap</b>\n\n{e('👤')} Kullanıcı ID veya @kullanıcıadı yaz:",
            inline([[btn("Geri", "adminpanel", style="danger", icon="🔙")]]))
        return
    if data == "rmadmin":
        if not db_is_admin(uid): return
        STATE[uid] = {"action": "rmadmin"}
        edit(chat_id, msg_id,
            f"{e('➖')} <b>Admin çıkar</b>\n\n{e('👤')} Kullanıcı ID veya @kullanıcıadı yaz:",
            inline([[btn("Geri", "adminpanel", style="danger", icon="🔙")]]))
        return
    if data == "duyuru":
        if not db_is_admin(uid): return
        STATE[uid] = {"action": "duyuru"}
        edit(chat_id, msg_id,
            f"{e('📢')} <b>Duyuru yap</b>\n\nDuyuru metnini yaz:",
            inline([[btn("Geri", "adminpanel", style="danger", icon="🔙")]]))
        return
    if data == "backup_now":
        if not db_is_admin(uid): return
        send_backup_now()
        answer_cb(cb_id, "Yedek gönderildi", True)
        return

def show_bot(uid, chat_id, msg_id, bid, extra=None):
    info = db_get_bot(bid)
    if not info:
        edit(chat_id, msg_id, "Bot yok",
             inline([[btn("Geri", "mybots", style="danger", icon="🔙")]]))
        return
    running = is_running(int(bid))
    status = f"{e('🟢')} Çalışıyor" if running else f"{e('🔴')} Duruyor"
    tok = info.get("token", "") or ""
    tok_disp = (tok[:20] + "...") if len(tok) > 20 else (tok or "-")
    name = info.get("name", f"Bot-{bid}")
    txt = (
        f"{e('🤖')} <b>{html.escape(name)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{e('👤')} Bot: @{info.get('bot_username','-')}\n"
        f"{e('👑')} Admin ID: <code>{info.get('admin_id','-')}</code>\n"
        f"{e('🔑')} Token: <code>{html.escape(tok_disp)}</code>\n"
        f"{e('📊')} Durum: {status}\n"
        f"{e('📁')} Klasör: <code>bots/{bid}</code>"
    )
    if extra:
        txt += f"\n\n{html.escape(extra)}"

    if running:
        rows = [
            [btn("Durdur", f"stop:{bid}", style="danger", icon="🚫")],
            [btn("Yeniden Başlat", f"restart:{bid}", icon="🔄")],
            [btn("Loglar", f"logs:{bid}", icon="📊"), btn("Pip Yükle", f"pipbot:{bid}", icon="📥")],
            [btn("Token Değiştir", f"chg_token:{bid}", icon="🔑"), btn("Dosya Değiştir", f"chg_file:{bid}", icon="📁")],
            [btn("Sil", f"del:{bid}", style="danger", icon="🗑")],
        ]
    else:
        rows = [
            [btn("Başlat", f"start:{bid}", style="success", icon="🚀")],
            [btn("Loglar", f"logs:{bid}", icon="📊"), btn("Pip Yükle", f"pipbot:{bid}", icon="📥")],
            [btn("Token Değiştir", f"chg_token:{bid}", icon="🔑"), btn("Dosya Değiştir", f"chg_file:{bid}", icon="📁")],
            [btn("Sil", f"del:{bid}", style="danger", icon="🗑")],
        ]
    rows.append([btn("Geri", "mybots", style="danger", icon="🔙")])
    edit(chat_id, msg_id, txt, inline(rows))

def handle_state(uid, chat_id, text, msg, state):
    action = state["action"]

    if action == "upload":
        if text.startswith("http"):
            STATE.pop(uid, None)
            threading.Thread(target=upload_from_url, args=(uid, chat_id, text), daemon=True).start()
            return
        if "document" in msg:
            doc = msg["document"]
            fname = doc.get("file_name", "")
            if fname.endswith(".py") or fname.endswith(".zip"):
                STATE.pop(uid, None)
                threading.Thread(target=upload_file, args=(uid, chat_id, doc["file_id"], fname), daemon=True).start()
                return
        send(chat_id, f"{e('❗️')} Lütfen .py, .zip veya GitHub URL gönder.")
        return

    if action == "file_add":
        if "document" not in msg:
            send(chat_id, f"{e('❗️')} Dosya gönder.")
            return
        doc = msg["document"]
        fname = doc.get("file_name", "dosya")
        data = get_file(doc["file_id"])
        if not data:
            send(chat_id, f"{e('❌')} Dosya alınamadı")
            STATE.pop(uid, None)
            return
        if len(data) > 20 * 1024 * 1024:
            send(chat_id, f"{e('❌')} Dosya çok büyük (max 20 MB)")
            STATE.pop(uid, None)
            return
        fid = db_add_file(uid, fname, data)
        STATE.pop(uid, None)
        send(chat_id,
            f"{e('✅')} Dosya kaydedildi!\n\n"
            f"{e('📄')} Ad: <b>{html.escape(fname)}</b>\n"
            f"{e('📊')} Boyut: {len(data)/1024:.1f} KB\n"
            f"{e('🪙')} ID: <code>{fid}</code>",
            inline([[btn("Dosyalarım", "files", icon="📁"), btn("Menü", "main", style="danger", icon="🔙")]]))
        return

    if action == "pip":
        STATE.pop(uid, None)
        threading.Thread(target=run_pip, args=(uid, chat_id, text, None), daemon=True).start()
        return

    if action == "pipbot":
        bid = state["bid"]
        STATE.pop(uid, None)
        threading.Thread(target=run_pip, args=(uid, chat_id, text, bid), daemon=True).start()
        return

    if action == "chg_token":
        bid = state["bid"]
        STATE.pop(uid, None)
        info = db_get_bot(bid)
        if not info:
            send(chat_id, "Bot yok"); return
        folder = bot_dir(bid)
        entry = find_entry(folder)
        if not entry:
            send(chat_id, "Dosya yok"); return
        try:
            with open(entry, "r", encoding="utf-8", errors="ignore") as f:
                src = f.read()
            new_src = re.sub(r'BOT_TOKEN\s*=\s*[\'"][^\'"]*[\'"]', f'BOT_TOKEN = "{text.strip()}"', src)
            tmp_entry = entry + ".tmp"
            with open(tmp_entry, "w", encoding="utf-8") as f:
                f.write(new_src)
            preserve_perms(tmp_entry, is_dir=False)
            os.replace(tmp_entry, entry)
            preserve_perms(entry, is_dir=False)
            new_name = get_bot_display_name(text.strip(), info.get("name"))
            db_update_bot_token(bid, text.strip(), new_name)
            send(chat_id, f"{e('✅')} Token güncellendi.\nYeni isim: <b>{html.escape(new_name)}</b>",
                 inline([[btn("Geri", f"bot:{bid}", style="danger", icon="🔙")]]))
        except Exception as ex:
            send(chat_id, f"{e('❌')} Hata: {html.escape(str(ex))}")
        return

    if action == "chg_file":
        bid = state["bid"]
        if "document" not in msg:
            send(chat_id, f"{e('❗️')} Dosya gönder."); return
        doc = msg["document"]
        data = get_file(doc["file_id"])
        if not data:
            send(chat_id, f"{e('❌')} Dosya alınamadı"); STATE.pop(uid, None); return
        folder = bot_dir(bid)
        fname = doc.get("file_name", "main.py")
        target_path = os.path.join(folder, fname)
        tmp_path = target_path + ".tmp"
        with open(tmp_path, "wb") as f:
            f.write(data)
        preserve_perms(tmp_path, is_dir=False)
        os.replace(tmp_path, target_path)
        preserve_perms(target_path, is_dir=False)
        main_path = os.path.join(folder, "main.py")
        if fname != "main.py" and not os.path.exists(main_path):
            shutil.copy2(target_path, main_path)
            preserve_perms(main_path, is_dir=False)
        embed_db_and_json_to_all_hosts(force=False)
        STATE.pop(uid, None)
        send(chat_id, f"{e('✅')} Dosya güncellendi. Botu yeniden başlat.",
             inline([[btn("Geri", f"bot:{bid}", style="danger", icon="🔙")]]))
        return

    if action in ("allow", "revoke", "mkadmin", "rmadmin"):
        if not db_is_admin(uid): return
        STATE.pop(uid, None)
        tid = db_find_user(text)
        if not tid:
            raw = text.strip().lstrip("@")
            if raw.isdigit():
                tid = int(raw)
            else:
                send(chat_id,
                    f"{e('❌')} Kullanıcı bulunamadı.\n"
                    f"Kullanıcının önce /start yazması gerek veya ID'sini direkt yaz.",
                    inline([[btn("Geri", "adminpanel", style="danger", icon="🔙")]]))
                return
        if action == "allow":
            db_allow(tid); msg_txt = f"{e('✅')} Kullanıcıya giriş izni verildi."
        elif action == "revoke":
            db_revoke(tid); msg_txt = f"{e('🚫')} Kullanıcıdan giriş izni alındı."
        elif action == "mkadmin":
            db_add_admin(tid); db_allow(tid); msg_txt = f"{e('👑')} Admin yapıldı."
        else:
            if tid == ADMIN_ID:
                msg_txt = f"{e('❌')} Ana admin çıkarılamaz."
            elif db_is_admin(tid):
                db_remove_admin(tid); msg_txt = f"{e('➖')} Admin çıkarıldı."
            else:
                msg_txt = f"{e('❌')} Bu kullanıcı zaten admin değil."
        sync_db_to_hosting()
        send(chat_id, f"{msg_txt}\n\n{e('🪙')} ID: <code>{tid}</code>",
             inline([[btn("Geri", "adminpanel", style="danger", icon="🔙")]]))
        return

    if action == "duyuru":
        if not db_is_admin(uid): return
        STATE.pop(uid, None)
        ids = db_all_user_ids()
        count = 0
        for target in ids:
            try:
                send(target, f"{e('📢')} <b>DUYURU</b>\n\n{text}")
                count += 1
                time.sleep(0.05)
            except: pass
        send(chat_id, f"{e('✅')} Duyuru gönderildi: {count} kişi",
             inline([[btn("Geri", "adminpanel", style="danger", icon="🔙")]]))
        return

def upload_file(uid, chat_id, file_id, fname):
    msg = send(chat_id, f"{e('📥')} Dosya indiriliyor...")
    if not msg.get("ok"): return
    mid = msg["result"]["message_id"]
    data = get_file(file_id)
    if not data:
        edit(chat_id, mid, f"{e('❌')} İndirilemedi"); return
    bid = int(time.time())
    folder = bot_dir(bid)
    os.makedirs(folder, mode=0o755, exist_ok=True)
    preserve_perms(folder, is_dir=True)

    if fname.endswith(".zip"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                z.extractall(folder)
        except Exception as ex:
            edit(chat_id, mid, f"{e('❌')} Zip açılamadı: {html.escape(str(ex))}"); return
        entries = os.listdir(folder)
        if len(entries) == 1 and os.path.isdir(os.path.join(folder, entries[0])):
            inner = os.path.join(folder, entries[0])
            for x in os.listdir(inner):
                dst_x = os.path.join(folder, x)
                if os.path.exists(dst_x):
                    if os.path.isdir(dst_x):
                        shutil.rmtree(dst_x, ignore_errors=True)
                    else:
                        os.remove(dst_x)
                shutil.move(os.path.join(inner, x), dst_x)
            os.rmdir(inner)
    else:
        main_p = os.path.join(folder, "main.py")
        with open(main_p, "wb") as f:
            f.write(data)
        preserve_perms(main_p, is_dir=False)

    for root, dirs, files in os.walk(folder):
        for d in dirs:
            preserve_perms(os.path.join(root, d), is_dir=True)
        for fl in files:
            preserve_perms(os.path.join(root, fl), is_dir=False)

    finalize_upload(uid, chat_id, mid, bid, fname)

def upload_from_url(uid, chat_id, url):
    msg = send(chat_id, f"{e('📥')} GitHub'dan indiriliyor...")
    if not msg.get("ok"): return
    mid = msg["result"]["message_id"]
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            data = r.read()
    except Exception as ex:
        edit(chat_id, mid, f"{e('❌')} İndirilemedi: {html.escape(str(ex))}"); return
    bid = int(time.time())
    folder = bot_dir(bid)
    os.makedirs(folder, mode=0o755, exist_ok=True)
    preserve_perms(folder, is_dir=True)
    if url.endswith(".zip") or data[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                z.extractall(folder)
            entries = os.listdir(folder)
            if len(entries) == 1 and os.path.isdir(os.path.join(folder, entries[0])):
                inner = os.path.join(folder, entries[0])
                for x in os.listdir(inner):
                    dst_x = os.path.join(folder, x)
                    if os.path.exists(dst_x):
                        if os.path.isdir(dst_x):
                            shutil.rmtree(dst_x, ignore_errors=True)
                        else:
                            os.remove(dst_x)
                    shutil.move(os.path.join(inner, x), dst_x)
                os.rmdir(inner)
        except Exception as ex:
            edit(chat_id, mid, f"{e('❌')} Zip açılamadı: {html.escape(str(ex))}"); return
    else:
        main_p = os.path.join(folder, "main.py")
        with open(main_p, "wb") as f:
            f.write(data)
        preserve_perms(main_p, is_dir=False)

    for root, dirs, files in os.walk(folder):
        for d in dirs:
            preserve_perms(os.path.join(root, d), is_dir=True)
        for fl in files:
            preserve_perms(os.path.join(root, fl), is_dir=False)

    finalize_upload(uid, chat_id, mid, bid, "github")

def finalize_upload(uid, chat_id, mid, bid, fname):
    folder = bot_dir(bid)
    token, admin_id, bot_name = parse_bot_meta(folder)
    name = get_bot_display_name(token, bot_name or f"Bot-{bid}")
    bot_username = ""
    if token:
        me = get_me_from_token(token)
        if me:
            bot_username = me.get("username", "")
            fname_me = me.get("first_name") or me.get("username") or name
            name = fname_me

    db_add_bot(bid, name, token or "", admin_id or uid, bot_username, uid)
    log_append(bid, "Yükleme tamamlandı")
    ok, m = start_bot(bid)

    edit(chat_id, mid,
        f"{e('✅')} <b>Bot Yüklendi</b>\n\n"
        f"{e('🤖')} İsim: <b>{html.escape(name)}</b>\n"
        f"{e('🔗')} Kullanıcı: @{bot_username or '-'}\n"
        f"{e('👑')} Admin: <code>{admin_id or '-'}</code>\n"
        f"{e('🚀')} Otomatik başlatma: <b>{m}</b>\n\n"
        f"{e('📊')} Bot Kontrol Merkezi:\n"
        f"  • Çalışıyor mu: {'Evet' if is_running(bid) else 'Hayır'}",
        inline([
            [btn("Loglar", f"logs:{bid}", icon="📊")],
            [btn("Botlarım", "mybots", icon="📦"), btn("Menü", "main", style="danger", icon="🔙")],
        ]))

def run_pip(uid, chat_id, pkg, bid):
    msg = send(chat_id, f"{e('📥')} Pip yükleniyor: <code>{html.escape(pkg)}</code>\n<pre>baslatiliyor...</pre>")
    if not msg.get("ok"): return
    mid = msg["result"]["message_id"]
    cwd = bot_dir(int(bid)) if bid else os.getcwd()
    lines = []
    last_update = 0
    try:
        proc = subprocess.Popen(
            [sys.executable, "-m", "pip", "install", pkg, "--upgrade"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, cwd=cwd
        )
        for line in proc.stdout:
            lines.append(line.rstrip())
            if len(lines) > 20:
                lines = lines[-20:]
            now = time.time()
            if now - last_update > 1.5:
                last_update = now
                raw = "\n".join(lines) or "..."
                safe = html.escape(raw)
                try:
                    edit(chat_id, mid,
                        f"{e('📥')} Pip yükleniyor: <code>{html.escape(pkg)}</code>\n<pre>{safe}</pre>")
                except Exception:
                    pass
        proc.wait()
        ok = proc.returncode == 0
        raw = "\n".join(lines[-15:]) or "(çıktı yok)"
        safe = html.escape(raw)
        back = "main" if not bid else f"bot:{bid}"
        edit(chat_id, mid,
            f"{e('✅') if ok else e('❌')} <b>Pip {'tamamlandı' if ok else 'hatalı'}</b>\n<pre>{safe}</pre>",
            inline([[btn("Geri", back, style="danger", icon="🔙")]]))
    except Exception as ex:
        try:
            edit(chat_id, mid, f"{e('❌')} Hata: {html.escape(str(ex))}")
        except: pass

# ================= POLLING =================
def poll():
    offset = 0
    while True:
        try:
            r = tg("getUpdates", offset=offset, timeout=30)
            if not r.get("ok"):
                if r.get("error_code") == 409:
                    time.sleep(10)
                else:
                    time.sleep(3)
                continue
            for u in r["result"]:
                offset = u["update_id"] + 1
                try:
                    threading.Thread(target=handle_update, args=(u,), daemon=True).start()
                except Exception as ex:
                    print("handle error", ex)
        except Exception as ex:
            print("poll err", ex); time.sleep(3)

# ================= MAIN =================
if __name__ == "__main__":
    print("Hosting Bot baslatiliyor...")
    db_init()
    sync_db_to_hosting()
    start_flask_and_health_loop()
    start_backup_loop()
    for info in db_all_bots():
        if info.get("running"):
            start_bot(int(info["bid"]))
    poll()
