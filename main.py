import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from moviepy.editor import ImageClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip
from moviepy.config import change_settings
from instagrapi import Client

# --- 1. CORE SETUP ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
ssl._create_default_https_context = ssl._create_unverified_context
change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})

GEMINI_KEY = "AIzaSyDrtk6SJPfNKezpUfznALAsp5koxrmyILY"
PEXELS_KEY = "WL3yssEpIwmP0fM7eCjmTlAXQGMb6HT58tonhacPHKHj2fOJpFc8CMcP"
INSTA_USER = "dailyscidrop"
INSTA_PASS = "Harish@4797"
FONT_BOLD = "Montserrat-Bold.ttf" 

# --- 2. PREMIUM VIRAL SOURCES ---
# These sites focus on "Mind-Blowing" rather than boring tech news
VIRAL_FEEDS = [
    "https://www.livescience.com/feeds/all",
    "https://www.sciencealert.com/feed",
    "https://bigthink.com/feed/",
    "https://www.iflscience.com/rss"
]

# --- 3. UTILS ---
def clean_text(text):
    """Removes text in brackets like (video) or [PDF]"""
    return re.sub(r'\([^)]*\)|\[[^\]]*\]', '', text).strip()

def get_chunks(text):
    words = text.split()
    return [" ".join(words[i:i+3]) for i in range(0, len(words), 3)]

async def generate_voice(text):
    # 'en-US-BrianNeural' is a deep, fast-paced 'Fact Channel' voice
    communicate = edge_tts.Communicate(text, "en-US-BrianNeural", rate="+20%")
    await communicate.save("voice.mp3")

def create_static_header(headline, filename):
    img = Image.new('RGBA', (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try: f_h = ImageFont.truetype(FONT_BOLD, 100)
    except: f_h = ImageFont.load_default()
    h_lines = textwrap.wrap(headline.upper(), width=13)
    y = 500 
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

# --- 4. THE MASTER JOB ---
def job():
    print(f"🚀 ENGINE START: Searching for Mind-Blowing Content...")
    
    if os.path.exists("posted.txt"):
        with open("posted.txt", "r") as f: posted = f.read().splitlines()
    else: posted = []

    try:
        # A. SOURCING
        random.shuffle(VIRAL_FEEDS)
        feed = feedparser.parse(VIRAL_FEEDS[0])
        article = next((e for e in feed.entries if e.link not in posted), None)
        if not article: return
        
        clean_title = clean_text(article.title)
        print(f"🔬 Topic: {clean_title}")

        # B. GEMINI BRAIN (Multi-Scene Visual Logic)
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        
        prompt = f"""
        Topic: '{clean_title}'
        Task: Create a 3-part SHOCKING science script.
        1. Hook: Why this is insane.
        2. Detail: The weirdest part of the fact.
        3. Impact: Why this matters.
        Return ONLY JSON:
        {{
          "header": "3-word viral title",
          "speech": "45-word high-energy narrative",
          "kw1": "keyword for scene 1",
          "kw2": "keyword for scene 2",
          "kw3": "keyword for scene 3",
          "caption": "Viral hashtags"
        }}
        """
        
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        raw = r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', '')
        data = json.loads(raw)
        
        # Clean the speech text before voice generation
        data['speech'] = clean_text(data['speech'])

        # C. CONTEXTUAL IMAGE FETCHING
        headers = {"Authorization": PEXELS_KEY}
        keywords = [data['kw1'], data['kw2'], data['kw3']]
        
        create_static_header(data['header'], "header.png")
        
        for i, kw in enumerate(keywords):
            p_res = requests.get(f"https://api.pexels.com/v1/search?query={kw}&per_page=1&orientation=portrait", headers=headers).json()
            # If Pexels fails for a specific keyword, use a generic science one
            if not p_res.get('photos'):
                p_res = requests.get(f"https://api.pexels.com/v1/search?query=science+space&per_page=1&orientation=portrait", headers=headers).json()
            
            img_url = p_res['photos'][0]['src']['large2x']
            create_bg_slide(img_url, f"bg{i}.jpg")

        # D. PRODUCTION
        asyncio.run(generate_voice(data['speech']))
        audio = AudioFileClip("voice.mp3")
        dur_bg = audio.duration / 3

        # BG Zoom Transitions
        c1 = ImageClip("bg0.jpg").set_duration(dur_bg).resize(lambda t: 1 + 0.15*t).crossfadeout(0.3)
        c2 = ImageClip("bg1.jpg").set_duration(dur_bg).resize(lambda t: 1.15 - 0.12*t).crossfadein(0.3).crossfadeout(0.3)
        c3 = ImageClip("bg2.jpg").set_duration(dur_bg).resize(lambda t: 1 + 0.15*t).crossfadein(0.3)
        bg_video = concatenate_videoclips([c1, c2, c3], method="compose")

        header_clip = ImageClip("header.png").set_duration(audio.duration).set_position('center')

        # Subtitles
        chunks = get_chunks(data['speech'])
        dur_chunk = audio.duration / len(chunks)
        subs = []
        start_t = 0
        for chunk in chunks:
            s = TextClip(chunk.upper(), fontsize=90, color='white', font=FONT_BOLD, stroke_color='black', stroke_width=5, method='caption', size=(900, None)).set_start(start_t).set_duration(dur_chunk).set_position(('center', 1150))
            subs.append(s)
            start_t += dur_chunk

        # E. MIX
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.06)
        
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        final_video.write_videofile("viral_final.mp4", fps=24, codec="libx264", bitrate="8000k")

        # F. UPLOAD
        cl = Client()
        cl.login(INSTA_USER, INSTA_PASS)
        cl.clip_upload("viral_final.mp4", caption=data['caption'])
        
        with open("posted.txt", "a") as f: f.write(article.link + "\n")
        print("✅ SUCCESS!")

    except Exception as e: print(f"❌ Error: {e}")

job()