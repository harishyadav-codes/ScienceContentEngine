import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from moviepy.editor import ImageClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip
from moviepy.config import change_settings
from instagrapi import Client

# --- 1. CORE SETUP & REPAIRS ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
ssl._create_default_https_context = ssl._create_unverified_context

# SMART IMAGEMAGICK PATH (Laptop vs GitHub Cloud)
if platform.system() == "Windows":
    change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})
else:
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})

# CONFIGURATION (Uses GitHub Secrets)
GEMINI_KEY = os.getenv("GEMINI_KEY", "AIzaSyDrtk6SJPfNKezpUfznALAsp5koxrmyILY")
PEXELS_KEY = os.getenv("PEXELS_KEY", "WL3yssEpIwmP0fM7eCjmTlAXQGMb6HT58tonhacPHKHj2fOJpFc8CMcP")
INSTA_USER = os.getenv("INSTA_USER", "dailyscidrop")
INSTA_PASS = os.getenv("INSTA_PASS", "Harish@4797")
FONT_BOLD = "Montserrat-Bold.ttf"

VIRAL_FEEDS = [
    "https://www.livescience.com/feeds/all",
    "https://www.sciencealert.com/feed",
    "https://bigthink.com/feed/",
    "https://phys.org/rss-feed/",
    "https://scitechdaily.com/feed/"
    "https://www.iflscience.com/rss",
    "https://www.space.com/feeds/all",
    "https://www.universetoday.com/feed/"
]

# --- 2. UTILS ---
def clean_text(text):
    """Removes (video), [PDF], etc."""
    return re.sub(r'\([^)]*\)|\[[^\]]*\]', '', text).strip()

def get_chunks(text, words_per_chunk=3):
    words = text.split()
    return [" ".join(words[i:i+words_per_chunk]) for i in range(0, len(words), words_per_chunk)]

async def generate_pro_voice(text):
    # AndrewNeural is the high-retention gold standard
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+22%")
    await communicate.save("voice.mp3")

def create_static_header(headline, filename):
    """Creates the yellow 'Billboard' title that never moves"""
    img = Image.new('RGBA', (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try: f_h = ImageFont.truetype(FONT_BOLD, 100)
    except: f_h = ImageFont.load_default()
    h_lines = textwrap.wrap(headline.upper(), width=13)
    y = 500 # Safe for IG Grid
    for line in h_lines:
        draw.text((540, y), line, fill="#FFD700", anchor="mm", font=f_h, stroke_width=8, stroke_fill="black")
        y += 120
    img.save(filename)

def create_bg_slide(img_url, filename):
    """High-quality background tinting"""
    res = requests.get(img_url)
    img = Image.open(BytesIO(res.content)).convert("RGBA").resize((1080, 1920))
    overlay = Image.new('RGBA', (1080, 1920), (0, 0, 0, 160)) 
    img = Image.alpha_composite(img, overlay).convert("RGB")
    img.save(filename)

# --- 3. THE ENGINE ---
def job():
    print(f"🚀 ENGINE START: {platform.system()} Cloud Environment")
    
    # 0. MEMORY CHECK
    if os.path.exists("posted.txt"):
        with open("posted.txt", "r") as f: posted = f.read().splitlines()
    else: posted = []

    try:
        # A. SMART SOURCING
        random.shuffle(VIRAL_FEEDS)
        feed = feedparser.parse(VIRAL_FEEDS[0])
        boring = ['knee', 'pain', 'diet', 'health', 'benefits']
        article = next((e for e in feed.entries if e.link not in posted and not any(w in e.title.lower() for w in boring)), None)
        
        if not article: 
            print("⏭️ No fresh topics found today."); return
        
        clean_title = clean_text(article.title)
        print(f"🔬 Selected: {clean_title}")

        # B. GEMINI BRAIN (With Safety & Fallback)
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"Fact: '{clean_title}'. Task: Write a 45-word SHOCKING science script. Return ONLY JSON: {{'header': '3 words', 'speech': 'narrative', 'kw1': 'keyword1', 'kw2': 'keyword2', 'kw3': 'keyword3', 'caption': 'tags'}}"
        
        payload = {"contents": [{"parts": [{"text": prompt}]}]}
        r = requests.post(g_url, json=payload).json()
        
        try:
            raw = r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', '')
            data = json.loads(raw)
        except:
            print("⚠️ Gemini Error. Using Contextual Fallback.")
            data = {"header": clean_title.split()[:3], "speech": f"Did you know? {clean_title}. It's changing history.", "kw1": "space", "kw2": "science", "kw3": "discovery", "caption": "#science"}

        # C. ASSET PRODUCTION
        headers = {"Authorization": PEXELS_KEY}
        keywords = [data.get('kw1', 'science'), data.get('kw2', 'space'), data.get('kw3', 'tech')]
        
        create_static_header(str(data['header']), "header.png")
        for i, kw in enumerate(keywords):
            p_res = requests.get(f"https://api.pexels.com/v1/search?query={kw}&per_page=1&orientation=portrait", headers=headers).json()
            img_url = p_res['photos'][0]['src']['large2x']
            create_bg_slide(img_url, f"bg{i}.jpg")

        asyncio.run(generate_pro_voice(data['speech']))
        audio = AudioFileClip("voice.mp3")
        dur_per_bg = audio.duration / 3

        # D. VIDEO ASSEMBLY (The Kinetic Build)
        # Backgrounds with alternating zooms
        c1 = ImageClip("bg0.jpg").set_duration(dur_per_bg).resize(lambda t: 1 + 0.15*t).crossfadeout(0.4)
        c2 = ImageClip("bg1.jpg").set_duration(dur_per_bg).resize(lambda t: 1.15 - 0.12*t).crossfadein(0.4).crossfadeout(0.4)
        c3 = ImageClip("bg2.jpg").set_duration(dur_per_bg).resize(lambda t: 1 + 0.15*t).crossfadein(0.4)
        bg_video = concatenate_videoclips([c1, c2, c3], method="compose")

        header_layer = ImageClip("header.png").set_duration(audio.duration).set_position('center')

        # Subtitles (3-word chunks)
        chunks = get_chunks(data['speech'])
        dur_chunk = audio.duration / len(chunks)
        subs = []
        start_t = 0
        for chunk in chunks:
            s = TextClip(chunk.upper(), fontsize=90, color='white', font=FONT_BOLD, stroke_color='black', stroke_width=5, method='caption', size=(900, None)).set_start(start_t).set_duration(dur_chunk).set_position(('center', 1150))
            subs.append(s)
            start_t += dur_chunk

        # Outro Logic
        outro = TextClip("FOLLOW FOR MORE\n@DAILYSCIDROP", fontsize=80, color='yellow', font=FONT_BOLD, size=(1080, 1920), method='caption').set_duration(2).fadein(0.5)

        # Mixing Audio
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration+2).volumex(0.06)
        
        # Combine everything
        main_clip = CompositeVideoClip([bg_video, header_layer] + subs).set_duration(audio.duration)
        final_video = concatenate_videoclips([main_clip, outro], method="compose").set_audio(CompositeAudioClip([audio, bg_m]))

        final_video.write_videofile("final_reel.mp4", fps=24, codec="libx264", bitrate="8000k")

        # E. UPLOAD & PERSISTENCE
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        
        cl.clip_upload("final_reel.mp4", caption=data['caption'])
        
        with open("posted.txt", "a") as f: f.write(article.link + "\n")
        print("✅ SUCCESS: Reel is Live!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1) # Force GitHub Failure for debugging

if __name__ == "__main__":
    job()
