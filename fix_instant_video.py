c = open("app.py", encoding="utf-8").read()

instant_video_engine = """
    # INSTANT BUILT-IN CLOUD VIDEO ENGINE (Zero AI Code Failures, 5-Second Render)
    if any(w in order.lower() for w in ["ভিডিও", "video", "কার্টুন", "shorts", "reels"]):
        try:
            update_job("running", "🎬 Instant Video Studio: Creating Voice & HD Slides...")
            import subprocess, re
            from PIL import Image, ImageDraw
            
            # Extract script inside quotes if provided, else ask AI for a short 3-sentence Bengali voice script
            qm = re.search(r'["“](.+?)["”]', order, re.S)
            if qm and len(qm.group(1).strip()) > 10:
                v_script = qm.group(1).strip()
            else:
                v_script = ask_ai("Bengali Script Writer", f"Write a short, natural 3-sentence Bengali voiceover script about: {order}. Output ONLY the Bengali text, no quotes or markdown.").strip()
                
            uid = datetime.now().strftime("%H%M%S")
            mp3_f = os.path.join(DL_DIR, f"v_{uid}.mp3")
            mp4_name = f"NexaCrew_Video_{uid}.mp4"
            mp4_f = os.path.join(DL_DIR, mp4_name)
            
            voice_id = "bn-BD-PradeepNeural" if ("ছেলে" in order or "pradeep" in order.lower()) else "bn-BD-NabanitaNeural"
            subprocess.run(["edge-tts", "--voice", voice_id, "--rate=-3%", "--text", v_script, "--write-media", mp3_f], check=True, timeout=25)
            
            # Generate 3 lightweight, vibrant HD slides (720x1280)
            colors = [(99, 102, 241), (236, 72, 153), (16, 185, 129)]
            titles = ["NEXACREW AI STUDIO", "SMART AUTOMATION", "CREATE IN 1-CLICK"]
            slides = []
            for idx in range(3):
                sp = os.path.join(DL_DIR, f"s_{uid}_{idx}.png")
                img = Image.new("RGB", (720, 1280), (10, 12, 24))
                d = ImageDraw.Draw(img)
                d.rounded_rectangle([40, 260, 680, 1020], radius=32, fill=(18, 22, 42), outline=colors[idx], width=6)
                d.ellipse([260, 340, 460, 540], fill=colors[idx])
                d.text((190, 620), titles[idx], fill=(255, 255, 255))
                d.text((210, 700), "onrender.com", fill=colors[idx])
                img.save(sp)
                slides.append(sp)
                
            ff_bin = "/tmp/bin/ffmpeg" if os.path.exists("/tmp/bin/ffmpeg") else "ffmpeg"
            cmd = [
                ff_bin, "-y",
                "-loop", "1", "-t", "5", "-i", slides[0],
                "-loop", "1", "-t", "5", "-i", slides[1],
                "-loop", "1", "-t", "15", "-i", slides[2],
                "-i", mp3_f,
                "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0,format=yuv420p[v]",
                "-map", "[v]", "-map", "3:a",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26",
                "-c:a", "aac", "-shortest", mp4_f
            ]
            subprocess.run(cmd, check=True, timeout=45)
            for tmpf in slides + [mp3_f]:
                if os.path.exists(tmpf): os.remove(tmpf)
            update_job("completed", "✅ Video Ready!", f"🎬 আপনার ভিডিওটি তৈরি হয়ে গেছে!\\n[VIDEO_FILE:{mp4_name}]")
            return
        except Exception as ve:
            print("Instant video fallback:", ve)
"""

# Inject right inside execute_job_thread before the slow LLM code-gen loop
target = 'update_job("running", "⚡ Turbo-Studio:'
if target in c:
    c = c.replace(target, instant_video_engine + "\n        " + target)
    open("app.py", "w", encoding="utf-8").write(c)
    print("✅ INSTANT 5-SECOND VIDEO ENGINE INSTALLED!")
else:
    print("Target not found.")
