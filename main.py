# good subtitles (word-by-word with transparent box)
# good gemini prompt (study first + growth analytics)
# fast
# static header

import requests, json, textwrap, feedparser, ssl, os, random, asyncio, re, platform, sys, urllib.parse, time, glob, base64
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
PIXABAY_KEY = os.getenv("PIXABAY_KEY") 
ELEVENLABS_KEY = os.getenv("ELEVENLABS_KEY")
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

# --- 2. QUOTA SYSTEM & RATE LIMITERS ---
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


# --- 3. YOUTUBE GROWTH ANALYTICS ENGINE ---
def get_youtube_growth_analytics():
    print("📊 Analyzing YouTube Growth & Viral Content...")
    if not os.path.exists("youtube_token.json"):
        return ""
    try:
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        youtube = build('youtube', 'v3', credentials=creds)
        
        channel_res = youtube.channels().list(mine=True, part='contentDetails').execute()
        playlist_id = channel_res['items'][0]['contentDetails']['relatedPlaylists']['uploads']
        
        pl_res = youtube.playlistItems().list(playlistId=playlist_id, part='snippet', maxResults=30).execute()
        video_ids = [item['snippet']['resourceId']['videoId'] for item in pl_res['items']]
        
        if not video_ids: return ""
        
        vid_res = youtube.videos().list(id=','.join(video_ids), part='snippet,statistics').execute()
        
        viral_topics = []
        for v in vid_res.get('items', []):
            views = int(v['statistics'].get('viewCount', 0))
            if views >= 1000:
                viral_topics.append(v['snippet']['title'])
        
        if viral_topics:
            topics_str = ", ".join(viral_topics[:5])
            print(f"📈 Found high-reach topics (>1k views): {topics_str}")
            return f"\nCRITICAL GROWTH DATA: Your channel's most viral recent videos were about: [{topics_str}]. Try to align the selected topic and tone with these winning themes to maximize reach."
    except Exception as e:
        print(f"⚠️ Analytics skip (Non-fatal): {e}")
    return ""


# --- 4. ROBUST GEMINI API CALLER ---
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

    for attempt in range(2):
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


# --- 5. UNIFIED GENERATION ---
FALLBACK_SCRIPT = {"header": "SPACE SECRETS", "caption": "Mind-blowing universe facts! 🤯 #science", "scenes": [{"text": "What happens in a black hole?", "use_ai": True, "kw": "black hole cinematic"}, {"text": "Time slows down.", "use_ai": False, "kw": "space time"}]}

def fetch_feed_task(url):
    try: return feedparser.parse(url).entries[:3]
    except: return []

def generate_unified_content(posted_links):
    viral_context = get_youtube_growth_analytics()
    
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
    
    prompt = f"""You are a viral YouTube Shorts producer and expert science communicator.{viral_context}
Read these articles:
{articles_text}
TASK:
1. STUDY the information above deeply to understand the core scientific mechanism and facts.
2. SYNTHESIZE this into a cohesive, highly engaging narrative.
3. Pick the ONE most shocking headline/topic.
4. Write a 60-second viral documentary script (approx 8 scenes).
5. Explain Like I'm 15. Hook -> Mechanism -> Revelation.
6. The "kw" MUST be a highly specific, 1-2 word search term for stock footage (e.g., 'nebula', 'microscope'). Do not use long phrases.
Return ONLY VALID JSON:
{{ "selected_index": 0, "header": "3-WORD TITLE", "scenes": [ {{"text": "Sentence 1 hook.", "use_ai": false, "kw": "galaxy"}} ], "caption": "Viral educational caption with tags" }}"""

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


