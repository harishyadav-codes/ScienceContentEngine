import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from moviepy.editor import ImageClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip
from moviepy.config import change_settings
from instagrapi import Client

# --- 1. CORE SETUP ---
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

# Deep-dive sources for better information
VIRAL_FEEDS = [
    "https://bigthink.com/feed/",
    "https://www.sciencealert.com/feed",
    "https://www.nature.com/nature.rss",
    "https://www.scientificamerican.com/section/all/rss/"
]

# --- 2. UTILS ---
def clean_text(text):
    return re.sub(r'\([^)]*\)|\[[^\]]*\]', '', text).strip()

def get_chunks(text):
    words = text.split()
    # Group in 3-4 words for high readability
    return [" ".join(words[i:i+3]) for i in range(0, len(words), 3)]

async def generate_pro_voice(text):
    # AndrewNeural is perfect for long-form educational storytelling
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+18%")
    await communicate.save("voice.mp3")

def create_static_header(headline, filename):
    if isinstance(headline, list): headline = " ".join(headline)
    img = Image.new('RGBA', (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try: f_h = ImageFont.truetype(FONT_FILE, 100)
    except: f_h = ImageFont.load_default()
    h_lines = textwrap.wrap(headline.upper(), width=13)
    y = 480 
    for line in h_lines:
        draw.text((540, y), line, fill="#FFD700", anchor="mm", font=f_h, stroke_width=8, stroke_fill="black")
        y += 120
    img.save(filename)

def create_bg_slide(img_url, filename):
    res = requests.get(img_url)
    img = Image.open(BytesIO(res.content)).convert("RGBA").resize((1080, 1920))
    overlay = Image.new('RGBA', (1080, 1920), (0, 0, 0, 160)) 
    img = Image.alpha_composite(img, overlay).convert("RGB")
    img.save(filename)

# --- 3. THE ENGINE ---
def job():
    print(f"🚀 STARTING DEEP-DIVE ENGINE...")
    
    if os.path.exists("posted.txt"):
        with open("posted.txt", "r") as f: posted = f.read().splitlines()
    else: posted = []

    try:
        # A. SOURCING DEEP CONTENT
        random.shuffle(VIRAL_FEEDS)
        feed = feedparser.parse(VIRAL_FEEDS[0])
        article = next((e for e in feed.entries if e.link not in posted), None)
        if not article: return
        
        # We grab the description too for more "Information"
        full_context = f"Title: {article.title}. Summary: {article.get('summary', '')}"
        print(f"🔬 Deep-Dive Topic: {article.title}")

        # B. GEMINI BRAIN (Advanced Explanation Logic)
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        
        prompt = f"""
        Article Context: '{full_context}'
        Task: Create a 60-second satisfying science explanation.
        Structure:
        1. The Hook (Shocking statement)
        2. The Mechanism (Explain HOW it works in simple terms)
        3. The Revelation (The most mind-blowing detail)
        4. The Impact (Why it changes everything)
        Rules: ~90 words total. Fast-paced but educational. No 'Elara' stories.
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "speech": "The full script",
          "visual_prompts": ["keyword1", "keyword2", "keyword3", "keyword4", "keyword5", "keyword6", "keyword7", "keyword8"],
          "caption": "Viral educational caption with tags"
        }}
        """
        
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        raw = r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', '')
        data = json.loads(raw)

        # C. ASSET PRODUCTION (8 Scene Logic)
        headers = {"Authorization": PEXELS_KEY}
        create_static_header(data['header'], "header.png")
        
        asyncio.run(generate_pro_voice(clean_text(data['speech'])))
        audio = AudioFileClip("voice.mp3")
        dur_per_bg = audio.duration / 8

        clips = []
        for i, kw in enumerate(data['visual_prompts']):
            p_res = requests.get(f"https://api.pexels.com/v1/search?query={kw}&per_page=1&orientation=portrait", headers=headers).json()
            if p_res.get('photos'):
                img_url = p_res['photos'][0]['src']['large2x']
                create_bg_slide(img_url, f"bg{i}.jpg")
                # Alternate Zoom Directions
                zoom = (lambda t: 1 + 0.15*t) if i % 2 == 0 else (lambda t: 1.18 - 0.15*t)
                c = ImageClip(f"bg{i}.jpg").set_duration(dur_per_bg).resize(zoom).crossfadein(0.5)
                clips.append(c)
        
        bg_video = concatenate_videoclips(clips, method="compose")
        header_layer = ImageClip("header.png").set_duration(audio.duration).set_position('center')

        # D. KINETIC SUBTITLES
        chunks = get_chunks(data['speech'])
        dur_chunk = audio.duration / len(chunks)
        subs = []
        start_t = 0
        for chunk in chunks:
            s = TextClip(chunk.upper(), fontsize=90, color='white', font=FONT_FILE, stroke_color='black', stroke_width=4, method='caption', size=(950, None)).set_start(start_t).set_duration(dur_chunk).set_position(('center', 1180))
            subs.append(s)
            start_t += dur_chunk

        # E. MIX & EXPORT
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.06)
        
        final_video = CompositeVideoClip([bg_video, header_layer] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        final_video.write_videofile("final_reel.mp4", fps=24, codec="libx264", bitrate="8000k")

        # F. UPLOAD
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        
        cl.clip_upload("final_reel.mp4", caption=data['caption'])
        with open("posted.txt", "a") as f: f.write(article.link + "\n")
        print("✅ SUCCESS: Deep-Dive Reel is Live!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
