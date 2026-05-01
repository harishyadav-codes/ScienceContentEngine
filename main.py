# PRO CONTENT CREATOR ENGINE - V55.2 (EDGE-TTS & NO YOUTUBE - ROBUST TIMELINE FIX)
# Features: Edge-TTS Free Voice/Timestamps, Popular-only Stock, Split Visual Prompting, Dynamic Zoom Fix, Cinematic Dark Wash

import requests, json, feedparser, ssl, os, random, asyncio, re, platform, sys, urllib.parse, time, glob
import concurrent.futures
from datetime import datetime
from io import BytesIO
import edge_tts  
import numpy as np # FIX APPLIED: Added for PIL to MoviePy conversion

# --- 1. CORE REPAIRS & SECURITY ---
# UPDATED: Removed deprecated ANTIALIAS and unused ImageEnhance/ImageFilter
from PIL import Image, ImageDraw, ImageFont

ssl._create_default_https_context = ssl._create_unverified_context
# REMOVED: TextClip removed to bypass ImageMagick dependency
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, ColorClip, ImageClip
from instagrapi import Client

from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

# REMOVED: ImageMagick binary path configurations. No longer needed!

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

# FIX APPLIED: Global set to prevent duplicate stock videos across scenes
USED_MEDIA_URLS = set()

# --- 2. QUOTA SYSTEM & RATE LIMITERS ---
LAST_CALL_TIME = 0
MAX_DAILY_CALLS = 200
USAGE_FILE = "usage.json"
# REMOVED: Unused CACHE_FILE variable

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
    # FIX APPLIED: Upgraded model cascade priority
    models_to_try = ["gemini-3.1-flash-preview", "gemini-2.5-flash", "gemini-1.5-flash"]
    payload = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "safetySettings": [
            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"}
        ]
    }
    for m_name in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_name}:generateContent?key={GEMINI_KEY}"
        try:
            print(f"DEBUG: Prompting {m_name}...")
            res = requests.post(url, json=payload, timeout=45).json()
            if 'error' in res:
                print(f"DEBUG: API Error {res['error'].get('code')}: {res['error'].get('message')}")
                if res['error'].get('code') == 429: 
                    time.sleep(15)
                    continue 
                continue
            if 'candidates' in res and 'content' in res['candidates'][0]:
                return res['candidates'][0]['content']['parts'][0]['text'].strip()
        except Exception as e: print(f"DEBUG: Request failed for {m_name}: {e}")
    return None

# --- 5. UNIFIED GENERATION ---
FALLBACK_SCRIPT = {"caption": "Mind-blowing universe facts! 🤯 #science", "scenes": [{"text": "What happens in a black hole?", "use_ai": True, "search_query": "black hole cinematic 4k", "image_prompt": "cinematic highly detailed view of a supermassive black hole consuming a star"}, {"text": "Time slows down.", "use_ai": True, "search_query": "galaxy space warp", "image_prompt": "surreal visualization of time bending in deep space glowing"}]}

def fetch_feed_task(url):
    try: return feedparser.parse(url).entries[:3]
    except Exception as e: return []

def generate_unified_content(posted_links):
    viral_context = get_youtube_growth_analytics()
    print("DEBUG: Scouring journals...")
    candidates = []
    
    # REMOVED: hardcoded `boring_words` list. Shifted responsibility to the LLM.
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        results = executor.map(fetch_feed_task, SCIENCE_FEEDS)
        for entries in results:
            for e in entries:
                if e.link not in posted_links:
                    candidates.append({"title": e.title, "link": e.link, "summary": e.get('summary', '')[:400]})
    
    if not candidates: return {"title": "Black Holes", "link": "fallback"}, FALLBACK_SCRIPT
    random.shuffle(candidates)
    candidates = candidates[:10]

    articles_text = "\n".join([f"[{i}] {c['title']} - {c['summary'][:150]}..." for i, c in enumerate(candidates)])
    
    # FIX APPLIED: Advanced Topic Analyzer & Visual Query constraints added
    prompt = f"""You are a viral YouTube Shorts producer and expert science communicator.{viral_context}
Read these articles:
{articles_text}
TASK:
1. EVALUATE all articles and strictly select the ONE with the highest viral potential based on: Curiosity gap, Shock value, Visual storytelling potential, and Western audience relevance.
2. Write a 60-second viral documentary script (approx 12 to 16 rapid-fire scenes) based on the winning article.
3. "search_query" MUST be highly context-aware, scene-driven queries optimized for stock video (Format: subject + action + style + quality). Ex: 'black hole accretion disk cinematic 4k', 'neurons firing brain macro'. DO NOT use generic 1-word terms.
4. "image_prompt" MUST be a highly detailed, 15+ word prompt for an AI image generator describing the exact visual composition.
Return ONLY VALID JSON:
{{ "selected_index": 0, "scenes": [ {{"text": "Sentence 1 hook.", "use_ai": true, "search_query": "glowing blue spiral galaxy 4k", "image_prompt": "highly detailed dramatic cinematic shot of a glowing blue spiral galaxy..."}} ], "caption": "Viral educational caption with tags" }}"""

    raw_text = ask_gemini_with_retry(prompt)
    if not raw_text: return candidates[0], FALLBACK_SCRIPT

    try:
        clean_json_text = raw_text.replace('```json', '').replace('```', '').strip()
        data = json.loads(clean_json_text)
        idx = min(max(int(data.get("selected_index", 0)), 0), len(candidates) - 1)
        return candidates[idx], data
    except Exception as e: 
        print(f"DEBUG: JSON parse failed. Error: {e}")
        return candidates[0], FALLBACK_SCRIPT

