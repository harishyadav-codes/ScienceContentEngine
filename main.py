import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
from io import BytesIO

# --- 1. CORE REPAIRS ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance, ImageFilter

ssl._create_default_https_context = ssl._create_unverified_context

from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip
from moviepy.config import change_settings
from instagrapi import Client
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials

# SMART IMAGEMAGICK PATH
if platform.system() == "Windows":
    change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})
else:
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})

# SECRETS
GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "Montserrat-Bold.ttf" 

# VIRAL SCIENCE SOURCES
SCIENCE_FEEDS = [
    "https://www.quantamagazine.org/feed/",
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://phys.org/rss-feed/",
    "https://www.space.com/feeds/all",
    "https://bigthink.com/feed/",
    "https://www.sciencealert.com/feed",
    "https://www.iflscience.com/rss",
    "https://www.scientificamerican.com/section/all/rss/"
]

# --- 2. LINGUISTIC UTILS ---
def clean_text(text):
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = text.replace("Universes", "Universe's").replace("universes", "universe's")
    text = text.replace("ligo", "LIGO").replace("Nasa", "NASA")
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_pro_voice(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+22%")
    await communicate.save("voice.mp3")

def safe_text_clip(txt, fsize, clr, duration, pos):
    """Creates rock-steady text constrained to an 800px width"""
    clean_txt = clean_text(txt)
    if not clean_txt:
        return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(duration)
    try:
        # NO .resize() here to keep text from zooming
        return TextClip(
            clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=6, 
            method='caption', 
            size=(800, None) # Constrained width fixes the 'out of bounds' issue
        ).set_duration(duration).set_position(pos)
    except:
        return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(duration)

# --- 3. THE VIRAL CURATOR ---
def select_best_topic(posted_links):
    print("📡 Scouring the web for the absolute best topic...")
    all_candidates = []
    boring = ['knee', 'pain', 'diet', 'health', 'benefit', 'exercise']
    for url in SCIENCE_FEEDS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:3]:
                if entry.link not in posted_links and not any(w in entry.title.lower() for w in boring):
                    all_candidates.append({"title": entry.title, "link": entry.link, "summary": entry.get('summary', '')})
        except: continue
    
    if not all_candidates: return None
    titles = "\n".join([f"{i}: {c['title']}" for i, c in enumerate(all_candidates[:15])])
    g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
    prompt = f"From these headlines, pick the ONE that is most shocking/satisfying for a science documentary. Return ONLY the number:\n{titles}"
    
    try:
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
        return all_candidates[idx]
    except: return random.choice(all_candidates)

# --- 4. THE CINEMA ENGINE ---
def job():
    print(f"🚀 V25.0 ARCHITECT ENGINE: STARTING...")
    if os.path.exists("posted.txt"):
        with open("posted.txt", "r") as f: posted = f.read().splitlines()
    else: posted = []

    try:
        article = select_best_topic(posted)
        if not article: 
            print("⏭️ No fresh viral topics found. Script stopping."); return
        print(f"🌟 WINNING TOPIC: {article['title']}")

        # GEMINI BRAIN (Deep Documentary Scripting)
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Topic: '{article['title']}' | Context: '{article['summary']}'
        Task: Create a 6-scene Deep-Dive Documentary. 
        RULES: 
        1. NO CONJUNCTION HANG: Phrases must be complete visual units. 
        2. ~140 words. Explain the 'Mechanism' (How it works). Be very informative.
        3. Visuals: Keywords MUST be cinematic 4k and relevant to the text.
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "scenes": [
            {{"text": "Sentence 1", "kw": "cinematic 4k keyword"}},
            {{"text": "Sentence 2", "kw": "science 4k keyword"}},
            {{"text": "Sentence 3", "kw": "macro 4k keyword"}},
            {{"text": "Sentence 4", "kw": "space 4k keyword"}},
            {{"text": "Sentence 5", "kw": "mystery 4k keyword"}},
            {{"text": "Sentence 6", "kw": "future 4k keyword"}}
          ],
          "caption": "Informative caption with scientific tags"
        }}
        """
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        data = json.loads(r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', ''))

        # PRODUCTION
        full_speech = clean_text(" ".join([s['text'] for s in data['scenes']]))
        asyncio.run(generate_pro_voice(full_speech))
        audio = AudioFileClip("voice.mp3")

        char_weights = []
        for scene in data['scenes']:
            w = len(scene['text']) + (30 if "." in scene['text'] else 15 if "," in scene['text'] else 0)
            char_weights.append(w)
        
        total_w = sum(char_weights)
        video_clips, subs, current_time, headers = [], [], 0, {"Authorization": PEXELS_KEY}

        print("🎥 Rendering Neural-Sync HD Scenes...")
        for i, scene in enumerate(data['scenes']):
            scene_dur = (char_weights[i] / total_w) * audio.duration
            p_res = requests.get(f"https://api.pexels.com/v1/videos/search?query={scene['kw']}+4k&per_page=1&orientation=portrait", headers=headers).json()
            
            if p_res.get('videos'):
                v_url = max(p_res['videos'][0]['video_files'], key=lambda x: x['width'])['link']
                with open(f"v{i}.mp4", 'wb') as f: f.write(requests.get(v_url).content)
                v_clip = VideoFileClip(f"v{i}.mp4").without_audio().resize(height=1920).crop(x_center=540, width=1080).set_duration(scene_dur).crossfadein(0.4)
                video_clips.append(v_clip)

            # 2-word Retention Subtitles
            s_text = clean_text(scene['text'])
            words = s_text.split()
            chunks = [" ".join(words[j:j+2]) for j in range(0, len(words), 2)]
            chunk_dur = scene_dur / len(chunks)
            for chunk in chunks:
                # FIXED: Static Subtitles at y=1250
                s = safe_text_clip(chunk, 100, 'white', chunk_dur, ('center', 1250))
                subs.append(s.set_start(current_time))
                current_time += chunk_dur

        bg_video = concatenate_videoclips(video_clips, method="compose")
        
        # STATIC HEADER at y=550
        h_text = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        header_clip = safe_text_clip(h_text, 110, '#FFD700', audio.duration, ('center', 550))

        # MIX & RENDER
        bg_m = AudioFileClip(os.path.join("music", random.choice([f for f in os.listdir("music") if f.endswith(".mp3")]))).fx(vfx.loop, duration=audio.duration).volumex(0.06)
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="12000k")

        # THUMBNAIL FIX: Force RGB conversion to avoid JPEG transparency error
        frame = final_video.get_frame(1.5)
        cover_img = Image.fromarray(frame).convert("RGB")
        cover_img.save("cover.jpg")

        # UPLOAD
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
        
        # YOUTUBE
        if os.path.exists("youtube_token.json"):
            creds = Credentials.from_authorized_user_file('youtube_token.json')
            youtube = build('youtube', 'v3', credentials=creds)
            request_body = {'snippet': {'title': h_text.upper(), 'description': data['caption'] + "\n#shorts #science", 'categoryId': '28'}, 'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}}
            youtube.videos().insert(part='snippet,status', body=request_body, media_body=MediaFileUpload("final.mp4", chunksize=-1, resumable=True)).execute()

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: Dual-Platform Post Complete!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
