import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
from io import BytesIO

# --- 1. CORE REPAIRS (PIL & SSL) ---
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

# Premium Feeds
FEEDS = ["https://www.sciencealert.com/feed", "https://bigthink.com/feed/", "https://www.iflscience.com/rss"]

def clean_text(text):
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

def safe_text_clip(txt, fsize, clr, duration, pos, width=900):
    try:
        return TextClip(
            txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=4, method='caption', size=(width, None)
        ).set_duration(duration).set_position(pos)
    except:
        return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(duration)

# --- 2. THE CINEMA ENGINE ---
def job():
    print(f"🚀 V17.0 NEURAL SYNC ENGINE STARTING...")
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

        # B. GEMINI BRAIN (Advanced Scene Mapping)
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Article: '{full_info}'
        Task: Create a 60-second Documentary Reel. 
        Rules: 5 distinct scenes. Each scene must have its own text and visual keyword.
        Total words: ~130. Return ONLY JSON.
        {{
          "header": "3-word shocking title",
          "scenes": [
            {{"text": "Sentence 1 hook", "kw": "4k cinematic keyword"}},
            {{"text": "Sentence 2 explanation", "kw": "science detail keyword"}},
            {{"text": "Sentence 3 data", "kw": "macro tech keyword"}},
            {{"text": "Sentence 4 revelation", "kw": "space mystery keyword"}},
            {{"text": "Sentence 5 conclusion", "kw": "futuristic keyword"}}
          ],
          "caption": "Viral hashtags"
        }}
        """
        
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        data = json.loads(r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', ''))

        # C. VOICE GENERATION
        full_speech = " ".join([s['text'] for s in data['scenes']])
        full_speech = clean_text(full_speech)
        asyncio.run(edge_tts.Communicate(full_speech, "en-US-AndrewNeural", rate="+20%").save("voice.mp3"))
        audio = AudioFileClip("voice.mp3")

        # D. NEURAL SYNC CALCULATION
        # We calculate how much time each scene gets based on its character weight
        total_chars = len(full_speech)
        video_clips = []
        headers = {"Authorization": PEXELS_KEY}
        
        print("🎥 Fetching High-Res B-Roll...")
        for i, scene in enumerate(data['scenes']):
            scene_text = clean_text(scene['text'])
            # Weight-based duration
            scene_duration = (len(scene_text) / total_chars) * audio.duration
            
            # Fetch Highest Quality Video
            p_url = f"https://api.pexels.com/v1/videos/search?query={scene['kw']}+cinematic+4k&per_page=1&orientation=portrait"
            p_res = requests.get(p_url, headers=headers).json()
            
            if p_res.get('videos'):
                # Get the link for the highest resolution file
                v_files = p_res['videos'][0]['video_files']
                # Pick the file with highest width
                best_file = max(v_files, key=lambda x: x['width'])
                video_url = best_file['link']
                
                with open(f"temp_v{i}.mp4", 'wb') as f: f.write(requests.get(video_url).content)
                
                v_clip = VideoFileClip(f"temp_v{i}.mp4").without_audio().resize(height=1920)
                v_clip = v_clip.crop(x_center=v_clip.w/2, width=1080).set_duration(scene_duration).crossfadein(0.5)
                video_clips.append(v_clip)

        bg_video = concatenate_videoclips(video_clips, method="compose")

        # E. STATIC HEADER & KINETIC CAPTIONS
        h_text = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        header_clip = safe_text_clip(h_text, 110, '#FFD700', audio.duration, ('center', 400))

        # Dynamic Subtitles (Syncing word-by-word within each scene)
        subs = []
        current_time = 0
        for scene in data['scenes']:
            words = clean_text(scene['text']).split()
            scene_dur = (len(clean_text(scene['text'])) / total_chars) * audio.duration
            word_dur = scene_dur / len(words)
            
            for word in words:
                s = safe_text_clip(word, 120, 'white', word_dur, ('center', 1150)).set_start(current_time)
                subs.append(s)
                current_time += word_dur

        # F. MIX & RENDER
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.06)
        
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        final_video.write_videofile("final_reel.mp4", fps=24, codec="libx264", bitrate="12000k", audio_codec="aac")

        # G. UPLOAD
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        cl.clip_upload("final_reel.mp4", caption=data['caption'])
        
        with open("posted.txt", "a") as f: f.write(article.link + "\n")
        print("✅ SUCCESS: High-End Cinema Reel Live!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
