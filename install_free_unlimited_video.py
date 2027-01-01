c = open("app.py", encoding="utf-8").read()

free_unlimited_block = """
    # 100% FREE & UNLIMITED AI CINEMA + STUDIO VOICE ENGINE (Zero API Cost, Zero Limits)
    if any(w in order.lower() for w in ["ভিডিও", "video", "কার্টুন", "shorts", "reels", "সিনেমা"]):
        try:
            update_job("running", "🎬 Free Unlimited Cinema AI: Generating Visual Scenes & Studio Voice...")
            import urllib.parse
            
            # 1. Extract Bengali voice script or generate a natural one
            qm = re.search(r'["“](.+?)["”]', order, re.S)
            if qm and len(qm.group(1).strip()) > 10:
                v_script = qm.group(1).strip()
            else:
                v_script = ask_ai("Bengali Script Writer", f"Write a short, engaging 3-sentence natural Bengali voiceover script about: {order}. Use commas and dandi (।) for natural human pauses. Output ONLY Bengali text.").strip()
            
            # 2. Ask AI for 3 distinct cinematic scene prompts in English
            scenes_raw = ask_ai("Visual Director", f"Write 3 short, vivid, photorealistic 3D cinematic image prompts (one per line, max 12 words each, no numbering) describing scenes for: {order}").strip()
            scene_prompts = [line.strip() for line in scenes_raw.splitlines() if line.strip()][:3]
            while len(scene_prompts) < 3:
                scene_prompts.append("cinematic futuristic 3d neon studio glowing lighting ultra hd")
                
            uid = datetime.now().strftime("%H%M%S")
            mp3_raw = os.path.join(DL_DIR, f"vr_{uid}.mp3")
            mp3_pro = os.path.join(DL_DIR, f"vp_{uid}.mp3")
            mp4_name = f"NexaCrew_FreeAI_{uid}.mp4"
            mp4_path = os.path.join(DL_DIR, mp4_name)
            
            # 3. Generate Natural Bengali Voice & Studio EQ Mastering (Unlimited Free)
            voice_id = "bn-BD-PradeepNeural" if ("ছেলে" in order or "pradeep" in order.lower()) else "bn-BD-NabanitaNeural"
            subprocess.run(["edge-tts", "--voice", voice_id, "--rate=-4%", "--pitch=-2Hz", "--text", v_script, "--write-media", mp3_raw], check=True, timeout=25)
            
            ff_bin = "/tmp/bin/ffmpeg" if os.path.exists("/tmp/bin/ffmpeg") else "ffmpeg"
            subprocess.run([ff_bin, "-y", "-i", mp3_raw, "-af", "highpass=f=85,equalizer=f=220:width_type=h:width=150:g=3,equalizer=f=3200:width_type=h:width=1000:g=4,loudnorm", mp3_pro], check=True, timeout=20)
            
            # 4. Fetch 3 Free Unlimited AI-Generated HD Images from Pollinations.ai (No API key needed!)
            img_files = []
            for idx, sp in enumerate(scene_prompts):
                img_p = os.path.join(DL_DIR, f"ai_img_{uid}_{idx}.jpg")
                enc_p = urllib.parse.quote(sp + ", 8k resolution, cinematic lighting, vertical 9:16")
                img_url = f"https://pollinations.ai{enc_p}?width=720&height=1280&nologo=true&seed={idx+10}"
                try:
                    ir = requests.get(img_url, timeout=25)
                    if ir.status_code == 200 and len(ir.content) > 5000:
                        open(img_p, "wb").write(ir.content)
                        img_files.append(img_p)
                except:
                    pass
            
            # Fallback sleek dark-neon gradient card if image network is slow
            if len(img_files) < 3:
                from PIL import Image, ImageDraw
                for idx in range(len(img_files), 3):
                    fp = os.path.join(DL_DIR, f"ai_img_{uid}_{idx}.jpg")
                    im = Image.new("RGB", (720, 1280), (12, 16, 32))
                    d = ImageDraw.Draw(im)
                    d.ellipse([160, 440, 560, 840], outline=(99, 102, 241), width=8)
                    im.save(fp)
                    img_files.append(fp)
                    
            # 5. Compile with Smooth Ken-Burns Zoom Motion + Studio Voice (Zero RAM spike!)
            cmd = [
                ff_bin, "-y",
                "-loop", "1", "-t", "5", "-i", img_files[0],
                "-loop", "1", "-t", "5", "-i", img_files[1],
                "-loop", "1", "-t", "15", "-i", img_files[2],
                "-i", mp3_pro,
                "-filter_complex",
                "[0:v]scale=800:1422,zoompan=z='min(zoom+0.0015,1.15)':d=125:s=720x1280[v0];"
                "[1:v]scale=800:1422,zoompan=z='min(zoom+0.0015,1.15)':d=125:s=720x1280[v1];"
                "[2:v]scale=800:1422,zoompan=z='min(zoom+0.0015,1.15)':d=375:s=720x1280[v2];"
                "[v0][v1][v2]concat=n=3:v=1:a=0,format=yuv420p[v]",
                "-map", "[v]", "-map", "3:a",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "25",
                "-c:a", "aac", "-shortest", mp4_path
            ]
            subprocess.run(cmd, check=True, timeout=55)
            
            for tmpf in img_files + [mp3_raw, mp3_pro]:
                if os.path.exists(tmpf): os.remove(tmpf)
                
            update_job("completed", "✅ Free Unlimited AI Video Ready!", f"🎬 আপনার সিনেম্যাটিক এআই ভিডিওটি তৈরি হয়ে গেছে (১০০% ফ্রি)!\\n[VIDEO_FILE:{mp4_name}]")
            return
        except Exception as fe:
            print("Free video engine error:", fe)
"""

# Replace any previous video hook cleanly
for marker in ["# TRUE GENERATIVE AI VIDEO", "# INSTANT BUILT-IN CLOUD VIDEO ENGINE"]:
    if marker in c:
        i1 = c.find(marker)
        i2 = c.find('update_job("running", "⚡ Turbo-Studio:')
        c = c[:i1] + c[i2:]

c = c.replace('update_job("running", "⚡ Turbo-Studio:', free_unlimited_block + '\n        update_job("running", "⚡ Turbo-Studio:')
open("app.py", "w", encoding="utf-8").write(c)
print("✅ 100% FREE & UNLIMITED AI VIDEO + VOICE ENGINE INSTALLED!")
