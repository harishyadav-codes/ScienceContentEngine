import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, urllib.parse, time, glob
import concurrent.futures
from datetime import datetime
from io import BytesIO

# --- 1. CORE REPAIRS & SECURITY ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance, ImageFilter, ImageDraw, ImageFont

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
PIXABAY_KEY = os.getenv("PIXABAY_KEY") # ADD THIS TO YOUR ENV
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "Montserrat-Bold.ttf" 

SCIENCE_FEEDS = [
    "https://www.quantamagazine.org/feed/",
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/",
    "https://asknature.org/",
    "https://www.nationalgeographic.com/content/natgeo/en_us/index.rss",
    "https://e360.yale.edu/feed.xml",
    "https://www.sciencealert.com/feed",
    "https://www.iflscience.com/rss"
]

# --- 2. QUOTA SYSTEM & RATE LIMITERS (RULES 3 & 4) ---
LAST_CALL_TIME = 0
MAX_DAILY_CALLS = 200
USAGE_FILE = "usage.json"
CACHE_FILE = "script_cache.json"

def check_daily_limit():
    today = datetime.now().strftime("%Y-%m-%d")
    usage = {"date": today, "calls": 0}
    if os.path.exists(USAGE_FILE):
        try:
            with open(USAGE_FILE, "r") as f:
                saved = json.load(f)
                if saved.get("date") == today: usage = saved
        except: pass
    if usage["calls"] >= MAX_DAILY_CALLS:
        print(f"🚨 Daily Gemini limit reached ({MAX_DAILY_CALLS}). Exiting safely to prevent quota ban.")
        sys.exit(0)
    usage["calls"] += 1
    with open(USAGE_FILE, "w") as f: json.dump(usage, f)

def wait_for_rate_limit():
    global LAST_CALL_TIME
    now = time.time()
    elapsed = now - LAST_CALL_TIME
    if elapsed < 6.5:
        time.sleep(6.5 - elapsed)
    LAST_CALL_TIME = time.time()


# --- 3. ROBUST GEMINI API CALLER ---
def ask_gemini_with_retry(prompt_text):
    check_daily_limit()
    wait_for_rate_limit()
    
    models_to_try = ["gemini-2.5-flash", "gemini-3.1-flash-lite-preview", "gemini-1.5-flash", "gemini-1.5-pro"]
    
    payload = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "safetySettings": [
            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"}
        ]
    }

    max_attempts = 2 
    for attempt in range(max_attempts):
        for m_name in models_to_try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_name}:generateContent?key={GEMINI_KEY}"
            try:
                print(f"🧠 Connecting to Model: {m_name}...")
                res = requests.post(url, json=payload, timeout=45).json()
                
                if 'error' in res:
                    if res['error'].get('code') == 429:
                        time.sleep(15)
                        continue 
                    continue
                
                if 'candidates' in res and 'content' in res['candidates'][0]:
                    return res['candidates'][0]['content']['parts'][0]['text'].strip()
                    
            except requests.exceptions.RequestException: pass
        time.sleep(10)
    return None


# --- 4. FALLBACK SCRIPT ---
FALLBACK_SCRIPT = {"header": "SPACE SECRETS", "caption": "Mind-blowing universe facts! 🤯 #science", "scenes": [{"text": "What happens in a black hole?", "use_ai": True, "kw": "black hole cinematic"}, {"text": "Time slows down.", "use_ai": False, "kw": "space time"}]}


# --- 5. UNIFIED GENERATION ---
def fetch_feed_task(url):
    try: return feedparser.parse(url).entries[:3]
    except: return []

