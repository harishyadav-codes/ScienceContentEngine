import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
from io import BytesIO

# --- 1. CORE REPAIRS ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance

ssl._create_default_https_context = ssl._create_unverified_context

from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip
from moviepy.config import change_settings
from instagrapi import Client

# SMART IMAGEMAGICK PATH
if platform.system() == "Windows":
    change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})
else:
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})

GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "Montserrat-Bold.ttf"

FEEDS = ["https://www.sciencealert.com/feed", "https://bigthink.com/feed/", "https://www.iflscience.com/rss"]

# --- 2. UTILS ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_voice(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+22%")
    await communicate.save("voice.mp3")

def safe_text_clip(txt, fsize, clr, duration, pos, width=950, is_highlight=False):
    try:
        # High-End Typography: Subtle stroke and larger font for highlights
        return TextClip(
            txt.upper(), fontsize=fsize + (15 if is_highlight else 0), 
            color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=5, method='caption', size=(width, None)
        ).set_duration(duration).set_position(pos)
    except:
        return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(duration)

# --- 3. THE CINEMA ENGINE ---
def job():
    print(f"🚀 V19.0 SEMANTIC-SYNC ENGINE STARTING...")
    if os.path.exists("posted.txt"):
        with open("posted.txt", "r") as f: posted = f.read().splitlines()
    else: posted = []

    try:
        # A. SOURCING
        random.shuffle(FEEDS)
        feed = feedparser.parse(FEEDS[0])
        article = next((e for e in feed.entries if e.link not in posted), None)
        if not article: return
        
        full_info = f"Topic: {article.title}. Summary: {article.get('summary', '')}"
        print(f"🔬 TOPIC: {article.title}")

        # B. GEMINI BRAIN (Semantic Phrasing Mode)
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        
        # We tell Gemini to group words into "Captions" (Semantic Phrasing)
        prompt = f"""
        Article: '{full_info}'
        Task: 45-second Viral Script. 
        Rules: Split the script into natural 'Human Clusters' (1-4 words each).
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "scenes": [
            {{"captions": ["Natural phrase 1", "Natural phrase 2"], "kw": "cinematic keyword"}},
            {{"captions": ["Natural phrase 3", "Natural phrase 4"], "kw": "visual keyword"}}
          ],
          "caption": "Instagram caption"
        }}
        """
        
        response = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        
        # Multi-layer JSON parsing for list/dict flexibility
        raw_node = response.get('candidates', [{}])[0].get('content', {}).get('parts', [{}])[0].get('text', '')
        data = json.loads(raw_node.strip().replace('```json', '').replace('```', ''))

        # C. VOICE & AUDIO PREP
        full_speech = ""
        for scene in data['scenes']:
            full_speech += " ".join(scene['captions']) + " "
        
        clean_speech = clean_text(full_speech)
        asyncio.run(generate_voice(clean_speech))
        audio = AudioFileClip("voice.mp3")

        # D. NEURAL TIMING & VIDEO ASSEMBLY
        total_chars = len(clean_speech)
        video_clips = []
        subs = []
        current_time = 0
        headers = {"Authorization": PEXELS_KEY}
        
        for i, scene in enumerate(data['scenes']):
            scene_text = clean_text(" ".join(scene['captions']))
            scene_duration = (len(scene_text) / total_chars) * audio.duration
            
            # 1. Video Sourcing (Scene Specific)
            p_res = requests.get(f"https://api.pexels.com/v1/videos/search?query={scene['kw']}+cinematic&per_page=1&orientation=portrait", headers=headers).json()
            if p_res.get('videos'):
                v_url = max(p_res['videos'][0]['video_files'], key=lambda x: x['width'])['link']
                with open(f"v{i}.mp4", 'wb') as f: f.write(requests.get(v_url).content)
                v_clip = VideoFileClip(f"v{i}.mp4").without_audio().resize(height=1920).crop(x_center=540, width=1080).set_duration(scene_duration).crossfadein(0.4)
                video_clips.append(v_clip)

            # 2. Semantic Subtitles (Syncing phrase-by-phrase)
            scene_char_count = len(scene_text)
            for phrase in scene['captions']:
                clean_phrase = clean_text(phrase)
                # Calculate phrase duration based on its character weight within the scene
                phrase_dur = (len(clean_phrase) / scene_char_count) * scene_duration
                
                # Intelligent Highlighting (Green for impact)
                is_high = any(w in clean_phrase.lower() for w in ['monster', 'secret', 'shocking', 'death', 'illegal', 'danger', 'unknown'])
                clr = "#32CD32" if is_high else "white"
                
                # Create the text clip with a slight zoom "pop"
                s = safe_text_clip(clean_phrase, 105, clr, phrase_dur, ('center', 1050), is_highlight=is_high)
                s = s.set_start(current_time).resize(lambda t: 1 + 0.03*t)
                subs.append(s)
                current_time += phrase_dur

        bg_video = concatenate_videoclips(video_clips, method="compose")

        # E. STATIC TV-NEWS HEADER
        h_text = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        header_clip = safe_text_clip(h_text, 105, '#FFD700', audio.duration, ('center', 480))

        # F. FINAL MIX
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.08)
        
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        final_video.write_videofile("final_reel.mp4", fps=24, codec="libx264", bitrate="12000k")

        # G. UPLOAD
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        cl.clip_upload("final_reel.mp4", caption=data['caption'])
        
        with open("posted.txt", "a") as f: f.write(article.link + "\n")
        print("✅ SUCCESS: Pro Semantic Reel Live!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
