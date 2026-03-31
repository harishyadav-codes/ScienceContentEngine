import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
import urllib.parse
from io import BytesIO

# --- 1. CORE REPAIRS & SECURITY ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance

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
PEXELS_KEY = os.getenv("PEXELS_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "Montserrat-Bold.ttf" 

SCIENCE_FEEDS =[
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://phys.org/rss-feed/",
    "https://www.space.com/feeds/all",
    "https://bigthink.com/feed/"
]

# --- 2. LINGUISTIC & SYNC UTILS ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = text.replace("Universes", "Universe's").replace("universes", "universe's")
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+15%", pitch="-1Hz")
    word_timestamps =[]
    with open("voice.mp3", "wb") as file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                file.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start_sec = chunk["offset"] / 10000000.0
                dur_sec = chunk["duration"] / 10000000.0
                word_timestamps.append({"word": chunk["text"], "start": start_sec, "end": start_sec + dur_sec})
    return word_timestamps

def safe_text_clip(txt, fsize, clr, duration, pos, width=850):
    if not txt.strip() or duration <= 0: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))
    try:
        return TextClip(txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE, stroke_color='black', stroke_width=6, method='caption', size=(width, None)).set_duration(duration).set_position(pos)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

# --- 3. THE HYBRID MEDIA ENGINE (AI + PEXELS) ---
def generate_ai_image(prompt, filename):
    """Generates a free 4K AI image using Pollinations API"""
    print(f"🎨 Generating AI Image for: '{prompt}'")
    # Force cinematic styling so it blends with real video
    style_prompt = f"National Geographic documentary film still, 8k hyper-realistic photography, dark cinematic lighting, {prompt}"
    safe_prompt = urllib.parse.quote(style_prompt)
    url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1080&height=1920&nologo=true"
    
    try:
        res = requests.get(url, timeout=20)
        with open(filename, 'wb') as f: f.write(res.content)
        return True
    except Exception as e:
        print(f"❌ AI Image failed: {e}")
        return False

def get_best_pexels_video(keyword, headers):
    try:
        res = requests.get(f"https://api.pexels.com/v1/videos/search?query={keyword}&per_page=1&orientation=portrait", headers=headers, timeout=10).json()
        if res.get('videos') and len(res['videos']) > 0:
            return max(res['videos'][0]['video_files'], key=lambda x: x.get('width', 0))['link']
    except: pass
    return None

# --- 4. THE VIRAL CURATOR ---
def select_viral_topic(posted_links):
    print("📡 Scouring for high-signal science...")
    candidates = []
    boring =['knee', 'pain', 'exercise', 'diet', 'health', 'benefit']
    for url in SCIENCE_FEEDS:
        try:
            for entry in feedparser.parse(url).entries[:3]:
                if entry.link not in posted_links and not any(w in entry.title.lower() for w in boring):
                    candidates.append({"title": entry.title, "link": entry.link, "summary": entry.get('summary', '')})
        except: continue
    
    if not candidates: return None
    titles = "\n".join([f"{i}: {c['title']}" for i, c in enumerate(candidates[:15])])
    prompt = f"Pick the ONE most mind-blowing Space or Physics headline. Return ONLY the integer number:\n\n{titles}"
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}", json={"contents": [{"parts":[{"text": prompt}]}]}).json()
        idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
        return candidates[idx] if 0 <= idx < len(candidates) else candidates[0]
    except: return random.choice(candidates)

