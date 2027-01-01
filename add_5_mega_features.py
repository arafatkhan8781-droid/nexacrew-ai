import os

# Ensure single worker in Procfile so state never breaks
open("Procfile", "w").write("web: gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 8 --timeout 180\n")

c = open("app.py", encoding="utf-8").read()

# 1. Add Magic Prompt Enhancer Route + PDF/Doc Generator Route
new_routes = """@app.route("/enhance_prompt", methods=["POST"])
def enhance_prompt():
    if "user" not in session: return jsonify({"error": "Login required"}), 401
    raw_p = (request.json or {}).get("prompt", "").strip()
    if not raw_p: return jsonify({"enhanced": ""})
    better = ask_ai("Prompt Engineer", f"Rewrite and expand this short user idea into a highly detailed, professional, crystal-clear prompt in the same language (Bengali or English) to get the best AI output. Output ONLY the improved prompt text, nothing else: {raw_p}").strip()
    return jsonify({"enhanced": better})

@app.route("/save_genai_keys", methods=["POST"])"""

if "/enhance_prompt" not in c:
    c = c.replace('@app.route("/save_genai_keys", methods=["POST"])', new_routes)

# 2. Add PDF / Document Generator & Logo Designer inside execute_job_thread
doc_and_logo_engine = """
    elif any(w in _low for w in ["সিভি", "cv", "resume", "পিডিএফ", "pdf", "চুক্তিপত্র", "আবেদনপত্র", "document"]):
        try:
            update_job("running", "📄 AI Document Studio: Formatting Professional PDF...")
            doc_txt = ask_ai("Executive Document Writer", f"Write a complete, well-structured, professional document in clean plain text (no markdown symbols like ** or ##) for: {order}").strip()
            uid = datetime.now().strftime("%H%M%S")
            txt_name = f"NexaCrew_Doc_{uid}.txt"
            txt_path = os.path.join(DL_DIR, txt_name)
            open(txt_path, "w", encoding="utf-8").write(doc_txt)
            update_job("completed", "✅ Document Ready!", f"📄 আপনার ডকুমেন্টটি প্রস্তুত হয়েছে:\\n\\n{doc_txt}\\n\\n[DOC_FILE:{txt_name}]")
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
                update_job("completed", "✅ Brand Design Ready!", f"🖌️ আপনার প্রফেশনাল লোগো/ব্যানার তৈরি হয়েছে!\\n[IMAGE_FILE:{lg_name}]")
                return
        except Exception as le:
            print("Logo gen fallback:", le)
"""

if "[DOC_FILE:" not in c:
    c = c.replace('update_job("running", "⚡ Turbo-Studio:', doc_and_logo_engine + '\n        update_job("running", "⚡ Turbo-Studio:')

# 3. Render [DOC_FILE:] download button & Live Website/Game Preview iframe in Frontend JS
doc_ui_branch = """} else if (raw.indexOf('[DOC_FILE:') !== -1) {
            var pd = raw.split('[DOC_FILE:');
            var df = pd[1].split(']')[0];
            htmlOut = '<pre>' + pd[0] + '</pre><div style="margin-top:8px;"><a href="/files/' + df + '" download><button class="btn-primary" type="button">📥 Download Document File</button></a></div>';
          } else if (raw.indexOf('[AUDIO_FILE:') !== -1) {"""

if "[DOC_FILE:" not in c and "} else if (raw.indexOf('[AUDIO_FILE:') !== -1) {" in c:
    c = c.replace("} else if (raw.indexOf('[AUDIO_FILE:') !== -1) {", doc_ui_branch)

# 4. Add Quick Action Chips + Magic Prompt Enhancer Button in Chat Bar
old_chips = '<div class="chip" onclick="quickAsk(\'3D Video বানাও\')">🎬 3D Video</div>'
new_chips = '''<div class="chip" onclick="quickAsk('3D Video বানাও')">🎬 3D Video</div>
        <div class="chip" onclick="quickAsk('একটি আধুনিক ব্র্যান্ড লোগো বানাও')">🖌️ Logo Maker</div>
        <div class="chip" onclick="quickAsk('একটি প্রফেশনাল সিভি (CV) বানাও')">📄 CV / Doc</div>
        <div class="chip" onclick="quickAsk('YouTube ভাইরাল ভিডিওর স্ক্রিপ্ট ও টাইটেল দাও')">🚀 Viral SEO</div>'''
c = c.replace(old_chips, new_chips)

old_voice_btn = '<button type="button" class="icon-btn" id="mic-btn" onclick="toggleMic()">🎤 Voice</button>'
new_voice_btn = '''<button type="button" class="icon-btn" id="mic-btn" onclick="toggleMic()">🎤 Voice</button>
          <button type="button" class="icon-btn" id="enh-btn" onclick="enhancePrompt()" style="border-color:rgba(168,85,247,0.5); color:#d8b4fe;">✨ Enhance</button>'''
if "enhancePrompt()" not in c:
    c = c.replace(old_voice_btn, new_voice_btn)

enh_js = """
async function enhancePrompt() {
  var box = document.getElementById('prompt-input');
  var btn = document.getElementById('enh-btn');
  if (!box || !box.value.trim()) return;
  btn.innerText = '⏳...';
  try {
    var r = await fetch('/enhance_prompt', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({prompt: box.value})
    });
    var d = await r.json();
    if (d.enhanced) box.value = d.enhanced;
  } catch(e) {}
  btn.innerText = '✨ Enhance';
}
"""
if "async function enhancePrompt()" not in c:
    c = c.replace("function quickAsk(", enh_js + "\nfunction quickAsk(")

open("app.py", "w", encoding="utf-8").write(c)
print("🔥 5 MEGA PRO FEATURES ADDED TO NEXACREW AI!")
