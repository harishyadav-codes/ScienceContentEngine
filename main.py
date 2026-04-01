import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, urllib.parse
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
PEXELS_KEY = os.getenv("PEXELS_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "Montserrat-Bold.ttf" 

SCIENCE_FEEDS = [
    "https://www.quantamagazine.org/feed/",
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/",
    "https://www.sciencealert.com/feed",
    "https://www.iflscience.com/rss"
]

# --- 2. LINGUISTIC & SYNC UTILS ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = text.replace("Universes", "Universe's").replace("universes", "universe's").replace("ligo", "LIGO").replace("Nasa", "NASA")
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+15%", pitch="-1Hz")
    word_timestamps = []
    with open("voice.mp3", "wb") as file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio": file.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start_sec = chunk["offset"] / 10000000.0
                dur_sec = chunk["duration"] / 10000000.0
                word_timestamps.append({"word": chunk["text"], "start": start_sec, "end": start_sec + dur_sec})
    return word_timestamps

def safe_text_clip(txt, fsize, clr, duration, pos, width=800):
    clean_txt = clean_text(txt)
    if not clean_txt: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))
    try:
        return TextClip(clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE, stroke_color='black', stroke_width=6, method='caption', size=(width, None)).set_duration(duration).set_position(pos)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

# --- 3. HYBRID MEDIA ENGINE (AI + PEXELS) ---
def generate_ai_image(prompt, filename):
    print(f"🎨 Generating AI Image: {prompt[:50]}...")
    style = "Cinematic documentary photography, hyper-realistic 8k, National Geographic style, dark mood, "
    safe_prompt = urllib.parse.quote(style + prompt)
    url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1400&height=2200&nologo=true" # Slightly larger for panning room
    try:
        res = requests.get(url, timeout=25)
        if res.status_code == 200:
            with open(filename, 'wb') as f: f.write(res.content)
            return True
    except: pass
    return False

def get_best_pexels_video(keyword, headers):
    try:
        res = requests.get(f"https://api.pexels.com/v1/videos/search?query={keyword}&per_page=1&orientation=portrait", headers=headers, timeout=12).json()
        v_list = res.get('videos', [])
        if v_list and len(v_list) > 0:
            files = v_list[0].get('video_files', [])
            if files: return max(files, key=lambda x: x.get('width', 0))['link']
    except: pass
    return None

def upload_to_youtube(video_path, title, description):
    if not os.path.exists("youtube_token.json"): return
    try:
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        youtube = build('youtube', 'v3', credentials=creds)
        youtube.videos().insert(part='snippet,status', body={
            'snippet': {'title': title[:100].upper(), 'description': description + "\n#shorts #science", 'categoryId': '28'},
            'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}
        }, media_body=MediaFileUpload(video_path, chunksize=-1, resumable=True)).execute()
        print("✅ YouTube Success!")
    except Exception as e: print(f"❌ YouTube Error: {e}")

def select_viral_topic(posted_links):
    print("📡 Scouring global journals for the ultimate topic...")
    candidates = []
    for url in SCIENCE_FEEDS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:5]:
                if entry.link not in posted_links:
                    candidates.append({"title": entry.title, "link": entry.link, "summary": entry.get('summary', '')})
        except: continue
    if not candidates: return None
    random.shuffle(candidates)
    titles = "\n".join([f"{i}: {clean_text(c['title'])}" for i, c in enumerate(candidates[:15])])
    prompt = f"Pick the ONE most mind-blowing Space/Science headline for a viral video. Return ONLY the number:\n{titles}"
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}", json={"contents": [{"parts":[{"text": prompt}]}]}).json()
        idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
        return candidates[idx]
    except: return candidates[0]

