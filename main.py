# PRO CONTENT CREATOR ENGINE - V55.1 (EDGE-TTS & NO YOUTUBE - ROBUST TIMELINE FIX)
# Features: Edge-TTS Free Voice/Timestamps, Popular-only Stock, Split Visual Prompting, Dynamic Zoom Fix, Cinematic Dark Wash

import requests, json, feedparser, ssl, os, random, asyncio, re, platform, sys, urllib.parse, time, glob
import concurrent.futures
from datetime import datetime
from io import BytesIO
import edge_tts  # NEW: Replaces ElevenLabs

# --- 1. CORE REPAIRS & SECURITY ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance, ImageFilter, ImageDraw, ImageFont

ssl._create_default_https_context = ssl._create_unverified_context
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip, ImageClip
from moviepy.config import change_settings
from instagrapi import Client

# YouTube Analytics dependencies kept, Upload dependencies removed.
from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

if platform.system() == "Windows":
    change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})
else:
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})

GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY")
PIXABAY_KEY = os.getenv("PIXABAY_KEY") 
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
        except Exception as e: print(f"DEBUG: Usage file read error: {e}")
    if usage["calls"] >= MAX_DAILY_CALLS:
        print(f"🚨 Daily Gemini limit reached ({MAX_DAILY_CALLS}). Exiting safely.")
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

# --- 3. YOUTUBE GROWTH ANALYTICS ENGINE (Read-Only) ---
def get_youtube_growth_analytics():
    print("DEBUG: Fetching YouTube Analytics...")
    if not os.path.exists("youtube_token.json"): return ""
    try:
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            with open('youtube_token.json', 'w') as token_file: token_file.write(creds.to_json())
        youtube = build('youtube', 'v3', credentials=creds)
        channel_res = youtube.channels().list(mine=True, part='contentDetails').execute()
        playlist_id = channel_res['items'][0]['contentDetails']['relatedPlaylists']['uploads']
        pl_res = youtube.playlistItems().list(playlistId=playlist_id, part='snippet', maxResults=30).execute()
        video_ids = [item['snippet']['resourceId']['videoId'] for item in pl_res['items']]
        if not video_ids: return ""
        vid_res = youtube.videos().list(id=','.join(video_ids), part='snippet,statistics').execute()
        viral_topics = [v['snippet']['title'] for v in vid_res.get('items', []) if int(v['statistics'].get('viewCount', 0)) >= 1000]
        if viral_topics:
            return f"\nCRITICAL GROWTH DATA: Your viral topics: [{', '.join(viral_topics[:5])}]. Align with these."
    except Exception as e:
        print(f"DEBUG: YouTube Analytics skipped: {e}")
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
                print(f"DEBUG: Prompting {m_name}...")
                res = requests.post(url, json=payload, timeout=45).json()
                if 'error' in res:
                    print(f"DEBUG: API Error {res['error'].get('code')}: {res['error'].get('message')}")
                    if res['error'].get('code') == 429: time.sleep(15); continue 
                    continue
                if 'candidates' in res and 'content' in res['candidates'][0]:
                    return res['candidates'][0]['content']['parts'][0]['text'].strip()
            except Exception as e: print(f"DEBUG: Request failed for {m_name}: {e}")
        time.sleep(10)
    return None

# --- 5. UNIFIED GENERATION ---
FALLBACK_SCRIPT = {"caption": "Mind-blowing universe facts! 🤯 #science", "scenes": [{"text": "What happens in a black hole?", "use_ai": True, "search_query": "space", "image_prompt": "cinematic highly detailed view of a supermassive black hole consuming a star"}, {"text": "Time slows down.", "use_ai": True, "search_query": "galaxy", "image_prompt": "surreal visualization of time bending in deep space glowing"}]}

def fetch_feed_task(url):
    try: return feedparser.parse(url).entries[:3]
    except Exception as e: 
        print(f"DEBUG: Feed error {url}: {e}")
        return []

