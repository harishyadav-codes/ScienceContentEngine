# PRO CONTENT CREATOR ENGINE - V54.2 (PRODUCTION STABLE)

import requests, json, feedparser, ssl, os, random, asyncio, re, platform, sys, urllib.parse, time, glob, base64, threading
import concurrent.futures
from datetime import datetime
from io import BytesIO
import traceback

import edge_tts 
import google.generativeai as genai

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

if platform.system() == "Windows":
    change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})
else:
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})

GEMINI_KEY = os.getenv("GEMINI_KEY")
if GEMINI_KEY:
    genai.configure(api_key=GEMINI_KEY)

PEXELS_KEY = os.getenv("PEXELS_KEY")
PIXABAY_KEY = os.getenv("PIXABAY_KEY") 
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
FONT_FILE = "Montserrat-Bold.ttf" 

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
MAX_DAILY_CALLS = 190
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

def ask_gemini_with_retry(prompt_text):
    if not GEMINI_KEY:
        print("❌ GEMINI_KEY not found.")
        return None
        
    check_daily_limit()
    wait_for_rate_limit()
    
    models_to_try = ["gemini-1.5-flash", "gemini-1.5-pro"]
    
    for attempt in range(3):
        for model_name in models_to_try:
            try:
                print(f"DEBUG: Prompting {model_name}...")
                model = genai.GenerativeModel(model_name)
                response = model.generate_content(
                    prompt_text,
                    safety_settings={
                        "HARM_CATEGORY_DANGEROUS_CONTENT": "BLOCK_NONE",
                        "HARM_CATEGORY_HARASSMENT": "BLOCK_NONE",
                        "HARM_CATEGORY_HATE_SPEECH": "BLOCK_NONE",
                        "HARM_CATEGORY_SEXUALLY_EXPLICIT": "BLOCK_NONE"
                    }
                )
                if response and response.text:
                    return response.text.strip()
            except Exception as e:
                print(f"DEBUG: Model {model_name} failed: {e}")
                if "429" in str(e) or "503" in str(e):
                    time.sleep(15)
                continue
        time.sleep(10)
    return None

FALLBACK_SCRIPT = {
    "caption": "Mind-blowing universe facts! 🤯 #science", 
    "scenes": [
        {"text": "What happens in a black hole?", "use_ai": True, "search_query": "space", "image_prompt": "cinematic highly detailed view of a supermassive black hole consuming a star"}, 
        {"text": "Time slows down.", "use_ai": True, "search_query": "galaxy", "image_prompt": "surreal visualization of time bending in deep space glowing"}
    ]
}

def fetch_feed_task(url):
    try: 
        return feedparser.parse(url).entries[:3]
    except Exception as e: 
        print(f"DEBUG: Feed error {url}: {e}")
        return []

def generate_unified_content(posted_links):
    print("DEBUG: Scouring journals...")
    candidates = []
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        results = executor.map(fetch_feed_task, SCIENCE_FEEDS)
        for entries in results:
            for e in entries:
                if e.link not in posted_links:
                    candidates.append({"title": e.title, "link": e.link, "summary": e.get('summary', '')[:400]})
    
    if not candidates: 
        print("DEBUG: No new articles found. Using fallback.")
        return {"title": "Black Holes", "link": "fallback"}, FALLBACK_SCRIPT
        
    random.shuffle(candidates)
    candidates = candidates[:10] 

    articles_text = "\n".join([f"[{i}] {c['title']} - {c['summary'][:150]}..." for i, c in enumerate(candidates)])
    
    prompt = f"""You are an elite YouTube Shorts producer.
Read these fetched articles:
{articles_text}

TASK:
1. INTELLIGENT TOPIC SELECTION: Select the SINGLE most viral topic. 
2. SCRIPTING: Synthesize the core mechanism into a 60-second highly engaging documentary script (12-16 rapid-fire scenes).
3. SEARCH QUERIES: "search_query" MUST be a 1-2 word LITERAL physical object or visual scene (e.g., 'nebula', 'laboratory', 'robot', 'desert') optimized for Pixabay/Pexels search engines.
4. AI PROMPTS: "image_prompt" MUST be a highly detailed, 15+ word prompt for an AI image generator focusing on dramatic, cinematic composition matching the scientific concept.

Return ONLY VALID JSON:
{{ "selected_index": 0, "scenes": [ {{"text": "Sentence 1 hook.", "use_ai": true, "search_query": "galaxy", "image_prompt": "highly detailed dramatic cinematic shot of a glowing blue spiral galaxy..."}} ], "caption": "Viral educational caption with tags" }}"""

    raw_text = ask_gemini_with_retry(prompt)
    if not raw_text: 
        print("DEBUG: LLM generation failed entirely. Using fallback.")
        return candidates[0], FALLBACK_SCRIPT

    try:
        clean_json_text = raw_text.replace('```json', '').replace('```', '').strip()
        data = json.loads(clean_json_text)
        idx = min(max(int(data.get("selected_index", 0)), 0), len(candidates) - 1)
        
        # Validation
        if not data.get("scenes") or not isinstance(data["scenes"], list):
            raise ValueError("Missing or invalid 'scenes' array in JSON")
            
        return candidates[idx], data
    except Exception as e: 
        print(f"DEBUG: JSON parse failed. Error: {e}")
        return candidates[0], FALLBACK_SCRIPT

