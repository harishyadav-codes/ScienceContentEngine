import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, urllib.parse
import concurrent.futures
from io import BytesIO

# --- 1. CORE REPAIRS ---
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

SCIENCE_FEEDS =[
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
    # 15% rate is the gold standard for educational retention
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
        return TextClip(
            clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=6, method='caption', size=(width, None)
        ).set_duration(duration).set_position(pos)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

# --- 3. HYBRID ASSET ENGINE ---
def generate_ai_image(prompt, filename):
    print(f"🎨 Art Directing AI: '{prompt[:40]}...'")
    style = "Cinematic IMAX documentary shot, hyper-realistic, 8k, scientific concept, dark moody lighting, "
    safe_prompt = urllib.parse.quote(style + prompt)
    url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1400&height=2200&nologo=true"
    try:
        res = requests.get(url, timeout=25)
        if res.status_code == 200:
            with open(filename, 'wb') as f: f.write(res.content)
            return True
    except: pass
    return False

def get_best_pexels_video(keyword, headers):
    search_queries = [keyword, " ".join(keyword.split()[:2]), "cosmic space nebula"]
    for query in search_queries:
        if not query.strip(): continue
        try:
            res = requests.get(f"https://api.pexels.com/v1/videos/search?query={query}&per_page=1&orientation=portrait", headers=headers, timeout=12).json()
            if res.get('videos') and len(res['videos']) > 0:
                return max(res['videos'][0]['video_files'], key=lambda x: x.get('width', 0))['link']
        except: pass
    return None

def upload_to_youtube(video_path, title, description):
    if not os.path.exists("youtube_token.json"): return
    try:
        print("📺 Uploading to YouTube Shorts...")
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        youtube = build('youtube', 'v3', credentials=creds)
        youtube.videos().insert(part='snippet,status', body={
            'snippet': {'title': title[:100].upper(), 'description': description + "\n#shorts #science", 'categoryId': '28'},
            'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}
        }, media_body=MediaFileUpload(video_path, chunksize=-1, resumable=True)).execute()
        print("✅ YouTube Success!")
    except Exception as e: print(f"❌ YouTube Error: {e}")

# --- 4. THE VIRAL CURATOR ---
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
    prompt = f"Pick the ONE most mind-blowing Space/Physics headline for students. Return ONLY the number:\n{titles}"
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}", json={"contents": [{"parts":[{"text": prompt}]}]}).json()
        if 'candidates' in r:
            idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
            return candidates[idx]
    except: pass
    return candidates[0]

# --- 5. THE MASTER JOB ---
def job():
    print(f"🚀 V39.0 DOCUMENTARY ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else []

    try:
        article = select_viral_topic(posted)
        if not article: return
        print(f"🌟 TOPIC: {article['title']}")

        # A. ROBUST GEMINI CALL
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Article: '{article['title']}' | Info: '{article['summary']}'
        Task: 60s viral documentary script (150 words). 
        Rules: 1. Explain Like I'm 15 (Simple analogies). 2. Hook -> Mechanism -> Revelation.
        Return ONLY JSON:
        {{
          "header": "3-word title",
          "scenes":[
            {{"text": "Sentence 1.", "use_ai": false, "kw": "literal keyword"}},
            {{"text": "Sentence 2.", "use_ai": true, "kw": "cinematic prompt"}},
            {{"text": "Sentence 3.", "use_ai": false, "kw": "literal keyword"}},
            {{"text": "Sentence 4.", "use_ai": true, "kw": "cinematic prompt"}},
            {{"text": "Sentence 5.", "use_ai": false, "kw": "literal keyword"}}
          ],
          "caption": "Viral educational caption"
        }}
        """
        payload = {"contents": [{"parts":[{"text": prompt}]}], "safetySettings": [{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}]}
        
        try:
            r = requests.post(g_url, json=payload).json()
            if 'candidates' in r:
                data = json.loads(r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', ''))
            else: raise ValueError("Safety Block")
        except:
            print("⚠️ AI Blocked. Activating Ironclad Fallback.")
            h_words = article['title'].split()[:3]
            data = {"header": " ".join(h_words), "scenes": [{"text": f"Have you heard the latest about {article['title']}?", "use_ai": False, "kw": "space galaxy"}, {"text": "This discovery is rewriting everything we thought we knew about our universe.", "use_ai": True, "kw": "nebula explosion cinematic"}, {"text": "Scientists are working around the clock to understand these bizarre new signals.", "use_ai": False, "kw": "scientist telescope"}, {"text": "It proves that the cosmos is much more active than it looks from Earth.", "use_ai": True, "kw": "black hole gravity"}, {"text": "Follow for your daily dose of mind-blowing science.", "use_ai": False, "kw": "futuristic technology"}], "caption": f"Unbelievable! 🤯\n\n{article['title']}\n\n#science #space"}

        # B. AUDIO & PERFECT SYNC
        full_speech = " ... ".join([clean_text(s['text']) for s in data['scenes']])
        print("🎙️ Neural Syncing...")
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        # C. HYBRID MOTION ASSEMBLE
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
            if scene.get('use_ai'):
                if generate_ai_image(scene['kw'], f"m{i}.jpg"):
                    # 3D PARALLAX EFFECT: Move while zooming
                    clip = ImageClip(f"m{i}.jpg").set_duration(dur).resize(lambda t: 1 + 0.12*t)
                    clip = clip.set_position(lambda t: (int(-70 + 35*t), 'center')) if i % 2 == 0 else clip.set_position(lambda t: (int(0 - 35*t), 'center'))

            if not clip:
                v_url = get_best_pexels_video(scene['kw'], headers)
                if v_url:
                    with open(f"m{i}.mp4", 'wb') as f: f.write(requests.get(v_url).content)
                    clip = VideoFileClip(f"m{i}.mp4").without_audio().resize(height=1920).crop(x_center=540, width=1080).set_duration(dur)
                else:
                    generate_ai_image(f"cinematic {scene['kw']} space", f"m{i}.jpg")
                    clip = ImageClip(f"m{i}.jpg").set_duration(dur).resize(lambda t: 1 + 0.08*t)

            media_clips.append(clip.crossfadein(0.5).fx(vfx.colorx, 0.65))

        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        # D. STATIC HEADER & SEMANTIC SUBTITLES
        h_txt = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        header_clip = safe_text_clip(h_txt, 110, '#FFD700', audio.duration, ('center', 550))
        
        subs = []
        for i in range(0, len(word_timestamps), 3): # 3-word chunks
            chunk = word_timestamps[i:i+3]
            chunk_txt = " ".join([w['word'] for w in chunk])
            start_t = chunk[0]['start']
            end_t = chunk[-1]['end'] if i+3 >= len(word_timestamps) else word_timestamps[i+3]['start']
            subs.append(safe_text_clip(chunk_txt, 100, 'white', end_t - start_t, ('center', 1250)).set_start(start_t))

        # E. MIX & RENDER
        bg_m = AudioFileClip(os.path.join("music", random.choice([f for f in os.listdir("music") if f.endswith(".mp3")]))).fx(vfx.loop, duration=audio.duration).volumex(0.06)
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="14000k", threads=os.cpu_count() or 4, preset="ultrafast")

        # F. UPLOADS
        Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
        upload_to_youtube("final.mp4", h_txt, data['caption'])

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: Pro Documentary Live!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
