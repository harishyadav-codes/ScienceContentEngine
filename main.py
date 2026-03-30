import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
from moviepy.editor import ImageClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip
from moviepy.config import change_settings
from instagrapi import Client

# --- 1. CORE REPAIRS & ENGINES ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
ssl._create_default_https_context = ssl._create_unverified_context

# SMART IMAGEMAGICK PATH
if platform.system() == "Windows":
    change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})
else:
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})

GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "Montserrat-Bold.ttf" # Ensure this is in your GitHub Root

# Informative Science Sources
VIRAL_FEEDS = ["https://bigthink.com/feed/", "https://www.sciencealert.com/feed", "https://www.livescience.com/feeds/all"]

def clean_text(text):
    text = re.sub(r'\([^)]*\)|\[[^\]]*\]', '', text)
    return text.replace('"', '').replace('*', '').strip()

# --- 2. THE CINEMA ENGINE ---
def create_cinema_slide(img_url, filename):
    res = requests.get(img_url)
    img = Image.open(BytesIO(res.content)).convert("RGBA").resize((1080, 1920))
    # Pro-Grade Darkening
    img = ImageEnhance.Brightness(img).enhance(0.4)
    vignette = Image.new('RGBA', (1080, 1920), (0, 0, 0, 150))
    img = Image.alpha_composite(img, vignette).convert("RGB")
    img.save(filename)

# --- 3. THE MASTER JOB ---
def job():
    print(f"🚀 ENGINE V13: STARTING DEEP-DIVE PRODUCTION...")
    
    if os.path.exists("posted.txt"):
        with open("posted.txt", "r") as f: posted = f.read().splitlines()
    else: posted = []

    try:
        # A. DEEP SOURCING
        random.shuffle(VIRAL_FEEDS)
        feed = feedparser.parse(VIRAL_FEEDS[0])
        article = next((e for e in feed.entries if e.link not in posted), None)
        if not article: return
        
        # Merge title and summary for Gemini to have enough "data" to be informative
        full_context = f"TITLE: {article.title}. INFO: {article.get('summary', '')}"
        print(f"🔬 TOPIC: {article.title}")

        # B. GEMINI DIRECTOR MODE
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Article: '{full_context}'
        Task: Create a 60-second Deep-Dive Science Documentary script.
        1. Script: 150 words. Explain the chemistry, physics, or biology in detail. Be satisfying.
        2. Header: A shocking 3-word title.
        3. Visuals: 6 specific search keywords for Pexels that match the narrative flow.
        Return ONLY JSON:
        {{
          "header": "3 words here",
          "speech": "Full 150 word script here",
          "visuals": ["kw1", "kw2", "kw3", "kw4", "kw5", "kw6"],
          "caption": "Informative caption"
        }}
        """
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        raw = r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', '')
        data = json.loads(raw)

        # C. ASSET PRODUCTION
        headers = {"Authorization": PEXELS_KEY}
        asyncio.run(edge_tts.Communicate(clean_text(data['speech']), "en-US-AndrewNeural", rate="+20%").save("voice.mp3"))
        audio = AudioFileClip("voice.mp3")
        dur_per_scene = audio.duration / 6

        clips = []
        for i, kw in enumerate(data['visuals']):
            p_res = requests.get(f"https://api.pexels.com/v1/search?query={kw}&per_page=1&orientation=portrait", headers=headers).json()
            img_url = p_res['photos'][0]['src']['large2x'] if p_res.get('photos') else "https://images.pexels.com/photos/259915/pexels-photo-259915.jpeg"
            create_cinema_slide(img_url, f"sc{i}.jpg")
            
            # Alternating Kinetic Zoom
            zoom = (lambda t: 1 + 0.15*t) if i % 2 == 0 else (lambda t: 1.15 - 0.15*t)
            clips.append(ImageClip(f"sc{i}.jpg").set_duration(dur_per_scene).resize(zoom).crossfadein(0.5))

        bg_video = concatenate_videoclips(clips, method="compose")

        # D. GUARANTEED READABILITY UI
        # 1. Static Gold Header (Joined if list)
        h_text = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        header_clip = TextClip(h_text.upper(), fontsize=100, color='#FFD700', font=FONT_FILE, stroke_color='black', stroke_width=6, method='caption', size=(1000, None)).set_duration(audio.duration).set_position(('center', 450))

        # 2. Kinetic Captions (2-word chunks)
        words = clean_text(data['speech']).split()
        chunks = [" ".join(words[i:i+2]) for i in range(0, len(words), 2)]
        dur_chunk = audio.duration / len(chunks)
        subs = []
        start_t = 0
        for chunk in chunks:
            s = TextClip(chunk.upper(), fontsize=110, color='white', font=FONT_FILE, stroke_color='black', stroke_width=6, method='caption', size=(1000, None))
            subs.append(s.set_start(start_t).set_duration(dur_chunk).set_position('center'))
            start_t += dur_chunk

        # E. MIX & RENDER
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.05)
        
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        final_video.write_videofile("pro_final.mp4", fps=24, codec="libx264", bitrate="8000k")

        # F. UPLOAD
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        cl.clip_upload("pro_final.mp4", caption=data['caption'])
        
        with open("posted.txt", "a") as f: f.write(article.link + "\n")
        print("✅ SUCCESS: Deep-Dive Cinematic Reel Live!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