# --- 5. THE MASTER JOB ---
def job():
    print(f"🚀 V35.0 HYBRID CINEMA ENGINE: STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else[]

    try:
        article = select_viral_topic(posted)
        if not article: return
        print(f"🌟 TOPIC: {article['title']}")

        # A. GEMINI (THE ART DIRECTOR)
        prompt = f"""
        Fact: '{article['title']}'. Summary: '{article['summary']}'
        Create a 60s viral documentary script (140 words). 
        VISUAL RULES: You are the Art Director. 
        If a scene describes a real, generic thing (like 'telescope' or 'scientist'), set "use_ai" to false and provide a 1-word "kw" for stock video.
        If a scene describes a complex, abstract, or historical event (like 'black hole devouring star', 'big bang', 'alien landscape'), set "use_ai" to true and provide a highly descriptive "kw".
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "scenes":[
            {{"text": "Sentence 1.", "use_ai": true, "kw": "descriptive AI prompt"}},
            {{"text": "Sentence 2.", "use_ai": false, "kw": "1-word stock keyword"}}
          ],
          "caption": "Viral caption"
        }}
        """
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}", json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        data = json.loads(r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', ''))

        # B. AUDIO SYNC
        full_speech = " ... ".join([clean_text(s['text']) for s in data['scenes']])
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        # C. KINETIC SUBTITLES
        subs =[]
        for i in range(0, len(word_timestamps), 2):
            chunk = word_timestamps[i:i+2]
            chunk_text = " ".join([w['word'] for w in chunk])
            start_t = chunk[0]['start']
            duration = audio.duration - start_t if i + 2 >= len(word_timestamps) else word_timestamps[i+2]['start'] - start_t
            s = safe_text_clip(chunk_text, 105, 'white', duration, ('center', 1300))
            subs.append(s.set_start(start_t))

        # D. HYBRID MEDIA FETCHING (PEXELS + AI)
        print("🎥 Fetching Hybrid Assets...")
        headers = {"Authorization": PEXELS_KEY}
        media_clips = []
        
        words_per_scene =[len(clean_text(s['text']).split()) for s in data['scenes']]
        current_word_idx = 0
        
        for i, scene in enumerate(data['scenes']):
            num_words = words_per_scene[i]
            if current_word_idx >= len(word_timestamps): break 
            
            scene_start = word_timestamps[current_word_idx]['start']
            scene_dur = audio.duration - scene_start if i == len(data['scenes']) - 1 else max(0.5, word_timestamps[min(current_word_idx + num_words, len(word_timestamps) - 1)]['start'] - scene_start)
            current_word_idx += num_words
            
            clip = None
            # 1. TRY AI IMAGE IF REQUESTED
            if scene.get('use_ai', False):
                if generate_ai_image(scene['kw'], f"m{i}.jpg"):
                    # Add Ken Burns zoom to AI Image
                    zoom = (lambda t: 1 + 0.08*t) if i % 2 == 0 else (lambda t: 1.15 - 0.08*t)
                    clip = ImageClip(f"m{i}.jpg").set_duration(scene_dur).resize(zoom)

            # 2. TRY PEXELS VIDEO IF REQUESTED (OR IF AI FAILED)
            if clip is None:
                v_url = get_best_pexels_video(scene['kw'], headers)
                if v_url:
                    with open(f"m{i}.mp4", 'wb') as f: f.write(requests.get(v_url).content)
                    clip = VideoFileClip(f"m{i}.mp4").without_audio().resize(height=1920).crop(x_center=540, width=1080).set_duration(scene_dur)
                else:
                    # Ultimate Fallback: Generate an AI image anyway if Pexels finds nothing
                    generate_ai_image(f"cinematic {scene['kw']}", f"m{i}.jpg")
                    clip = ImageClip(f"m{i}.jpg").set_duration(scene_dur).resize(lambda t: 1 + 0.05*t)

            # Unified Color Grading for Cohesion
            clip = clip.crossfadein(0.4).fx(vfx.colorx, 0.65)
            media_clips.append(clip)

        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        # E. STATIC HEADER
        h_txt = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        header_clip = safe_text_clip(h_txt, 110, '#FFD700', audio.duration, ('center', 500))

        # F. MIX & RENDER
        m_files =[f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.06)
        
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        print("🎬 Rendering Hybrid Cinema Video...")
        threads_count = os.cpu_count() or 4
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="12000k", threads=threads_count, preset="ultrafast")

        # G. UPLOADS
        Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
        print("✅ Instagram Success!")

        if os.path.exists("youtube_token.json"):
            try:
                creds = Credentials.from_authorized_user_file('youtube_token.json')
                youtube = build('youtube', 'v3', credentials=creds)
                req_body = {'snippet': {'title': h_txt.upper()[:100], 'description': data['caption'], 'categoryId': '28'}, 'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}}
                youtube.videos().insert(part='snippet,status', body=req_body, media_body=MediaFileUpload("final.mp4", chunksize=-1, resumable=True)).execute()
                print("✅ YouTube Success!")
            except Exception as e: print(f"❌ YouTube Error: {e}")

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ FULL SUCCESS: Hybrid Engine Run Complete!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
