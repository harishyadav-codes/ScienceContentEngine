import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
from io import BytesIO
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

def clean_text(text):
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

def safe_text_clip(txt, fsize, clr, duration, pos, width=950):
    try:
        return TextClip(
            txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=6, method='caption', size=(width, None)
        ).set_duration(duration).set_position(pos)
    except:
        return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(duration)

# --- 2. THE CINEMA ENGINE ---
def job():
    print(f"🚀 V18.0 ALGORITHM-MAX ENGINE STARTING...")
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

        # B. GEMINI BRAIN (Aggressive Hooking)
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Article: '{full_info}'
        Task: Create a 50-second Viral Reel Script. 
        Rules: 
        1. THE HOOK: Start with 'STOP SCROLLING' or 'YOU'VE BEEN LIED TO' or a direct question.
        2. STRUCTURE: 5 scenes. No intros. Academic and shocking.
        3. TOTAL WORDS: 120 words exactly.
        Return ONLY JSON:
        {{
          "header": "3-word viral title",
          "scenes": [
            {{"text": "Sentence 1", "kw": "4k video keyword"}},
            {{"text": "Sentence 2", "kw": "science keyword"}},
            {{"text": "Sentence 3", "kw": "space keyword"}},
            {{"text": "Sentence 4", "kw": "tech keyword"}},
            {{"text": "Sentence 5", "kw": "futuristic keyword"}}
          ],
          "caption": "Viral hashtags"
        }}
        """
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        data = json.loads(r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', ''))

        # C. VOICE & PRODUCTION
        full_speech = " ".join([s['text'] for s in data['scenes']])
        full_speech = clean_text(full_speech)
        asyncio.run(edge_tts.Communicate(full_speech, "en-US-AndrewNeural", rate="+25%").save("voice.mp3"))
        audio = AudioFileClip("voice.mp3")

        total_chars = len(full_speech)
        video_clips = []
        headers = {"Authorization": PEXELS_KEY}
        
        for i, scene in enumerate(data['scenes']):
            scene_duration = (len(clean_text(scene['text'])) / total_chars) * audio.duration
            p_res = requests.get(f"https://api.pexels.com/v1/videos/search?query={scene['kw']}+cinematic&per_page=1&orientation=portrait", headers=headers).json()
            if p_res.get('videos'):
                v_url = max(p_res['videos'][0]['video_files'], key=lambda x: x['width'])['link']
                with open(f"v{i}.mp4", 'wb') as f: f.write(requests.get(v_url).content)
                v_clip = VideoFileClip(f"v{i}.mp4").without_audio().resize(height=1920).crop(x_center=540, width=1080).set_duration(scene_duration).crossfadein(0.5)
                video_clips.append(v_clip)

        bg_video = concatenate_videoclips(video_clips, method="compose")

        # D. REFINED UI LAYOUT (Close focal point)
        h_text = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        header_clip = safe_text_clip(h_text, 100, '#FFD700', audio.duration, ('center', 550))

        # 3-word "Contextual" Chunking
        subs = []
        current_time = 0
        for scene in data['scenes']:
            words = clean_text(scene['text']).split()
            scene_dur = (len(clean_text(scene['text'])) / total_chars) * audio.duration
            # Create chunks of 3 words
            chunks = [" ".join(words[j:j+3]) for j in range(0, len(words), 3)]
            chunk_dur = scene_dur / len(chunks)
            
            for chunk in chunks:
                # Highlight logic: If chunk contains big science words, turn it LIME GREEN
                color = "#32CD32" if any(w in chunk.lower() for w in ['space', 'monster', 'monsters', 'black hole', 'quantum', 'mystery', 'shocking']) else 'white'
                
                s = safe_text_clip(chunk, 110, color, chunk_dur, ('center', 1050), width=850).set_start(current_time)
                subs.append(s)
                current_time += chunk_dur

        # E. AUDIO MIX (High Energy Phonk)
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.12)
        
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        final_video.write_videofile("final_reel.mp4", fps=24, codec="libx264", bitrate="12000k")

        # F. UPLOAD
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        cl.clip_upload("final_reel.mp4", caption=data['caption'])
        
        with open("posted.txt", "a") as f: f.write(article.link + "\n")
        print("✅ SUCCESS: Viral Engine v18 Active.")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