# --- 4. THE CINEMA MOTION ENGINE ---
def job():
    print(f"🚀 V38.0 CINEMA-MOTION ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else []

    try:
        article = select_viral_topic(posted)
        if not article: return
        print(f"🌟 TOPIC: {article['title']}")

        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Topic: '{article['title']}' | Info: '{article['summary']}'
        Task: 60s viral documentary script (150 words). 
        Structure: 1. Mysterious Hook. 2. How it works (The science). 3. Why it matters.
        Return ONLY JSON:
        {{
          "header": "3-word title",
          "scenes":[
            {{"text": "Sentence 1.", "use_ai": false, "kw": "literal keyword"}},
            {{"text": "Sentence 2.", "use_ai": true, "kw": "descriptive visual prompt"}},
            {{"text": "Sentence 3.", "use_ai": false, "kw": "literal keyword"}},
            {{"text": "Sentence 4.", "use_ai": true, "kw": "descriptive visual prompt"}},
            {{"text": "Sentence 5.", "use_ai": false, "kw": "literal keyword"}}
          ],
          "caption": "Viral educational caption"
        }}
        """
        payload = {"contents": [{"parts":[{"text": prompt}]}], "safetySettings": [{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}]}
        r = requests.post(g_url, json=payload).json()
        data = json.loads(r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', ''))

        full_speech = " ... ".join([clean_text(s['text']) for s in data['scenes']])
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        print("🎥 Producing Hybrid Motion Media...")
        headers = {"Authorization": PEXELS_KEY}
        media_clips = []
        words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
        curr_idx = 0
        
        for i, scene in enumerate(data['scenes']):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            start_t = word_timestamps[curr_idx]['start']
            dur = audio.duration - start_t if i == len(data['scenes'])-1 else max(0.5, word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start'] - start_t)
            curr_idx += num_w
            
            clip = None
            # AI IMAGE WITH PARALLAX MOTION
            if scene.get('use_ai'):
                if generate_ai_image(scene['kw'], f"m{i}.jpg"):
                    # Effect: Move the center of the image slightly while zooming
                    # This makes the 2D image feel like a 3D video clip
                    zoom_factor = 1.1 if i % 2 == 0 else 1.2
                    clip = ImageClip(f"m{i}.jpg").set_duration(dur).resize(lambda t: 1 + 0.1*t)
                    # Add sliding motion (Panning)
                    if i % 2 == 0:
                        clip = clip.set_position(lambda t: (int(-50 + 20*t), 'center'))
                    else:
                        clip = clip.set_position(lambda t: (int(0 - 20*t), 'center'))

            # PEXELS VIDEO
            if not clip:
                v_url = get_best_pexels_video(scene['kw'], headers)
                if v_url:
                    with open(f"m{i}.mp4", 'wb') as f: f.write(requests.get(v_url, timeout=20).content)
                    clip = VideoFileClip(f"m{i}.mp4").without_audio().resize(height=1920).crop(x_center=540, width=1080).set_duration(dur)
                else:
                    generate_ai_image(f"cinematic {scene['kw']} space", f"m{i}.jpg")
                    clip = ImageClip(f"m{i}.jpg").set_duration(dur).resize(lambda t: 1 + 0.06*t)

            media_clips.append(clip.crossfadein(0.5).fx(vfx.colorx, 0.65))

        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        # UI & SUBTITLES
        h_txt = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        header_clip = safe_text_clip(h_txt, 110, '#FFD700', audio.duration, ('center', 500))
        subs = [safe_text_clip(" ".join([w['word'] for w in word_timestamps[i:i+3]]), 100, 'white', (word_timestamps[i+2]['start'] - word_timestamps[i]['start'] if i+3 < len(word_timestamps) else audio.duration - word_timestamps[i]['start']), ('center', 1250)).set_start(word_timestamps[i]['start']) for i in range(0, len(word_timestamps), 3)]

        # MIX & RENDER
        bg_m = AudioFileClip(os.path.join("music", random.choice([f for f in os.listdir("music") if f.endswith(".mp3")]))).fx(vfx.loop, duration=audio.duration).volumex(0.06)
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="12000k", threads=os.cpu_count() or 4, preset="ultrafast")

        Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        
        # UPLOADS
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
        upload_to_youtube("final.mp4", h_txt, data['caption'])

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: Cinematic Motion Reel Live!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
