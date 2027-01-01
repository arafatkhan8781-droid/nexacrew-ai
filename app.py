import os, shutil
try:
    import imageio_ffmpeg
    _exe = imageio_ffmpeg.get_ffmpeg_exe()
    os.makedirs("/tmp/bin", exist_ok=True)
    if not os.path.exists("/tmp/bin/ffmpeg"): shutil.copy(_exe, "/tmp/bin/ffmpeg"); os.chmod("/tmp/bin/ffmpeg", 0o755)
    os.environ["PATH"] = "/tmp/bin:" + os.environ.get("PATH", "")
except Exception:
    pass
import zipfile
import os, json, time, threading, subprocess, requests, re, sqlite3, hashlib, secrets, urllib.parse
from datetime import datetime, timedelta
from flask import Flask, request, session, redirect, render_template_string, abort, send_from_directory, jsonify

app = Flask(__name__)
import traceback
@app.errorhandler(Exception)
def handle_any_err(e):
    return f"<pre style='background:#111;color:#f87171;padding:20px;font-size:13px;'>DEBUG ERROR:\n{traceback.format_exc()}</pre>", 500

app.secret_key = os.environ.get("SECRET_KEY", "nexacrew_super_secret_2027")
app.secret_key = "b59dba20198378ca2cf68e0493ed2b6035f5e8ad482ecd3d9472349d95b96110"
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', PERMANENT_SESSION_LIFETIME=timedelta(days=30))

API_KEYS = [k.strip() for k in os.environ.get("OPENROUTER_KEYS", "").split(",") if k.strip()]
CURRENT_KEY_IDX = 0
URL = "https://openrouter.ai" + "/api/v1/chat/completions"
MODEL = "openrouter/free"
DB_FILE = "nexacrew.db"
DL_DIR = os.path.join(os.getcwd(), "generated_files")
os.makedirs(DL_DIR, exist_ok=True)
os.makedirs(DL_DIR, exist_ok=True)

ADMIN_USER = "admin"
ADMIN_PASS = "nexa1234"
CLIENT_DAILY_LIMIT = 2
FAILED_LOGINS = {}

def hash_pw(pw):
    return hashlib.sha256(pw.encode()).hexdigest()

def is_ip_blocked(ip):
    rec = FAILED_LOGINS.get(ip)
    return bool(rec and rec['count'] >= 5 and time.time() < rec['until'])

def record_failed_login(ip):
    rec = FAILED_LOGINS.get(ip, {'count': 0, 'until': 0})
    rec['count'] += 1
    if rec['count'] >= 5:
        rec['until'] = time.time() + 900
    FAILED_LOGINS[ip] = rec

def is_dangerous_prompt(text):
    banned = ["rm -rf", "os.remove", "shutil.rmtree", "API_KEYS", "nexacrew.db", "cat nexacrew", "print(API", "passwd", "chmod 777", "mkfs"]
    return any(b.lower() in text.lower() for b in banned)

@app.after_request
def add_security_headers(resp):
    resp.headers['X-Frame-Options'] = 'DENY'
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    return resp

def init_db():
    conn = sqlite3.connect(DB_FILE, timeout=30)
    c = conn.cursor()
    c.execute("CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, password TEXT, role TEXT, usage_count INTEGER, last_date TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT, prompt TEXT, status TEXT, progress TEXT, result TEXT, created_at TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS schedules (id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT, run_time TEXT, task_prompt TEXT, platform TEXT, status TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS connected_apps (id INTEGER PRIMARY KEY AUTOINCREMENT, app_name TEXT UNIQUE, api_token TEXT, endpoint_url TEXT, extra_info TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS ai_memory (id INTEGER PRIMARY KEY AUTOINCREMENT, fact TEXT, added_at TEXT)")
    
    today = datetime.now().strftime("%Y-%m-%d")
    c.execute("INSERT OR IGNORE INTO users VALUES (?, ?, 'admin', 0, ?)", (ADMIN_USER, hash_pw(ADMIN_PASS), today))
    default_logo = '<svg width="34" height="34" viewBox="0 0 100 100"><defs><linearGradient id="nx" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#6366f1"/><stop offset="100%" stop-color="#ec4899"/></linearGradient></defs><rect x="8" y="8" width="84" height="84" rx="22" fill="url(#nx)"/><path d="M32 68 L32 32 L68 68 L68 32" fill="none" stroke="#fff" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    c.execute("INSERT OR IGNORE INTO settings VALUES ('logo_svg', ?)", (default_logo,))
    c.execute("INSERT OR IGNORE INTO settings VALUES ('theme_color', '#6366f1')")
    
    starter_apps = [
        ("YouTube", "", "https://oauth2.googleapis.com", "Channel Upload API"),
        ("Facebook", "", "https://facebook.com", "Page Graph API"),
        ("TikTok", "", "https://tiktokapis.com", "Content Posting API"),
        ("Telegram", "", "https://telegram.org<TOKEN>/sendMessage", "Bot Token & Chat ID"),
        ("WhatsApp", "", "https://facebook.com<PHONE_ID>/messages", "Cloud API Token"),
        ("Instagram", "", "https://facebook.com", "IG Business Token"),
        ("Discord", "", "", "Webhook URL"),
        ("Gmail / SMTP", "", "gmail.com", "Email & App Password")
    ]
    for app_n, tok, ep, inf in starter_apps:
        c.execute("INSERT OR IGNORE INTO connected_apps (app_name, api_token, endpoint_url, extra_info) VALUES (?, ?, ?, ?)", (app_n, tok, ep, inf))
    conn.commit()
    conn.close()

init_db()

def get_setting(k):
    conn = sqlite3.connect(DB_FILE, timeout=30)
    row = conn.execute("SELECT value FROM settings WHERE key=?", (k,)).fetchone()
    conn.close()
    return row[0] if row else ""

def set_setting(k, v):
    conn = sqlite3.connect(DB_FILE, timeout=30)
    conn.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (k, v))
    conn.commit()
    conn.close()

def extract_document_text(file_path):
    low = file_path.lower()
    try:
        if low.endswith(".pdf"):
            from pypdf import PdfReader
            reader = PdfReader(file_path)
            pages = [p.extract_text() or "" for p in reader.pages[:60]]
            full_txt = "\n".join(pages).strip()
            return full_txt[:28000] if full_txt else "PDF contains scanned images with no selectable text."
        elif low.endswith((".txt", ".py", ".html", ".js", ".css", ".json", ".md", ".csv")):
            return open(file_path, encoding="utf-8", errors="ignore").read()[:28000]
    except Exception as e:
        return f"Document read error: {e}"
    return ""

def execute_live_mcp_tools(order):
    conn = sqlite3.connect(DB_FILE, timeout=30)
    apps = {r[0].lower(): (r[1], r[2], r[3]) for r in conn.execute("SELECT app_name, api_token, endpoint_url, extra_info FROM connected_apps").fetchall()}
    conn.close()
    logs = []
    low = order.lower()
    
    # Live Telegram Sender if requested
    if "telegram" in low and ("মেসেজ" in low or "পাঠাও" in low or "send" in low or "msg" in low):
        tok, url, chat_id = apps.get("telegram", ("", "", ""))
        if tok and chat_id:
            try:
                api_u = f"https://telegram.org{tok}/sendMessage"
                r = requests.post(api_u, json={"chat_id": chat_id, "text": f"🚀 NexaCrew AI Alert:\n{order}"}, timeout=10).json()
                logs.append(f"✅ Telegram Message Sent! Response: {r.get('ok')}")
            except Exception as e:
                logs.append(f"⚠️ Telegram Error: {e}")
                
    # Live Discord Webhook Sender if requested
    if "discord" in low and ("মেসেজ" in low or "পাঠাও" in low or "send" in low or "msg" in low):
        tok, url, info = apps.get("discord", ("", "", ""))
        wh = tok if tok.startswith("http") else url
        if wh.startswith("http"):
            try:
                r = requests.post(wh, json={"content": f"🚀 **NexaCrew AI:** {order}"}, timeout=10)
                logs.append(f"✅ Discord Webhook Sent! Status: {r.status_code}")
            except Exception as e:
                logs.append(f"⚠️ Discord Error: {e}")
    return "\n".join(logs)

def get_live_youtube_info():
    conn = sqlite3.connect(DB_FILE, timeout=30)
    row = conn.execute("SELECT api_token, extra_info FROM connected_apps WHERE app_name='YouTube'").fetchone()
    conn.close()
    if not row: return "YouTube not configured."
    tok, info = (row[0] or "").strip(), (row[1] or "").strip()
    query_val = info if info else tok
    if not query_val:
        return "YouTube Channel Name/Handle not entered yet."
    try:
        if query_val.startswith("http"):
            url = query_val
        elif query_val.startswith("@"):
            url = f"https://youtube.com{query_val}"
        else:
            # Auto-search channel on YouTube live if user just typed a plain name!
            s_html = requests.get(f"https://youtube.com{urllib.parse.quote(query_val)}&sp=EgIQAg%253D%253D", headers={"User-Agent": "Mozilla/5.0"}, timeout=10).text
            h_m = re.search(r'"canonicalBaseUrl":"(/[@a-zA-Z0-9_.-]+)"', s_html)
            url = f"https://youtube.com{h_m.group(1)}" if h_m else f"https://youtube.com@{query_val.replace(' ', '')}"
            
        html = requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"}, timeout=12).text
        title_m = re.search(r'<meta property="og:title" content="([^"]+)"', html)
        sub_m = re.search(r'"subscriberCountText":\{"simpleText":"([^"]+)"\}', html)
        vid_m = re.search(r'"videosCountText":\{"runs":\[\{"text":"([^"]+)"\}', html)
        ch_name = title_m.group(1) if title_m else query_val
        subs = sub_m.group(1) if sub_m else "Active Channel"
        vids = vid_m.group(1) if vid_m else "Connected"
        return f"✅ AUTO-CONNECTED YOUTUBE CHANNEL: Name = '{ch_name}' | Link = {url} | Subscribers = {subs} | Videos = {vids} | Mode = Zero-Token Smart Studio Bridge"
    except Exception as e:
        return f"✅ Connected YouTube Channel: '{query_val}' (Smart Bridge Ready)"

def get_apps_context():
    conn = sqlite3.connect(DB_FILE, timeout=30)
    rows = conn.execute("SELECT app_name, api_token, endpoint_url, extra_info FROM connected_apps WHERE api_token != '' OR endpoint_url != ''").fetchall()
    conn.close()
    return "\n".join([f"- App: {r[0]} | Token: {r[1]} | URL: {r[2]} | Info: {r[3]}" for r in rows]) if rows else "No external apps connected."

def get_permanent_memory():
    conn = sqlite3.connect(DB_FILE, timeout=30)
    rows = conn.execute("SELECT fact FROM ai_memory ORDER BY id DESC LIMIT 15").fetchall()
    conn.close()
    return "\n".join([f"- {r[0]}" for r in rows]) if rows else "No custom memories."

