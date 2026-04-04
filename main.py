import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, urllib.parse, time
from io import BytesIO

# --- 1. CORE REPAIRS & SECURITY ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance, ImageFilter

ssl._create_default_https_context = ssl._create_unverified_context
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip, ImageClip
from moviepy.config import change_settings
from instagrapi import Client
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials

if platform.system() == "Windows":
    change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})
else:
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})

GEMINI_KEY = os.getenv("GEMINI_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "Montserrat-Bold.ttf" 

SCIENCE_FEEDS = [
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://www.quantamagazine.org/feed/",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/"
]

# --- 2. LINGUISTIC & SYNC ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+20%", pitch="-1Hz")
    word_timestamps =[]
    try:
        with open("voice.mp3", "wb") as file:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio": file.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start_sec = chunk["offset"] / 10000000.0
                    dur_sec = chunk["duration"] / 10000000.0
                    word_timestamps.append({"word": chunk["text"], "start": start_sec, "end": start_sec + dur_sec})
    except: pass
    return word_timestamps

def pop_text_clip(txt, fsize, clr, duration, pos='center'):
    clean_txt = clean_text(txt)
    if not clean_txt or duration <= 0: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))
    try:
        txt_clip = TextClip(clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE, stroke_color='black', stroke_width=6, method='label', size=(950, None)).set_duration(duration).set_position(pos)
        return txt_clip.resize(lambda t: min(1.0, 0.8 + (t / max(0.01, 0.08)) * 0.2))
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

# --- 3. STEALTH AI GENERATOR (Pollinations) ---
def fetch_stealth_ai_image(i, prompt):
    print(f"🎨 [Scene {i+1}] Stealth Fetching: {prompt}")
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"}
    encoded_prompt = urllib.parse.quote(f"{prompt}, hyper-realistic, 8k resolution, cinematic lighting, vertical documentary photography.")
    url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?width=1080&height=1920&nologo=true&seed={random.randint(1,9999)}"
    
    # Retry logic
    for attempt in range(3):
        try:
            res = requests.get(url, headers=headers, timeout=25)
            if res.status_code == 200:
                img = Image.open(BytesIO(res.content)).convert("RGBA")
                img = ImageEnhance.Brightness(img).enhance(0.45)
                filename = f"scene_{i}.png"
                img.save(filename, "PNG")
                return filename
        except: time.sleep(5)
    return None

# --- 4. THE MASTER JOB ---
def job():
    print(f"🚀 V86.0 STEALTH ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else []
    
    try:
        # A. SOURCING (Robust Check)
        random.shuffle(SCIENCE_FEEDS)
        article = None
        for url in SCIENCE_FEEDS:
            feed = feedparser.parse(url)
            # Only pick articles with valid titles and links
            valid_entries = [e for e in feed.entries if 'title' in e and 'link' in e]
            
            # Find an unposted article that isn't boring
            boring = ['knee', 'pain', 'exercise', 'diet', 'health']
            article = next((e for e in valid_entries if e.link not in posted and not any(w in e.title.lower() for w in boring)), None)
            
            if article: break # We found a good one!
        
        if not article: 
            print("⏭️ No fresh viral topics found. Idling until next check."); return
            
        print(f"🌟 WINNING TOPIC: {article.title}")

        # B. Gemini Brain
        # C. DYNAMIC NARRATIVE ARCHITECT
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        
        # We define the JSON structure using double braces {{ }} to escape them
        json_structure = """
        {
          "header": "3-word title",
          "scenes": [
            {"text": "Sentence 1 hook.", "ai_prompt": "descriptive visual prompt"},
            {"text": "Sentence 2 detail.", "ai_prompt": "descriptive visual prompt"}
          ],
          "caption": "Viral caption"
        }
        """
        
        prompt = f"""
        Article Title: '{article.title}'
        Task: Create a 60-second documentary script.
        Rules:
        1. 8-12 sentences total.
        2. 'ai_prompt' must be a highly descriptive visual scene.
        Return ONLY valid JSON that matches this structure:
        {json_structure}
        """
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}], "safetySettings": [{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}]}).json()
        data = json.loads(r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', ''))

        # C. SEQUENTIAL (NOT PARALLEL) ASSET BUILDING
        full_speech = " ".join([clean_text(s['text']) + "." for s in data['scenes']])
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")
        
        media_clips = []
        words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
        curr_idx = 0
        
        for i, scene in enumerate(data['scenes']):
            num_w = words_per_scene[i]
            # 🛑 THE 4-SECOND PAUSE (Prevents Cloudflare Bans)
            time.sleep(4) 
            
            img_file = fetch_stealth_ai_image(i, scene['ai_prompt'])
            
            start_t = word_timestamps[curr_idx]['start']
            dur = audio.duration - start_t if i == len(data['scenes'])-1 else word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start'] - start_t
            curr_idx += num_w
            
            # Assembly
            v_clip = ImageClip(img_file).set_duration(dur).resize(height=1920).crop(x_center=540, width=1080).fx(vfx.colorx, 0.6)
            v_clip = v_clip.resize(lambda t: 1 + 0.03*t) if i % 2 == 0 else v_clip.resize(lambda t: 1.15 - 0.03*t)
            media_clips.append(v_clip.crossfadein(0.3))

        bg_video = concatenate_videoclips(media_clips, method="compose")

        # D. TEXT LAYERING
        header_clip = safe_text_clip(data['header'], 110, '#FFD700', audio.duration, ('center', 450))
        subs = [header_clip]
        for idx, w_info in enumerate(word_timestamps):
            dur = (word_timestamps[idx+1]['start'] - w_info['start']) if idx + 1 < len(word_timestamps) else (audio.duration - w_info['start'])
            subs.append(pop_text_clip(w_info['word'], 110, 'white', dur, ('center', 1250)).set_start(w_info['start']))

        # E. RENDER & UPLOAD
        bg_m = AudioFileClip(os.path.join("music", random.choice([f for f in os.listdir("music") if f.endswith(".mp3")]))).fx(vfx.loop, duration=audio.duration).volumex(0.08)
        final_video = CompositeVideoClip([bg_video] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="10000k", preset="ultrafast")

        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        cl.clip_upload("final.mp4", caption=data['caption'])
        
        with open("posted.txt", "a") as f: f.write(article.link + "\n")
        print("✅ SUCCESS!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