def generate_unified_content(posted_links):
    viral_context = get_youtube_growth_analytics()
    print("DEBUG: Scouring journals...")
    candidates = []
    boring_words = ['knee', 'pain', 'exercise', 'diet', 'health', 'cancer', 'syndrome', 'patient', 'pill']
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        results = executor.map(fetch_feed_task, SCIENCE_FEEDS)
        for entries in results:
            for e in entries:
                if e.link not in posted_links and not any(w in e.title.lower() for w in boring_words):
                    candidates.append({"title": e.title, "link": e.link, "summary": e.get('summary', '')[:400]})
    
    if not candidates: return {"title": "Black Holes", "link": "fallback"}, FALLBACK_SCRIPT
    random.shuffle(candidates)
    candidates = candidates[:8]

    articles_text = "\n".join([f"[{i}] {c['title']} - {c['summary'][:150]}..." for i, c in enumerate(candidates)])
    
    prompt = f"""You are a viral YouTube Shorts producer and expert science communicator.{viral_context}
Read these articles:
{articles_text}
TASK:
1. SYNTHESIZE the core mechanism of the most shocking article into a highly engaging narrative.
2. Write a 60-second viral documentary script (approx 12 to 16 rapid-fire scenes).
3. "search_query" MUST be a strictly 1-2 word generic term for stock video sites (e.g. 'nebula', 'microscope', 'desert').
4. "image_prompt" MUST be a highly detailed, 15+ word prompt for an AI image generator describing the exact visual composition needed to explain the sentence.
Return ONLY VALID JSON:
{{ "selected_index": 0, "scenes": [ {{"text": "Sentence 1 hook.", "use_ai": true, "search_query": "galaxy", "image_prompt": "highly detailed dramatic cinematic shot of a glowing blue spiral galaxy..."}} ], "caption": "Viral educational caption with tags" }}"""

    raw_text = ask_gemini_with_retry(prompt)
    if not raw_text: return candidates[0], FALLBACK_SCRIPT

    try:
        clean_json_text = raw_text.replace('```json', '').replace('```', '').strip()
        data = json.loads(clean_json_text)
        idx = min(max(int(data.get("selected_index", 0)), 0), len(candidates) - 1)
        return candidates[idx], data
    except Exception as e: 
        print(f"DEBUG: JSON parse failed. Error: {e}\nRaw Text: {raw_text[:200]}...")
        return candidates[0], FALLBACK_SCRIPT