# --- 6. AUDIO & LINGUISTIC (BEST DOC VOICE) ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    print("🎙️ Generating Voice & Word Timestamps with ElevenLabs API...")
    if not ELEVENLABS_KEY:
        print("❌ CRITICAL: ELEVENLABS_KEY not found in env.")
        return []

    # 'TX3OmTkO4R1nFpXl6p0T' (Marcus) or 'JBFqnCBrubwt715RSz10' (George) - Best authoritative documentary voices for Science Facts
    voice_id = "TX3OmTkO4R1nFpXl6p0T" 
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps"
    
    headers = {
        "Content-Type": "application/json",
        "xi-api-key": ELEVENLABS_KEY
    }
    
    payload = {
        "text": text,
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {"stability": 0.45, "similarity_boost": 0.75}
    }
    
    try:
        res = requests.post(url, json=payload, headers=headers, timeout=60)
        res.raise_for_status()
        data = res.json()
        
        audio_bytes = base64.b64decode(data["audio_base64"])
        with open("voice.mp3", "wb") as f:
            f.write(audio_bytes)
            
        alignment = data.get("alignment", {})
        chars = alignment.get("characters", [])
        start_times = alignment.get("character_start_times_seconds", [])
        end_times = alignment.get("character_end_times_seconds", [])
        
        word_timestamps = []
        current_word = ""
        current_start = 0.0
        
        for i, char in enumerate(chars):
            if current_word == "":
                current_start = start_times[i]
                
            if char != " ":
                current_word += char
                
            if (i + 1 == len(chars) or chars[i + 1] == " ") and current_word.strip():
                word_timestamps.append({
                    "word": current_word.strip(),
                    "start": current_start,
                    "end": end_times[i]
                })
                current_word = ""
                
        return word_timestamps

    except Exception as e:
        print(f"❌ ElevenLabs Voice Generation Failed: {e}")
        return []


# --- 7. PERFECT MEDIA FETCHING & FORMATTING ---
def fit_to_1080x1920(clip):
    # Guaranteed mathematically perfect framing to prevent any black bars
    clip_ratio = clip.w / clip.h
    target_ratio = 1080 / 1920
    
    if clip_ratio > target_ratio:
        clip = clip.resize(height=1920)
        clip = clip.crop(x_center=clip.w/2, width=1080)
    else:
        clip = clip.resize(width=1080)
        clip = clip.crop(y_center=clip.h/2, height=1920)
        
    # Failsafe enforcing absolute dimensions
    return clip.resize((1080, 1920))

def build_sub(chunk_data):
    word = chunk_data['word'].upper()
    start_t = chunk_data['start']
    duration = max(0.1, chunk_data['end'] - start_t + 0.05) 
    
    if not re.sub(r'[^A-Z0-9]', '', word): 
        return None
        
    try:
        # Create the text
        txt_clip = TextClip(word, fontsize=95, color='white', font=FONT_FILE, 
                            stroke_color='black', stroke_width=4, 
                            method='caption', align='center', size=(900, None))
        
        w, h = txt_clip.size
        # Create full transparent (opacity 0.65) background box for maximum contrast
        bg_box = ColorClip(size=(int(w + 50), int(h + 30)), color=(0,0,0)).set_opacity(0.65)
        
        # Composite text directly onto the transparent box
        combo = CompositeVideoClip([bg_box.set_position('center'), txt_clip.set_position('center')], size=bg_box.size)
        
        return combo.set_position(('center', 1250)).set_start(start_t).set_duration(duration)
    except: 
        return None