def generate_unified_content(posted_links):
    print("📡 Parallel Scouring of science journals...")
    candidates = []
    boring_words = ['knee', 'pain', 'exercise', 'diet', 'health', 'cancer', 'syndrome', 'patient', 'pill']
    
    with concurrent.futures.ThreadPoolExecutor() as executor:
        results = executor.map(fetch_feed_task, SCIENCE_FEEDS)
        for entries in results:
            for e in entries:
                if e.link not in posted_links and not any(w in e.title.lower() for w in boring_words):
                    candidates.append({"title": e.title, "link": e.link, "summary": e.get('summary', '')[:400]})
    
    if not candidates: return {"title": "Black Holes", "link": "fallback"}, FALLBACK_SCRIPT
    random.shuffle(candidates)
    candidates = candidates[:8]

    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r") as f: cache = json.load(f)
            for link, cached_data in cache.items():
                if link not in posted_links:
                    print(f"📦 [CACHE HIT] Using saved script for: {cached_data['title']}")
                    return {"title": cached_data['title'], "link": link}, cached_data['script']
        except: pass

    articles_text = "\n".join([f"[{i}] {c['title']} - {c['summary'][:150]}..." for i, c in enumerate(candidates)])
    
    prompt = f"""You are a viral YouTube Shorts producer. Read these articles:
{articles_text}
TASK:
1. Pick the ONE most shocking headline.
2. Write a 60-second viral documentary script (approx 8 scenes) about it.
3. Explain Like I'm 15. Hook -> Mechanism -> Revelation.
Return ONLY VALID JSON:
{{ "selected_index": 0, "header": "3-WORD TITLE", "scenes": [ {{"text": "Sentence 1 hook.", "use_ai": false, "kw": "literal keyword"}} ], "caption": "Viral educational caption with tags" }}"""

    raw_text = ask_gemini_with_retry(prompt)
    if not raw_text: return candidates[0], FALLBACK_SCRIPT

    try:
        clean_json_text = raw_text.replace('```json', '').replace('```', '').strip()
        data = json.loads(clean_json_text)
        idx = min(max(int(data.get("selected_index", 0)), 0), len(candidates) - 1)
        
        try:
            cache = {}
            if os.path.exists(CACHE_FILE):
                with open(CACHE_FILE, "r") as f: cache = json.load(f)
            cache[candidates[idx]['link']] = {"title": candidates[idx]['title'], "script": data}
            with open(CACHE_FILE, "w") as f: json.dump(cache, f)
        except: pass
        return candidates[idx], data
    except Exception: return candidates[0], FALLBACK_SCRIPT


# --- 6. AUDIO & LINGUISTIC ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+10%", pitch="-1Hz")
    word_timestamps = []
    try:
        with open("voice.mp3", "wb") as file:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio": file.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start_sec = chunk["offset"] / 10000000.0
                    dur_sec = chunk["duration"] / 10000000.0
                    word_timestamps.append({"word": chunk["text"], "start": start_sec, "end": start_sec + dur_sec})
    except: pass
    return word_timestamps


# --- 7. PERFECT MEDIA FETCHING & FORMATTING ---
def fit_to_1080x1920(clip):
    w, h = clip.size
    target_ratio = 1080 / 1920
    current_ratio = w / h
    
    if current_ratio > target_ratio:
        clip = clip.resize(height=1920)
        clip = clip.crop(x_center=clip.w/2, width=1080)
    else:
        clip = clip.resize(width=1080)
        clip = clip.crop(y_center=clip.h/2, height=1920)
    return clip

def safe_text_clip(txt, fsize, clr, duration, pos, max_width=900):
    clean_txt = re.sub(r'[^A-Za-z0-9 \.,!\?\']', '', txt).upper().strip()
    if not clean_txt: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0.25).set_duration(max(0.1, duration))
    try:
        txt_clip = TextClip(clean_txt, fontsize=fsize, color=clr, font=FONT_FILE, method='caption', align='center', size=(max_width, None)).set_duration(duration)
        if txt_clip.w > max_width: txt_clip = txt_clip.resize(width=max_width)
        
        bg_box = ColorClip(size=(txt_clip.w + 60, txt_clip.h + 40), color=(0,0,0)).set_opacity(0.25).set_duration(duration)
        combo = CompositeVideoClip([bg_box.set_position('center'), txt_clip.set_position('center')], size=bg_box.size)
        return combo.set_position(pos).set_duration(duration)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

