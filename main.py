import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
from io import BytesIO
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance
ssl._create_default_https_context = ssl._create_unverified_context

from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip
from moviepy.config import change_settings
from instagrapi import Client
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials

# --- 1. CORE SETUP ---
if platform.system() == "Windows":
    change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})
else:
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})

GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "Montserrat-Bold.ttf" 

SCIENCE_FEEDS = [
    "https://www.quantamagazine.org/feed/",
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://phys.org/rss-feed/",
    "https://www.space.com/feeds/all",
    "https://bigthink.com/feed/",
    "https://www.iflscience.com/rss"
]

# --- 2. LINGUISTIC REFINER ---
def refine_linguistics(text):
    text = text.replace("Universes", "Universe's").replace("universes", "universe's")
    text = text.replace("ligo", "LIGO").replace("Nasa", "NASA").replace("nasa", "NASA")
    return re.sub(r'\(.*?\)|\[.*?\]', '', text).strip()

async def generate_pro_voice(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+22%")
    await communicate.save("voice.mp3")

def safe_text_clip(txt, fsize, clr, duration, pos, width=900, shadow=True):
    try:
        return TextClip(
            txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=5 if shadow else 2, 
            method='caption', size=(width, None)
        ).set_duration(duration).set_position(pos)
    except:
        return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(duration)

# --- 3. THE VIRAL CURATOR ---
def select_best_topic(posted_links):
    all_candidates = []
    boring = ['knee', 'pain', 'exercise', 'diet', 'health', 'benefit']
    for url in SCIENCE_FEEDS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:5]:
                if entry.link not in posted_links and not any(w in entry.title.lower() for w in boring):
                    all_candidates.append({"title": entry.title, "link": entry.link, "summary": entry.get('summary', '')})
        except: continue
    
    if not all_candidates: return None
    titles_list = "\n".join([f"{i}: {c['title']}" for i, c in enumerate(all_candidates[:15])])
    g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
    prompt = f"Pick the ONE most mind-blowing headline for a viral video. Return ONLY the number:\n{titles_list}"
    
    try:
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        winner_idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
        return all_candidates[winner_idx]
    except: return random.choice(all_candidates)

# --- 4. THE ENGINE ---
def job():
    print(f"🚀 V23.0 CINEMA MASTER STARTING...")
    if os.path.exists("posted.txt"):
        with open("posted.txt", "r") as f: posted = f.read().splitlines()
    else: posted = []

    try:
        # A. SOURCING
        article = select_best_topic(posted)
        if not article: return
        print(f"🌟 WINNING TOPIC: {article['title']}")

        # B. GEMINI BRAIN (Semantic Phrasing + Space-Strict Visuals)
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Fact: '{article['title']}' | Info: '{article['summary']}'
        Create a 60-second Documentary script.
        LINGUISTIC RULES:
        1. NO CONJUNCTION HANG: End phrases on nouns/verbs. 
        2. ~140 words. Explain the 'unseen mechanism' of this science.
        3. VISUALS: Keywords MUST be cinematic/space related. (No boats/nature if space topic).
        Return ONLY JSON:
        {{
          "header": "3-word title",
          "scenes": [
            {{"captions": ["Phrase 1", "Phrase 2"], "kw": "cinematic 4k keyword"}},
            {{"captions": ["Phrase 3", "Phrase 4"], "kw": "science 4k keyword"}},
            {{"captions": ["Phrase 5", "Phrase 6"], "kw": "space 4k keyword"}},
            {{"captions": ["Phrase 7", "Phrase 8"], "kw": "macro 4k keyword"}},
            {{"captions": ["Phrase 9", "Phrase 10"], "kw": "future 4k keyword"}},
            {{"captions": ["Phrase 11", "Phrase 12"], "kw": "mystery 4k keyword"}}
          ],
          "caption": "Viral hashtags"
        }}
        """
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        data = json.loads(r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', ''))

        # C. PRODUCTION
        full_speech = refine_linguistics(" ".join([" ".join(s['captions']) for s in data['scenes']]))
        asyncio.run(generate_pro_voice(full_speech))
        audio = AudioFileClip("voice.mp3")

        char_weights = []
        for scene in data['scenes']:
            txt = " ".join(scene['captions'])
            w = len(txt) + (30 if "." in txt else 15 if "," in txt else 0)
            char_weights.append(w)
        
        total_w = sum(char_weights)
        video_clips, subs, current_time, headers = [], [], 0, {"Authorization": PEXELS_KEY}

        print("🎥 Building Neural-Sync HD Assets...")
        for i, scene in enumerate(data['scenes']):
            scene_dur = (char_weights[i] / total_w) * audio.duration
            p_res = requests.get(f"https://api.pexels.com/v1/videos/search?query={scene['kw']}+4k&per_page=1&orientation=portrait", headers=headers).json()
            
            if p_res.get('videos'):
                v_url = max(p_res['videos'][0]['video_files'], key=lambda x: x['width'])['link']
                with open(f"v{i}.mp4", 'wb') as f: f.write(requests.get(v_url).content)
                v_clip = VideoFileClip(f"v{i}.mp4").without_audio().resize(height=1920).crop(x_center=540, width=1080).set_duration(scene_dur).crossfadein(0.4)
                video_clips.append(v_clip)

            # Phrasing Logic Subtitles
            scene_chars = sum(len(p) for p in scene['captions'])
            for phrase in scene['captions']:
                p_clean = refine_linguistics(phrase)
                p_dur = (len(p_clean) / scene_chars) * scene_dur
                
                # Rule: Bottom-Third (y=1450) and smaller font (90) for high-end look
                s = safe_text_clip(p_clean, 90, 'white', p_dur, ('center', 1450))
                s = s.set_start(current_time).resize(lambda t: 1 + 0.03*t)
                subs.append(s)
                current_time += p_dur

        bg_video = concatenate_videoclips(video_clips, method="compose")
        h_text = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        header_clip = safe_text_clip(refine_linguistics(h_text), 95, '#FFD700', audio.duration, ('center', 450))

        # D. MIX & RENDER
        bg_m = AudioFileClip(os.path.join("music", random.choice([f for f in os.listdir("music") if f.endswith(".mp3")]))).fx(vfx.loop, duration=audio.duration).volumex(0.06)
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        
        # EXPORT
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="14000k")

        # E. BEST THUMBNAIL SELECTION
        # Save frame at 1.5 seconds as the high-res cover
        final_video.save_frame("cover.jpg", t=1.5)

        # F. DUAL UPLOAD
        # Instagram with Custom Cover
        try:
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
            print("✅ Instagram Success!")
        except Exception as e: print(f"❌ IG Error: {e}")
        
        # YouTube
        if os.path.exists("youtube_token.json"):
            creds = Credentials.from_authorized_user_file('youtube_token.json')
            youtube = build('youtube', 'v3', credentials=creds)
            request_body = {'snippet': {'title': h_text.upper(), 'description': data['caption'] + "\n#shorts #science", 'categoryId': '28'}, 'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}}
            youtube.videos().insert(part='snippet,status', body=request_body, media_body=MediaFileUpload("final.mp4", chunksize=-1, resumable=True)).execute()
            print("✅ YouTube Success!")

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