# --- 6. AUDIO & LINGUISTIC (EDGE-TTS REPLACEMENT) ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    print("DEBUG: Generating Free Voice & Timestamps via Edge-TTS...")
    
    # Excellent documentary-style voices: en-US-ChristopherNeural or en-US-BrianNeural
    VOICE_NAME = "en-US-ChristopherNeural" 
    
    try:
        communicate = edge_tts.Communicate(text, VOICE_NAME, rate="+5%")
        
        audio_data = bytearray()
        word_timestamps = []
        
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_data.extend(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                # Edge-TTS offset and duration are in 100-nanosecond units (ticks)
                start_time = chunk["offset"] / 10000000.0
                duration = chunk["duration"] / 10000000.0
                word_timestamps.append({
                    "word": chunk["text"],
                    "start": start_time,
                    "end": start_time + duration
                })
                
        with open("voice.mp3", "wb") as f:
            f.write(audio_data)
            
        return word_timestamps
        
    except Exception as e:
        print(f"DEBUG: Edge-TTS Failed: {e}")
        return []

# --- 7. PERFECT MEDIA FETCHING & FORMATTING ---
def fit_to_1080x1920(clip):
    clip_ratio = clip.w / clip.h
    target_ratio = 1080 / 1920
    if clip_ratio > target_ratio:
        clip = clip.resize(height=1920)
        clip = clip.crop(x_center=clip.w/2, width=1080)
    else:
        clip = clip.resize(width=1080)
        clip = clip.crop(y_center=clip.h/2, height=1920)
    return clip.resize((1080, 1920))

def build_sub(chunk_data):
    word = chunk_data['word'].upper()
    start_t = chunk_data['start']
    duration = max(0.1, chunk_data['end'] - start_t + 0.05) 
    clean_word = re.sub(r'[^A-Z0-9\.,!\?\']', '', word).strip()
    if not clean_word: return None
        
    try:
        shadow_clip = TextClip(clean_word, fontsize=95, color='black', font=FONT_FILE, method='caption', align='center', size=(900, None))
        main_clip = TextClip(clean_word, fontsize=95, color='white', font=FONT_FILE, method='caption', align='center', size=(900, None))
        
        canvas_w, canvas_h = main_clip.w + 8, main_clip.h + 8
        combo = CompositeVideoClip([shadow_clip.set_position((8, 8)).set_opacity(1.0), main_clip.set_position((0, 0))], size=(canvas_w, canvas_h))
        return combo.set_position(('center', 1250)).set_start(start_t).set_duration(duration)
    except Exception as e: 
        print(f"DEBUG: Subtitle Error for word '{clean_word}': {e}")
        return None

def generate_ai_image(prompt, filename):
    print(f"DEBUG: Generating AI Image for: {prompt[:50]}...")
    style = "vertical portrait 9:16, bright, vivid colors, cinematic IMAX documentary shot, hyper-realistic, 8k resolution, highly detailed, masterpiece, "
    safe_prompt = urllib.parse.quote(style + prompt)
    url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1080&height=1920&nologo=true&enhance=true"
    
    for _ in range(2):
        try:
            res = requests.get(url, timeout=80)
            if res.status_code == 200:
                Image.open(BytesIO(res.content)).verify() 
                with open(filename, 'wb') as f: f.write(res.content)
                return True
        except Exception as e: print(f"DEBUG: Pollinations fail: {e}")
        time.sleep(5)
    return False

def get_best_stock_video(keyword, headers):
    search_queries = [f"{keyword} 4k", f"{keyword} cinematic", keyword]
    for query in search_queries:
        if not query.strip(): continue
        try:
            print(f"DEBUG: Searching Pexels for '{query}'...")
            res = requests.get(f"https://api.pexels.com/v1/videos/search?query={query}&per_page=5&orientation=portrait&sort=popular", headers=headers, timeout=12).json()
            if videos := res.get('videos', []):
                for v in videos:
                    hd_files = [f for f in v.get('video_files', []) if f.get('width', 0) >= 1080]
                    if hd_files: return max(hd_files, key=lambda x: x.get('width', 0))['link']
                # FIX: Fallback if no 1080p source is found to prevent empty sequences
                if videos[0].get('video_files'):
                    return max(videos[0]['video_files'], key=lambda x: x.get('width', 0))['link']
        except Exception as e: print(f"DEBUG: Pexels error: {e}")
        
    if PIXABAY_KEY:
        for query in search_queries:
            try:
                print(f"DEBUG: Searching Pixabay for '{query}'...")
                res = requests.get(f"https://pixabay.com/api/videos/?key={PIXABAY_KEY}&q={urllib.parse.quote(query)}&per_page=5&order=popular", timeout=12).json()
                if hits := res.get('hits', []): return hits[0]['videos']['large']['url']
            except Exception as e: print(f"DEBUG: Pixabay error: {e}")
    return None

def download_media_sequential(i, scene, headers):
    img_prompt = scene.get('image_prompt', scene.get('text', 'cinematic science scene'))
    sq = scene.get('search_query', 'science')

    if generate_ai_image(img_prompt, f"m{i}.jpg"): return ("img", f"m{i}.jpg")
        
    v_url = get_best_stock_video(sq, headers)
    if v_url:
        try:
            with open(f"m{i}.mp4", 'wb') as f: f.write(requests.get(v_url, timeout=30).content)
            return ("vid", f"m{i}.mp4")
        except Exception as e: print(f"DEBUG: Stock DL failed: {e}")
        
    if generate_ai_image(f"cinematic {sq} space", f"m{i}.jpg"): return ("img", f"m{i}.jpg")
    
    # FIX: Properly register complete failure instead of returning a phantom file
    return None

# --- 8. THE HIGH-PERFORMANCE MAIN PIPELINE ---
def job():
    print(f"🚀 V55.1 PRO CONTENT CREATOR ENGINE STARTING...")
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

        # FIX: Edge-TTS Fallback. If timestamps fail to generate, calculate them mathematically
        if not word_timestamps or len(word_timestamps) == 0:
            print("DEBUG: Edge-TTS WordBoundary missing. Using approximate calculation fallback...")
            words = full_speech.split()
            total_chars = sum(len(w) for w in words)
            curr = 0
            for w in words:
                dur = (len(w) / total_chars) * audio.duration
                word_timestamps.append({"word": w, "start": curr, "end": curr + dur})
                curr += dur

        print("DEBUG: Processing media arrays...")
        headers = {"Authorization": PEXELS_KEY} if PEXELS_KEY else {}
        media_results = [download_media_sequential(i, scene, headers) for i, scene in enumerate(data['scenes'])]

        words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
        clip_params = []
        curr_idx = 0
        
        for i, res in enumerate(media_results):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            start_t = word_timestamps[curr_idx]['start']
            
            if i == len(data['scenes']) - 1: dur = audio.duration - start_t
            else:
                next_start = word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start']
                dur = (next_start - start_t) + 0.5 
                
            curr_idx += num_w
            
            # FIX: If media totally failed to download, assign a fallback "color" clip to maintain timeline sync
            if res is None:
                clip_params.append((i, "color", None, dur))
            else:
                m_type, filename = res
                clip_params.append((i, m_type, filename, dur))

        def build_media_clip(i, m_type, filename, dur):
            try:
                if m_type == "color":
                    clip = ColorClip(size=(1080, 1920), color=(0,0,0)).set_duration(dur)
                elif m_type == "img":
                    clip = ImageClip(filename).set_duration(dur)
                else: 
                    clip = VideoFileClip(filename).without_audio()
                    clip = clip.fx(vfx.loop, duration=dur) if clip.duration < dur else clip.set_duration(dur)

                if m_type != "color":
                    clip = fit_to_1080x1920(clip)
                    if i % 2 == 0: clip = clip.resize(lambda t: 1.04 + 0.04*t)
                    else: clip = clip.resize(lambda t: max(1.04, 1.15 - 0.04*t))
                    clip = clip.set_position(('center', 'center'))
                
                return clip.crossfadein(0.5) if i > 0 else clip
            except Exception as e:
                print(f"DEBUG: build_media_clip error on {filename}: {e}")
                # Ultimate Safety Net: If rendering still fails, return a black frame
                return ColorClip(size=(1080, 1920), color=(0,0,0)).set_duration(dur)

        print("DEBUG: Compiling Video Backgrounds O(N/K)...")
        media_clips = [None] * len(clip_params)
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            future_to_idx = {executor.submit(build_media_clip, p[0], p[1], p[2], p[3]): p[0] for p in clip_params}
            for future in concurrent.futures.as_completed(future_to_idx):
                media_clips[future_to_idx[future]] = future.result()

        media_clips = [c for c in media_clips if c is not None]
        
        # FIX: Ensure we never pass an empty list to MoviePy
        if not media_clips:
            raise Exception("All timeline media failed to generate and compile. Exiting to prevent crash.")

        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        dark_wash = ColorClip(size=(1080, 1920), color=(0,0,0)).set_opacity(0.2).set_duration(bg_video.duration)
        bg_video_with_wash = CompositeVideoClip([bg_video, dark_wash])

        print("DEBUG: Generating Subs...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            subs = [s for s in list(executor.map(build_sub, word_timestamps)) if s is not None]

        print("DEBUG: Applying Audio & Music...")
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")] if os.path.exists("music") else []
        if m_files:
            bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.08)
            final_video = CompositeVideoClip([bg_video_with_wash] + subs, size=(1080, 1920)).set_audio(CompositeAudioClip([audio, bg_m]))
        else:
            final_video = CompositeVideoClip([bg_video_with_wash] + subs, size=(1080, 1920)).set_audio(audio)
            
        print(f"🎬 Multi-Core Final Rendering final.mp4...")
        threads_count = os.cpu_count() or 4
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="12000k", threads=threads_count, preset="ultrafast")

        try: Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        except: pass
        
        # --- Upload Logic (Instagram Only) ---
        if INSTA_USER and INSTA_PASS:
            print("📱 Uploading to Instagram...")
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            try: cl.clip_upload("final.mp4", caption=data.get('caption', ''), thumbnail="cover.jpg" if os.path.exists("cover.jpg") else None)
            except Exception as e: print(f"❌ IG Upload failed: {e}")

        # YouTube Upload Block Successfully Removed

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: Post Live!")

    except Exception as e:
        print(f"❌ Fatal Error in Pipeline: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    finally:
        print("DEBUG: Cleaning up temp files...")
        for p in ["voice.mp3", "final.mp4", "cover.jpg", "header.png", "m*.jpg", "m*.mp4"]:
            for f in glob.glob(p):
                try: os.remove(f)
                except: pass

if __name__ == "__main__":
    job()