def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    print("DEBUG: Generating Voice & Timestamps via Edge TTS (Free)...")
    voice_id = "en-US-ChristopherNeural" 
    
    try:
        communicate = edge_tts.Communicate(text, voice_id, rate="+10%")
        word_timestamps = []
        audio_data = bytearray()
        
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_data.extend(chunk["data"])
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
        
        if not audio_data or not word_timestamps:
            print("DEBUG: Edge TTS returned empty audio or timestamps.")
            return []
            
        with open("voice.mp3", "wb") as f:
            f.write(audio_data)
            
        return word_timestamps
    except Exception as e:
        print(f"DEBUG: Edge TTS Failed: {e}")
        return []

def fit_to_1080x1920(clip):
    clip_w, clip_h = clip.size
    target_w, target_h = 1080, 1920
    scale = max(target_h / clip_h, target_w / clip_w)
    res_clip = clip.resize(scale)
    res_w, res_h = res_clip.size
    crop_x = int((res_w - target_w) / 2)
    crop_y = int((res_h - target_h) / 2)
    return res_clip.crop(x1=crop_x, y1=crop_y, width=target_w, height=target_h)

def build_sub(chunk_data):
    word = chunk_data['word'].upper()
    start_t = chunk_data['start']
    duration = chunk_data['end'] - start_t
    
    if duration <= 0.05: 
        return None
    
    clean_word = re.sub(r'[^A-Z0-9\.,!\?\']', '', word).strip()
    if not clean_word: return None
        
    try:
        font_to_use = FONT_FILE if os.path.exists(FONT_FILE) else 'Arial'
        shadow_clip = TextClip(clean_word, fontsize=105, color='black', font=font_to_use, method='caption', align='center', size=(900, None))
        main_clip = TextClip(clean_word, fontsize=105, color='yellow', font=font_to_use, method='caption', align='center', size=(900, None))
        
        canvas_w, canvas_h = main_clip.w + 10, main_clip.h + 10
        combo = CompositeVideoClip([shadow_clip.set_position((6, 6)).set_opacity(1.0), main_clip.set_position((0, 0))], size=(canvas_w, canvas_h))
        return combo.set_position(('center', 1350)).set_start(start_t).set_duration(duration)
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
            res = requests.get(url, timeout=40)
            if res.status_code == 200:
                img_data = res.content
                # Verify image integrity before writing
                try:
                    img = Image.open(BytesIO(img_data))
                    img.verify()
                    with open(filename, 'wb') as f: 
                        f.write(img_data)
                    return True
                except Exception as img_err:
                    print(f"DEBUG: Corrupt image received from Pollinations: {img_err}")
        except Exception as e: print(f"DEBUG: Pollinations fail: {e}")
        time.sleep(3)
    return False

def get_best_stock_video(keyword, headers):
    global USED_MEDIA_URLS
    search_queries = [f"{keyword} 4k", f"{keyword} cinematic", keyword]
    
    if PIXABAY_KEY:
        for query in search_queries:
            try:
                res = requests.get(f"https://pixabay.com/api/videos/?key={PIXABAY_KEY}&q={urllib.parse.quote(query)}&per_page=20&order=popular", timeout=10).json()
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
            res = requests.get(f"https://api.pexels.com/v1/videos/search?query={query}&per_page=20&orientation=portrait&sort=popular", headers=headers, timeout=10).json()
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

def download_media_sequential(i, scene, headers):
    img_prompt = scene.get('image_prompt', scene.get('text', 'cinematic science scene'))
    sq = scene.get('search_query', 'science')

    v_url = get_best_stock_video(sq, headers)
    if v_url:
        try:
            with open(f"m{i}.mp4", 'wb') as f: 
                f.write(requests.get(v_url, timeout=30).content)
            return ("vid", f"m{i}.mp4")
        except Exception as e: 
            print(f"DEBUG: Stock DL failed: {e}")
        
    if generate_ai_image(img_prompt, f"m{i}.jpg"): 
        return ("img", f"m{i}.jpg")
        
    generate_ai_image(f"cinematic {sq} space", f"m{i}.jpg")
    return ("img", f"m{i}.jpg")
    
