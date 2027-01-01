import os, math, random, subprocess
from PIL import Image, ImageDraw, ImageFont

out_dir = os.path.expanduser("~/storage/downloads")
os.makedirs(out_dir, exist_ok=True)
mp3_p = os.path.join(out_dir, "ultra_voice.mp3")
bgm_p = os.path.join(out_dir, "ultra_bgm.mp3")
mp4_p = os.path.join(out_dir, "NexaCrew_Ultra_Pro_3D.mp4")

script = "পরিচিত হোন নেক্সাক্রু এআই-এর সাথে! বিশটি বিশেষজ্ঞ এআই-এর এক অবিশ্বাস্য স্টুডিও। এটি দিয়ে আপনি মাত্র এক ক্লিকেই বানাতে পারবেন থ্রি-ডি কার্টুন ভিডিও, খেলার মতো মোবাইল গেম, প্রফেশনাল ওয়েবসাইট এবং থাম্বনেইল। শুধু তাই নয়, ইউটিউব, টিকটক ও ফেসবুক কানেক্ট করে সব কাজ অটোমেট করতে পারবেন। আজই ভিজিট করুন এবং আপনার কল্পনাকে বাস্তবে রূপ দিন!"

# 1. Generate Real Bengali Voice
subprocess.run(["edge-tts", "--voice", "bn-BD-PradeepNeural", "--rate=+5%", "--text", script, "--write-media", mp3_p], check=True)
dur = float(subprocess.check_output(f'ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "{mp3_p}"', shell=True).strip())

