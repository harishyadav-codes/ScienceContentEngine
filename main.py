import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
from io import BytesIO
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip
from moviepy.config import change_settings
from instagrapi import Client

# --- YOUTUBE IMPORTS ---
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials

# --- 1. CORE REPAIRS & ENGINES ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance

ssl._create_default_https_context = ssl._create_unverified_context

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

FEEDS = ["https://www.sciencealert.com/feed", "https://bigthink.com/feed/", "https://www.iflscience.com/rss"]

# --- 2. LINGUISTIC & UPLOAD UTILS ---
def refine_linguistics(text):
    """Rule 3: Corrects grammar and enforces acronym casing"""
    text = text.replace("Universes", "Universe's").replace("universes", "universe's")
    text = text.replace("ligo", "LIGO").replace("Ligo", "LIGO").replace("Nasa", "NASA")
    return re.sub(r'\(.*?\)|\[.*?\]', '', text).strip()

def upload_to_youtube(video_path, title, description):
    try:
        print("📺 Uploading to YouTube Shorts...")
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        youtube = build('youtube', 'v3', credentials=creds)
        request_body = {
            'snippet': {
                'title': title[:100].upper(),
                'description': description + "\n\n#shorts #science #discovery #fact",
                'categoryId': '28' 
            },
            'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}
        }
        media = MediaFileUpload(video_path, chunksize=-1, resumable=True)
        youtube.videos().insert(part='snippet,status', body=request_body, media_body=media).execute()
        print("✅ YouTube Success!")
    except Exception as e: print(f"❌ YouTube Error: {e}")

def safe_text_clip(txt, fsize, clr, duration, pos):
    try:
        return TextClip(txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
                        stroke_color='black', stroke_width=5, method='caption', size=(920, None)
        ).set_duration(duration).set_position(pos)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(duration)

async def generate_pro_voice(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+22%")
    await communicate.save("voice.mp3")

# --- 3. THE ENGINE ---
def job():
    print(f"🚀 V21.0 DUAL-PLATFORM LINGUISTIC ENGINE STARTING...")
    if os.path.exists("posted.txt"):
        with open("posted.txt", "r") as f: posted = f.read().splitlines()
    else: posted = []

    try:
        # A. SOURCING
        random.shuffle(FEEDS)
        feed = feedparser.parse(FEEDS[0])
        article = next((e for e in feed.entries if e.link not in posted), None)
        if not article: return
        print(f"🔬 TOPIC: {article.title}")

        # B. GEMINI BRAIN (Rule 1 & 2: Phrasing Integrity)
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Article: '{article.title}'
        Task: Create a 6-scene Documentary script.
        LINGUISTIC RULES:
        1. NO CONJUNCTION HANG: Never end a caption with 'and', 'but', 'the', or 'a'.
        2. NOUN-PHRASE INTEGRITY: Keep adjectives and nouns together.
        3. Explain the data clearly. ~130 words.
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "scenes": [
            {{"captions": ["Meaningful Phrase 1", "Meaningful Phrase 2"], "kw": "cinematic 4k keyword"}},
            {{"captions": ["Meaningful Phrase 3", "Meaningful Phrase 4"], "kw": "science 4k keyword"}},
            {{"captions": ["Meaningful Phrase 5", "Meaningful Phrase 6"], "kw": "space 4k keyword"}},
            {{"captions": ["Meaningful Phrase 7", "Meaningful Phrase 8"], "kw": "macro 4k keyword"}},
            {{"captions": ["Meaningful Phrase 9", "Meaningful Phrase 10"], "kw": "tech 4k keyword"}},
            {{"captions": ["Meaningful Phrase 11", "Meaningful Phrase 12"], "kw": "future 4k keyword"}}
          ],
          "caption": "Instagram caption"
        }}
        """
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        raw_node = r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', '')
        data = json.loads(raw_node)

        # C. PRODUCTION PREP (Voice & Character Weighting)
        full_speech = refine_linguistics(" ".join([" ".join(s['captions']) for s in data['scenes']]))
        asyncio.run(generate_pro_voice(full_speech))
        audio = AudioFileClip("voice.mp3")

        # Neural Pacing: Commas and periods add duration "weight"
        char_weights = []
        for scene in data['scenes']:
            scene_text = " ".join(scene['captions'])
            weight = len(scene_text)
            if "." in scene_text: weight += 20 
            if "," in scene_text: weight += 10
            char_weights.append(weight)
        
        total_weight = sum(char_weights)
        video_clips = []
        subs = []
        current_time = 0
        headers = {"Authorization": PEXELS_KEY}

        # D. SCENE & SUBTITLE ASSEMBLY
        print("🎥 Building Neural-Sync HD Assets...")
        for i, scene in enumerate(data['scenes']):
            scene_dur = (char_weights[i] / total_weight) * audio.duration
            
            p_url = f"https://api.pexels.com/v1/videos/search?query={scene['kw']}+4k&per_page=1&orientation=portrait"
            p_res = requests.get(p_url, headers=headers).json()
            if p_res.get('videos'):
                v_files = p_res['videos'][0]['video_files']
                v_url = max(v_files, key=lambda x: x['width'])['link']
                with open(f"v{i}.mp4", 'wb') as f: f.write(requests.get(v_url).content)
                v_clip = VideoFileClip(f"v{i}.mp4").without_audio().resize(height=1920).crop(x_center=540, width=1080).set_duration(scene_dur).crossfadein(0.4)
                video_clips.append(v_clip)

            scene_char_count = sum(len(p) for p in scene['captions'])
            for phrase in scene['captions']:
                clean_p = refine_linguistics(phrase)
                phrase_dur = (len(clean_p) / scene_char_count) * scene_dur
                # Rule 5: Bottom-Third Alignment (y=1400)
                s = safe_text_clip(clean_p, 95, 'white', phrase_dur, ('center', 1400))
                subs.append(s.set_start(current_time).resize(lambda t: 1 + 0.02*t))
                current_time += phrase_dur

        bg_video = concatenate_videoclips(video_clips, method="compose")
        h_text = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        header_clip = safe_text_clip(refine_linguistics(h_text), 105, '#FFD700', audio.duration, ('center', 480))

        # E. MIX & RENDER
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.06)
        
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="12000k")

        # F. DUAL UPLOAD
        # 1. Instagram
        try:
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            cl.clip_upload("final.mp4", caption=data['caption'])
            print("✅ Instagram Post Success")
        except Exception as e: print(f"❌ Instagram Error: {e}")

        # 2. YouTube
        if os.path.exists("youtube_token.json"):
            upload_to_youtube("final.mp4", h_text, data['caption'])
        else:
            print("⏭️ youtube_token.json missing. Skipping YouTube.")

        with open("posted.txt", "a") as f: f.write(article.link + "\n")
        print("✅ SUCCESS: Dual Post Complete!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