def deliver_to_telegram(video_filepath, ai_caption):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("DEBUG: Telegram credentials not found. Skipping delivery.")
        return
        
    print("📲 Delivering final assets to Telegram...")
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendVideo"
    
    try:
        with open(video_filepath, 'rb') as video_file:
            payload = {'chat_id': TELEGRAM_CHAT_ID, 'caption': ai_caption, 'parse_mode': 'HTML'}
            files = {'video': video_file}
            response = requests.post(url, data=payload, files=files, timeout=120)
            if response.status_code == 200:
                print("✅ SUCCESS! Video delivered to Telegram.")
            else:
                print(f"⚠️ Delivery failed: {response.text}")
    except Exception as e:
        print(f"⚠️ Telegram API error: {e}")

def job():
    print(f"🚀 V54.2 PRO CONTENT CREATOR ENGINE STARTING...")
    
    # Pre-flight cleanup
    for p in ["voice.mp3", "final.mp4", "cover.jpg", "header.png", "m*.jpg", "m*.mp4"]:
        for f in glob.glob(p):
            try: os.remove(f)
            except: pass
            
    posted_path = "posted.txt"
    posted = open(posted_path, "r").read().splitlines() if os.path.exists(posted_path) else []

    try:
        article, data = generate_unified_content(posted)
        if not data or 'scenes' not in data: 
            raise ValueError("No valid scene data generated.")

        full_speech = clean_text(" ".join([s.get('text', '') for s in data['scenes']]))
        if not full_speech:
             raise ValueError("Generated speech text is empty.")
             
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        
        if not os.path.exists("voice.mp3") or not word_timestamps:
            raise RuntimeError("Voice file or timestamps generation failed.")
            
        audio = AudioFileClip("voice.mp3")

        print("DEBUG: Processing media arrays...")
        headers = {"Authorization": PEXELS_KEY} if PEXELS_KEY else {}
        media_results = [download_media_sequential(i, scene, headers) for i, scene in enumerate(data['scenes'])]

        words_per_scene = [len(clean_text(s.get('text', '')).split()) for s in data['scenes']]
        clip_params = []
        curr_idx = 0
        
        for i, (m_type, filename) in enumerate(media_results):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            start_t = word_timestamps[curr_idx]['start']
            
            if i == len(data['scenes']) - 1: 
                dur = max(audio.duration - start_t, 1.0) # Ensure minimum duration
            else:
                next_start = word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start']
                dur = max((next_start - start_t) + 0.5, 1.0)
                
            curr_idx += num_w
            clip_params.append((i, m_type, filename, dur))

        def build_media_clip(i, m_type, filename, dur):
            try:
                if not os.path.exists(filename):
                     raise FileNotFoundError(f"Media file {filename} missing.")
                     
                clip = ImageClip(filename).set_duration(dur) if m_type == "img" else VideoFileClip(filename).without_audio()
                if m_type == "vid":
                    clip = clip.fx(vfx.loop, duration=dur) if clip.duration < dur else clip.set_duration(dur)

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
                return None

        print("DEBUG: Compiling Video Backgrounds...")
        media_clips = [None] * len(clip_params)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor: # Reduced workers to prevent RAM exhaustion
            future_to_idx = {executor.submit(build_media_clip, p[0], p[1], p[2], p[3]): p[0] for p in clip_params}
            for future in concurrent.futures.as_completed(future_to_idx):
                media_clips[future_to_idx[future]] = future.result()

        media_clips = [c for c in media_clips if c is not None]
        
        if not media_clips:
            raise RuntimeError("All background media clips failed to build.")
            
        bg_video = concatenate_videoclips(media_clips, padding=-0.5, method="compose").set_position(('center', 'center'))
        dark_wash = ColorClip(size=(1080, 1920), color=(0,0,0)).set_opacity(0.2).set_duration(bg_video.duration)
        bg_video_with_wash = CompositeVideoClip([bg_video, dark_wash])

        print("DEBUG: Generating Subs...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            subs = [s for s in list(executor.map(build_sub, word_timestamps)) if s is not None]

        print("DEBUG: Applying Audio...")
        
        final_video = CompositeVideoClip([bg_video_with_wash] + subs, size=(1080, 1920)).set_audio(audio)
            
        print(f"🎬 Rendering final.mp4...")
        threads_count = max(2, os.cpu_count() or 4)
        
        # Audio rendering fix: Explicitly set audio parameters
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", audio_codec="aac", audio_bitrate="192k", bitrate="8000k", threads=threads_count, preset="ultrafast", logger=None)

        if article['link'] != "fallback":
            with open(posted_path, "a") as f: 
                f.write(article['link'] + "\n")
                
        # Delivery execution
        deliver_to_telegram("final.mp4", data.get('caption', 'Daily Science Facts #science #shorts'))

        print("✅ SUCCESS: Engine Run Complete!")

    except Exception as e:
        print(f"❌ Fatal Error in Pipeline: {e}")
        traceback.print_exc()
        sys.exit(1)
    finally:
        print("DEBUG: Post-run cleanup...")
        # Clean resources
        try:
             if 'audio' in locals(): audio.close()
             if 'bg_video' in locals(): bg_video.close()
             if 'final_video' in locals(): final_video.close()
        except: pass

if __name__ == "__main__":
    job()