# --- 6. AUDIO & LINGUISTIC (EDGE-TTS) ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    print("DEBUG: Generating Free Voice & Timestamps via Edge-TTS...")
    VOICE_NAME = "en-US-ChristopherNeural" 
    
    try:
        communicate = edge_tts.Communicate(text, VOICE_NAME, rate="+5%")
        audio_data = bytearray()
        word_timestamps = []
        
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_data.extend(chunk["data"])
            elif chunk["type"] == "WordBoundary":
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

# FIX APPLIED: Subtitle Chunking System for better readability
def chunk_timestamps(word_timestamps, max_words=3, max_chars=18):
    chunks = []
    current_chunk = []
    current_chars = 0
    for wt in word_timestamps:
        current_chunk.append(wt)
        current_chars += len(wt['word'])
        if len(current_chunk) >= max_words or current_chars >= max_chars or wt['word'].endswith(('.', '?', '!')):
            chunks.append({
                'word': " ".join([w['word'] for w in current_chunk]),
                'start': current_chunk[0]['start'],
                'end': current_chunk[-1]['end']
            })
            current_chunk = []
            current_chars = 0
    if current_chunk:
        chunks.append({
            'word': " ".join([w['word'] for w in current_chunk]),
            'start': current_chunk[0]['start'],
            'end': current_chunk[-1]['end']
        })
    return chunks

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

# FIX APPLIED: ImageMagick Completely Bypassed using Native PIL Rendering
def build_sub(chunk_data):
    word = chunk_data['word'].upper()
    start_t = chunk_data['start']
    duration = max(0.1, chunk_data['end'] - start_t) 
    clean_word = re.sub(r'[^A-Z0-9\.,!\?\' ]', '', word).strip()
    if not clean_word: return None
        
    try:
        canvas_w, canvas_h = 1000, 300
        img = Image.new('RGBA', (canvas_w, canvas_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        try: font = ImageFont.truetype(FONT_FILE, 95)
        except: font = ImageFont.load_default()

        # Center text alignment math
        bbox = draw.textbbox((0, 0), clean_word, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]
        x = (canvas_w - text_w) / 2
        y = (canvas_h - text_h) / 2

        # Draw robust stroke shadow + main text
        draw.text((x, y), clean_word, font=font, fill="white", stroke_width=6, stroke_fill="black")
        
        img_array = np.array(img)
        return ImageClip(img_array).set_position(('center', 1250)).set_start(start_t).set_duration(duration)
    except Exception as e: 
        print(f"DEBUG: Subtitle Error: {e}")
        return None

def generate_ai_image(prompt, filename):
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

# FIX APPLIED: Strict Priority -> Pixabay > Pexels. Added deduplication logic.
def get_best_stock_video_pixabay(keyword):
    if not PIXABAY_KEY: return None
    try:
        print(f"DEBUG: Searching Pixabay for '{keyword}'...")
        res = requests.get(f"https://pixabay.com/api/videos/?key={PIXABAY_KEY}&q={urllib.parse.quote(keyword)}&per_page=10&video_type=film&safesearch=true", timeout=12).json()
        for hit in res.get('hits', []):
            url = hit['videos'].get('large', {}).get('url') or hit['videos'].get('medium', {}).get('url')
            if url and url not in USED_MEDIA_URLS:
                USED_MEDIA_URLS.add(url)
                return url
    except Exception as e: print(f"DEBUG: Pixabay error: {e}")
    return None

def get_best_stock_video_pexels(keyword, headers):
    if not PEXELS_KEY: return None
    try:
        print(f"DEBUG: Searching Pexels for '{keyword}'...")
        res = requests.get(f"https://api.pexels.com/v1/videos/search?query={urllib.parse.quote(keyword)}&per_page=10&orientation=portrait&size=large", headers=headers, timeout=12).json()
        for v in res.get('videos', []):
            hd_files = sorted([f for f in v.get('video_files', []) if f.get('width', 0) >= 1080], key=lambda x: x.get('width', 0), reverse=True)
            if hd_files:
                url = hd_files[0]['link']
                if url not in USED_MEDIA_URLS:
                    USED_MEDIA_URLS.add(url)
                    return url
    except Exception as e: print(f"DEBUG: Pexels error: {e}")
    return None

def download_media_sequential(i, scene, headers):
    sq = scene.get('search_query', 'science')
    
    # 1. Primary: Pixabay
    v_url = get_best_stock_video_pixabay(sq)
    
    # 2. Secondary: Pexels
    if not v_url:
        v_url = get_best_stock_video_pexels(sq, headers)
        
    if v_url:
        try:
            with open(f"m{i}.mp4", 'wb') as f: f.write(requests.get(v_url, timeout=30).content)
            return ("vid", f"m{i}.mp4")
        except Exception as e: print(f"DEBUG: Stock DL failed: {e}")
        
    # 3. Fallback: Pollinations AI Image
    img_prompt = scene.get('image_prompt', sq)
    if generate_ai_image(img_prompt, f"m{i}.jpg"): 
        return ("img", f"m{i}.jpg")
    
    return None

# --- 8. THE HIGH-PERFORMANCE MAIN PIPELINE ---
def job():
    print(f"🚀 V55.2 PRO CONTENT CREATOR ENGINE STARTING...")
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
        
        # Timeline Math relies on raw word arrays to maintain background sync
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

        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        dark_wash = ColorClip(size=(1080, 1920), color=(0,0,0)).set_opacity(0.2).set_duration(bg_video.duration)
        bg_video_with_wash = CompositeVideoClip([bg_video, dark_wash])

        print("DEBUG: Chunking and Generating Subs...")
        # FIX APPLIED: Convert raw words to chunks specifically for text overlays
        chunked_timestamps = chunk_timestamps(word_timestamps)
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            subs = [s for s in list(executor.map(build_sub, chunked_timestamps)) if s is not None]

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
