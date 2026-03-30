import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
from moviepy.editor import ImageClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip
from moviepy.config import change_settings
from instagrapi import Client

# --- 1. PRO SETUP & REPAIRS ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
ssl._create_default_https_context = ssl._create_unverified_context

if platform.system() == "Windows":
    change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})
else:
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})

GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "Montserrat-Bold.ttf"

VIRAL_FEEDS = ["https://bigthink.com/feed/", "https://www.sciencealert.com/feed", "https://www.iflscience.com/rss"]

# --- 2. THE DESIGN ENGINE (CINEMATIC STYLE) ---
def create_cinematic_frame(img_url, filename):
    res = requests.get(img_url)
    img = Image.open(BytesIO(res.content)).convert("RGBA").resize((1080, 1920))
    # Darken and add contrast for neon text to pop
    img = ImageEnhance.Brightness(img).enhance(0.4)
    img = ImageEnhance.Contrast(img).enhance(1.2)
    # Strong Vignette
    vignette = Image.new('RGBA', (1080, 1920), (0,0,0,180))
    img = Image.alpha_composite(img, vignette).convert("RGB")
    img.save(filename)

# --- 3. THE MASTER JOB ---
def job():
    print(f"🚀 VERSION 12.0: CINEMATIC ENGINE STARTING...")
    if os.path.exists("posted.txt"):
        with open("posted.txt", "r") as f: posted = f.read().splitlines()
    else: posted = []

    try:
        # A. DEEP DATA SOURCING
        random.shuffle(VIRAL_FEEDS)
        feed = feedparser.parse(VIRAL_FEEDS[0])
        article = next((e for e in feed.entries if e.link not in posted), None)
        if not article: return
        
        full_text = f"Fact: {article.title}. Summary: {article.get('summary', '')}"
        
        # B. GEMINI BRAIN (Advanced Scripting)
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Article: '{full_text}'
        Task: Create a 60-second satisfying documentary-style Reel script.
        1. Deep Dive: Start with a mystery, explain the mechanism using data, conclude with the global impact.
        2. Words: 130-150 words (Essential for long-form).
        3. Visuals: Provide 10 VERY DESCRIPTIVE Pexels search prompts that match each part of the script.
        Return ONLY JSON:
        {{
          "speech": "Full 150-word script here",
          "prompts": ["descriptive search 1", "descriptive search 2", "search 3", "...up to 10"],
          "caption": "Deep-dive caption with scientific context"
        }}
        """
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        data = json.loads(r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', ''))

        # C. KINETIC PRODUCTION (10-15 Scene Logic)
        asyncio.run(edge_tts.Communicate(data['speech'], "en-US-AndrewNeural", rate="+22%").save("voice.mp3"))
        audio = AudioFileClip("voice.mp3")
        
        headers = {"Authorization": PEXELS_KEY}
        clips = []
        dur_per_scene = audio.duration / len(data['prompts'])

        for i, kw in enumerate(data['prompts']):
            p_res = requests.get(f"https://api.pexels.com/v1/search?query={kw}&per_page=1&orientation=portrait", headers=headers).json()
            img_url = p_res['photos'][0]['src']['large2x'] if p_res.get('photos') else "https://images.pexels.com/photos/259915/pexels-photo-259915.jpeg"
            create_cinematic_frame(img_url, f"sc{i}.jpg")
            
            # Fast Ken Burns: Alternating high-speed zooms
            zoom_factor = 0.25
            zoom = (lambda t: 1 + zoom_factor*t) if i % 2 == 0 else (lambda t: (1 + zoom_factor) - zoom_factor*t)
            c = ImageClip(f"sc{i}.jpg").set_duration(dur_per_scene).resize(zoom)
            # Add a white "flash" transition between scenes
            clips.append(c.crossfadein(0.2))

        bg_video = concatenate_videoclips(clips, method="compose")

        # D. RETENTION TYPOGRAPHY (3-word pop-ups)
        words = data['speech'].split()
        chunks = [" ".join(words[i:i+2]) for i in range(0, len(words), 2)]
        dur_per_chunk = audio.duration / len(chunks)
        subs = []
        start_t = 0
        for chunk in chunks:
            # Huge Neon Style Center Text
            s = TextClip(chunk.upper(), fontsize=120, color='white', font=FONT_FILE, 
                         stroke_color='black', stroke_width=6, method='caption', size=(1000, None))
            s = s.set_start(start_t).set_duration(dur_per_chunk).set_position('center')
            # Add a tiny "pop" animation to each word
            s = s.resize(lambda t: 1 + 0.05*t) 
            subs.append(s)
            start_t += dur_per_chunk

        # E. MIX & RENDER
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.05)
        
        final_video = CompositeVideoClip([bg_video] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        
        # High Quality Export
        final_video.write_videofile("final_reel.mp4", fps=24, codec="libx264", bitrate="10000k")

        # F. UPLOAD
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.clip_upload("final_reel.mp4", caption=data['caption'])
        
        with open("posted.txt", "a") as f: f.write(article.link + "\n")
        print("✅ SUCCESS: Deep-Dive Cinematic Reel Live!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