def create_static_header(headline, filename):
    img = Image.new('RGBA', (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try: f_h = ImageFont.truetype(FONT_FILE, 110)
    except: f_h = ImageFont.load_default()
    h_lines = textwrap.wrap(headline.upper(), width=13)
    y = 500
    for line in h_lines:
        draw.text((540, y), line, fill="#FFD700", anchor="mm", font=f_h, stroke_width=8, stroke_fill="black")
        y += 125
    img.save(filename)

def generate_ai_image(prompt, filename):
    print(f"🎨 Generating AI Image: {prompt[:40]}...")
    style = "vertical portrait 9:16, Cinematic IMAX documentary shot, hyper-realistic, 8k, dark moody lighting, "
    safe_prompt = urllib.parse.quote(style + prompt)
    url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1080&height=1920&nologo=true"
    
    for attempt in range(2):
        try:
            res = requests.get(url, timeout=80)
            if res.status_code == 200:
                Image.open(BytesIO(res.content)).verify() 
                with open(filename, 'wb') as f: f.write(res.content)
                return True
        except: pass
        if attempt == 0:
            print("   ↳ ⚠️ Pollinations AI failed. Waiting 8s and retrying...")
            time.sleep(8)
    return False

def get_best_stock_video(keyword, headers):
    search_queries = [keyword, " ".join(keyword.split()[:2]), keyword.split()[0] + " cinematic", "galaxy space"]
    
    for query in search_queries:
        if not query.strip(): continue
        try:
            res = requests.get(f"https://api.pexels.com/v1/videos/search?query={query}&per_page=1&orientation=portrait", headers=headers, timeout=12).json()
            if videos := res.get('videos', []):
                if files := videos[0].get('video_files', []):
                    return max(files, key=lambda x: x.get('width', 0))['link']
        except: continue
        
    if PIXABAY_KEY:
        for query in search_queries:
            try:
                res = requests.get(f"https://pixabay.com/api/videos/?key={PIXABAY_KEY}&q={urllib.parse.quote(query)}&per_page=3", timeout=12).json()
                if hits := res.get('hits', []):
                    return hits[0]['videos']['large']['url']
            except: continue
            
    return None

def download_media_sequential(i, scene, headers):
    """PRO FIX: Removed from ThreadPool to protect APIs from Rate Limits. Returning 2 values."""
    if scene.get('use_ai'):
        if generate_ai_image(scene.get('kw', ''), f"m{i}.jpg"): return ("img", f"m{i}.jpg")
        
    v_url = get_best_stock_video(scene.get('kw', ''), headers)
    if v_url:
        try:
            with open(f"m{i}.mp4", 'wb') as f: f.write(requests.get(v_url, timeout=30).content)
            return ("vid", f"m{i}.mp4")
        except: pass
        
    generate_ai_image(f"cinematic {scene.get('kw', 'space')} space", f"m{i}.jpg")
    return ("img", f"m{i}.jpg")

# --- 8. THE HIGH-PERFORMANCE MAIN PIPELINE ---
def job():
    print(f"🚀 V50.1 PRO CONTENT CREATOR ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else []

    try:
        article, data = generate_unified_content(posted)
        if not data or 'scenes' not in data: return

        full_speech = clean_text(" ".join([s['text'] for s in data['scenes']]))
        print("🎙️ Generating Voice & Timestamps...")
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        if not word_timestamps or len(word_timestamps) == 0:
            words = full_speech.split()
            total_chars = sum(len(w) for w in words)
            curr = 0
            for w in words:
                dur = (len(w) / total_chars) * audio.duration
                word_timestamps.append({"word": w, "start": curr, "end": curr + dur})
                curr += dur

        print("📥 Fetching Media Sequentially (Protecting AI Rate Limits)...")
        headers = {"Authorization": PEXELS_KEY} if PEXELS_KEY else {}
        media_results = [None] * len(data['scenes'])
        
        for i, scene in enumerate(data['scenes']):
            media_results[i] = download_media_sequential(i, scene, headers)

        print("⚡ Concurrent Threading: Building Media Clips O(N/K)...")
        words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
        clip_params = []
        curr_idx = 0
        
        # BUG FIXED: Unpacking 2 values (m_type, filename) instead of 3
        for i, (m_type, filename) in enumerate(media_results):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            start_t = word_timestamps[curr_idx]['start']
            dur = audio.duration - start_t if i == len(data['scenes'])-1 else max(0.5, word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start'] - start_t)
            curr_idx += num_w
            clip_params.append((i, m_type, filename, dur))

        def build_media_clip(i, m_type, filename, dur):
            if m_type == "img":
                clip = ImageClip(filename).set_duration(dur)
            else:
                clip = VideoFileClip(filename).without_audio().set_duration(dur)

            clip = fit_to_1080x1920(clip)

            if i % 2 == 0: clip = clip.resize(lambda t: max(1.0, 1 + 0.06*t)).set_position(('center', 'center'))
            else: clip = clip.resize(lambda t: max(1.0, 1.15 - 0.06*t)).set_position(('center', 'center'))
            
            return clip.crossfadein(0.5).fx(vfx.colorx, 1.15)

        media_clips = [None] * len(clip_params)
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            future_to_idx = {executor.submit(build_media_clip, p[0], p[1], p[2], p[3]): p[0] for p in clip_params}
            for future in concurrent.futures.as_completed(future_to_idx):
                media_clips[future_to_idx[future]] = future.result()

        media_clips = [c for c in media_clips if c is not None]
        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        print("⚡ Concurrent Threading: Building Subtitles...")
        def build_sub(chunk, start_t, duration):
            chunk_text = " ".join([w['word'] for w in chunk])
            return safe_text_clip(chunk_text, 85, 'white', duration, ('center', 1300)).set_start(start_t)

        sub_params = []
        for i in range(0, len(word_timestamps), 2):
            chunk = word_timestamps[i:i+2]
            start_t = chunk[0]['start']
            duration = max(0.1, (chunk[-1]['end'] - start_t) if i + 2 >= len(word_timestamps) else (word_timestamps[i+2]['start'] - start_t))
            sub_params.append((chunk, start_t, duration, i // 2))

        subs = [None] * len(sub_params)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            future_to_sub = {executor.submit(build_sub, p[0], p[1], p[2]): p[3] for p in sub_params}
            for future in concurrent.futures.as_completed(future_to_sub):
                subs[future_to_sub[future]] = future.result()

        subs = [s for s in subs if s is not None]

        h_txt = " ".join(data['header']) if isinstance(data.get('header', 'SCIENCE'), list) else data.get('header', 'SCIENCE')
        create_static_header(h_txt, "header.png")
        header_duration = min(3.5, audio.duration)
        header_clip = ImageClip("header.png").set_duration(header_duration).crossfadeout(0.5).set_position('center')

        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")] if os.path.exists("music") else []
        
        if m_files:
            bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.08)
            final_video = CompositeVideoClip([bg_video, header_clip] + subs, size=(1080, 1920)).set_audio(CompositeAudioClip([audio, bg_m]))
        else:
            final_video = CompositeVideoClip([bg_video, header_clip] + subs, size=(1080, 1920)).set_audio(audio)
            
        print(f"🎬 Multi-Core Final Rendering final.mp4...")
        threads_count = os.cpu_count() or 4
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="12000k", threads=threads_count, preset="ultrafast")

        try: Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        except: pass
        
        if INSTA_USER and INSTA_PASS:
            print("📱 Uploading to Instagram...")
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            try: cl.clip_upload("final.mp4", caption=data.get('caption', ''), thumbnail="cover.jpg" if os.path.exists("cover.jpg") else None)
            except Exception as e: print(f"❌ IG Upload failed: {e}")

        if os.path.exists("youtube_token.json"):
            try:
                creds = Credentials.from_authorized_user_file('youtube_token.json')
                youtube = build('youtube', 'v3', credentials=creds)
                youtube.videos().insert(part='snippet,status', body={
                    'snippet': {'title': h_txt[:100].upper(), 'description': data.get('caption', '') + "\n#shorts #science", 'categoryId': '28'},
                    'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}
                }, media_body=MediaFileUpload("final.mp4", chunksize=-1, resumable=True)).execute()
            except Exception as e: print(f"❌ YouTube Error: {e}")

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        
        if os.path.exists(CACHE_FILE):
            try:
                with open(CACHE_FILE, "r") as f: cache = json.load(f)
                if article['link'] in cache:
                    del cache[article['link']]
                    with open(CACHE_FILE, "w") as f: json.dump(cache, f)
            except: pass

        print("✅ SUCCESS: Dual-Platform Post Live & Memory Updated!")

    except Exception as e:
        print(f"❌ Fatal Error: {e}")
        sys.exit(1)
    finally:
        for p in ["voice.mp3", "final.mp4", "cover.jpg", "header.png", "m*.jpg", "m*.mp4"]:
            for f in glob.glob(p):
                try: os.remove(f)
                except: pass

if __name__ == "__main__":
    job()
