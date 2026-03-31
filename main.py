import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
from io import BytesIO

# --- 1. THE CRITICAL FIX (DO NOT REMOVE) ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
# -------------------------------------------

from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip
from moviepy.config import change_settings
from instagrapi import Client

# --- 2. CORE SETUP ---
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

FEEDS = ["https://bigthink.com/feed/", "https://www.sciencealert.com/feed", "https://www.livescience.com/feeds/all"]

def clean_text(text):
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

def safe_text_clip(txt, fsize, clr, duration, pos):
    clean_txt = clean_text(txt)
    if not clean_txt:
        return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(duration)
    try:
        return TextClip(
            clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=5, method='caption', size=(950, None)
        ).set_duration(duration).set_position(pos)
    except:
        return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(duration)

# --- 3. THE CINEMA ENGINE ---
def job():
    print(f"🚀 V15.1 CINEMA ENGINE: STARTING...")
    if os.path.exists("posted.txt"):
        with open("posted.txt", "r") as f: posted = f.read().splitlines()
    else: posted = []

    try:
        # A. SOURCING
        random.shuffle(FEEDS)
        feed = feedparser.parse(FEEDS[0])
        article = next((e for e in feed.entries if e.link not in posted), None)
        if not article: return
        
        full_context = f"TITLE: {article.title}. SUMMARY: {article.get('summary', '')}"
        print(f"🔬 TOPIC: {article.title}")

        # B. GEMINI AI SCRIPTING
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Article: '{full_context}'
        Task: Write a 50-second deep science documentary script. 
        Rules: 120 words. Academic and fast. Explain the 'How' in detail.
        Return ONLY JSON:
        {{
          "header": "3-word title",
          "speech": "Full 120-word script",
          "visual_vids": ["keyword1", "keyword2", "keyword3", "keyword4"],
          "caption": "Viral hashtags"
        }}
        """
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        raw = r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', '')
        data = json.loads(raw)

        # C. AUDIO & B-ROLL FETCHING
        asyncio.run(edge_tts.Communicate(clean_text(data['speech']), "en-US-AndrewNeural", rate="+22%").save("voice.mp3"))
        audio = AudioFileClip("voice.mp3")
        dur_per_vid = audio.duration / 4

        video_clips = []
        headers = {"Authorization": PEXELS_KEY}
        
        for i, kw in enumerate(data['visual_vids']):
            print(f"🎥 Fetching B-Roll for: {kw}")
            p_res = requests.get(f"https://api.pexels.com/v1/videos/search?query={kw}&per_page=1&orientation=portrait", headers=headers).json()
            if p_res.get('videos'):
                video_url = p_res['videos'][0]['video_files'][0]['link']
                v_data = requests.get(video_url).content
                with open(f"temp_v{i}.mp4", 'wb') as f: f.write(v_data)
                
                # Process the B-roll
                clip = VideoFileClip(f"temp_v{i}.mp4").without_audio().resize(height=1920)
                clip = clip.crop(x_center=clip.w/2, width=1080).set_duration(dur_per_vid).crossfadein(0.5)
                video_clips.append(clip)

        bg_video = concatenate_videoclips(video_clips, method="compose")

        # D. KINETIC TEXT LAYERS
        h_text = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        header_clip = safe_text_clip(h_text, 100, '#FFD700', audio.duration, ('center', 450))

        words = clean_text(data['speech']).split()
        chunks = [" ".join(words[i:i+2]) for i in range(0, len(words), 2)]
        dur_chunk = audio.duration / len(chunks)
        subs = []
        start_t = 0
        for chunk in chunks:
            s = safe_text_clip(chunk, 115, 'white', dur_chunk, 'center').set_start(start_t)
            subs.append(s)
            start_t += dur_chunk

        # E. MIX & RENDER
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.06)
        
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        final_video.write_videofile("final_reel.mp4", fps=24, codec="libx264", bitrate="8000k")

        # F. UPLOAD
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        cl.clip_upload("final_reel.mp4", caption=data['caption'])
        
        with open("posted.txt", "a") as f: f.write(article.link + "\n")
        print("✅ SUCCESS!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
