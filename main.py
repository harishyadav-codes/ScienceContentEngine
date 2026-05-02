# PRO CONTENT CREATOR ENGINE - V54.2 (SENIOR OPTIMIZED & PATCHED)
# Features: Intelligent Topic Selection, Pixabay-First Media, Edge-TTS Sync, Viral Subs

import requests, json, feedparser, ssl, os, random, asyncio, re, platform, sys, urllib.parse, time, glob, threading
import concurrent.futures
from datetime import datetime
from io import BytesIO
from typing import Tuple, Optional, Dict, Any

# Free Edge TTS
import edge_tts 

# FIX APPLIED: Prevents 'Event loop is closed' crash on Windows with asyncio & edge-tts
if platform.system() == 'Windows':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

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
from google.auth.transport.requests import Request
import google.generativeai as genai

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

if GEMINI_KEY:
    genai.configure(api_key=GEMINI_KEY)
else:
    print("⚠️ WARNING: GEMINI_KEY is missing. API calls will fail.")

USED_MEDIA_URLS = set()
media_lock = threading.Lock()

SCIENCE_FEEDS = [
    "https://www.quantamagazine.org/feed/",
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/",
    "https://www.sciencealert.com/feed",
    "https://www.iflscience.com/rss"
]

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

def get_youtube_growth_analytics() -> str:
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

