import os, subprocess
from PIL import Image, ImageDraw

out_dir = os.path.expanduser("~/storage/downloads")
os.makedirs(out_dir, exist_ok=True)
mp3_p = os.path.join(out_dir, "promo_voice.mp3")
mp4_p = os.path.join(out_dir, "NexaCrew_AI_Promo.mp4")

script = "পরিচিত হোন নেক্সাক্রু এআই-এর সাথে! বিশটি বিশেষজ্ঞ এআই-এর এক অবিশ্বাস্য স্টুডিও। এটি দিয়ে আপনি মাত্র এক ক্লিকেই বানাতে পারবেন থ্রি-ডি কার্টুন ভিডিও, খেলার মতো মোবাইল গেম, প্রফেশনাল ওয়েবসাইট এবং থাম্বনেইল। শুধু তাই নয়, ইউটিউব, টিকটক ও ফেসবুক কানেক্ট করে সব কাজ অটোমেট করতে পারবেন। আজই ভিজিট করুন এবং আপনার কল্পনাকে বাস্তবে রূপ দিন!"

subprocess.run(["edge-tts", "--voice", "bn-BD-PradeepNeural", "--text", script, "--write-media", mp3_p], check=True)
dur = float(subprocess.check_output(f'ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "{mp3_p}"', shell=True).strip())

W, H, FPS = 720, 1280, 15
total_frames = int(dur * FPS) + 5
slides = [
    ("NEXACREW AI", "20-Agent Mega Swarm OS", (99, 102, 241)),
    ("3D & 2D VIDEOS", "Real Bengali Voice & Auto Render", (236, 72, 153)),
    ("GAMES & WEB APPS", "1-Click Playable Games & Sites", (16, 185, 129)),
    ("AUTO SOCIAL HUB", "YouTube • TikTok • Facebook", (245, 158, 11)),
    ("VISIT NOW", "nexacrew-ai.onrender.com", (56, 189, 248))
]

cmd = f'ffmpeg -y -f rawvideo -vcodec rawvideo -s {W}x{H} -pix_fmt rgb24 -r {FPS} -i - -i "{mp3_p}" -c:v libx264 -preset ultrafast -crf 23 -pix_fmt yuv420p -c:a aac -shortest "{mp4_p}"'
proc = subprocess.Popen(cmd, shell=True, stdin=subprocess.PIPE)

for f in range(total_frames):
    idx = min(len(slides)-1, int((f / total_frames) * len(slides)))
    title, sub, col = slides[idx]
    img = Image.new("RGB", (W, H), (8, 8, 16))
    draw = ImageDraw.Draw(img)
    pulse = int(30 * abs((f % 30) - 15) / 15)
    draw.ellipse([W//2 - 220 - pulse, H//2 - 220 - pulse, W//2 + 220 + pulse, H//2 + 220 + pulse], outline=col, width=6)
    draw.rectangle([60, H//2 - 110, W - 60, H//2 + 110], fill=(18, 18, 30), outline=col, width=4)
    draw.text((130, H//2 - 55), title, fill=(255, 255, 255))
    draw.text((130, H//2 + 15), sub, fill=col)
    proc.stdin.write(img.tobytes())

proc.stdin.close()
proc.wait()
os.system(f'am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d "file:///sdcard/Download/NexaCrew_AI_Promo.mp4" > /dev/null 2>&1')
print("🎬 VIDEO SAVED IN GALLERY: NexaCrew_AI_Promo.mp4")