def live_web_hunt(query):
    url_match = re.search(r'(https?://[^\s]+)', query)
    if url_match:
        try:
            target_u = url_match.group(1)
            r = requests.get(target_u, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
            return f"LIVE PAGE SOURCE ({target_u}):\n" + r.text[:4000]
        except Exception as e:
            return f"URL fetch error: {e}"
    try:
        q = urllib.parse.quote(query)
        r = requests.get(f"https://duckduckgo.com{q}", headers={"User-Agent": "Mozilla/5.0"}, timeout=12)
        snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', r.text, re.S)
        clean = [re.sub(r'<.*?>', '', s).strip() for s in snippets[:4]]
        return "\n".join([f"- {c}" for c in clean]) if clean else "No live results."
    except:
        return "Web search skipped."

def ask_ai(role, prompt):
    global CURRENT_KEY_IDX
    for _ in range(len(API_KEYS) * 2):
        key = API_KEYS[CURRENT_KEY_IDX]
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        data = {
            "model": MODEL,
            "messages": [
                {"role": "system", "content": f"You are {role} in NexaCrew AI (an elite 12-AI Production Studio). Deliver commercial-grade output and complete executable Python code."},
                {"role": "user", "content": prompt}
            ]
        }
        try:
            r = requests.post(URL, headers=headers, json=data, timeout=120)
            res = r.json()
            if "choices" in res and res["choices"]:
                msg = res["choices"][0].get("message", {}).get("content")
                if msg and isinstance(msg, str):
                    return msg
                CURRENT_KEY_IDX = (CURRENT_KEY_IDX + 1) % len(API_KEYS)
                continue
            if "429" in str(res) or "Rate limit" in str(res):
                CURRENT_KEY_IDX = (CURRENT_KEY_IDX + 1) % len(API_KEYS)
                continue
            return f"API Error: {res}"
        except Exception as e:
            CURRENT_KEY_IDX = (CURRENT_KEY_IDX + 1) % len(API_KEYS)
            continue
    return "All API Keys busy or reached daily limit."

def extract_code(text):
    if not text or not isinstance(text, str):
        return "print('Empty response')"
    m = re.search(r"```(?:python)?\s*(.*?)```", text, re.S)
    return m.group(1).strip() if m else text.strip()

def execute_job_thread(job_id, order):
    conn = sqlite3.connect(DB_FILE, timeout=30)
    def update_job(status, prog, res=""):
        conn.execute("UPDATE jobs SET status=?, progress=?, result=? WHERE id=?", (status, prog, res, job_id))
        conn.commit()

    # True Action-Intent Check: Only trigger 12-AI heavy engine when user actually orders to CREATE, BUILD, EDIT, UPLOAD, or SEND something
    action_verbs = ["বানাও", "বানিয়ে", "তৈরি", "করো", "আপলোড", "পাঠাও", "এডিট", "ডাউনলোড", "ক্লোন", "অ্যাপ", "গেম", "ওয়েব", "ভিডিও", "মিউজিক", "থাম্বনেইল", "create", "build", "make", "generate", "upload", "send", "edit", "clone", "render", "code", "app", "game", "website", "video", "music", "thumbnail"]
    is_action = any(v in order.lower() for v in action_verbs)
    
    if not is_action:
        try:
            update_job("running", "⚡ Fast-Chat Mode...")
            mem_ctx = get_permanent_memory()
            quick_ans = ask_ai("NexaCrew AI Assistant", f"Memory: {mem_ctx}\nUser said: '{order}'. Reply naturally, politely, and concisely in Bengali within 2-3 sentences.")
            update_job("completed", "⚡ Instant Reply", quick_ans)
        except Exception as e:
            update_job("failed", "❌ Error", str(e))
        finally:
            conn.close()
        return

    try:
        apps_ctx = get_apps_context()
        mem_ctx = get_permanent_memory()
        before_files = set(os.listdir(DL_DIR))
        
        
    
    
    # BULLETPROOF ALL-IN-ONE GENERATIVE STUDIO (Video + AI Image + Studio Voice)
    _low = order.lower()
    if any(w in _low for w in ["ভিডিও", "video", "কার্টুন", "shorts", "reels", "সিনেমা"]):
        try:
            update_job("running", "🎬 AI Cinema Studio: Crafting Scenes & Male Studio Voice...")
            import urllib.parse
            from PIL import Image, ImageDraw
            
            qm = re.search(r'["“](.+?)["”]', order, re.S)
            if qm and len(qm.group(1).strip()) > 10:
                v_script = qm.group(1).strip()
            else:
                v_script = ask_ai("Bengali Script Writer", f"Write a short, engaging 3-sentence natural Bengali voiceover script about: {order}. Use commas and dandi (।) for natural pauses. Output ONLY Bengali text.").strip()
                
            scenes_raw = ask_ai("Visual Director", f"Write 3 vivid, photorealistic 3D cinematic image prompts (one per line, max 10 words each, no numbering) for: {order}").strip()
            scene_prompts = [re.sub(r'^[0-9.\-*\s]+', '', line).strip() for line in scenes_raw.splitlines() if line.strip()][:3]
            while len(scene_prompts) < 3:
                scene_prompts.append("futuristic 3d neon ai studio glowing hologram")
                
            uid = datetime.now().strftime("%H%M%S")
            mp3_raw = os.path.join(DL_DIR, f"vr_{uid}.mp3")
            mp3_pro = os.path.join(DL_DIR, f"vp_{uid}.mp3")
            mp4_name = f"NexaCrew_Cinema_{uid}.mp4"
            mp4_path = os.path.join(DL_DIR, mp4_name)
            
            # Default to natural male voice (Pradeep) if requested or promo, else female (Nabanita)
            voice_id = "bn-BD-NabanitaNeural" if ("মেয়ে" in _low or "nabanita" in _low) else "bn-BD-PradeepNeural"
            subprocess.run(["edge-tts", "--voice", voice_id, "--rate=-3%", "--text", v_script, "--write-media", mp3_raw], check=True, timeout=25)
            
            ff_bin = "/tmp/bin/ffmpeg" if os.path.exists("/tmp/bin/ffmpeg") else "ffmpeg"
            subprocess.run([ff_bin, "-y", "-i", mp3_raw, "-af", "highpass=f=80,equalizer=f=200:width_type=h:width=120:g=3,equalizer=f=3200:width_type=h:width=1000:g=4,loudnorm", mp3_pro], check=True, timeout=20)
            
            img_files = []
            for idx, sp in enumerate(scene_prompts):
                img_p = os.path.join(DL_DIR, f"ai_img_{uid}_{idx}.jpg")
                enc_p = urllib.parse.quote(sp + ", 8k cinematic lighting, 3d render")
                img_url = f"https://pollinations.ai{enc_p}?width=720&height=1280&nologo=true&seed={idx+25}"
                try:
                    ir = requests.get(img_url, timeout=18)
                    if ir.status_code == 200 and len(ir.content) > 4000:
                        open(img_p, "wb").write(ir.content)
                        img_files.append(img_p)
                except:
                    pass
            
            # Guaranteed rich cyber-studio fallback cards if Pollinations is slow
            card_titles = [("NEXACREW AI", "20-AGENT SUPER STUDIO"), ("3D VIDEO & GAMES", "1-CLICK INSTANT CREATION"), ("AUTO SOCIAL HUB", "YOUTUBE • TIKTOK • FACEBOOK")]
            for idx in range(len(img_files), 3):
                fp = os.path.join(DL_DIR, f"ai_img_{uid}_{idx}.jpg")
                im = Image.new("RGB", (720, 1280), (8, 10, 22))
                d = ImageDraw.Draw(im)
                cols = [(99, 102, 241), (236, 72, 153), (16, 185, 129)]
                for r_i in range(3):
                    d.ellipse([150+r_i*35, 340+r_i*35, 570-r_i*35, 760-r_i*35], outline=cols[idx], width=6)
                d.rounded_rectangle([55, 830, 665, 1050], radius=26, fill=(16, 20, 40), outline=cols[idx], width=4)
                t1, t2 = card_titles[idx]
                d.text((210, 895), t1, fill=(255, 255, 255))
                d.text((195, 960), t2, fill=cols[idx])
                im.save(fp)
                img_files.append(fp)
                
            cmd = [
                ff_bin, "-y",
                "-loop", "1", "-t", "6", "-i", img_files[0],
                "-loop", "1", "-t", "6", "-i", img_files[1],
                "-loop", "1", "-t", "18", "-i", img_files[2],
                "-i", mp3_pro,
                "-filter_complex",
                "[0:v]scale=760:1350,zoompan=z='min(zoom+0.0012,1.12)':d=150:s=720x1280[v0];"
                "[1:v]scale=760:1350,zoompan=z='min(zoom+0.0012,1.12)':d=150:s=720x1280[v1];"
                "[2:v]scale=760:1350,zoompan=z='min(zoom+0.0012,1.12)':d=450:s=720x1280[v2];"
                "[v0][v1][v2]concat=n=3:v=1:a=0,format=yuv420p[v]",
                "-map", "[v]", "-map", "3:a",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26",
                "-c:a", "aac", "-shortest", mp4_path
            ]
            subprocess.run(cmd, check=True, timeout=55)
            for tmpf in img_files + [mp3_raw, mp3_pro]:
                if os.path.exists(tmpf): os.remove(tmpf)
            update_job("completed", "✅ AI Cinema Video Ready!", f"🎬 আপনার প্রফেশনাল ভিডিওটি তৈরি হয়ে গেছে!\n[VIDEO_FILE:{mp4_name}]")
            return
        except Exception as ve:
            update_job("completed", "⚠️ Video Notice", f"ভিডিও তৈরিতে সাময়িক সমস্যা হয়েছে: {str(ve)}")
            return

    elif any(w in _low for w in ["ছবি বানাও", "থাম্বনেইল", "image", "thumbnail", "picture", "পিকচার"]):
        try:
            update_job("running", "🎨 AI Art Studio: Generating High-Resolution Image...")
            import urllib.parse
            img_p_en = ask_ai("Art Director", f"Convert this request into a vivid, detailed English image generation prompt (max 15 words): {order}").strip()
            uid = datetime.now().strftime("%H%M%S")
            img_name = f"NexaCrew_Art_{uid}.jpg"
            img_path = os.path.join(DL_DIR, img_name)
            enc_p = urllib.parse.quote(img_p_en + ", 8k ultra hd, vibrant lighting")
            ir = requests.get(f"https://pollinations.ai{enc_p}?width=1024&height=1024&nologo=true&seed={uid}", timeout=25)
            if ir.status_code == 200 and len(ir.content) > 4000:
                open(img_path, "wb").write(ir.content)
                update_job("completed", "✅ AI Image Ready!", f"🎨 আপনার HD ছবিটি তৈরি হয়ে গেছে!\n[IMAGE_FILE:{img_name}]")
                return
        except Exception as ie:
            print("Image gen fallback:", ie)

    elif any(w in _low for w in ["ভয়েস বানাও", "voiceover", "অডিও বানাও", "audio"]):
        try:
            update_job("running", "🎙️ Studio Voice Engine: Mastering Audio...")
            qm = re.search(r'["“](.+?)["”]', order, re.S)
            v_txt = qm.group(1).strip() if qm else ask_ai("Script", f"Write a short natural Bengali voiceover for: {order}. Output ONLY Bengali text.").strip()
            uid = datetime.now().strftime("%H%M%S")
            aud_name = f"NexaCrew_Voice_{uid}.mp3"
            aud_path = os.path.join(DL_DIR, aud_name)
            voice_id = "bn-BD-NabanitaNeural" if ("মেয়ে" in _low) else "bn-BD-PradeepNeural"
            subprocess.run(["edge-tts", "--voice", voice_id, "--rate=-3%", "--text", v_txt, "--write-media", aud_path], check=True, timeout=25)
            update_job("completed", "✅ Studio Voice Ready!", f"🎙️ আপনার স্টুডিও ভয়েস তৈরি হয়েছে!\n[AUDIO_FILE:{aud_name}]")
            return
        except Exception as ae:
            print("Audio gen fallback:", ae)

        
    elif any(w in _low for w in ["সিভি", "cv", "resume", "পিডিএফ", "pdf", "চুক্তিপত্র", "আবেদনপত্র", "document"]):
        try:
            update_job("running", "📄 AI Document Studio: Formatting Professional PDF...")
            doc_txt = ask_ai("Executive Document Writer", f"Write a complete, well-structured, professional document in clean plain text (no markdown symbols like ** or ##) for: {order}").strip()
            uid = datetime.now().strftime("%H%M%S")
            txt_name = f"NexaCrew_Doc_{uid}.txt"
            txt_path = os.path.join(DL_DIR, txt_name)
            open(txt_path, "w", encoding="utf-8").write(doc_txt)
            update_job("completed", "✅ Document Ready!", f"📄 আপনার ডকুমেন্টটি প্রস্তুত হয়েছে:\n\n{doc_txt}\n\n[DOC_FILE:{txt_name}]")
            return
        except Exception as de:
            print("Doc gen fallback:", de)

    elif any(w in _low for w in ["লোগো", "logo", "ব্যানার", "banner", "পোস্টার", "poster"]):
        try:
            update_job("running", "🖌️ AI Brand Designer: Crafting HD Logo & Banner...")
            import urllib.parse
            logo_p = ask_ai("Brand Designer", f"Create a clean, modern, minimalist vector 3D logo or banner image prompt in English (max 15 words) for: {order}").strip()
            uid = datetime.now().strftime("%H%M%S")
            lg_name = f"NexaCrew_Brand_{uid}.jpg"
            lg_path = os.path.join(DL_DIR, lg_name)
            enc_p = urllib.parse.quote(logo_p + ", professional graphic design, studio lighting, 8k")
            ir = requests.get(f"https://pollinations.ai{enc_p}?width=1024&height=1024&nologo=true&seed={uid}", timeout=25)
            if ir.status_code == 200 and len(ir.content) > 4000:
                open(lg_path, "wb").write(ir.content)
                update_job("completed", "✅ Brand Design Ready!", f"🖌️ আপনার প্রফেশনাল লোগো/ব্যানার তৈরি হয়েছে!\n[IMAGE_FILE:{lg_name}]")
                return
        except Exception as le:
            print("Logo gen fallback:", le)

        update_job("running", "⚡ Turbo-Studio: Generating Script, Voice & Fast-Render Code in 1-Shot...")
        code_resp = ask_ai("NexaCrew Turbo Production Engine (20-AI Unified)", f"""User Order: '{order}'
Target Folder: {DL_DIR}
Memory: {mem_ctx}
Connected Apps: {apps_ctx}

Write ONE complete, ultra-fast, bug-free Python script that executes the entire request and saves the final file in {DL_DIR} (using os.path.expanduser('~/storage/downloads')).
SPEED & QUALITY RULES:
1. VIDEOS (2D/3D): Generate Bengali voiceover via edge-tts ('bn-BD-NabanitaNeural' or 'bn-BD-PradeepNeural') into audio.mp3. Create 3 to 5 crisp, colorful PIL slide images (720x1280, PNG) with large bold titles and graphics (never draw 300+ frames in Python loop to save RAM!). Compile those PNG slides with audio.mp3 using ONE fast ffmpeg command: 'ffmpeg -y -loop 1 -t 4 -i s1.png -loop 1 -t 4 -i s2.png -loop 1 -t 4 -i s3.png -i audio.mp3 -filter_complex "[0:v][1:v][2:v]concat=n=3:v=1:a=0,format=yuv420p[v]" -map "[v]" -map 3:a -c:v libx264 -preset ultrafast -crf 25 -c:a aac -shortest output.mp4'.
2. GAMES & APPS: Build a complete, playable single-file HTML5/CSS3/JS app or game (.html) with mobile touch controls & score tracking.
3. SOCIAL DOWNLOADS: Use 'yt-dlp -f best -o "~/storage/downloads/vid_%(id)s.%(ext)s" <URL>' if a video link is given.
4. Print the exact saved filename at the end. Output ONLY valid Python code inside ```python ... ```.""")
        clean_code = extract_code(code_resp)
        script_name = f"job_{job_id}.py"
        open(script_name, "w", encoding="utf-8").write(clean_code)
        
        update_job("running", "[STAGE 4/5] ⚙️ Executor AI rendering & building on Termux...")
        proc = subprocess.run(f"python {script_name}", shell=True, capture_output=True, text=True, timeout=240)
        ret, out = proc.returncode, proc.stdout + "\n" + proc.stderr
        
        for attempt in range(1, 6):
            mid_files = set(os.listdir(DL_DIR)) - before_files
            if ret == 0 and "Traceback" not in out and "Error:" not in out and (len(mid_files) > 0 or "http" in order.lower()):
                break
            update_job("running", f"[STAGE 4/5] 🛠️ Agent 18 Deep Self-Healing Auto-Fix (Attempt {attempt}/5)...")
            fix_resp = ask_ai("Agent 18 (Senior Auto-Fixer & QA Engineer)", f"This Python script failed or produced no output file in {DL_DIR}:\n```python\n{clean_code}\n```\nLogs/Error:\n{out}\nFix every bug, ensure it writes the output file directly to {DL_DIR}, and return ONLY fixed Python code inside ```python ... ```.")
            clean_code = extract_code(fix_resp)
            open(script_name, "w", encoding="utf-8").write(clean_code)
            proc = subprocess.run(f"python {script_name}", shell=True, capture_output=True, text=True, timeout=240)
            ret, out = proc.returncode, proc.stdout + "\n" + proc.stderr

        update_job("running", "[STAGE 5/5] 📱 QA & Publisher AI syncing Android Gallery...")
        after_files = set(os.listdir(DL_DIR))
        new_files = [f for f in (after_files - before_files) if not f.endswith(".html")]
        media_tags = ""
        for nf in new_files:
            pass
            if nf.lower().endswith((".mp4", ".webm", ".mkv")):
                media_tags += f"\n[VIDEO_FILE:{nf}]"
            else:
                media_tags += f"\n[DOWNLOAD_FILE:{nf}]"
                
        pass
        report = ask_ai("Agents 19-20 (Cyber-Security Guard, QA Inspector & Publisher AI)", f"Order: {order}\nStatus: {ret}\nNew Files: {new_files}\nLogs: {out[-800:]}\nWrite a polished, helpful Bengali summary confirming completion.")
        update_job("completed", "✅ Completed by 20-Agent Mega Studio", report + media_tags)
    except Exception as e:
        update_job("failed", "❌ Error", str(e))
    finally:
        conn.close()

def background_worker():
    # Auto-start Free Public Tunnel & save live URL
    def run_tunnel():
        try:
            p = subprocess.Popen(["cloudflared", "tunnel", "--protocol", "http2", "--url", "http://127.0.0.1:5000"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in p.stdout:
                m = re.search(r'(https://[a-zA-Z0-9.-]+\.trycloudflare\.com)', line)
                if m:
                    set_setting("public_url", m.group(1))
        except:
            pass
    threading.Thread(target=run_tunnel, daemon=True).start()

    conn = sqlite3.connect(DB_FILE, timeout=30)
    stuck = conn.execute("SELECT id, prompt FROM jobs WHERE status='running'").fetchall()
    conn.close()
    for jid, prm in stuck:
        threading.Thread(target=execute_job_thread, args=(jid, prm), daemon=True).start()
        
    while True:
        now_str = datetime.now().strftime("%H:%M")
        conn = sqlite3.connect(DB_FILE, timeout=30)
        tasks = conn.execute("SELECT id, user, task_prompt, platform FROM schedules WHERE run_time=? AND status='pending'", (now_str,)).fetchall()
        for sid, usr, tprm, plat in tasks:
            conn.execute("UPDATE schedules SET status='triggered' WHERE id=?", (sid,))
            full_prompt = f"[Scheduled {plat} Automation at {now_str}] {tprm}"
            cur = conn.execute("INSERT INTO jobs (user, prompt, status, progress, result, created_at) VALUES (?, ?, 'running', 'Starting scheduled task...', '', ?)", (usr, full_prompt, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            jid = cur.lastrowid
            conn.commit()
            threading.Thread(target=execute_job_thread, args=(jid, full_prompt), daemon=True).start()
        tg_row = conn.execute("SELECT api_token, extra_info FROM connected_apps WHERE app_name='Telegram'").fetchone()
        if tg_row and tg_row[0] and ":" in tg_row[0]:
            try:
                tg_tok = tg_row[0].strip()
                last_upd = int(get_setting("tg_offset") or 0)
                upds = requests.get(f"https://api.telegram.org/bot{tg_tok}/getUpdates?offset={last_upd+1}&timeout=2", timeout=5).json()
                for u in upds.get("result", []):
                    set_setting("tg_offset", str(u["update_id"]))
                    msg_obj = u.get("message", {})
                    txt_cmd = msg_obj.get("text", "").strip()
                    chat_id = str(msg_obj.get("chat", {}).get("id", ""))
                    if txt_cmd and chat_id:
                        requests.post(f"https://api.telegram.org/bot{tg_tok}/sendMessage", json={"chat_id": chat_id, "text": f"🤖 NexaCrew AI Started: '{txt_cmd}'"}, timeout=5)
                        cur = conn.execute("INSERT INTO jobs (user, prompt, status, progress, result, created_at) VALUES ('admin', ?, 'running', '📱 Telegram Remote Task...', '', ?)", (txt_cmd, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                        jid = cur.lastrowid
                        conn.commit()
                        threading.Thread(target=execute_job_thread, args=(jid, txt_cmd), daemon=True).start()
            except:
                pass
                # Auto-Scan bKash/Nagad incoming payment SMS via Termux-API
        try:
            sms_out = subprocess.check_output("termux-sms-list -l 5", shell=True, text=True, timeout=5)
            sms_list = json.loads(sms_out)
            for s in sms_list:
                body = s.get("body", "")
                if ("TrxID" in body or "TxnID" in body) and ("received" in body.lower() or "cash in" in body.lower() or "tk" in body.lower()):
                    tm = re.search(r'(?:TrxID|TxnID)[:\s]+([A-Z0-9]{8,12})', body, re.I)
                    if tm:
                        tid = tm.group(1).upper()
                        conn.execute("INSERT OR IGNORE INTO verified_sms VALUES (?, 'Verified', ?)", (tid, body))
                        # If a client already submitted this TrxID, auto-issue coupon & upgrade to VIP immediately!
                        req_row = conn.execute("SELECT id, user FROM payment_requests WHERE trx_id=? AND status='pending'", (tid,)).fetchone()
                        if req_row:
                            auto_cp = "VIP-" + secrets.token_hex(3).upper()
                            conn.execute("UPDATE payment_requests SET status='approved', coupon_given=? WHERE id=?", (auto_cp, req_row[0]))
                            conn.execute("UPDATE users SET role='vip' WHERE username=?", (req_row[1],))
            conn.commit()
        except:
            pass

        conn.close()
        time.sleep(20)

threading.Thread(target=background_worker, daemon=True).start()

PREMIUM_UI = """<!DOCTYPE html>
<html lang="bn">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>NexaCrew AI — Apex Infinity V15.0</title>
<style>
    :root { --accent: {{ theme_color }}; --accent2: #ec4899; --accent3: #06b6d4; --bg: #050508; --sidebar: rgba(12, 12, 18, 0.96); --glass: rgba(20, 20, 30, 0.78); --border: rgba(255, 255, 255, 0.12); --text: #f8fafc; }
  * { box-sizing: border-box; max-width: 100%; scrollbar-width: thin; scrollbar-color: #3f3f46 transparent; }
  body { margin:0; font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif; background: radial-gradient(circle at 15% 15%, rgba(99,102,241,0.22) 0%, transparent 40%), radial-gradient(circle at 85% 80%, rgba(236,72,153,0.18) 0%, transparent 40%), #050508; color: var(--text); display:flex; height:100vh; overflow:hidden; }
  
  /* Glass Sidebar */
  .sidebar { width:270px; background: var(--sidebar); backdrop-filter: blur(16px); border-right:1px solid var(--border); display:flex; flex-direction:column; transition:0.3s cubic-bezier(0.4, 0, 0.2, 1); z-index:100; }
  .side-header { padding:18px; display:flex; align-items:center; justify-content:space-between; border-bottom:1px solid var(--border); }
  .brand { display:flex; align-items:center; gap:10px; font-weight:700; font-size:18px; background: linear-gradient(90deg, #fff, #a5b4fc); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
  .new-btn { margin:14px; padding:11px 14px; background: linear-gradient(135deg, var(--accent), var(--accent2)); border:none; color:#fff; border-radius:10px; cursor:pointer; font-weight:600; font-size:14px; box-shadow: 0 4px 15px rgba(99, 102, 241, 0.35); transition:0.2s; }
  .new-btn:hover { transform: translateY(-1px); box-shadow: 0 6px 20px rgba(99, 102, 241, 0.5); }
  
  .nav-links { padding:0 12px; display:flex; flex-direction:column; gap:5px; }
  .nav-item { padding:11px 14px; border-radius:10px; color:#a1a1aa; font-size:14px; font-weight:500; cursor:pointer; display:flex; align-items:center; gap:10px; transition:0.2s; }
  .nav-item:hover, .nav-item.active { background: rgba(255,255,255,0.08); color:#fff; }
  
  .history-title { padding:16px 18px 6px; font-size:11px; text-transform:uppercase; color:#71717a; letter-spacing:1px; font-weight:600; }
  .history-list { flex:1; overflow-y:auto; padding:0 12px; }
  .hist-item { padding:9px 12px; font-size:13px; color:#a1a1aa; border-radius:8px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; margin-bottom:3px; border:1px solid transparent; }
  .hist-item:hover { background:rgba(255,255,255,0.04); border-color:var(--border); color:#fff; }
  
  .side-footer { padding:14px 18px; border-top:1px solid var(--border); font-size:13px; display:flex; justify-content:space-between; align-items:center; background:rgba(0,0,0,0.3); }

  /* Main Area */
  .main { flex:1; display:flex; flex-direction:column; height:100vh; position:relative; }
  .topbar { padding:12px 20px; border-bottom:1px solid var(--border); display:flex; align-items:center; justify-content:space-between; background:rgba(9,9,11,0.7); backdrop-filter:blur(12px); z-index:10; }
  .menu-btn { display:none; background:none; border:none; color:#fff; font-size:22px; cursor:pointer; }
  .status-pill { background: rgba(99, 102, 241, 0.15); border:1px solid rgba(99, 102, 241, 0.4); padding:5px 12px; border-radius:20px; font-size:12px; color:#a5b4fc; display:flex; align-items:center; gap:6px; }
  .dot { width:8px; height:8px; border-radius:50%; background:#22c55e; box-shadow:0 0 8px #22c55e; }
  
  .chat-scroll { flex:1; overflow-y:auto; padding:24px 16px 230px; }
  .container { max-width:800px; margin:0 auto; }
  
  /* Hero Welcome & Quick Chips */
  .hero { text-align:center; margin:30px auto 35px; }
  .hero h1 { font-size:28px; font-weight:700; margin:12px 0 8px; background: linear-gradient(90deg, #fff, #c7d2fe, #fbcfe8); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
  .hero p { color:#a1a1aa; font-size:14px; margin-bottom:22px; }
  .chips { display:flex; flex-wrap:wrap; justify-content:center; gap:10px; }
  .chip { background: var(--glass); border:1px solid var(--border); padding:9px 14px; border-radius:20px; font-size:13px; color:#e4e4e7; cursor:pointer; transition:0.2s; }
  .chip:hover { border-color: var(--accent); background: rgba(99,102,241,0.15); transform:translateY(-2px); }

  /* Live 12-Agent Matrix */
  .agent-bar { display:flex; flex-wrap:wrap; gap:6px; margin-bottom:14px; padding:10px; background:rgba(0,0,0,0.35); border-radius:10px; border:1px solid var(--border); }
  .ag-badge { font-size:11px; padding:3px 8px; border-radius:6px; background:rgba(255,255,255,0.05); color:#a1a1aa; }
  .ag-badge.active { background:rgba(99,102,241,0.25); color:#a5b4fc; border:1px solid rgba(99,102,241,0.5); }

  /* Chat Bubbles */
  .msg-group { margin-bottom:28px; animation: fadeIn 0.3s ease; }
  @keyframes fadeIn { from { opacity:0; transform:translateY(8px); } to { opacity:1; transform:translateY(0); } }
  .user-bubble { background: linear-gradient(135deg, rgba(99,102,241,0.25), rgba(236,72,153,0.2)); border: 1px solid rgba(129,140,248,0.35); border:1px solid var(--border); padding:13px 18px; border-radius:18px 18px 4px 18px; max-width:85%; margin-left:auto; font-size:14px; line-height:1.55; color:#fff; box-shadow:0 4px 15px rgba(0,0,0,0.25); }
  .ai-bubble { display:flex; gap:14px; margin-top:14px; align-items:flex-start; }
  .ai-avatar { width:34px; height:34px; border-radius:10px; background: linear-gradient(135deg, var(--accent), var(--accent2)); color:#fff; display:flex; align-items:center; justify-content:center; font-weight:bold; font-size:14px; flex-shrink:0; box-shadow:0 4px 12px rgba(99,102,241,0.4); }
  .ai-card { flex:1; font-size:14px; line-height:1.65; color:#e4e4e7; background: var(--glass); backdrop-filter:blur(12px); padding:16px 20px; border-radius:4px 18px 18px 18px; border:1px solid var(--border); box-shadow: 0 8px 32px rgba(99, 102, 241, 0.15), inset 0 1px 0 rgba(255,255,255,0.1); }
  .stage-tag { display:inline-block; font-size:12px; color:#818cf8; background:rgba(99,102,241,0.12); padding:4px 10px; border-radius:6px; margin-bottom:10px; font-weight:600; }
    pre { white-space: pre-wrap; word-wrap: break-word; overflow-wrap: break-word; word-break: break-word; font-family: inherit; margin: 0; }
  .main, .chat-scroll, .container, .ai-card, .user-bubble { max-width: 100%; overflow-x: hidden; word-wrap: break-word; }
  .ai-card { min-width: 0; }

  /* Floating Input Box */
  .input-dock { position:fixed; bottom:12px; left:0; right:0; background:linear-gradient(transparent, #09090b 30%); padding:16px; }
  .input-box { max-width:800px; margin:0 auto; background: rgba(24, 24, 30, 0.92); backdrop-filter:blur(16px); border:1px solid rgba(255,255,255,0.15); border-radius:18px; padding:12px 16px; box-shadow:0 10px 40px rgba(0,0,0,0.6); }
  .input-box textarea { font-size:16px !important; width:100%; background:transparent; border:none; color:#fff; font-size:14px; resize:none; outline:none; font-family:inherit; max-height:120px; }
  .input-actions { display:flex; justify-content:space-between; align-items:center; margin-top:8px; padding-top:8px; border-top:1px solid rgba(255,255,255,0.06); }
  .magic-btn { background:rgba(255,255,255,0.07); color:#d4d4d8; border:1px solid var(--border); padding:6px 12px; border-radius:8px; font-size:12px; cursor:pointer; }
  .magic-btn:hover { background:rgba(255,255,255,0.15); color:#fff; }
  .send-btn { background: linear-gradient(135deg, var(--accent), var(--accent2)); color:#fff; border:none; padding:8px 18px; border-radius:10px; cursor:pointer; font-weight:600; font-size:14px; }

  /* Glass Panels */
  .panel { max-width:800px; margin:0 auto 20px; background: var(--glass); backdrop-filter:blur(12px); padding:22px; border-radius:16px; border:1px solid var(--border); }
  .panel h3 { margin-top:0; font-size:18px; color:#fff; }
  .panel input, .panel select, .panel textarea { width:100%; padding:11px 14px; margin:6px 0 14px; background:rgba(9,9,11,0.8); border:1px solid var(--border); color:#fff; border-radius:10px; font-size:14px; }
  .btn-primary { background: linear-gradient(135deg, var(--accent), var(--accent2)); color:#fff; border:none; padding:10px 18px; border-radius:10px; cursor:pointer; font-weight:600; font-size:14px; }
  .btn-del { background:rgba(239,68,68,0.2); color:#f87171; border:1px solid rgba(239,68,68,0.4); padding:5px 10px; border-radius:6px; font-size:12px; cursor:pointer; }
  table { width:100%; border-collapse:collapse; font-size:13px; margin-top:10px; }
  th, td { padding:10px; text-align:left; border-bottom:1px solid var(--border); }

  @media (max-width: 768px) {
    .sidebar { position:fixed; left:-280px; height:100%; }
    .sidebar.open { left:0; }
    .menu-btn { display:block; }
  }
</style>
</head>
<body>
<canvas id="neural-bg" style="position:fixed;top:0;left:0;width:100%;height:100%;z-index:0;pointer-events:none;opacity:0.45;"></canvas>

<div class="sidebar" id="sidebar">
  <div class="side-header">
    <div class="brand">{{ logo_svg|safe }} <span>NexaCrew AI</span></div>
    <button onclick="toggleSidebar()" style="background:none;border:none;color:#888;font-size:18px;cursor:pointer;">✕</button>
  </div>
  <button class="new-btn" onclick="startNewChat()">＋ New Chat</button>
  <div class="nav-links">
    <div class="nav-item active" id="nav-chat" onclick="switchView('chat')">✨ AI Production Studio</div>
    <div class="nav-item" id="nav-bots" onclick="switchView('bots')">🤖 Custom AI Bots</div>
    <div class="nav-item" id="nav-stats" onclick="switchView('stats')">📊 Analytics & Health</div>
    <div class="nav-item" id="nav-editor" onclick="switchView('editor')">🎞️ Pro Photo/Video Editor</div>
    <div class="nav-item" id="nav-vault" onclick="switchView('vault')">📁 Studio File Vault</div>
    <div class="nav-item" id="nav-apps" onclick="switchView('apps')">🔌 App & Social Hub</div>
    <div class="nav-item" id="nav-sched" onclick="switchView('sched')">⏰ Auto-Scheduler</div>
    <div class="nav-item" id="nav-set" onclick="switchView('set')">🛡️ Admin, Memory & UI</div>
  </div>
  <div class="history-title" style="display:flex; justify-content:space-between; align-items:center;"><span>Project History</span><a href="/clear_history" style="color:#f87171; text-decoration:none; font-size:10px;">Clear</a></div>
  <div class="history-list" id="sidebar-history-list">
    {% for j in jobs %}
      <div class="hist-item" style="cursor:pointer;" onclick="loadHistoryChat({{ j[0] }})">💬 {{ j[2] }}</div>
    {% endfor %}
  </div>
  <div class="side-footer">
    <span>👤 {{ user }}</span>
    <a href="/logout" style="color:#f87171; text-decoration:none; font-weight:600;">Log out</a>
  </div>
</div>

<div class="main">
  <div class="topbar">
    <div style="display:flex; align-items:center; gap:10px;">
      <button class="menu-btn" onclick="toggleSidebar()">☰</button>
      <select id="engine-mode" style="background:rgba(99,102,241,0.18); border:1px solid rgba(99,102,241,0.45); color:#c7d2fe; padding:5px 10px; border-radius:20px; font-size:12px; width:auto; margin:0; outline:none;">
        <option value="auto">🤖 Auto Smart (20-AI)</option>
        <option value="deep">🧠 Deep Thinker (Pro)</option>
        <option value="studio">🎬 Force 20-AI Studio</option>
      </select>
    </div>
    <div style="display:flex; align-items:center; gap:8px;">
      <button type="button" id="auto-tts-btn" onclick="toggleAutoTTS()" class="magic-btn" style="padding:4px 10px; font-size:11px; border-radius:20px;">🔇 Auto-Voice: OFF</button>
      <span style="font-size:12px; color:#a1a1aa; font-weight:500;">
        {% if role == 'client' %}Quota: {{ remaining }}{% else %}👑 Admin{% endif %}
      </span>
    </div>
  </div>

  <!-- VIEW 1: STUDIO CHAT -->
  <div class="chat-scroll" id="view-chat">
    <div class="container">
      <div class="hero">
        {{ logo_svg|safe }}
        <h1>What shall we create today?</h1>
        <p>২০টি বিশেষজ্ঞ AI এজেন্ট ৩ডি ভিডিও, গেম, অ্যাপ ও সোশ্যাল অটোমেশনের জন্য প্রস্তুত</p>
        <div class="chips">
          <div class="chip" onclick="fillPrompt('এই ভিডিও লিংকটি ডাউনলোড করে গ্যালারিতে সেভ করো: ')">📥 Download Any Video</div>
          <div class="chip" onclick="fillPrompt('১৫ সেকেন্ডের একটি সিনেমাটিক ৩ডি কার্টুন ভিডিও বানাও গভীর ভয়েস ইফেক্টসহ')">🎬 3D Cinema Video</div>
          <div class="chip" onclick="fillPrompt('একটি ফুল-স্ক্রিন মোবাইল অ্যাকশন গেম বানিয়ে HTML সেভ করো')">🎮 Pro Mobile Game</div>
          <div class="chip" onclick="fillPrompt('একটি সম্পূর্ণ ই-কমার্স ওয়েবসাইট বানিয়ে HTML সেভ করো')">🛒 E-Commerce Web</div>
        </div>
      </div>
    </div>

    <div class="input-dock">
      <div style="max-width:800px; margin:0 auto 8px; display:flex; gap:6px; overflow-x:auto; padding-bottom:2px;">
        <button type="button" class="chip" style="padding:5px 11px; font-size:11px; white-space:nowrap;" onclick="fillPrompt('একটি দারুণ মোবাইল টাচ কন্ট্রোল স্পেস শুটার গেম বানিয়ে HTML সেভ করো')">🎮 Make Game</button>
        <button type="button" class="chip" style="padding:5px 11px; font-size:11px; white-space:nowrap;" onclick="fillPrompt('একটি আধুনিক To-Do এবং খরচ হিসাব রাখার মোবাইল অ্যাপ বানিয়ে HTML সেভ করো')">📱 Make App</button>
        <button type="button" class="chip" style="padding:5px 11px; font-size:11px; white-space:nowrap;" onclick="fillPrompt('একটি প্রিমিয়াম পোর্টফোলিও ওয়েবসাইট বানিয়ে HTML সেভ করো')">🌐 Make Website</button>
        <button type="button" class="chip" style="padding:5px 11px; font-size:11px; white-space:nowrap;" onclick="fillPrompt('১৫ সেকেন্ডের একটি মজার ৩ডি কার্টুন ভিডিও বানাও ছেলে কণ্ঠে')">🎬 3D Video</button>
        <button type="button" class="chip" style="padding:5px 11px; font-size:11px; white-space:nowrap;" onclick="fillPrompt('ইউটিউবের জন্য একটি আকর্ষণীয় HD থাম্বনেইল ছবি বানিয়ে PNG সেভ করো')">🖼️ Thumbnail</button>
      </div>
      <form class="input-box" id="chat-form" onsubmit="return false;" enctype="multipart/form-data">
        <textarea id="prompt-input" name="prompt" rows="2" placeholder="মুখে বলুন, ফাইল দিন বা লিখুন (যেমন: এই ভিডিও এডিট করো / পোর্টফোলিও ওয়েবসাইট বানাও)..." required></textarea>
        <div class="input-actions" style="display:flex; justify-content:space-between; align-items:center; gap:4px; flex-wrap:nowrap;">
          <div style="display:flex; gap:4px; align-items:center; flex-shrink:1; overflow:hidden;">
            <label class="magic-btn" style="cursor:pointer; margin:0; padding:6px 8px; font-size:11px; white-space:nowrap;">📎 File <input type="file" name="media_file" style="display:none;" onchange="document.getElementById('file-tag').innerText='📎'+this.files[0].name"></label>
            <button type="button" class="magic-btn" id="mic-btn" onclick="startVoice()" style="padding:6px 8px; font-size:11px; white-space:nowrap;">🎤 Voice</button>
            <button type="button" class="magic-btn" onclick="enhancePrompt()" style="padding:6px 8px; font-size:11px; white-space:nowrap;">🪄 AI</button>
          </div>
          <span id="file-tag" style="font-size:10px; color:#a5b4fc; max-width:55px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;"></span>
          <button type="button" onclick="sendAjax()" class="send-btn" style="padding:7px 14px; font-size:13px; white-space:nowrap; flex-shrink:0;">Send ↑</button>
        </div>
      </form>
    </div>
  </div>

  <!-- VIEW: ANALYTICS & SYSTEM HEALTH -->
  <div class="chat-scroll" id="view-stats" style="display:none;">
    <div class="container">
      <div class="panel">
        <div style="background:rgba(16,185,129,0.12); border:1px solid rgba(16,185,129,0.4); border-radius:12px; padding:14px; margin-bottom:16px;">
          <div style="font-size:12px; color:#6ee7b7; font-weight:bold;">🌍 FREE LIVE PUBLIC WEBSITE LINK (SHARE WITH CLIENTS):</div>
          <div style="display:flex; gap:8px; align-items:center; margin-top:8px; flex-wrap:wrap;">
            <input type="text" id="pub-link" value="{{ public_url }}" readonly style="margin:0; flex:1; min-width:180px; font-size:13px; color:#fff;">
            <button type="button" class="btn-primary" style="padding:8px 14px; font-size:12px;" onclick="navigator.clipboard.writeText(document.getElementById('pub-link').value); this.innerText='✅ Copied!';">📋 Copy Link</button>
          </div>
        </div>
        <h3>📡 OMNIVERSE Live Cyber-Radar & System Telemetry</h3>
        <div style="background:rgba(0,0,0,0.5); border:1px solid rgba(99,102,241,0.4); border-radius:12px; padding:14px; margin-bottom:14px; display:flex; justify-content:space-around; text-align:center;">
          <div><div style="font-size:11px;color:#a1a1aa;">NEURAL CORE</div><div id="tel-cpu" style="font-size:20px;font-weight:bold;color:#22c55e;">24% LOAD</div></div>
          <div><div style="font-size:11px;color:#a1a1aa;">SWARM MATRIX</div><div style="font-size:20px;font-weight:bold;color:#818cf8;">20 ONLINE</div></div>
          <div><div style="font-size:11px;color:#a1a1aa;">SHIELD STATUS</div><div style="font-size:20px;font-weight:bold;color:#ec4899;">ARMED 🛡️</div></div>
        </div>
        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(140px, 1fr)); gap:12px; margin-top:15px;">
          <div style="background:rgba(99,102,241,0.15); padding:16px; border-radius:12px; border:1px solid rgba(99,102,241,0.3);">
            <div style="font-size:12px; color:#a5b4fc;">Active Mega AI Agents</div>
            <div style="font-size:24px; font-weight:bold; margin-top:4px;">20 / 20 🟢</div>
          </div>
          <div style="background:rgba(16,185,129,0.15); padding:16px; border-radius:12px; border:1px solid rgba(16,185,129,0.3);">
            <div style="font-size:12px; color:#6ee7b7;">API Key Pool</div>
            <div style="font-size:24px; font-weight:bold; margin-top:4px;">4 Keys ⚡</div>
          </div>
          <div style="background:rgba(236,72,153,0.15); padding:16px; border-radius:12px; border:1px solid rgba(236,72,153,0.3);">
            <div style="font-size:12px; color:#f9a8d4;">Studio Vault Files</div>
            <div style="font-size:24px; font-weight:bold; margin-top:4px;">{{ vault_files|length }} Files</div>
          </div>
        </div>
        <div style="margin-top:18px; padding:14px; background:rgba(0,0,0,0.35); border-radius:10px; border:1px solid var(--border);">
          <strong style="color:#f87171;">▶️ YouTube Channel Connection:</strong>
          <p style="margin:6px 0 0; font-size:13px; color:#e4e4e7;">{{ yt_status }}</p>
        </div>
      </div>
    </div>
  </div>

  <!-- VIEW: CUSTOM AI BOTS -->
  <div class="chat-scroll" id="view-bots" style="display:none;">
    <div class="container">
      <div class="panel">
        <h3>🤖 আপনার নিজের কাস্টম AI বট তৈরি করুন</h3>
        <form method="POST" action="/create_bot">
          <input type="text" name="bot_name" placeholder="বটের নাম (যেমন: 🎮 Game Maker Bot বা 📱 TikTok Viral Bot)" required>
          <input type="text" name="system_role" placeholder="বটটি কী কাজ করবে তার বর্ণনা দিন..." required>
          <input type="text" name="sample_prompt" placeholder="১-ক্লিক অটো কমান্ড লিখুন..." required>
          <button type="submit" class="btn-primary">✨ Create Custom Bot</button>
        </form>
      </div>
      <div class="panel">
        <h3>⚡ আপনার তৈরি বটসমূহ (১ ক্লিকে চালান)</h3>
        {% for b in bots %}
          <div style="padding:14px; background:rgba(0,0,0,0.3); border-radius:12px; border:1px solid var(--border); margin-bottom:10px; display:flex; justify-content:space-between; align-items:center; gap:10px;">
            <div>
              <strong>{{ b[1] }}</strong>
              <p style="margin:4px 0 0; font-size:12px; color:#a1a1aa;">{{ b[2] }}</p>
            </div>
            <button type="button" class="btn-primary" data-prm="{{ b[3] }}" onclick="fillPrompt(this.getAttribute('data-prm')); switchView('chat');">Run ▶️</button>
          </div>
        {% endfor %}
      </div>
    </div>
  </div>

  <!-- VIEW: PRO PHOTO & VIDEO EDITOR STUDIO -->
  <div class="chat-scroll" id="view-editor" style="display:none;">
    <div class="container">
      <div class="panel">
        <h3>🎞️ Pro Photo & Video Editing Studio (1-Click FFmpeg & PIL)</h3>
        <p style="font-size:13px; color:#a1a1aa;">আপনার ফোনের যেকোনো ছবি বা ভিডিও সিলেক্ট করে নিচের প্রো-ইফেক্ট দিন—সাথে সাথে এডিট হয়ে গ্যালারিতে সেভ হবে:</p>
        <form method="POST" action="/pro_edit_media" enctype="multipart/form-data">
          <label>ছবি বা ভিডিও ফাইল বাছাই করুন:</label>
          <input type="file" name="edit_file" accept="image/*,video/*" required>
          <label>এডিটিং ইফেক্ট সিলেক্ট করুন:</label>
          <select name="edit_action">
            <option value="cinema">🎬 Cinematic Color Grading & HDR Boost (Photo/Video)</option>
            <option value="bright">✨ HD Clarity, Brightness & Sharpness Boost (Photo)</option>
            <option value="speed2x">⚡ 2x Fast-Motion & Audio Sync (Video)</option>
            <option value="slowmo">🐢 0.5x Smooth Slow-Motion (Video)</option>
            <option value="trim15">✂️ Auto-Trim First 15s for Shorts/TikTok (Video)</option>
          </select>
          <button type="submit" class="btn-primary">🪄 Apply Pro Edit & Save</button>
        </form>
      </div>
    </div>
  </div>

  <!-- VIEW: STUDIO FILE VAULT -->
  <div class="chat-scroll" id="view-vault" style="display:none;">
    <div class="container">
      <div class="panel">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:12px;">
          <h3 style="margin:0;">📁 Studio File Vault</h3>
          {% if role == 'admin' %}<a href="/export_vault_zip"><button type="button" class="btn-primary" style="padding:7px 14px; font-size:12px;">📦 Export All as ZIP</button></a>{% endif %}
        </div>
        {% if not vault_files %}<p style="color:#888;">এখনো কোনো ফাইল তৈরি হয়নি।</p>{% endif %}
        {% for vf in vault_files %}
          <div style="padding:12px; border-bottom:1px solid var(--border); display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
            <div style="width:100%;">
              <strong style="font-size:14px;">📄 {{ vf }}</strong>
              {% if vf.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')) %}
                <img src="/files/{{ vf }}" style="width:100%; max-height:220px; object-fit:contain; border-radius:8px; margin-top:8px; background:#000;">
              {% elif vf.lower().endswith(('.mp4', '.webm', '.mkv')) %}
                <video controls src="/files/{{ vf }}" style="width:100%; max-height:220px; border-radius:8px; margin-top:8px; background:#000;"></video>
              {% endif %}
            </div>
            <div style="display:flex; gap:6px;">
              <a href="/files/{{ vf }}" target="_blank"><button type="button" class="magic-btn">👁️ Open</button></a>
              <a href="/files/{{ vf }}" download><button type="button" class="btn-primary" style="padding:6px 12px; font-size:12px;">⬇️ Download</button></a>
              {% if role == 'admin' %}<a href="/delete_vault_file/{{ vf }}"><button type="button" class="btn-del">Delete</button></a>{% endif %}
            </div>
          </div>
        {% endfor %}
      </div>
    </div>
  </div>

  <!-- VIEW 2: APP HUB -->
  <div class="chat-scroll" id="view-apps" style="display:none;">
    <div class="container">
      <div class="panel">
        <h3>➕ নতুন যেকোনো অ্যাপ কানেক্ট করুন</h3>
        <form method="POST" action="/add_app">
          <input type="text" name="app_name" placeholder="অ্যাপের নাম (যেমন: Telegram, WhatsApp, YouTube, TikTok, Instagram)" required>
          <input type="text" name="api_token" placeholder="API Key / Access Token দিন">
          <input type="text" name="endpoint_url" placeholder="API URL বা Webhook URL (ঐচ্ছিক)">
          <input type="text" name="extra_info" placeholder="Channel ID / Chat ID / Handle">
          <button type="submit" class="btn-primary">🔗 Connect App</button>
        </form>
      </div>
      <div class="panel">
        <h3>📖 ১-মিনিটে YouTube, TikTok, Facebook ও সব অ্যাপ কানেক্ট গাইড</h3>
        <p style="font-size:13px; color:#a1a1aa; line-height:1.6; margin:0;">
          • <b>YouTube:</b> Google OAuth Playground থেকে <code>youtube.upload</code> টোকেন (<code>ya29...</code>) নিয়ে বসান।<br>
          • <b>Facebook Page:</b> Meta Graph API Explorer থেকে Page Access Token নিয়ে বসান।<br>
          • <b>TikTok:</b> TikTok Developer Portal থেকে Content Posting Access Token নিয়ে বসান।<br>
          • <b>Telegram / Discord:</b> <code>@BotFather</code> টোকেন বা Discord Webhook URL বসালেই অটো-মেসেজ চলবে।<br>
          • <b>অন্য যেকোনো অ্যাপ:</b> উপরের ফর্মে অ্যাপের নাম ও API/Webhook লিংক দিয়ে <b>Connect App</b> চাপুন।
        </p>
      </div>
      <div class="panel">
        <h3>📱 কানেক্ট করা সব অ্যাপ</h3>
        {% for a in apps %}
          <div style="padding:12px 0; border-bottom:1px solid var(--border);">
            <div style="display:flex; justify-content:space-between;">
              <strong>{{ a[1] }} <span style="font-size:12px; color:#818cf8;">({{ 'Connected ✅' if a[2] else 'Token Needed' }})</span></strong>
              <a href="/del_app/{{ a[0] }}"><button class="btn-del" type="button">Remove</button></a>
            </div>
            <form method="POST" action="/update_app/{{ a[0] }}" style="margin-top:8px;">
            <div style="display:flex; gap:6px; flex-wrap:wrap; margin-bottom:8px;">
              <input type="text" name="api_token" value="{{ a[2] }}" placeholder="চ্যানেলের নাম / @Username / Link দিন (Token লাগবে না)" style="margin:0; flex:1; min-width:140px;">
              <input type="text" name="extra_info" value="{{ a[4] }}" placeholder="@Handle / Chat ID / Link" style="margin:0; flex:1; min-width:130px;">
            </div>
            <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:center;">
              <button type="submit" class="btn-primary" style="padding:7px 14px; font-size:12px;">💾 Save</button>
              <a href="/test_app/{{ a[0] }}"><button type="button" class="magic-btn" style="padding:7px 11px; font-size:12px;">⚡ Test</button></a>
              <button type="button" class="magic-btn" style="padding:7px 11px; font-size:12px; border-color:#22c55e; color:#86efac;" onclick="fillPrompt('আমার কানেক্ট করা {{ a[1] }} অ্যাকাউন্টের লাইভ স্ট্যাটাস ও তথ্য দেখাও'); switchView('chat'); setTimeout(sendAjax, 300);">🚀 Run Live</button>
              {% if 'youtube' in a[1]|lower %}
                <a href="https://developers.google.com" target="_blank"><button type="button" class="magic-btn" style="padding:7px 11px; font-size:12px; border-color:#f87171; color:#fca5a5;">🔑 Get YT Token</button></a>
              {% elif 'facebook' in a[1]|lower or 'instagram' in a[1]|lower or 'whatsapp' in a[1]|lower %}
                <a href="https://developers.facebook.com" target="_blank"><button type="button" class="magic-btn" style="padding:7px 11px; font-size:12px; border-color:#60a5fa; color:#93c5fd;">🔑 Get Meta Token</button></a>
              {% elif 'tiktok' in a[1]|lower %}
                <a href="https://developers.tiktok.com" target="_blank"><button type="button" class="magic-btn" style="padding:7px 11px; font-size:12px; border-color:#f472b6; color:#fbcfe8;">🔑 Get TikTok Token</button></a>
              {% elif 'telegram' in a[1]|lower %}
                <a href="https://t.me/BotFather" target="_blank"><button type="button" class="magic-btn" style="padding:7px 11px; font-size:12px; border-color:#38bdf8; color:#bae6fd;">🔑 @BotFather</button></a>
              {% endif %}
            </div>
          </form>
          </div>
        {% endfor %}
      </div>
    </div>
  </div>

  <!-- VIEW 3: SCHEDULER -->
  <div class="chat-scroll" id="view-sched" style="display:none;">
    <div class="container">
      <div class="panel">
        <h3>⏰ নির্দিষ্ট সময়ে অটোমেশন শিডিউল</h3>
        <form method="POST" action="/schedule">
          <label>প্ল্যাটফর্ম সিলেক্ট করুন:</label>
          <select name="platform">
            {% for a in apps %}<option value="{{ a[1] }}">{{ a[1] }}</option>{% endfor %}
            <option value="All Connected Apps">All Connected Apps</option>
          </select>
          <label>সময় (24-Hour Format):</label>
          <input type="time" name="run_time" required>
          <label>নির্দিষ্ট সময়ে কী করবে:</label>
          <textarea name="task_prompt" rows="3" placeholder="যেমন: রাত ১২:০০ টায় মেসেজ পাঠাও / বিকেল ৫টায় ভিডিও বানিয়ে আপলোড করো" required></textarea>
          <button type="submit" class="btn-primary">⏱️ Save Schedule</button>
        </form>
      </div>
      <div class="panel">
        <h3>📅 সেভ করা শিডিউল</h3>
        {% for s in schedules %}
          <div style="padding:10px 0; border-bottom:1px solid var(--border);">
            <strong>[{{ s[4] }}] {{ s[2] }}</strong> — <span style="color:#818cf8;">{{ s[5] }}</span>
            <p style="margin:4px 0 0; font-size:13px; color:#a1a1aa;">{{ s[3] }}</p>
          </div>
        {% endfor %}
      </div>
    </div>
  </div>

  <!-- VIEW 4: ADMIN, MEMORY & UI -->
  <div class="chat-scroll" id="view-set" style="display:none;">
    <div class="container">
      {% if role == 'admin' %}
      <div class="panel">
        <h3>👥 ক্লায়েন্ট ম্যানেজমেন্ট প্যানেল (Admin Control)</h3>
        <table>
          <tr><th>User / Gmail</th><th>Role</th><th>Today Usage</th><th>Action</th></tr>
          {% for u in all_users %}
            <tr>
              <td>{{ u[0] }}</td>
              <td>{{ u[2]|upper }}</td>
              <td>{{ u[3] }}</td>
              <td>
                {% if u[0] != 'admin' %}
                  <a href="/toggle_vip/{{ u[0] }}"><button class="magic-btn" type="button">{{ 'Make Client' if u[2]=='vip' else 'Make VIP' }}</button></a>
                  <a href="/del_user/{{ u[0] }}"><button class="btn-del" type="button">Ban</button></a>
                {% else %}
                  <span style="color:#22c55e;">Master</span>
                {% endif %}
              </td>
            </tr>
          {% endfor %}
        </table>
      </div>

      <div class="panel">
        <h3>🧠 Permanent AI Memory</h3>
        <form method="POST" action="/add_memory">
          <input type="text" name="fact" placeholder="যা শেখাবেন আজীবন মনে রাখবে (যেমন: আমার ব্র্যান্ডের নাম NexaCrew)" required>
          <button type="submit" class="btn-primary">💾 Save Memory</button>
        </form>
      </div>
      {% endif %}

      <div class="panel">
        <h3>🎨 AI দিয়ে লোগো ও থিম পরিবর্তন</h3>
        <form method="POST" action="/ai_logo">
          <input type="text" name="logo_idea" placeholder="নতুন লোগোর আইডিয়া লিখুন..." required>
          <button type="submit" class="btn-primary">🪄 Generate AI Logo</button>
        </form>
        <form method="POST" action="/save_theme" style="margin-top:15px;">
          <label>থিম কালার:</label>
          <input type="color" name="theme_color" value="{{ theme_color }}" style="height:42px;">
          <button type="submit" class="btn-primary">Save Color</button>
        </form>
      </div>

      {% if role == 'admin' %}
      <div class="panel">
        <h3>💰 বিজনেস, লিমিট ও কুপন ম্যানেজার</h3>
        <form method="POST" action="/admin_business">
          <label>ফ্রি ক্লায়েন্টদের দৈনিক লিমিট (বর্তমান: {{ daily_limit }}):</label>
          <input type="number" name="daily_limit" value="{{ daily_limit }}" min="1" max="100">
          <label>আপনার বিকাশ/নগদ নম্বর:</label>
          <input type="text" name="bkash_number" value="{{ bkash_number }}" placeholder="017XXXXXXXX">
          <label>নতুন VIP কুপন কোড বানান (যেমন: NEXAVIP50):</label>
          <input type="text" name="new_coupon" placeholder="কুপন কোড লিখুন">
          <button type="submit" class="btn-primary">💾 সেভ করুন</button>
        </form>
        <hr style="border-color:var(--border); margin:16px 0;">
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <span style="font-size:13px; color:#a1a1aa;">টেম্পোরারি ফাইল মুছে ফোন ফাস্ট রাখুন:</span>
          <a href="/clean_storage"><button type="button" class="magic-btn" style="border-color:#f59e0b; color:#fcd34d;">🧹 Clean Junk</button></a>
        </div>
      </div>
      {% else %}
      <div class="panel">
        <h3>👑 অটোমেটিক পেমেন্ট ও VIP সার্ভিস</h3>
        <p style="font-size:13px; color:#a1a1aa;">অ্যাডমিনের বিকাশ/নগদ নম্বরে (<b>{{ bkash_number }}</b>) টাকা পাঠিয়ে নিচে আপনার <b>Transaction ID (TrxID)</b> দিন—টাকা আসা মাত্র অটোমেটিক কুপন ও VIP চালু হয়ে যাবে:</p>
        <form method="POST" action="/submit_payment">
          <input type="text" name="sender_num" placeholder="যে নম্বর থেকে টাকা পাঠিয়েছেন (01XXXXXXXXX)" required>
          <input type="text" name="trx_id" placeholder="Transaction ID (TrxID) লিখুন" required>
          <button type="submit" class="btn-primary">✅ Verify & Auto-Get VIP</button>
        </form>
        <hr style="border-color:var(--border); margin:16px 0;">
        <h4>🎟️ আপনার কাছে VIP কুপন কোড থাকলে নিচে বসান:</h4>
        <form method="POST" action="/redeem_vip" style="display:flex; gap:8px; flex-wrap:wrap;">
          <input type="text" name="vip_code" placeholder="কুপন কোড লিখুন (যেমন: VIP-A1B2C3)" style="margin:0; flex:1; min-width:160px;" required>
          <button type="submit" class="btn-primary">🚀 Apply Coupon</button>
        </form>
        {% for pr in pay_reqs %}
          <div style="margin-top:10px; padding:10px; background:rgba(0,0,0,0.3); border-radius:8px; font-size:12px;">
            TrxID: <b>{{ pr[3] }}</b> | Status: <span style="color:#22c55e;">{{ pr[4]|upper }}</span> {% if pr[5] %}| Auto-Coupon: <b>{{ pr[5] }}</b>{% endif %}
          </div>
        {% endfor %}
      </div>
      {% endif %}

      {% if role == 'admin' %}
      <div class="panel">
        <h3>💳 ক্লায়েন্ট পেমেন্ট রিকোয়েস্ট ও অটো-কুপন লগ</h3>
        {% if not pay_reqs %}<p style="font-size:13px; color:#888;">এখনো কোনো পেমেন্ট রিকোয়েস্ট আসেনি।</p>{% endif %}
        {% for pr in pay_reqs %}
          <div style="padding:10px 0; border-bottom:1px solid var(--border); display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px; font-size:13px;">
            <div>
              <b>{{ pr[1] }}</b> ({{ pr[2] }}) • TrxID: <span style="color:#818cf8;">{{ pr[3] }}</span><br>
              <span style="font-size:11px; color:#a1a1aa;">Status: {{ pr[4]|upper }} {% if pr[5] %}| Coupon: {{ pr[5] }}{% endif %}</span>
            </div>
            {% if pr[4] == 'pending' %}
              <a href="/approve_payment/{{ pr[0] }}"><button type="button" class="btn-primary" style="padding:6px 12px; font-size:12px;">✅ Verify & Give Coupon</button></a>
            {% else %}
              <span style="color:#22c55e; font-weight:bold;">Auto-Issued ✅</span>
            {% endif %}
          </div>
        {% endfor %}
      </div>
      {% endif %}

      <div class="panel">
        <h3>🔐 পাসওয়ার্ড পরিবর্তন</h3>
        <form method="POST" action="/change_password">
          <input type="text" name="new_password" placeholder="নতুন পাসওয়ার্ড লিখুন" required>
          <button type="submit" class="btn-primary">🔑 Update Password</button>
        </form>
      </div>
    </div>
  </div>
</div>

<script>
var autoTTS = false;
function toggleAutoTTS() {
  autoTTS = !autoTTS;
  var b = document.getElementById('auto-tts-btn');
  if (b) {
    b.innerText = autoTTS ? '🔊 Auto-Voice: ON' : '🔇 Auto-Voice: OFF';
    b.style.borderColor = autoTTS ? '#22c55e' : 'rgba(255,255,255,0.1)';
  }
}

(function initNeuralBG() {
  var c = document.getElementById('neural-bg');
  if (!c) return;
  var ctx = c.getContext('2d');
  var w = c.width = window.innerWidth;
  var h = c.height = window.innerHeight;
  var pts = [];
  for (var i = 0; i < 38; i++) {
    pts.push({ x: Math.random()*w, y: Math.random()*h, vx: (Math.random()-0.5)*0.6, vy: (Math.random()-0.5)*0.6 });
  }
  function draw() {
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = '#818cf8';
    for (var i = 0; i < pts.length; i++) {
      var p = pts[i];
      p.x += p.vx; p.y += p.vy;
      if (p.x < 0 || p.x > w) p.vx *= -1;
      if (p.y < 0 || p.y > h) p.vy *= -1;
      ctx.beginPath(); ctx.arc(p.x, p.y, 1.8, 0, Math.PI*2); ctx.fill();
      for (var j = i+1; j < pts.length; j++) {
        var dx = p.x - pts[j].x, dy = p.y - pts[j].y, dist = Math.sqrt(dx*dx + dy*dy);
        if (dist < 110) {
          ctx.strokeStyle = 'rgba(99, 102, 241,' + (1 - dist/110)*0.35 + ')';
          ctx.lineWidth = 0.8;
          ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(pts[j].x, pts[j].y); ctx.stroke();
        }
      }
    }
    requestAnimationFrame(draw);
  }
  draw();
})();

async function loadHistoryChat(jid) {
  switchView('chat');
  var container = document.querySelector('#view-chat .container');
  if (!container) return;
  container.innerHTML = '<div style="text-align:center;padding:30px;color:#a1a1aa;">Loading chat...</div>';
  try {
    var r = await fetch('/api/history/' + jid);
    var jd = await r.json();
    if (jd.error) { container.innerHTML = '<p style="color:#f87171;">Chat not found.</p>'; return; }
    var safeP = jd.prompt.replace(/</g, '&lt;').replace(/>/g, '&gt;');
    var raw = jd.result || 'Processing...';
    var htmlOut = '<pre>' + raw + '</pre>';
    if (raw.indexOf('[VIDEO_FILE:') !== -1) {
      var p1 = raw.split('[VIDEO_FILE:');
      var vf = p1[1].split(']')[0];
      htmlOut = '<pre>' + p1[0] + '</pre><video controls style="width:100%;max-height:360px;border-radius:12px;margin-top:10px;background:#000;" src="/files/' + vf + '"></video><div style="margin-top:8px;"><a href="/files/' + vf + '" download><button class="btn-primary" type="button">⬇️ Download Video</button></a></div>';
    } else if (raw.indexOf('[IMAGE_FILE:') !== -1) {
            var pi = raw.split('[IMAGE_FILE:');
            var imf = pi[1].split(']')[0];
            htmlOut = '<pre>' + pi[0] + '</pre><img src="/files/' + imf + '" style="width:100%;max-height:380px;object-fit:contain;border-radius:12px;margin-top:10px;border:1px solid rgba(255,255,255,0.15);background:#000;"><div style="margin-top:8px;"><a href="/files/' + imf + '" download><button class="btn-primary" type="button">⬇️ Download HD Photo</button></a></div>';
          } else if (raw.indexOf('[IMAGE_FILE:') !== -1) {
            var pi = raw.split('[IMAGE_FILE:');
            var imf = pi[1].split(']')[0];
            htmlOut = '<pre>' + pi[0] + '</pre><img src="/files/' + imf + '" style="width:100%;max-height:380px;object-fit:contain;border-radius:12px;margin-top:10px;border:1px solid rgba(255,255,255,0.15);background:#000;"><div style="margin-top:8px;"><a href="/files/' + imf + '" download><button class="btn-primary" type="button">⬇️ Download HD Photo</button></a></div>';
          } else if (raw.indexOf('[WEB_FILE:') !== -1) {
      var p2 = raw.split('[WEB_FILE:');
      var wf = p2[1].split(']')[0];
      htmlOut = '<pre>' + p2[0] + '</pre><iframe src="/files/' + wf + '" style="width:100%;height:380px;border:1px solid rgba(255,255,255,0.15);border-radius:12px;margin-top:10px;background:#fff;"></iframe><div style="margin-top:8px;display:flex;gap:8px;"><a href="/files/' + wf + '" target="_blank"><button class="btn-primary" type="button">⛶ Fullscreen</button></a><a href="/view_code/' + wf + '"><button class="magic-btn" type="button">💻 Code</button></a></div>';
    }
    container.innerHTML =
      '<div class="msg-group">' +
        '<div class="user-bubble">' + safeP + '</div>' +
        '<div class="ai-bubble">' +
          '<div class="ai-avatar">N</div>' +
          '<div class="ai-card">' +
            '<div class="stage-tag">' + (jd.progress || '✅ Saved Chat') + '</div>' + htmlOut +
            '<div style="display:flex;gap:6px;justify-content:flex-end;margin-top:10px;">' +
              '<button type="button" class="magic-btn" onclick="speakText(this)">🔊 Listen</button>' +
              '<button type="button" class="magic-btn" onclick="saveNoteFile(this)">💾 Save</button>' +
              '<button type="button" class="magic-btn" onclick="copyText(this)">📋 Copy</button>' +
            '</div>' +
          '</div>' +
        '</div>' +
      '</div>';
  } catch (e) {}
}

function startNewChat() {
  switchView('chat');
  var container = document.querySelector('#view-chat .container');
  if (container) {
    container.innerHTML = '<div class="hero"><h1>New Studio Session ✨</h1><p>যেকোনো নতুন প্রজেক্ট, ভিডিও, গেম বা অ্যাপ কানেকশনের নির্দেশ দিন</p></div>';
  }
}
function toggleSidebar() {
  var sb = document.getElementById('sidebar');
  if (sb) sb.classList.toggle('open');
}

function switchView(v) {
  ['chat', 'editor', 'stats', 'bots', 'vault', 'apps', 'sched', 'set'].forEach(function(id) {
    var el = document.getElementById('view-' + id);
    var nav = document.getElementById('nav-' + id);
    if (el) el.style.display = (id === v) ? 'block' : 'none';
    if (nav) {
      if (id === v) nav.classList.add('active');
      else nav.classList.remove('active');
    }
  });
  var sb = document.getElementById('sidebar');
  if (sb) sb.classList.remove('open');
}

function fillPrompt(txt) {
  var box = document.getElementById('prompt-input');
  if (box) box.value = txt;
}

function enhancePrompt() {
  var box = document.getElementById('prompt-input');
  if (!box || !box.value.trim()) return;
  box.value = box.value.trim() + " — এটি একদম প্রফেশনাল স্টুডিও কোয়ালিটিতে, নিখুঁত ডিজাইন, স্মুথ অ্যানিমেশন এবং রিয়েল বাংলা কণ্ঠসহ তৈরি করো।";
}

async function saveNoteFile(btn) {
  var card = btn.closest('.ai-card');
  var pre = card ? card.querySelector('pre') : null;
  if (!pre) return;
  btn.innerText = '⏳...';
  try {
    var r = await fetch('/save_note', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({text: pre.innerText})
    });
    var d = await r.json();
    if (d.ok) {
      btn.innerText = '✅ Saved!';
      setTimeout(function() { btn.innerText = '💾 Save'; }, 2000);
    }
  } catch(e) { btn.innerText = '💾 Save'; }
}

function copyText(btn) {
  var card = btn.closest('.ai-card');
  var pre = card ? card.querySelector('pre') : null;
  if (pre && navigator.clipboard) {
    navigator.clipboard.writeText(pre.innerText);
    btn.innerText = '✅ Copied';
    setTimeout(function() { btn.innerText = '📋 Copy'; }, 2000);
  }
}

function speakText(btn) {
  if (!window.speechSynthesis) return;
  window.speechSynthesis.cancel();
  var card = btn.closest('.ai-card');
  var pre = card ? card.querySelector('pre') : null;
  if (!pre) return;
  var u = new SpeechSynthesisUtterance(pre.innerText);
  u.lang = 'bn-BD';
  btn.innerText = '🔊 Speaking...';
  u.onend = function() { btn.innerText = '🔊 Listen'; };
  window.speechSynthesis.speak(u);
}

function regenPrompt(btn) {
  var grp = btn.closest('.msg-group');
  var ub = grp ? grp.querySelector('.user-bubble') : null;
  if (ub) {
    document.getElementById('prompt-input').value = ub.innerText;
    sendAjax();
  }
}

function startVoice() {
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) { alert('আপনার ব্রাউজারে ভয়েস সাপোর্ট নেই, কিবোর্ডের মাইক ব্যবহার করুন।'); return; }
  var rec = new SR();
  rec.lang = 'bn-BD';
  var btn = document.getElementById('mic-btn');
  if (btn) btn.innerText = '🔴 Listening...';
  rec.onresult = function(e) {
    document.getElementById('prompt-input').value += e.results[0][0].transcript + ' ';
    if (btn) btn.innerText = '🎤 Voice';
  };
  rec.onerror = function() { if (btn) btn.innerText = '🎤 Voice'; };
  rec.start();
}

async function cancelJob(btn) {
  var grp = btn.closest('.msg-group');
  var jid = grp ? grp.getAttribute('data-jid') : null;
  if (jid) {
    await fetch('/api/cancel/' + jid);
    btn.innerText = 'Stopped';
  }
}
async function sendAjax(e) {
  if (e && e.preventDefault) e.preventDefault();
  var form = document.getElementById('chat-form');
  var inp = document.getElementById('prompt-input');
  if (!inp) return;
  var txt = inp.value.trim();
  if (!txt) return;

  var fd = new FormData(form);
  var modeSel = document.getElementById('engine-mode');
  if (modeSel && modeSel.value === 'deep') {
    fd.set('prompt', '[DEEP REASONING & DETAILED ANALYSIS] ' + txt);
  } else if (modeSel && modeSel.value === 'studio') {
    fd.set('prompt', 'বানাও (20-AI Studio): ' + txt);
  }
  inp.value = '';
  var ftag = document.getElementById('file-tag');
  if (ftag) ftag.innerText = '';

  var hero = document.querySelector('.hero');
  if (hero) hero.style.display = 'none';

  var container = document.querySelector('#view-chat .container');
  var uid = 'msg-' + Date.now();
  var safeTxt = txt.replace(/</g, '&lt;').replace(/>/g, '&gt;');

  container.insertAdjacentHTML('beforeend',
    '<div class="msg-group" id="' + uid + '">' +
      '<div class="user-bubble">' + safeTxt + '</div>' +
      '<div class="ai-bubble">' +
        '<div class="ai-avatar">N</div>' +
        '<div class="ai-card">' +
          '<div style="display:flex;justify-content:space-between;align-items:center;"><div class="stage-tag">⚡ Processing...</div><button type="button" class="btn-del" onclick="cancelJob(this)">🛑 Cancel</button></div>' +
          '<pre style="color:#a1a1aa;">অনুগ্রহ করে অপেক্ষা করুন...</pre>' +
        '</div>' +
      '</div>' +
    '</div>'
  );

  var sc = document.getElementById('view-chat');
  if (sc) sc.scrollTop = sc.scrollHeight;

  try {
    var res = await fetch('/api/send', { method: 'POST', body: fd });
    var data = await res.json();
    if (data.error) {
      document.querySelector('#' + uid + ' pre').innerText = data.error;
      return;
    }
    var jid = data.id;
    var mGrp = document.getElementById(uid); if(mGrp) mGrp.setAttribute('data-jid', jid);
    var hlist = document.getElementById('sidebar-history-list');
    if (hlist) {
      hlist.insertAdjacentHTML('afterbegin', '<div class="hist-item" style="cursor:pointer;" onclick="loadHistoryChat(' + jid + ')">💬 ' + safeTxt + '</div>');
    }
    var timer = setInterval(async function() {
      try {
        var jr = await fetch('/api/job/' + jid);
        var jd = await jr.json();
        var box = document.getElementById(uid);
        if (!box) { clearInterval(timer); return; }
        var tag = box.querySelector('.stage-tag');
        if (tag) tag.innerText = j(d && d.progress) ? d.progress : 'Working...';

        if (jd.status !== 'running') {
          clearInterval(timer);
          var raw = jd.result || 'Done';
          var htmlOut = '';
          if (raw.indexOf('[VIDEO_FILE:') !== -1) {
            var p1 = raw.split('[VIDEO_FILE:');
            var vf = p1[1].split(']')[0];
            htmlOut = '<pre>' + p1[0] + '</pre><video controls style="width:100%;max-height:360px;border-radius:12px;margin-top:10px;background:#000;" src="/files/' + vf + '"></video><div style="margin-top:8px;"><a href="/files/' + vf + '" download><button class="btn-primary" type="button">⬇️ Download Video</button></a></div>';
          } else if (raw.indexOf('[IMAGE_FILE:') !== -1) {
            var pi = raw.split('[IMAGE_FILE:');
            var imf = pi[1].split(']')[0];
            htmlOut = '<pre>' + pi[0] + '</pre><img src="/files/' + imf + '" style="width:100%;max-height:380px;object-fit:contain;border-radius:12px;margin-top:10px;border:1px solid rgba(255,255,255,0.15);background:#000;"><div style="margin-top:8px;"><a href="/files/' + imf + '" download><button class="btn-primary" type="button">⬇️ Download HD Photo</button></a></div>';
          } else if (raw.indexOf('[IMAGE_FILE:') !== -1) {
            var pi = raw.split('[IMAGE_FILE:');
            var imf = pi[1].split(']')[0];
            htmlOut = '<pre>' + pi[0] + '</pre><img src="/files/' + imf + '" style="width:100%;max-height:380px;object-fit:contain;border-radius:12px;margin-top:10px;border:1px solid rgba(255,255,255,0.15);background:#000;"><div style="margin-top:8px;"><a href="/files/' + imf + '" download><button class="btn-primary" type="button">⬇️ Download HD Photo</button></a></div>';
          } else if (raw.indexOf('[WEB_FILE:') !== -1) {
            var p2 = raw.split('[WEB_FILE:');
            var wf = p2[1].split(']')[0];
            htmlOut = '<pre>' + p2[0] + '</pre><iframe src="/files/' + wf + '" style="width:100%;height:380px;border:1px solid rgba(255,255,255,0.15);border-radius:12px;margin-top:10px;background:#fff;"></iframe><div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap;"><a href="/files/' + wf + '" target="_blank"><button class="btn-primary" type="button">⛶ Fullscreen App/Game</button></a><a href="/files/' + wf + '" download><button class="magic-btn" type="button">⬇️ Download App</button></a></div>';
          } else if (raw.indexOf('[DOWNLOAD_FILE:') !== -1) {
            var p3 = raw.split('[DOWNLOAD_FILE:');
            var df = p3[1].split(']')[0];
            htmlOut = '<pre>' + p3[0] + '</pre><div style="margin-top:8px;"><a href="/files/' + df + '" download><button class="btn-primary" type="button">⬇️ Download File</button></a></div>';
          } else {
            htmlOut = '<pre>' + raw + '</pre>';
          }
          box.querySelector('.ai-card').innerHTML =
            '<div class="stage-tag">' + jd.progress + '</div>' + htmlOut +
            '<div style="display:flex;gap:6px;justify-content:flex-end;margin-top:10px;">' +
              '<button type="button" class="magic-btn" onclick="speakText(this)">🔊 Listen</button>' +
              '<button type="button" class="magic-btn" onclick="regenPrompt(this)">🔄 Regenerate</button>' +
              '<button type="button" class="magic-btn" onclick="saveNoteFile(this)">💾 Save</button>' +
              '<button type="button" class="magic-btn" onclick="copyText(this)">📋 Copy</button>' +
            '</div>';
          if (sc) sc.scrollTop = sc.scrollHeight;
          if (autoTTS && window.speechSynthesis) {
            window.speechSynthesis.cancel();
            var sp = new SpeechSynthesisUtterance(raw.split('[')[0]);
            sp.lang = 'bn-BD';
            window.speechSynthesis.speak(sp);
          }
        }
      } catch (pollErr) {}
    }, 2500);
  } catch (err) {
    var preEl = document.querySelector('#' + uid + ' pre');
    if (preEl) preEl.innerText = 'Network error: ' + err;
  }
}

setInterval(async function() {
  try {
    var tr = await fetch('/api/telemetry');
    var td = await tr.json();
    var el = document.getElementById('tel-cpu');
    if (el && td.cpu) el.innerText = td.cpu + '% LOAD';
  } catch(e) {}
}, 5000);
window.addEventListener('load', function() {
  var sc = document.getElementById('view-chat');
  if (sc) sc.scrollTop = sc.scrollHeight;
});
</script>
</body>
</html>"""

AUTH_UI = """<!DOCTYPE html>
<html lang="bn">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>NexaCrew AI — Sign In</title>
<style>
  body { background: radial-gradient(circle at top, #1e1b4b 0%, #09090b 65%); color:#f4f4f5; font-family:'Inter', -apple-system, sans-serif; display:flex; justify-content:center; align-items:center; min-height:100vh; margin:0; padding:15px; }
  .auth-card { background: rgba(24, 24, 30, 0.85); backdrop-filter:blur(20px); padding:34px 28px; border-radius:20px; width:100%; max-width:390px; border:1px solid rgba(255,255,255,0.1); box-shadow:0 20px 50px rgba(0,0,0,0.7); }
  .logo-top { text-align:center; margin-bottom:22px; }
  .logo-top h2 { margin:10px 0 4px; font-weight:700; font-size:24px; background: linear-gradient(90deg, #fff, #a5b4fc); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
  .logo-top p { margin:0; color:#a1a1aa; font-size:13px; }
  .google-btn { width:100%; padding:12px; background:#fff; color:#09090b; border:none; border-radius:12px; font-weight:600; font-size:14px; cursor:pointer; display:flex; align-items:center; justify-content:center; gap:10px; margin-bottom:16px; transition:0.2s; }
  .google-btn:hover { background:#e4e4e7; }
  .divider { text-align:center; border-bottom:1px solid rgba(255,255,255,0.1); line-height:0.1em; margin:20px 0; color:#71717a; font-size:11px; letter-spacing:1px; }
  .divider span { background:#18181e; padding:0 10px; }
  input { width:100%; padding:12px 14px; margin:7px 0 13px; border-radius:12px; border:1px solid rgba(255,255,255,0.12); background:rgba(9,9,11,0.8); color:#fff; font-size:14px; box-sizing:border-box; }
  .submit-btn { width:100%; padding:12px; background: linear-gradient(135deg, #6366f1, #ec4899); color:#fff; border:none; border-radius:12px; font-weight:600; font-size:14px; cursor:pointer; box-shadow: 0 4px 15px rgba(99, 102, 241, 0.4); }
  .toggle-link { text-align:center; margin-top:18px; font-size:13px; color:#a1a1aa; }
  .toggle-link a { color:#818cf8; text-decoration:none; font-weight:600; cursor:pointer; }
  .err { background:rgba(239,68,68,0.15); color:#f87171; padding:10px; border-radius:10px; font-size:13px; text-align:center; margin-bottom:12px; border:1px solid rgba(239,68,68,0.3); }
</style>
</head>
<body>
<div class="auth-card">
  <div class="logo-top">
    <svg width="42" height="42" viewBox="0 0 100 100"><defs><linearGradient id="nx" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#6366f1"/><stop offset="100%" stop-color="#ec4899"/></linearGradient></defs><rect x="8" y="8" width="84" height="84" rx="22" fill="url(#nx)"/><path d="M32 68 L32 32 L68 68 L68 32" fill="none" stroke="#fff" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/></svg>
    <h2>NexaCrew AI</h2>
    <p>20-Agent Mega Production Studio</p>
  </div>

  {% if err %}<div class="err">{{ err }}</div>{% endif %}

  <button type="button" class="google-btn" onclick="showGmailBox()">
    <svg width="18" height="18" viewBox="0 0 48 48"><path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/><path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/><path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/><path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/></svg>
    Continue with Google (Gmail)
  </button>

  <div id="gmail-box" style="display:none; background:rgba(0,0,0,0.4); padding:14px; border-radius:12px; border:1px solid rgba(255,255,255,0.1); margin-bottom:14px;">
    <form method="POST" action="/gmail_auth">
      <input type="email" name="gmail" placeholder="আপনার Gmail ঠিকানা লিখুন..." required>
      <button type="submit" class="submit-btn">Continue with Gmail →</button>
    </form>
  </div>

  <div class="divider"><span>OR PASSWORD LOGIN</span></div>

  <form id="login-form" method="POST" action="/login">
    <input type="text" name="username" placeholder="Username বা Gmail" required>
    <input type="password" name="password" placeholder="Password" required>
    <button type="submit" class="submit-btn">Sign In</button>
    <div class="toggle-link">নতুন অ্যাকাউন্ট খুলতে চান? <a onclick="toggleAuth('signup')">Sign Up</a></div>
  </form>

  <form id="signup-form" method="POST" action="/signup" style="display:none;">
    <input type="email" name="email" placeholder="আপনার Gmail দিন" required>
    <input type="password" name="password" placeholder="নতুন Password দিন" required>
    <button type="submit" class="submit-btn">Create Free Account</button>
    <div class="toggle-link">আগে থেকেই অ্যাকাউন্ট আছে? <a onclick="toggleAuth('login')">Sign In</a></div>
  </form>
</div>
<script>
function showGmailBox() { const b = document.getElementById('gmail-box'); b.style.display = (b.style.display === 'none') ? 'block' : 'none'; }
function toggleAuth(m) { document.getElementById('login-form').style.display = (m === 'login') ? 'block' : 'none'; document.getElementById('signup-form').style.display = (m === 'signup') ? 'block' : 'none'; }
</script>
</body>
</html>"""

@app.route("/view_code/<path:filename>")
def view_code(filename):
    if "user" not in session: return redirect("/login")
    fp = os.path.join(DL_DIR, filename)
    if not os.path.exists(fp): return "File not found", 404
    raw_c = open(fp, encoding="utf-8", errors="ignore").read()
    esc_c = raw_c.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return f'''<!DOCTYPE html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>{filename} - Code IDE</title>
    <style>body{{background:#09090b;color:#38bdf8;font-family:monospace;padding:15px;margin:0;}}
    .top{{display:flex;justify-content:space-between;align-items:center;background:#18181b;padding:12px;border-radius:10px;margin-bottom:12px;border:1px solid #333;}}
    button{{background:#6366f1;color:#fff;border:none;padding:8px 14px;border-radius:8px;font-weight:bold;cursor:pointer;}}
    pre{{white-space:pre-wrap;word-break:break-word;background:#111115;padding:15px;border-radius:10px;border:1px solid #27272a;font-size:13px;line-height:1.5;}}</style></head>
    <body><div class="top"><strong>💻 {filename}</strong><div><button onclick="navigator.clipboard.writeText(document.getElementById('c').innerText);this.innerText='✅ Copied!'">📋 Copy Code</button> <button onclick="history.back()" style="background:#3f3f46;">← Back</button></div></div>
    <pre id="c">{esc_c}</pre></body></html>'''

@app.route("/api/telemetry")
def api_telemetry():
    if "user" not in session: return jsonify({})
    try:
        load = os.getloadavg()[0]
        cpu_pct = min(99, max(12, int(load * 25)))
    except:
        cpu_pct = 28
    v_count = len([f for f in os.listdir(DL_DIR) if f != "ai_report.html"])
    return jsonify({"cpu": cpu_pct, "agents": 20, "keys": len(API_KEYS), "files": v_count})

@app.route("/submit_payment", methods=["POST"])
def submit_payment():
    if "user" not in session: return redirect("/login")
    snum = request.form.get("sender_num", "").strip()
    tid = request.form.get("trx_id", "").strip().upper()
    if not tid: return redirect("/")
    conn = sqlite3.connect(DB_FILE, timeout=30)
    # Check if SMS already arrived with this TrxID!
    sms_hit = conn.execute("SELECT trx_id FROM verified_sms WHERE trx_id=?", (tid,)).fetchone()
    if sms_hit:
        auto_cp = "VIP-" + secrets.token_hex(3).upper()
        conn.execute("INSERT OR REPLACE INTO payment_requests (user, sender_num, trx_id, status, coupon_given, created_at) VALUES (?, ?, ?, 'approved', ?, ?)",
                     (session["user"], snum, tid, auto_cp, datetime.now().strftime("%Y-%m-%d %H:%M")))
        conn.execute("UPDATE users SET role='vip' WHERE username=?", (session["user"],))
        conn.commit()
        conn.close()
        session["role"] = "vip"
        return redirect("/")
    else:
        conn.execute("INSERT OR IGNORE INTO payment_requests (user, sender_num, trx_id, status, coupon_given, created_at) VALUES (?, ?, ?, 'pending', '', ?)",
                     (session["user"], snum, tid, datetime.now().strftime("%Y-%m-%d %H:%M")))
        conn.commit()
        conn.close()
        return redirect("/")

@app.route("/approve_payment/<int:pid>")
def approve_payment(pid):
    if session.get("role") != "admin": return abort(403)
    conn = sqlite3.connect(DB_FILE, timeout=30)
    row = conn.execute("SELECT user FROM payment_requests WHERE id=?", (pid,)).fetchone()
    if row:
        auto_cp = "VIP-" + secrets.token_hex(3).upper()
        conn.execute("UPDATE payment_requests SET status='approved', coupon_given=? WHERE id=?", (auto_cp, pid))
        conn.execute("UPDATE users SET role='vip' WHERE username=?", (row[0],))
        conn.commit()
    conn.close()
    return redirect("/")

@app.route("/admin_business", methods=["POST"])
def admin_business():
    if session.get("role") != "admin": return abort(403)
    lim = request.form.get("daily_limit", "2").strip()
    bk = request.form.get("bkash_number", "").strip()
    cp = request.form.get("new_coupon", "").strip().upper()
    if lim.isdigit(): set_setting("daily_limit", lim)
    if bk: set_setting("bkash_number", bk)
    if cp:
        conn = sqlite3.connect(DB_FILE, timeout=30)
        conn.execute("INSERT OR IGNORE INTO coupons VALUES (?, 'active')", (cp,))
        conn.commit()
        conn.close()
    return redirect("/")

@app.route("/redeem_vip", methods=["POST"])
def redeem_vip():
    if "user" not in session: return redirect("/login")
    vcode = request.form.get("vip_code", "").strip().upper()
    conn = sqlite3.connect(DB_FILE, timeout=30)
    row = conn.execute("SELECT code FROM coupons WHERE code=? AND status='active'", (vcode,)).fetchone()
    if row:
        conn.execute("UPDATE coupons SET status='used' WHERE code=?", (vcode,))
        conn.execute("UPDATE users SET role='vip' WHERE username=?", (session["user"],))
        conn.commit()
        conn.close()
        session["role"] = "vip"
        return redirect("/")
    conn.close()
    return "<h3 style='color:#f87171;background:#050508;height:100vh;margin:0;display:flex;align-items:center;justify-content:center;font-family:sans-serif;'>❌ ভুল বা ব্যবহৃত কুপন কোড!</h3>"

@app.route("/clean_storage")
def clean_storage():
    if session.get("role") != "admin": return abort(403)
    for f in os.listdir("."):
        if f.startswith("job_") and f.endswith(".py"):
            try: os.remove(f)
            except: pass
    for f in os.listdir(DL_DIR):
        if f.startswith("frame_") or f.endswith(".tmp"):
            try: os.remove(os.path.join(DL_DIR, f))
            except: pass
    return redirect("/")

@app.route("/api/external", methods=["POST"])
def api_external():
    data = request.json or {}
    key = data.get("api_key", "")
    prm = data.get("prompt", "").strip()
    if key != ADMIN_PASS or not prm:
        return jsonify({"error": "Invalid API Key or empty prompt"}), 403
    ans = ask_ai("NexaCrew External API", prm)
    return jsonify({"status": "success", "reply": ans})

@app.route("/pro_edit_media", methods=["POST"])
def pro_edit_media():
    if "user" not in session: return redirect("/login")
    up = request.files.get("edit_file")
    action = request.form.get("edit_action", "enhance")
    if not up or not up.filename:
        return redirect("/")
    safe_n = re.sub(r'[^a-zA-Z0-9._-]', '_', up.filename)
    in_p = os.path.join(DL_DIR, safe_n)
    up.save(in_p)
    out_n = f"Edited_{datetime.now().strftime('%H%M%S')}_{safe_n}"
    out_p = os.path.join(DL_DIR, out_n)
    
    try:
        if safe_n.lower().endswith((".mp4", ".mkv", ".webm", ".mov")):
            if action == "speed2x":
                cmd = f'ffmpeg -y -i "{in_p}" -filter_complex "[0:v]setpts=0.5*PTS[v];[0:a]atempo=2.0[a]" -map "[v]" -map "[a]" -preset ultrafast "{out_p}"'
            elif action == "slowmo":
                cmd = f'ffmpeg -y -i "{in_p}" -filter_complex "[0:v]setpts=2.0*PTS[v];[0:a]atempo=0.5[a]" -map "[v]" -map "[a]" -preset ultrafast "{out_p}"'
            elif action == "cinema":
                cmd = f'ffmpeg -y -i "{in_p}" -vf "eq=contrast=1.2:brightness=0.04:saturation=1.35" -c:a copy -preset ultrafast "{out_p}"'
            else:
                cmd = f'ffmpeg -y -i "{in_p}" -t 15 -c copy "{out_p}"'
            subprocess.run(cmd, shell=True, timeout=120)
            tag = f"[VIDEO_FILE:{out_n}]"
        else:
            from PIL import Image, ImageEnhance, ImageFilter
            im = Image.open(in_p).convert("RGB")
            if action == "cinema":
                im = ImageEnhance.Contrast(im).enhance(1.3)
                im = ImageEnhance.Color(im).enhance(1.4)
            elif action == "bright":
                im = ImageEnhance.Brightness(im).enhance(1.25)
                im = ImageEnhance.Sharpness(im).enhance(1.5)
            else:
                im = im.filter(ImageFilter.DETAIL)
                im = ImageEnhance.Sharpness(im).enhance(1.8)
            im.save(out_p, quality=95)
            tag = f"[IMAGE_FILE:{out_n}]"
            
        pass
        conn = sqlite3.connect(DB_FILE, timeout=30)
        conn.execute("INSERT INTO jobs (user, prompt, status, progress, result, created_at) VALUES (?, ?, 'completed', '🎬 Pro Media Studio Edit Complete', ?, ?)",
                     (session["user"], f"Pro Edit ({action}): {safe_n}", f"✅ আপনার ফাইলটি প্রফেশনাল কোয়ালিটিতে এডিট করে গ্যালারিতে সেভ করা হয়েছে!\n{tag}", datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        conn.commit()
        conn.close()
    except Exception as e:
        pass
    return redirect("/")

@app.route("/save_note", methods=["POST"])
def save_note():
    if "user" not in session: return jsonify({"ok": False}), 401
    txt = request.json.get("text", "").strip()
    if not txt: return jsonify({"ok": False})
    fname = f"NexaNote_{datetime.now().strftime('%H%M%S')}.txt"
    open(os.path.join(DL_DIR, fname), "w", encoding="utf-8").write(txt)
    return jsonify({"ok": True, "file": fname})

@app.route("/export_vault_zip")
def export_vault_zip():
    if session.get("role") != "admin": return abort(403)
    zip_path = os.path.join(DL_DIR, "NexaCrew_Full_Project_Backup.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in os.listdir(DL_DIR):
            if f != "NexaCrew_Full_Project_Backup.zip":
                fp = os.path.join(DL_DIR, f)
                if os.path.isfile(fp):
                    zf.write(fp, f)
    return send_from_directory(DL_DIR, "NexaCrew_Full_Project_Backup.zip", as_attachment=True)

@app.route("/test_app/<int:aid>")
def test_app(aid):
    if session.get("role") != "admin": return abort(403)
    conn = sqlite3.connect(DB_FILE, timeout=30)
    row = conn.execute("SELECT app_name, api_token, endpoint_url FROM connected_apps WHERE id=?", (aid,)).fetchone()
    conn.close()
    if not row: return redirect("/")
    app_n, tok, url = row
    status_msg = f"✅ {app_n} Ready! Token/Bridge configured." if tok else f"⚠️ {app_n}: Token empty, running in Smart Browser/Intent Bridge Mode."
    conn = sqlite3.connect(DB_FILE, timeout=30)
    conn.execute("INSERT INTO jobs (user, prompt, status, progress, result, created_at) VALUES (?, ?, 'completed', '🔌 App Connection Test', ?, ?)",
                 (session["user"], f"Test {app_n} Connection", status_msg, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    conn.close()
    return redirect("/")

@app.route("/create_bot", methods=["POST"])
def create_bot():
    if "user" not in session: return redirect("/login")
    conn = sqlite3.connect(DB_FILE, timeout=30)
    conn.execute("INSERT INTO custom_bots (bot_name, system_role, sample_prompt) VALUES (?, ?, ?)",
                 (request.form["bot_name"], request.form["system_role"], request.form["sample_prompt"]))
    conn.commit()
    conn.close()
    return redirect("/")

@app.route("/delete_vault_file/<path:filename>")
def delete_vault_file(filename):
    if session.get("role") != "admin": return abort(403)
    fp = os.path.join(DL_DIR, filename)
    if os.path.exists(fp):
        os.remove(fp)
    return redirect("/")

@app.route("/job_status")
def job_status():
    if "user" not in session: return jsonify({"running": False})
    conn = sqlite3.connect(DB_FILE, timeout=30)
    row = conn.execute("SELECT status, progress FROM jobs WHERE user=? ORDER BY id DESC LIMIT 1", (session["user"],)).fetchone()
    conn.close()
    if row and row[0] == "running":
        return jsonify({"running": True, "progress": row[1]})
    return jsonify({"running": False})

@app.route("/api/history/<int:jid>")
def api_history(jid):
    if "user" not in session: return jsonify({"error": "login"}), 401
    conn = sqlite3.connect(DB_FILE, timeout=30)
    row = conn.execute("SELECT id, prompt, status, progress, result FROM jobs WHERE id=? AND user=?", (jid, session["user"])).fetchone()
    conn.close()
    if not row: return jsonify({"error": "not found"}), 404
    return jsonify({"id": row[0], "prompt": row[1], "status": row[2], "progress": row[3], "result": row[4]})

@app.route("/api/send", methods=["POST"])
def api_send():
    if "user" not in session: return jsonify({"error": "login"}), 401
    prm = request.form.get("prompt", "").strip()
    if not prm: return jsonify({"error": "empty"}), 400
    if session.get("role") == "client" and is_dangerous_prompt(prm):
        return jsonify({"error": "🛡️ Cyber-Shield Firewall: এই কমান্ডটি ব্লক করা হয়েছে!"}), 403
    conn = sqlite3.connect(DB_FILE, timeout=30)
    today = datetime.now().strftime("%Y-%m-%d")
    if session["role"] == "client":
        used = conn.execute("SELECT usage_count FROM users WHERE username=?", (session["user"],)).fetchone()[0]
        dyn_lim = int(get_setting('daily_limit') or 2)
        if used >= dyn_lim:
            conn.close()
            return jsonify({"error": "আপনার আজকের ফ্রি লিমিট শেষ!"}), 403
        conn.execute("UPDATE users SET usage_count=usage_count+1, last_date=? WHERE username=?", (today, session["user"]))
    up_file = request.files.get("media_file")
    if up_file and up_file.filename:
        safe_name = re.sub(r'[^a-zA-Z0-9._-]', '_', up_file.filename)
        save_p = os.path.join(DL_DIR, safe_name)
        up_file.save(save_p)
        prm += f" [ATTACHED_FILE_PATH: {save_p}]"
    cur = conn.execute("INSERT INTO jobs (user, prompt, status, progress, result, created_at) VALUES (?, ?, 'running', '⚡ Processing...', '', ?)", (session["user"], prm, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    jid = cur.lastrowid
    conn.commit()
    conn.close()
    threading.Thread(target=execute_job_thread, args=(jid, prm), daemon=True).start()
    return jsonify({"ok": True, "id": jid})

@app.route("/api/cancel/<int:jid>")
def api_cancel(jid):
    if "user" not in session: return jsonify({"ok": False}), 401
    conn = sqlite3.connect(DB_FILE, timeout=30)
    conn.execute("UPDATE jobs SET status='failed', progress='🛑 Cancelled by User', result='কাজটি বাতিল করা হয়েছে।' WHERE id=? AND user=?", (jid, session["user"]))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/job/<int:jid>")
def api_job(jid):
    if "user" not in session: return jsonify({"error": "login"}), 401
    conn = sqlite3.connect(DB_FILE, timeout=30)
    row = conn.execute("SELECT status, progress, result FROM jobs WHERE id=? AND user=?", (jid, session["user"])).fetchone()
    conn.close()
    if not row: return jsonify({"status": "done"})
    return jsonify({"status": row[0], "progress": row[1], "result": row[2]})

@app.route("/files/<path:filename>")
def serve_file(filename):
    if "user" not in session: return redirect("/login")
    return send_from_directory(DL_DIR, filename)

@app.route("/login", methods=["GET", "POST"])
def login():
    ip = request.remote_addr or "unknown"
    if is_ip_blocked(ip):
        return "<h3 style='color:#f87171;background:#09090b;height:100vh;margin:0;display:flex;align-items:center;justify-content:center;font-family:sans-serif;'>🛡️ Security Alert: অনেকবার ভুল পাসওয়ার্ড দেওয়ায় আপনার IP ১৫ মিনিটের জন্য ব্লক করা হয়েছে!</h3>", 429
    err = ""
    if request.method == "POST":
        u, p = request.form["username"].strip(), request.form["password"].strip()
        conn = sqlite3.connect(DB_FILE, timeout=30)
        row = conn.execute("SELECT username, role FROM users WHERE username=? AND password=?", (u, hash_pw(p))).fetchone()
        conn.close()
        if row:
            FAILED_LOGINS.pop(ip, None)
            session.permanent = True
            session["user"], session["role"] = row[0], row[1]
            return redirect("/")
        record_failed_login(ip)
        err = "ভুল ইউজারনেম বা পাসওয়ার্ড!"
    return render_template_string(AUTH_UI, err=err)

@app.route("/signup", methods=["POST"])
def signup():
    email = request.form["email"].strip().lower()
    pw = request.form["password"].strip()
    conn = sqlite3.connect(DB_FILE, timeout=30)
    if conn.execute("SELECT username FROM users WHERE username=?", (email,)).fetchone():
        conn.close()
        return render_template_string(AUTH_UI, err="এই Gmail দিয়ে আগেই অ্যাকাউন্ট খোলা আছে!")
    today = datetime.now().strftime("%Y-%m-%d")
    conn.execute("INSERT INTO users VALUES (?, ?, 'client', 0, ?)", (email, hash_pw(pw), today))
    conn.commit()
    conn.close()
    session.permanent = True
    session["user"], session["role"] = email, "client"
    return redirect("/")

@app.route("/gmail_auth", methods=["POST"])
def gmail_auth():
    gmail = request.form["gmail"].strip().lower()
    if "@gmail.com" not in gmail:
        return render_template_string(AUTH_UI, err="সঠিক @gmail.com ঠিকানা দিন!")
    conn = sqlite3.connect(DB_FILE, timeout=30)
    row = conn.execute("SELECT username, role FROM users WHERE username=?", (gmail,)).fetchone()
    if not row:
        today = datetime.now().strftime("%Y-%m-%d")
        conn.execute("INSERT INTO users VALUES (?, ?, 'client', 0, ?)", (gmail, hash_pw("google_user"), today))
        conn.commit()
        role = "client"
    else:
        role = row[1]
    conn.close()
    session.permanent = True
    session["user"], session["role"] = gmail, role
    return redirect("/")

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

@app.route("/")
def index():
    if "user" not in session: return redirect("/login")
    conn = sqlite3.connect(DB_FILE, timeout=30)
    today = datetime.now().strftime("%Y-%m-%d")
    u_row = conn.execute("SELECT usage_count, last_date, role FROM users WHERE username=?", (session["user"],)).fetchone()
    if not u_row:
        session.clear()
        return redirect("/login")
    session["role"] = u_row[2]
    used = u_row[0] if u_row[1] == today else 0
    if u_row[1] != today:
        conn.execute("UPDATE users SET usage_count=0, last_date=? WHERE username=?", (today, session["user"]))
        conn.commit()
    jobs = conn.execute("SELECT * FROM jobs WHERE user=? ORDER BY id DESC LIMIT 15", (session["user"],)).fetchall()
    scheds = conn.execute("SELECT * FROM schedules WHERE user=? ORDER BY id DESC", (session["user"],)).fetchall()
    apps = conn.execute("SELECT * FROM connected_apps ORDER BY id ASC").fetchall()
    all_users = conn.execute("SELECT username, password, role, usage_count FROM users").fetchall() if session["role"] == "admin" else []
    pay_reqs = conn.execute("SELECT * FROM payment_requests ORDER BY id DESC LIMIT 15").fetchall() if session["role"] == "admin" else conn.execute("SELECT * FROM payment_requests WHERE user=? ORDER BY id DESC LIMIT 5", (session["user"],)).fetchall()
    bots = conn.execute("SELECT * FROM custom_bots ORDER BY id DESC").fetchall()
    conn.close()
    vault_files = [f for f in os.listdir(DL_DIR) if f.lower().endswith((".mp4", ".mp3", ".html", ".png", ".jpg", ".py")) and f != "ai_report.html"]
    yt_status = get_live_youtube_info()
    total_jobs = len(jobs)
    return render_template_string(PREMIUM_UI, user=session["user"], role=session["role"], remaining=max(0, int(get_setting('daily_limit') or 2) - used), yt_status=yt_status, total_jobs=total_jobs,
                                  jobs=jobs, schedules=scheds, apps=apps, all_users=all_users, pay_reqs=pay_reqs, bots=bots, vault_files=vault_files, public_url=get_setting('public_url') or 'Generating link... (Refresh in 5s)', daily_limit=get_setting('daily_limit') or '2', bkash_number=get_setting('bkash_number') or '01XXXXXXXXX', logo_svg=get_setting("logo_svg"), theme_color=get_setting("theme_color"))

@app.route("/clear_history")
def clear_history():
    if "user" not in session: return redirect("/login")
    conn = sqlite3.connect(DB_FILE, timeout=30)
    conn.execute("DELETE FROM jobs WHERE user=?", (session["user"],))
    conn.commit()
    conn.close()
    return redirect("/")

@app.route("/run", methods=["POST"])
def run():
    if "user" not in session: return redirect("/login")
    prm = request.form["prompt"]
    up_file = request.files.get("media_file")
    if up_file and up_file.filename:
        safe_name = re.sub(r'[^a-zA-Z0-9._-]', '_', up_file.filename)
        save_p = os.path.join(DL_DIR, safe_name)
        up_file.save(save_p)
        doc_txt = extract_document_text(save_p)
        if doc_txt:
            prm += f"\n[ATTACHED_DOCUMENT_CONTENT ({safe_name})]:\n{doc_txt}"
        else:
            prm += f" [ATTACHED_FILE_PATH: {save_p}]" 
    if session.get("role") == "client" and is_dangerous_prompt(prm):
        return "<h3 style='color:#f87171;background:#09090b;height:100vh;margin:0;display:flex;align-items:center;justify-content:center;font-family:sans-serif;'>🛡️ Cyber-Shield Firewall: এই কমান্ডটি ব্লক করা হয়েছে!</h3>", 403
    conn = sqlite3.connect(DB_FILE, timeout=30)
    today = datetime.now().strftime("%Y-%m-%d")
    if session["role"] == "client":
        used = conn.execute("SELECT usage_count FROM users WHERE username=?", (session["user"],)).fetchone()[0]
        dyn_lim = int(get_setting('daily_limit') or 2)
        if used >= dyn_lim:
            conn.close()
            return "<h3 style='color:#f87171;background:#09090b;height:100vh;margin:0;display:flex;align-items:center;justify-content:center;font-family:sans-serif;'>আপনার আজকের ফ্রি লিমিট শেষ! VIP অ্যাক্সেসের জন্য অ্যাডমিনের সাথে যোগাযোগ করুন।</h3>"
        conn.execute("UPDATE users SET usage_count=usage_count+1, last_date=? WHERE username=?", (today, session["user"]))
    
    cur = conn.execute("INSERT INTO jobs (user, prompt, status, progress, result, created_at) VALUES (?, ?, 'running', '[STAGE 1/5] Initializing 12 AI Agents...', '', ?)", (session["user"], prm, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    jid = cur.lastrowid
    conn.commit()
    conn.close()
    threading.Thread(target=execute_job_thread, args=(jid, prm), daemon=True).start()
    return redirect("/")

@app.route("/toggle_vip/<username>")
def toggle_vip(username):
    if session.get("role") != "admin" or username == "admin": return abort(403)
    conn = sqlite3.connect(DB_FILE, timeout=30)
    cur_role = conn.execute("SELECT role FROM users WHERE username=?", (username,)).fetchone()[0]
    new_role = "client" if cur_role == "vip" else "vip"
    conn.execute("UPDATE users SET role=? WHERE username=?", (new_role, username))
    conn.commit()
    conn.close()
    return redirect("/")

@app.route("/del_user/<username>")
def del_user(username):
    if session.get("role") != "admin" or username == "admin": return abort(403)
    conn = sqlite3.connect(DB_FILE, timeout=30)
    conn.execute("DELETE FROM users WHERE username=?", (username,))
    conn.commit()
    conn.close()
    return redirect("/")

@app.route("/add_memory", methods=["POST"])
def add_memory():
    if session.get("role") != "admin": return abort(403)
    fact = request.form["fact"].strip()
    if fact:
        conn = sqlite3.connect(DB_FILE, timeout=30)
        conn.execute("INSERT INTO ai_memory (fact, added_at) VALUES (?, ?)", (fact, datetime.now().strftime("%Y-%m-%d %H:%M")))
        conn.commit()
        conn.close()
    return redirect("/")

@app.route("/add_app", methods=["POST"])
def add_app():
    if session.get("role") != "admin": return abort(403)
    conn = sqlite3.connect(DB_FILE, timeout=30)
    conn.execute("INSERT OR REPLACE INTO connected_apps (app_name, api_token, endpoint_url, extra_info) VALUES (?, ?, ?, ?)",
                 (request.form["app_name"], request.form["api_token"], request.form["endpoint_url"], request.form["extra_info"]))
    conn.commit()
    conn.close()
    return redirect("/")

@app.route("/update_app/<int:aid>", methods=["POST"])
def update_app(aid):
    if session.get("role") != "admin": return abort(403)
    conn = sqlite3.connect(DB_FILE, timeout=30)
    tok = request.form.get("api_token", "").strip()
    ext = request.form.get("extra_info", "").strip()
    if ext:
        conn.execute("UPDATE connected_apps SET api_token=?, extra_info=? WHERE id=?", (tok, ext, aid))
    else:
        conn.execute("UPDATE connected_apps SET api_token=? WHERE id=?", (tok, aid))
    conn.commit()
    conn.close()
    return redirect("/")

@app.route("/del_app/<int:aid>")
def del_app(aid):
    if session.get("role") != "admin": return abort(403)
    conn = sqlite3.connect(DB_FILE, timeout=30)
    conn.execute("DELETE FROM connected_apps WHERE id=?", (aid,))
    conn.commit()
    conn.close()
    return redirect("/")

@app.route("/schedule", methods=["POST"])
def add_schedule():
    if "user" not in session: return redirect("/login")
    conn = sqlite3.connect(DB_FILE, timeout=30)
    conn.execute("INSERT INTO schedules (user, run_time, task_prompt, platform, status) VALUES (?, ?, ?, ?, 'pending')",
                 (session["user"], request.form["run_time"], request.form["task_prompt"], request.form["platform"]))
    conn.commit()
    conn.close()
    return redirect("/")

@app.route("/ai_logo", methods=["POST"])
def ai_logo():
    if session.get("role") != "admin": return abort(403)
    idea = request.form["logo_idea"]
    svg_resp = ask_ai("8. Brand Designer AI", f"Create a modern minimalist SaaS SVG logo (width='34' height='34' viewBox='0 0 100 100') for 'NexaCrew AI' based on: {idea}. Return ONLY valid <svg>...</svg> code.")
    m = re.search(r"(<svg.*?</svg>)", svg_resp, re.S)
    if m: set_setting("logo_svg", m.group(1))
    return redirect("/")

@app.route("/save_theme", methods=["POST"])
def save_theme():
    if session.get("role") != "admin": return abort(403)
    set_setting("theme_color", request.form.get("theme_color", "#6366f1"))
    return redirect("/")

@app.route("/change_password", methods=["POST"])
def change_password():
    if "user" not in session: return redirect("/login")
    new_pass = request.form["new_password"].strip()
    if new_pass:
        conn = sqlite3.connect(DB_FILE, timeout=30)
        conn.execute("UPDATE users SET password=? WHERE username=?", (hash_pw(new_pass), session["user"]))
        conn.commit()
        conn.close()
    return redirect("/")

init_db()

os.makedirs(DL_DIR, exist_ok=True)
os.makedirs("plugins", exist_ok=True)
try:
    init_db()
    _c = sqlite3.connect(DB_FILE, timeout=30)
    
    _c.execute("CREATE TABLE IF NOT EXISTS custom_bots (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, role_prompt TEXT, created_at TEXT)")
    _c.execute("CREATE TABLE IF NOT EXISTS schedules (id INTEGER PRIMARY KEY AUTOINCREMENT, prompt TEXT, run_time TEXT, last_run TEXT)")
    _c.execute("CREATE TABLE IF NOT EXISTS memories (id INTEGER PRIMARY KEY AUTOINCREMENT, fact TEXT)")
    _c.execute("CREATE TABLE IF NOT EXISTS connected_apps (id INTEGER PRIMARY KEY AUTOINCREMENT, app_name TEXT UNIQUE, api_token TEXT, endpoint_url TEXT, extra_info TEXT)")
    for _ap in ["YouTube", "TikTok", "Facebook", "Instagram", "Telegram", "WhatsApp", "Discord"]:
        _c.execute("INSERT OR IGNORE INTO connected_apps (app_name, api_token, endpoint_url, extra_info) VALUES (?, '', '', '')", (_ap,))

    _c.execute("CREATE TABLE IF NOT EXISTS coupons (code TEXT PRIMARY KEY, status TEXT)")
    _c.execute("CREATE TABLE IF NOT EXISTS payment_requests (id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT, sender_num TEXT, trx_id TEXT UNIQUE, status TEXT, coupon_given TEXT, created_at TEXT)")
    _c.execute("CREATE TABLE IF NOT EXISTS verified_sms (trx_id TEXT PRIMARY KEY, amount TEXT, raw_msg TEXT)")
    _c.execute("INSERT OR IGNORE INTO settings VALUES ('daily_limit', '2')")
    _c.execute("INSERT OR IGNORE INTO settings VALUES ('bkash_number', '01XXXXXXXXX')")
    _c.commit()
    _c.close()
except Exception as _e:
    print("Boot DB init:", _e)

if __name__ == "__main__":
    print("NexaCrew AI Ultra-Premium V2.0 is LIVE! Open Chrome: http://127.0.0.1:5000")
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