def ask_gemini_with_retry(prompt_text: str) -> Optional[str]:
    check_daily_limit()
    wait_for_rate_limit()
    
    safety_settings = [
        {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
        {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
        {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
        {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"}
    ]
    
    for model_name in ["gemini-3.1-flash-lite-preview", "gemini-2.5-flash"]:
        try:
            model = genai.GenerativeModel(model_name)
            response = model.generate_content(
                prompt_text,
                safety_settings=safety_settings,
                generation_config={"response_mime_type": "application/json"}
            )
            return response.text 
        except Exception as e:
            print(f"DEBUG: Model {model_name} failed: {e}")
            continue
    return None
    
FALLBACK_SCRIPT = {"caption": "Mind-blowing universe facts! 🤯 #science", "scenes": [{"text": "What happens in a black hole?", "use_ai": True, "search_query": "space", "image_prompt": "cinematic highly detailed view of a supermassive black hole consuming a star"}, {"text": "Time slows down.", "use_ai": True, "search_query": "galaxy", "image_prompt": "surreal visualization of time bending in deep space glowing"}]}

def fetch_feed_task(url):
    try: return feedparser.parse(url).entries[:3]
    except Exception as e: 
        print(f"DEBUG: Feed error {url}: {e}")
        return []

def generate_unified_content(posted_links) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    viral_context = get_youtube_growth_analytics()
    print("DEBUG: Scouring journals...")
    candidates = []
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        results = executor.map(fetch_feed_task, SCIENCE_FEEDS)
        for entries in results:
            for e in entries:
                if e.link not in posted_links:
                    candidates.append({"title": e.title, "link": e.link, "summary": e.get('summary', '')[:400]})
    
    if not candidates: return {"title": "Black Holes", "link": "fallback"}, FALLBACK_SCRIPT
    random.shuffle(candidates)
    candidates = candidates[:15]

    articles_text = "\n".join([f"[{i}] {c['title']} - {c['summary'][:150]}..." for i, c in enumerate(candidates)])
    
    prompt = f"""You are an elite YouTube Shorts producer targeting US, UK, and Western audiences.{viral_context}
Read these fetched articles:
{articles_text}

TASK:
1. INTELLIGENT TOPIC SELECTION: Select the SINGLE most viral topic. Optimize for extreme curiosity gap, trending science/tech, and deep emotional or mind-blowing triggers that retain viewers.
2. SCRIPTING: Synthesize the core mechanism into a 60-second highly engaging documentary script (12-16 rapid-fire scenes).
3. SEARCH QUERIES (CRITICAL): "search_query" MUST be a 1-2 word LITERAL physical object or visual scene (e.g., 'nebula', 'laboratory', 'robot', 'desert') optimized for Pixabay/Pexels search engines. NEVER use abstract concepts.
4. AI PROMPTS: "image_prompt" MUST be a highly detailed, 15+ word prompt for an AI image generator focusing on dramatic, cinematic composition matching the scientific concept.

Return ONLY VALID JSON matching this structure exactly:
{{ "selected_index": 0, "scenes": [ {{"text": "Sentence 1 hook.", "use_ai": true, "search_query": "galaxy", "image_prompt": "highly detailed dramatic cinematic shot of a glowing blue spiral galaxy..."}} ], "caption": "Viral educational caption with tags" }}"""

    raw_text = ask_gemini_with_retry(prompt)
    if not raw_text: return candidates[0], FALLBACK_SCRIPT

    try:
        data = json.loads(raw_text.strip())
        idx = min(max(int(data.get("selected_index", 0)), 0), len(candidates) - 1)
        return candidates[idx], data
    except Exception as e: 
        print(f"DEBUG: JSON parse failed. Error: {e}\nRaw Text: {raw_text[:200]}...")
        return candidates[0], FALLBACK_SCRIPT

def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()


# FIX APPLIED: Completely restructured to write stream directly to disk + Exponential Retry
async def generate_perfect_sync_audio(text):
    print("DEBUG: Generating Voice & Timestamps via Edge TTS (Free)...")
    voice_id = "en-US-ChristopherNeural" 
    audio_filename = "voice.mp3"
    
    for attempt in range(3):
        word_timestamps = []
        try:
            # Re-instantiate communicate per attempt
            communicate = edge_tts.Communicate(text, voice_id, rate="+10%")
            
            # Write immediately to file, protecting against stream drops and OOM memory buffers
            with open(audio_filename, "wb") as f:
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        f.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        start_time = chunk["offset"] / 10_000_000.0
                        duration = chunk["duration"] / 10_000_000.0
                        clean_word = chunk["text"]
                        
                        if clean_word.strip():
                            word_timestamps.append({
                                "word": clean_word,
                                "start": start_time,
                                "end": start_time + duration
                            })
            
            # Validate output is safe to use
            if os.path.exists(audio_filename) and os.path.getsize(audio_filename) > 0:
                return word_timestamps
            else:
                raise Exception("Audio file saved but is 0 bytes.")
                
        except Exception as e:
            print(f"   ↳ ⚠️ Edge TTS Attempt {attempt+1} Failed: {e}")
            time.sleep(2 ** attempt)

    print("❌ Edge TTS completely failed after 3 attempts.")
    return []

def fit_to_1080x1920(clip):
    clip_w, clip_h = clip.size
    target_w, target_h = 1080, 1920
    scale = max(target_h / clip_h, target_w / clip_w)
    res_clip = clip.resize(scale)
    res_w, res_h = res_clip.size
    crop_x = (res_w - target_w) / 2
    crop_y = (res_h - target_h) / 2
    return res_clip.crop(x1=crop_x, y1=crop_y, width=target_w, height=target_h)

def build_sub(chunk_data):
    word = chunk_data['word'].upper()
    start_t = chunk_data['start']
    duration = chunk_data['end'] - start_t
    
    if duration <= 0: return None
    
    clean_word = re.sub(r'[^A-Z0-9\.,!\?\']', '', word).strip()
    if not clean_word: return None
        
    try:
        shadow_clip = TextClip(clean_word, fontsize=105, color='black', font=FONT_FILE, method='caption', align='center', size=(900, None))
        main_clip = TextClip(clean_word, fontsize=105, color='yellow', font=FONT_FILE, method='caption', align='center', size=(900, None))
        
        canvas_w, canvas_h = main_clip.w + 10, main_clip.h + 10
        combo = CompositeVideoClip([shadow_clip.set_position((6, 6)).set_opacity(1.0), main_clip.set_position((0, 0))], size=(canvas_w, canvas_h))
        return combo.set_position(('center', 1350)).set_start(start_t).set_duration(duration)
    except Exception as e: 
        print(f"DEBUG: Subtitle Error for word '{clean_word}': {e}")
        return None

def generate_ai_image(prompt, filename) -> bool:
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

def get_best_stock_video(keyword, headers) -> Optional[str]:
    global USED_MEDIA_URLS
    search_queries = [f"{keyword} 4k", f"{keyword} cinematic", keyword]
    
    if PIXABAY_KEY:
        for query in search_queries:
            try:
                print(f"DEBUG: Searching Pixabay for '{query}'...")
                res = requests.get(f"https://pixabay.com/api/videos/?key={PIXABAY_KEY}&q={urllib.parse.quote(query)}&per_page=20&order=popular", timeout=12).json()
                if hits := res.get('hits', []): 
                    for hit in hits:
                        vid_url = hit['videos']['large']['url']
                        with media_lock:
                            if vid_url not in USED_MEDIA_URLS:
                                USED_MEDIA_URLS.add(vid_url)
                                return vid_url
            except Exception as e: print(f"DEBUG: Pixabay error: {e}")

    for query in search_queries:
        if not query.strip(): continue
        try:
            print(f"DEBUG: Searching Pexels for '{query}'...")
            res = requests.get(f"https://api.pexels.com/v1/videos/search?query={query}&per_page=20&orientation=portrait&sort=popular", headers=headers, timeout=12).json()
            if videos := res.get('videos', []):
                for v in videos:
                    hd_files = [f for f in v.get('video_files', []) if f.get('width', 0) >= 1080]
                    if hd_files: 
                        best_file = max(hd_files, key=lambda x: x.get('width', 0))['link']
                        with media_lock:
                            if best_file not in USED_MEDIA_URLS:
                                USED_MEDIA_URLS.add(best_file)
                                return best_file
        except Exception as e: print(f"DEBUG: Pexels error: {e}")
            
    return None

def download_media_sequential(i, scene, headers) -> Optional[Tuple[str, str]]:
    img_prompt = scene.get('image_prompt', scene.get('text', 'cinematic science scene'))
    sq = scene.get('search_query', 'science')

    v_url = get_best_stock_video(sq, headers)
    if v_url:
        try:
            r = requests.get(v_url, timeout=30)
            if r.status_code == 200:
                with open(f"m{i}.mp4", 'wb') as f: f.write(r.content)
                return ("vid", f"m{i}.mp4")
        except Exception as e: print(f"DEBUG: Stock DL failed: {e}")
        
    if generate_ai_image(img_prompt, f"m{i}.jpg"): 
        return ("img", f"m{i}.jpg")
        
    if generate_ai_image(f"cinematic {sq} space", f"m{i}.jpg"):
        return ("img", f"m{i}.jpg")
        
    return None 

def job():
    print(f"🚀 V54.2 PRO CONTENT CREATOR ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else []

    try:
        article, data = generate_unified_content(posted)
        if not data or 'scenes' not in data: return

        full_speech = clean_text(" ".join([s['text'] for s in data['scenes']]))
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        
        # FIX APPLIED: Strict 0-byte file check prevents MoviePy/FFmpeg Crash
        if not os.path.exists("voice.mp3") or os.path.getsize("voice.mp3") == 0:
            print("❌ Voice file missing or empty. Aborting run.")
            return
            
        audio = AudioFileClip("voice.mp3")
        
        # FIX APPLIED: Fallback Math guarantees execution if timestamps failed but audio passed
        if not word_timestamps or len(word_timestamps) == 0:
            print("DEBUG: Edge-TTS WordBoundary missing. Using approximate calculation fallback...")
            words = full_speech.split()
            total_chars = sum(len(w) for w in words)
            curr = 0
            for w in words:
                dur = (len(w) / max(total_chars, 1)) * audio.duration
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
            
            if res is None:
                clip_params.append((i, "color", None, dur))
            else:
                m_type, filename = res
                clip_params.append((i, m_type, filename, dur))

        def build_media_clip(i, m_type, filename, dur):
            try:
                if m_type == "color" or filename is None:
                    clip = ColorClip(size=(1080, 1920), color=(0,0,0)).set_duration(dur)
                elif m_type == "img":
                    clip = ImageClip(filename).set_duration(dur)
                else:
                    clip = VideoFileClip(filename).without_audio()
                    clip = clip.fx(vfx.loop, duration=dur) if clip.duration < dur else clip.set_duration(dur)

                if m_type != "color":
                    clip = fit_to_1080x1920(clip)
                    if i % 2 == 0: 
                        clip = clip.resize(lambda t: 1.04 + 0.04*t)
                    else: 
                        clip = clip.resize(lambda t: max(1.04, 1.15 - 0.04*t))
                
                clip = clip.set_position(('center', 'center'))
                scene = CompositeVideoClip([clip], size=(1080, 1920)).set_duration(dur)
                
                return scene.crossfadein(0.5) if i > 0 else scene
            except Exception as e:
                print(f"DEBUG: build_media_clip error on {filename}: {e}")
                return ColorClip(size=(1080, 1920), color=(0,0,0)).set_duration(dur)

        print("DEBUG: Compiling Video Backgrounds O(N/K)...")
        media_clips = [None] * len(clip_params)
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            future_to_idx = {executor.submit(build_media_clip, p[0], p[1], p[2], p[3]): p[0] for p in clip_params}
            for future in concurrent.futures.as_completed(future_to_idx):
                media_clips[future_to_idx[future]] = future.result()

        media_clips = [c for c in media_clips if c is not None]
        
        if not media_clips:
            raise Exception("All timeline media failed to generate and compile. Exiting to prevent crash.")
        
        bg_video = concatenate_videoclips(media_clips, padding=-0.5, method="compose").set_position(('center', 'center'))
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
                if creds and creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                    with open('youtube_token.json', 'w') as token_file: token_file.write(creds.to_json())
                youtube = build('youtube', 'v3', credentials=creds)
                safe_title = article['title'][:85].upper() + " | 11.ai"
                youtube.videos().insert(part='snippet,status', body={
                    'snippet': {'title': safe_title, 'description': data.get('caption', '') + "\n#shorts #science", 'categoryId': '28'},
                    'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}
                }, media_body=MediaFileUpload("final.mp4", chunksize=-1, resumable=True)).execute()
            except Exception as e: print(f"❌ YouTube Error: {e}")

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