def create_static_header(headline, filename):
    img = Image.new('RGBA', (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try: f_h = ImageFont.truetype(FONT_FILE, 110)
    except: f_h = ImageFont.load_default()
    h_lines = textwrap.wrap(headline.upper(), width=13)
    y = 400
    for line in h_lines:
        draw.text((540, y), line, fill="#FFD700", anchor="mm", font=f_h, stroke_width=8, stroke_fill="black")
        y += 125
    img.save(filename)

def generate_ai_image(prompt, filename):
    print(f"🎨 Generating AI Image: {prompt[:40]}...")
    style = "vertical portrait 9:16, bright, vivid colors, cinematic IMAX documentary shot, hyper-realistic, 8k resolution, highly detailed, masterpiece, "
    safe_prompt = urllib.parse.quote(style + prompt)
    url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1080&height=1920&nologo=true&enhance=true"
    
    for attempt in range(2):
        try:
            res = requests.get(url, timeout=80)
            if res.status_code == 200:
                Image.open(BytesIO(res.content)).verify() 
                with open(filename, 'wb') as f: f.write(res.content)
                return True
        except: pass
        if attempt == 0: time.sleep(8)
    return False

def get_best_stock_video(keyword, headers):
    # Upgraded stock matching using exact context
    search_queries = [f"{keyword} 4k", f"{keyword} cinematic", keyword]
    
    for query in search_queries:
        if not query.strip(): continue
        try:
            res = requests.get(f"https://api.pexels.com/v1/videos/search?query={query}&per_page=3&orientation=portrait", headers=headers, timeout=12).json()
            if videos := res.get('videos', []):
                # Prioritize HD/4K videos to prevent pixelation borders
                for v in videos:
                    if files := v.get('video_files', []):
                        hd_files = [f for f in files if f.get('width', 0) >= 1080]
                        if hd_files: return max(hd_files, key=lambda x: x.get('width', 0))['link']
                return max(videos[0]['video_files'], key=lambda x: x.get('width', 0))['link']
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
    print(f"🚀 V52.0 PRO CONTENT CREATOR ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else []

    try:
        article, data = generate_unified_content(posted)
        if not data or 'scenes' not in data: return

        full_speech = clean_text(" ".join([s['text'] for s in data['scenes']]))
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        
        if not os.path.exists("voice.mp3"):
            print("❌ Voice file missing. Aborting run.")
            return
            
        audio = AudioFileClip("voice.mp3")

        if not word_timestamps or len(word_timestamps) == 0:
            words = full_speech.split()
            total_chars = sum(len(w) for w in words)
            curr = 0
            for w in words:
                dur = (len(w) / total_chars) * audio.duration
                word_timestamps.append({"word": w, "start": curr, "end": curr + dur})
                curr += dur

        print("📥 Fetching Media Sequentially...")
        headers = {"Authorization": PEXELS_KEY} if PEXELS_KEY else {}
        media_results = [None] * len(data['scenes'])
        
        for i, scene in enumerate(data['scenes']):
            media_results[i] = download_media_sequential(i, scene, headers)

        print("⚡ Concurrent Threading: Building Media Clips O(N/K)...")
        words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
        clip_params = []
        curr_idx = 0
        
        for i, (m_type, filename) in enumerate(media_results):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            start_t = word_timestamps[curr_idx]['start']
            dur = audio.duration - start_t if i == len(data['scenes'])-1 else max(0.5, word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start'] - start_t)
            curr_idx += num_w
            clip_params.append((i, m_type, filename, dur))

        def build_media_clip(i, m_type, filename, dur):
            if m_type == "img": clip = ImageClip(filename).set_duration(dur)
            else: clip = VideoFileClip(filename).without_audio().set_duration(dur)

            # Mathematical perfect fitting
            clip = fit_to_1080x1920(clip)

            # Fixed zooming math so it never scales below 1.0 (prevents black borders)
            if i % 2 == 0: 
                clip = clip.resize(lambda t: 1.0 + 0.04*t).set_position(('center', 'center'))
            else: 
                clip = clip.resize(lambda t: max(1.0, 1.15 - 0.04*t)).set_position(('center', 'center'))
            
            return clip.crossfadein(0.5).fx(vfx.colorx, 1.10)

        media_clips = [None] * len(clip_params)
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            future_to_idx = {executor.submit(build_media_clip, p[0], p[1], p[2], p[3]): p[0] for p in clip_params}
            for future in concurrent.futures.as_completed(future_to_idx):
                media_clips[future_to_idx[future]] = future.result()

        media_clips = [c for c in media_clips if c is not None]
        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        print("⚡ Concurrent Threading: Building Word-by-Word Subtitles...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            subs = list(executor.map(build_sub, word_timestamps))
            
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
                
                safe_title = h_txt[:85].upper() + " | 11.ai"
                
                youtube.videos().insert(part='snippet,status', body={
                    'snippet': {'title': safe_title, 'description': data.get('caption', '') + "\n#shorts #science", 'categoryId': '28'},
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
