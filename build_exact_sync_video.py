import os, math, random, subprocess
from PIL import Image, ImageDraw, ImageFont

out_dir = os.path.expanduser("~/storage/downloads")
raw_voice = os.path.join(out_dir, "NexaCrew_Final_Viral_Video_Voice.mp3")
pro_voice = raw_voice
final_mp4 = os.path.join(out_dir, "NexaCrew_Final_Viral_Video.mp4")

if not os.path.exists(raw_voice):
    print("❌ NexaCrew_Final_Viral_Video_Voice.mp3 পাওয়া যায়নি! ফাইলটির নাম ও ফোল্ডার চেক করুন।")
    exit(1)

# 1. Studio Master the Voice (Noise reduction + Warmth + Clarity + Loudness)
subprocess.run(f'ffmpeg -y -i "{raw_voice}" -af "afftdn=nf=-25,highpass=f=80,equalizer=f=200:width_type=h:width=120:g=3,equalizer=f=3200:width_type=h:width=1000:g=4,acompressor=threshold=-20dB:ratio=3:attack=10:release=100,loudnorm" "{pro_voice}"', shell=True, stdout=subprocess.DEVNULL)

# 2. Get exact duration of the voice file
dur = float(subprocess.check_output(f'ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "{pro_voice}"', shell=True).strip())

font_paths = ["/system/fonts/Roboto-Bold.ttf", "/system/fonts/NotoSans-Bold.ttf", "/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"]
f_big, f_med, f_sm = None, None, None
for fp in font_paths:
    if os.path.exists(fp):
        f_big = ImageFont.truetype(fp, 52)
        f_med = ImageFont.truetype(fp, 32)
        f_sm = ImageFont.truetype(fp, 23)
        break

W, H, FPS = 720, 1280, 24
total_frames = int(dur * FPS) + 6

random.seed(99)
particles = [[random.randint(0, W), random.randint(0, H), random.uniform(2.0, 5.0), random.choice([(99,102,241),(236,72,153),(56,189,248),(16,185,129)])] for _ in range(60)]

scenes = [
    ("NEXACREW AI", "20-AGENT MEGA SWARM", "ALL-IN-ONE AI OPERATING SYSTEM", (99, 102, 241)),
    ("3D & 2D VIDEOS", "AUTO ANIMATION & STUDIO", "CREATE VIRAL SHORTS & REELS", (236, 72, 153)),
    ("MOBILE GAMES & APPS", "1-CLICK FULL SOURCE CODE", "PLAYABLE GAMES & WEBSITES", (16, 185, 129)),
    ("SOCIAL AUTOMATION", "YOUTUBE • TIKTOK • FACEBOOK", "CONNECT & AUTOMATE EVERYTHING", (245, 158, 11)),
    ("TRY IT FREE NOW", "NEXACREW-AI.ONRENDER.COM", "START YOUR AI JOURNEY TODAY", (56, 189, 248))
]

cmd = f'ffmpeg -y -f rawvideo -vcodec rawvideo -s {W}x{H} -pix_fmt rgb24 -r {FPS} -i - -i "{pro_voice}" -map 0:v -map 1:a -c:v libx264 -preset ultrafast -crf 21 -pix_fmt yuv420p -c:a aac -shortest "{final_mp4}"'
proc = subprocess.Popen(cmd, shell=True, stdin=subprocess.PIPE)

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
    title, sub1, sub2, accent = scenes[s_idx]
    
    img = Image.new("RGB", (W, H), (6, 7, 15))
    draw = ImageDraw.Draw(img)
    
    # Moving 3D Cyber Grid
    horizon_y = 820
    for gx in range(-600, W + 600, 90):
        draw.line([(W // 2 + (gx - W // 2) * 0.25, horizon_y), (gx, H)], fill=(25, 32, 65), width=2)
    speed_offset = (f * 9) % 60
    for gy in range(0, 460, 60):
        y_pos = horizon_y + gy + speed_offset
        if y_pos < H:
            draw.line([(0, y_pos), (W, y_pos)], fill=(30, 40, 80), width=2)
            
    # Floating Glowing Particles
    for p in particles:
        p[1] -= p[2]
        if p[1] < 0: p[1] = H
        r = int(p[2])
        draw.ellipse([p[0]-r, p[1]-r, p[0]+r, p[1]+r], fill=p[3])
        
    # 3D Rotating Hologram Reactor & AI Robot Head
    cx, cy = W // 2, 390
    pulse = math.sin(f * 0.28) * 18
    for ring_i, rad in enumerate([165, 130, 95]):
        r_cur = rad + (pulse if ring_i == 0 else -pulse * 0.5)
        ang_start = (f * (5 if ring_i % 2 == 0 else -7)) % 360
        draw.arc([cx - r_cur, cy - r_cur, cx + r_cur, cy + r_cur], ang_start, ang_start + 240, fill=accent, width=6 - ring_i)
        
    draw.rounded_rectangle([cx - 58, cy - 52, cx + 58, cy + 52], radius=24, fill=(16, 20, 38), outline=(255, 255, 255), width=3)
    eye_glow = (255, 255, 255) if (f % 45) != 0 else accent
    draw.rounded_rectangle([cx - 42, cy - 22, cx - 10, cy - 4], radius=6, fill=accent)
    draw.rounded_rectangle([cx + 10, cy - 22, cx + 42, cy - 4], radius=6, fill=accent)
    draw.ellipse([cx - 32, cy - 17, cx - 20, cy - 9], fill=eye_glow)
    draw.ellipse([cx + 20, cy - 17, cx + 32, cy - 9], fill=eye_glow)
    mouth_h = 4 + int(abs(math.sin(f * 0.75)) * 16)
    draw.rounded_rectangle([cx - 28, cy + 20 - mouth_h//2, cx + 28, cy + 20 + mouth_h//2], radius=5, fill=(56, 189, 248))
    
    # Glassmorphic Feature Card
    card_y1, card_y2 = 630, 930
    draw.rounded_rectangle([42, card_y1 + 8, W - 34, card_y2 + 8], radius=28, fill=(0, 0, 0))
    draw.rounded_rectangle([38, card_y1, W - 38, card_y2], radius=28, fill=(15, 18, 34), outline=accent, width=4)
    draw.rounded_rectangle([180, card_y1 - 18, W - 180, card_y1 + 18], radius=14, fill=accent)
    draw_centered(draw, card_y1 - 13, f"FEATURE 0{s_idx+1} / 05", f_sm, (255, 255, 255))
    
    draw_centered(draw, card_y1 + 55, title, f_big, (255, 255, 255))
    draw_centered(draw, card_y1 + 135, sub1, f_med, accent)
    draw_centered(draw, card_y1 + 195, sub2, f_sm, (200, 210, 230))
    
    # Audio Visualizer Bars
    bar_count = 24
    bar_w = 14
    start_x = (W - (bar_count * (bar_w + 8))) // 2
    for b in range(bar_count):
        bh = 12 + int(abs(math.sin(f * 0.45 + b * 0.6)) * 55)
        bx = start_x + b * (bar_w + 8)
        draw.rounded_rectangle([bx, 1140 - bh, bx + bar_w, 1140], radius=5, fill=accent if b % 2 == 0 else (255, 255, 255))

    try: proc.stdin.write(img.tobytes())
    except BrokenPipeError: break

proc.stdin.close()
proc.wait()
os.system(f'am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d "file:///sdcard/Download/NexaCrew_Final_Viral_Video.mp4" > /dev/null 2>&1')
print(f"🎬 EXACT-SYNC FINAL VIDEO READY ({dur:.1f}s): NexaCrew_Final_Viral_Video.mp4")