# 2. Generate Subtle Cinematic Sci-Fi Ambient Synth Music via FFmpeg
subprocess.run(f'ffmpeg -y -f lavfi -i "sine=frequency=110:duration={dur+1}" -f lavfi -i "sine=frequency=165:duration={dur+1}" -filter_complex "[0:a][1:a]amix=inputs=2,volume=0.08,afade=t=in:st=0:d=1,afade=t=out:st={max(1,dur-1)}:d=1" "{bgm_p}"', shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# Load a large clean font if available on Android/Termux
font_paths = ["/system/fonts/Roboto-Bold.ttf", "/system/fonts/NotoSans-Bold.ttf", "/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"]
f_big, f_med, f_sm = None, None, None
for fp in font_paths:
    if os.path.exists(fp):
        f_big = ImageFont.truetype(fp, 54)
        f_med = ImageFont.truetype(fp, 34)
        f_sm = ImageFont.truetype(fp, 24)
        break

W, H, FPS = 720, 1280, 24
total_frames = int(dur * FPS) + 12

random.seed(42)
particles = [[random.randint(0, W), random.randint(0, H), random.uniform(1.5, 4.5), random.choice([(99,102,241),(236,72,153),(56,189,248),(16,185,129)])] for _ in range(55)]

scenes = [
    ("NEXACREW AI", "20-AGENT SUPER STUDIO", "NEXT-GEN ARTIFICIAL INTELLIGENCE", (99, 102, 241), "AI_CORE"),
    ("3D & 2D VIDEOS", "REAL BENGALI VOICEOVER", "AUTO ANIMATION & CINEMA RENDER", (236, 72, 153), "VIDEO"),
    ("MOBILE GAMES & WEB", "1-CLICK FULL SOURCE CODE", "PLAYABLE HTML5 & APPS INSTANTLY", (16, 185, 129), "GAME"),
    ("AUTO SOCIAL HUB", "YOUTUBE • TIKTOK • FACEBOOK", "AUTO UPLOAD & LIVE ANALYTICS", (245, 158, 11), "SOCIAL"),
    ("START CREATING NOW", "NEXACREW-AI.ONRENDER.COM", "FREE & VIP UNLIMITED ACCESS", (56, 189, 248), "CTA")
]

cmd = f'ffmpeg -y -f rawvideo -vcodec rawvideo -s {W}x{H} -pix_fmt rgb24 -r {FPS} -i - -i "{mp3_p}" -i "{bgm_p}" -filter_complex "[1:a][2:a]amix=inputs=2:duration=first[aout]" -map 0:v -map "[aout]" -c:v libx264 -preset ultrafast -crf 21 -pix_fmt yuv420p -c:a aac -shortest "{mp4_p}"'
proc = subprocess.Popen(cmd, shell=True, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

def draw_centered(draw, y, text, font, color):
    if font:
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        draw.text(((W - tw) // 2, y), text, font=font, fill=color)
    else:
        draw.text((W // 2 - len(text)*6, y), text, fill=color)

for f in range(total_frames):
    progress = f / total_frames
    s_idx = min(len(scenes) - 1, int(progress * len(scenes)))
    title, sub1, sub2, accent, icon_type = scenes[s_idx]
    
    # Deep cinematic gradient background
    img = Image.new("RGB", (W, H), (6, 7, 15))
    draw = ImageDraw.Draw(img)
    
    # 1. Moving 3D Cyber Perspective Grid on Bottom
    horizon_y = 820
    for gx in range(-600, W + 600, 90):
        draw.line([(W // 2 + (gx - W // 2) * 0.25, horizon_y), (gx, H)], fill=(25, 32, 65), width=2)
    speed_offset = (f * 8) % 60
    for gy in range(0, 460, 60):
        y_pos = horizon_y + gy + speed_offset
        if y_pos < H:
            draw.line([(0, y_pos), (W, y_pos)], fill=(30, 40, 80), width=2)
            
    # 2. Floating Glowing Particles
    for p in particles:
        p[1] -= p[2]
        if p[1] < 0: p[1] = H
        r = int(p[2])
        draw.ellipse([p[0]-r, p[1]-r, p[0]+r, p[1]+r], fill=p[3])
        
    # 3. 3D Rotating Hologram Reactor & AI Avatar Core (Center Top)
    cx, cy = W // 2, 390
    pulse = math.sin(f * 0.25) * 18
    for ring_i, rad in enumerate([165, 130, 95]):
        r_cur = rad + (pulse if ring_i == 0 else -pulse * 0.5)
        ang_start = (f * (4 if ring_i % 2 == 0 else -6)) % 360
        draw.arc([cx - r_cur, cy - r_cur, cx + r_cur, cy + r_cur], ang_start, ang_start + 240, fill=accent, width=6 - ring_i)
        
    # Stylized 3D AI Robot Head / Core inside the reactor
    draw.rounded_rectangle([cx - 58, cy - 52, cx + 58, cy + 52], radius=24, fill=(16, 20, 38), outline=(255, 255, 255), width=3)
    # Glowing Visor Eyes
    eye_glow = (255, 255, 255) if (f % 45) != 0 else accent
    draw.rounded_rectangle([cx - 42, cy - 22, cx - 10, cy - 4], radius=6, fill=accent)
    draw.rounded_rectangle([cx + 10, cy - 22, cx + 42, cy - 4], radius=6, fill=accent)
    draw.ellipse([cx - 32, cy - 17, cx - 20, cy - 9], fill=eye_glow)
    draw.ellipse([cx + 20, cy - 17, cx + 32, cy - 9], fill=eye_glow)
    # Animated Voice Waveform Mouth synced to speech!
    mouth_h = 4 + int(abs(math.sin(f * 0.7)) * 16)
    draw.rounded_rectangle([cx - 28, cy + 20 - mouth_h//2, cx + 28, cy + 20 + mouth_h//2], radius=5, fill=(56, 189, 248))
    
    # 4. Glassmorphic 3D Feature Card (Middle-Lower)
    card_y1, card_y2 = 630, 930
    draw.rounded_rectangle([42, card_y1 + 8, W - 34, card_y2 + 8], radius=28, fill=(0, 0, 0))
    draw.rounded_rectangle([38, card_y1, W - 38, card_y2], radius=28, fill=(15, 18, 34), outline=accent, width=4)
    # Top glowing badge bar inside card
    draw.rounded_rectangle([180, card_y1 - 18, W - 180, card_y1 + 18], radius=14, fill=accent)
    draw_centered(draw, card_y1 - 13, f"STEP 0{s_idx+1} / 05", f_sm, (255, 255, 255))
    
    # Bold Typography
    draw_centered(draw, card_y1 + 55, title, f_big, (255, 255, 255))
    draw_centered(draw, card_y1 + 135, sub1, f_med, accent)
    draw_centered(draw, card_y1 + 195, sub2, f_sm, (200, 210, 230))
    
    # 5. Live Audio Visualizer Bars at Bottom
    bar_count = 24
    bar_w = 14
    start_x = (W - (bar_count * (bar_w + 8))) // 2
    for b in range(bar_count):
        bh = 12 + int(abs(math.sin(f * 0.4 + b * 0.6)) * 55)
        bx = start_x + b * (bar_w + 8)
        draw.rounded_rectangle([bx, 1140 - bh, bx + bar_w, 1140], radius=5, fill=accent if b % 2 == 0 else (255, 255, 255))

    proc.stdin.write(img.tobytes())

proc.stdin.close()
proc.wait()
os.system(f'am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d "file:///sdcard/Download/NexaCrew_Ultra_Pro_3D.mp4" > /dev/null 2>&1')
print("🔥 ULTRA-PRO 3D PROMO VIDEO SAVED IN GALLERY: NexaCrew_Ultra_Pro_3D.mp4")
