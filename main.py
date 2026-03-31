import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
from io import BytesIO

# --- 1. CORE REPAIRS & SECURITY ---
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

# CLOUD VS LOCAL IMAGEMAGICK ROUTING
if platform.system() == "Windows":
    change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})
else:
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})

# ENVIRONMENT SECRETS
GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "Montserrat-Bold.ttf" 

SCIENCE_FEEDS =[
    "https://www.quantamagazine.org/feed/",
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/",
    "https://www.iflscience.com/rss",
    "https://www.sciencealert.com/feed"
]

# --- 2. LINGUISTIC & SAFETY UTILITIES ---
def clean_text(text):
    """Deep cleans text to prevent ImageMagick/MoviePy crashes"""
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = text.replace("Universes", "Universe's").replace("universes", "universe's")
    text = text.replace("ligo", "LIGO").replace("Nasa", "NASA").replace("*", "")
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_pro_voice(text):
    """High-retention documentary voice"""
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+22%", pitch="-1Hz")
    await communicate.save("voice.mp3")

def safe_text_clip(txt, fsize, clr, duration, pos, width=850):
    """Renders crash-proof, contained kinetic text"""
    clean_txt = clean_text(txt)
    if not clean_txt: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(duration)
    try:
        return TextClip(
            clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=6, method='caption', size=(width, None)
        ).set_duration(duration).set_position(pos)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(duration)

# --- 3. THE VIRAL CURATOR ---
def select_best_topic(posted_links):
    print("📡 Scouring global journals for the ultimate topic...")
    candidates =[]
    boring_words =['knee', 'pain', 'exercise', 'diet', 'health', 'benefit', 'hospital', 'patient']
    
    for url in SCIENCE_FEEDS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:4]:
                if entry.link not in posted_links and not any(w in entry.title.lower() for w in boring_words):
                    candidates.append({"title": entry.title, "link": entry.link, "summary": entry.get('summary', '')})
        except: continue
    
    if not candidates: return None
    
    # Let Gemini pick the most viral headline
    titles = "\n".join([f"{i}: {c['title']}" for i, c in enumerate(candidates[:15])])
    g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
    prompt = f"Pick the ONE most mind-blowing, scary, or fascinating science headline for a young audience. Return ONLY the number:\n{titles}"
    
    try:
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
        return candidates[idx]
    except: return random.choice(candidates)

# --- 4. THE MASTER CINEMA ENGINE ---
def job():
    print(f"🚀 V27.0 OPUS ENGINE: STARTING PRODUCTION...")
    if os.path.exists("posted.txt"):
        with open("posted.txt", "r") as f: posted = f.read().splitlines()
    else: posted =[]

    try:
        # A. SMART SOURCING
        article = select_best_topic(posted)
        if not article: 
            print("⏭️ No fresh viral topics found. Idling."); return
        print(f"🌟 WINNING TOPIC: {article['title']}")

        # B. GEMINI BRAIN (The Feynman/Hormozi Script)
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Fact: '{article['title']}' | Context: '{article['summary']}'
        Task: Create a 60-second viral 'Explain Like I'm 15' documentary script. 
        RULES: 
        1. Simple analogies. High energy. 
        2. NO CONJUNCTION HANGS. 
        3. 6 scenes total. Exactly ~145 words.
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "scenes":[
            {{"text": "Hook sentence", "kw": "cinematic 4k space keyword"}},
            {{"text": "Analogy sentence", "kw": "science 4k keyword"}},
            {{"text": "Detailed fact 1", "kw": "macro tech 4k keyword"}},
            {{"text": "Detailed fact 2", "kw": "nature 4k keyword"}},
            {{"text": "Shocking reveal", "kw": "mystery 4k keyword"}},
            {{"text": "Conclusion", "kw": "future 4k keyword"}}
          ],
          "caption": "Viral educational caption with #shorts #science"
        }}
        """
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        data = json.loads(r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', ''))

        # C. NARRATION & NEURAL SYNC MATH
        full_speech = clean_text(" ".join([s['text'] for s in data['scenes']]))
        asyncio.run(generate_pro_voice(full_speech))
        audio = AudioFileClip("voice.mp3")

        char_weights =[]
        for scene in data['scenes']:
            t = scene['text']
            # Punctuation adds visual duration so the video breathes with the voice
            char_weights.append(len(t) + (30 if "." in t else 15 if "," in t else 0))
        
        total_w = sum(char_weights)
        headers = {"Authorization": PEXELS_KEY}
        video_clips, subs, current_time = [],[], 0

        # D. ASSEMBLE CINEMA LAYERS (4K Video Fetching)
        print("🎥 Building Neural-Sync HD Assets...")
        for i, scene in enumerate(data['scenes']):
            scene_dur = (char_weights[i] / total_w) * audio.duration
            p_res = requests.get(f"https://api.pexels.com/v1/videos/search?query={scene['kw']}&per_page=1&orientation=portrait", headers=headers).json()
            
            if p_res.get('videos'):
                v_url = max(p_res['videos'][0]['video_files'], key=lambda x: x['width'])['link']
                with open(f"v{i}.mp4", 'wb') as f: f.write(requests.get(v_url).content)
                
                # Format B-Roll: Crop to 9:16, Darken, Crossfade, Alternating Zoom
                v_clip = VideoFileClip(f"v{i}.mp4").without_audio().resize(height=1920).crop(x_center=540, width=1080).set_duration(scene_dur).crossfadein(0.4)
                v_clip = v_clip.fx(vfx.colorx, 0.6) # Cinematic darkening
                video_clips.append(v_clip)

            # 3-word Semantic Chunks (Y=1300 Safe Zone)
            words = clean_text(scene['text']).split()
            chunks =[" ".join(words[j:j+3]) for j in range(0, len(words), 3)]
            chunk_dur = scene_dur / len(chunks)
            for chunk in chunks:
                s = safe_text_clip(chunk, 100, 'white', chunk_dur, ('center', 1300))
                subs.append(s.set_start(current_time))
                current_time += chunk_dur

        bg_video = concatenate_videoclips(video_clips, method="compose")
        
        # STATIC PRO HEADER (Y=500 Profile Grid Safe)
        h_txt = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        header_clip = safe_text_clip(h_txt, 110, '#FFD700', audio.duration, ('center', 500))

        # E. AUDIO MIX & RENDER
        m_files =[f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.06)
        
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        print("🎬 Rendering 12,000k Video (This will take a few minutes)...")
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="12000k", audio_codec="aac")

        # F. THUMBNAIL FIX (Convert to RGB for safe upload)
        frame = final_video.get_frame(1.5)
        Image.fromarray(frame).convert("RGB").save("cover.jpg")

        # G. DUAL UPLOAD
        # 1. Instagram
        try:
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
            print("✅ IG Upload Success!")
        except Exception as e: print(f"❌ IG Error: {e}")
        
        # 2. YouTube
        if os.path.exists("youtube_token.json"):
            try:
                creds = Credentials.from_authorized_user_file('youtube_token.json')
                youtube = build('youtube', 'v3', credentials=creds)
                request_body = {'snippet': {'title': h_txt.upper()[:100], 'description': data['caption'], 'categoryId': '28'}, 'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}}
                youtube.videos().insert(part='snippet,status', body=request_body, media_body=MediaFileUpload("final.mp4", chunksize=-1, resumable=True)).execute()
                print("✅ YT Upload Success!")
            except Exception as e: print(f"❌ YT Error: {e}")

        # H. MEMORY SAVE
        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: The Opus Engine Run is Complete!")

    except Exception as e:
        print(f"❌ Fatal Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
