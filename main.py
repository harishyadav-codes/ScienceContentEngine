# PRO CONTENT CREATOR ENGINE - V62.0 (SEMANTIC MATCHING & GEN-Z RETENTION SYNC)
import requests, json, feedparser, ssl, os, random, asyncio, re, platform, sys, urllib.parse, time, glob, threading
import concurrent.futures
from datetime import datetime
from io import BytesIO
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import edge_tts

# Semantic Matching Imports
try:
    from sentence_transformers import SentenceTransformer, util
    print("🧠 Loading Semantic Embedding Model...")
    SEMANTIC_MODEL = SentenceTransformer('all-MiniLM-L6-v2')
except ImportError:
    print("⚠️ 'sentence-transformers' not found. Falling back to sequence matching.")
    SEMANTIC_MODEL = None
    import difflib

import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image

ssl._create_default_https_context = ssl._create_unverified_context
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip, ImageClip
from moviepy.config import change_settings
from instagrapi import Client

from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.http import MediaFileUpload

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

LAST_CALL_TIME = 0
MAX_DAILY_CALLS = 200
USAGE_FILE = "usage.json"
MIN_SEMANTIC_SCORE = 0.25 # Threshold for rejecting unrelated B-roll

MEDIA_LOCK = threading.Lock()
USED_MEDIA_URLS = set()

session = requests.Session()
retries = Retry(total=3, backoff_factor=0.5, status_forcelist=[429, 500, 502, 503, 504])
session.mount('https://', HTTPAdapter(pool_connections=20, pool_maxsize=20, max_retries=retries))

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
        print(f"🚨 Daily Gemini limit reached ({MAX_DAILY_CALLS}). Exiting safely.")
        sys.exit(0)
    usage["calls"] += 1
    with open(USAGE_FILE, "w") as f: json.dump(usage, f)

def wait_for_rate_limit():
    global LAST_CALL_TIME
    now = time.time()
    elapsed = now - LAST_CALL_TIME
    if elapsed < 6.5: time.sleep(6.5 - elapsed)
    LAST_CALL_TIME = time.time()

def get_youtube_growth_analytics():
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
    except: pass
    return ""

def ask_gemini_with_retry(prompt_text):
    check_daily_limit()
    wait_for_rate_limit()
    
    models_to_try = ["gemini-3.1-flash-lite-preview", "gemini-2.5-flash", "gemini-1.5-flash"]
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
                res = session.post(url, json=payload, timeout=45).json()
                if 'error' in res:
                    if res['error'].get('code') == 429: time.sleep(15); continue 
                    continue
                if 'candidates' in res and 'content' in res['candidates'][0]:
                    return res['candidates'][0]['content']['parts'][0]['text'].strip()
            except: pass
        time.sleep(10)
    return None

FALLBACK_SCRIPT = {"caption": "Mind-blowing universe facts! 🤯 #science", "scenes": [{"text": "What happens in a black hole?", "use_ai": True, "search_query": "black hole absorbing light cinematic", "image_prompt": "cinematic highly detailed view of a supermassive black hole consuming a star"}, {"text": "Time slows down.", "use_ai": True, "search_query": "galaxy fast motion animation", "image_prompt": "surreal visualization of time bending in deep space glowing"}]}

def fetch_feed_task(url):
    try: 
        xml_data = session.get(url, timeout=10).content
        return feedparser.parse(xml_data).entries[:4] 
    except: return []

def generate_unified_content(posted_links):
    viral_context = get_youtube_growth_analytics()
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
    
    prompt = f"""You are a viral YouTube Shorts producer and expert science communicator.{viral_context}
Read these articles:
{articles_text}
TASK:
1. TOPIC SELECTION: Select the ONE topic with the highest viral potential based on: Curiosity gap, Shock value, and Western audience relevance.
2. SYNTHESIZE the core mechanism into a highly engaging narrative.
3. Write a 60-second viral documentary script. DYNAMICALLY decide the number of scenes: if a concept requires multiple visual shifts, split it into multiple rapid-fire short scenes (12 to 16 total).
4. "search_query" MUST be a short, natural language phrase (3-5 words) combining subject + action + style for stock video APIs. (❌ Avoid: 1-word keywords like "brain". ✅ Use: "brain neurons firing animation" or "black hole absorbing light").
5. "image_prompt" MUST be a highly descriptive, cinematic, visually explanatory prompt (15+ words) strictly optimized for AI image generation, totally distinct from the search_query.

Return ONLY VALID JSON:
{{ "selected_index": 0, "scenes": [ {{"text": "Sentence 1 hook.", "use_ai": true, "search_query": "brain neurons firing animation", "image_prompt": "highly detailed dramatic cinematic shot of glowing blue neurons firing inside a human brain, macro photography..."}} ], "caption": "Viral educational caption with tags", "youtube_title": "Viral Title #shorts", "youtube_tags": ["science", "facts"] }}"""

    raw_text = ask_gemini_with_retry(prompt)
    if not raw_text: return candidates[0], FALLBACK_SCRIPT

    try:
        clean_json_text = raw_text.replace('```json', '').replace('
```', '').strip()
        data = json.loads(clean_json_text)
        idx = min(max(int(data.get("selected_index", 0)), 0), len(candidates) - 1)
        return candidates[idx], data
    except Exception as e: 
        return candidates[0], FALLBACK_SCRIPT

def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

def calculate_semantic_similarity(script_text, media_tags):
    if not script_text or not media_tags: return 0.0
    if SEMANTIC_MODEL:
        emb1 = SEMANTIC_MODEL.encode(script_text, convert_to_tensor=True)
        emb2 = SEMANTIC_MODEL.encode(media_tags, convert_to_tensor=True)
        return util.cos_sim(emb1, emb2).item()
    else:
        return difflib.SequenceMatcher(None, script_text.lower(), media_tags.lower()).ratio()

async def generate_perfect_sync_audio(text):
    # UPGRADE: Swapped to an authoritative, fast-paced documentary voice suited for Science Facts.
    VOICE_NAME = "en-US-SteffanNeural" 
    
    try:
        communicate = edge_tts.Communicate(
            text, 
            VOICE_NAME, 
            rate="+15%",  # Faster pace for high retention
            pitch="+2Hz", # Slightly elevated for energy
            volume="+10%"
        )
        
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

def fit_to_1080x1920(clip):
    clip_ratio = clip.w / clip.h
    target_ratio = 1080 / 1920
    if clip_ratio > target_ratio:
        clip = clip.resize(height=1920)
        return clip.crop(x_center=clip.w/2, width=1080)
    else:
        clip = clip.resize(width=1080)
        return clip.crop(y_center=clip.h/2, height=1920)

def build_sub(chunk_data):
    word = chunk_data['word'].upper()
    start_t = chunk_data['start']
    duration = max(0.1, chunk_data['end'] - start_t) 
    
    clean_word = re.sub(r'[^A-Z0-9\.,!\?\']', '', word).strip()
    if not clean_word: return None
        
    try:
        # UPGRADE: High-retention bold styling. Uses a striking yellow fill with a heavy black outline to pop off the screen.
        main_clip = TextClip(
            clean_word, 
            fontsize=120,          
            color='#FFDE59',       # Gen-Z active highlight yellow
            stroke_color='black', 
            stroke_width=6,        # Heavy border for contrast
            font=FONT_FILE, 
            method='caption', 
            align='center', 
            size=(950, None)
        )
        
        # Add a subtle bounce/pop animation by adjusting scale slightly during duration (simulated with standard clip if vfx not perfect, but keeping it robust here)
        canvas_w, canvas_h = main_clip.w + 10, main_clip.h + 10
        combo = CompositeVideoClip([main_clip.set_position(('center', 'center'))], size=(canvas_w, canvas_h))
        return combo.set_position(('center', 'center')).set_start(start_t).set_duration(duration)
    except: return None

def generate_ai_image(prompt, filename):
    # UPGRADE: Sci-Fi Cinematic / Hyper-Realistic visual constraints applied to the LLM prompt.
    style = "vertical portrait 9:16, hyper-realistic Unreal Engine 5 render, cinematic sci-fi concept art, macro-photography, glowing neon futuristic infographics, 8k, highly detailed, "
    safe_prompt = urllib.parse.quote(style + prompt)
    url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1080&height=1920&nologo=true&enhance=true"
    
    for _ in range(2):
        try:
            res = requests.get(url, timeout=80)
            if res.status_code == 200:
                Image.open(BytesIO(res.content)).verify() 
                with open(filename, 'wb') as f: f.write(res.content)
                return True
        except: pass
        time.sleep(5)
    return False

def get_best_stock_video(scene_text, keyword, headers):
    search_queries = [keyword, f"{keyword} cinematic"]
    best_candidate_url = None
    highest_score = 0.0

    if PEXELS_KEY:
        for query in search_queries:
            if not query.strip(): continue
            try:
                res = session.get(f"https://api.pexels.com/v1/videos/search?query={query}&per_page=10&orientation=portrait&sort=popular", headers=headers, timeout=12).json()
                if videos := res.get('videos', []):
                    for v in videos:
                        # STRICT FILTERING: Must be portrait and minimum 1080p
                        hd_files = [f for f in v.get('video_files', []) if f.get('width', 0) >= 1080 and f.get('height', 0) >= 1920]
                        if not hd_files: continue
                        
                        best_file = sorted(hd_files, key=lambda x: x.get('width', 0), reverse=True)[0]
                        vid_url = best_file['link']
                        
                        # SEMANTIC CHECK: Extract description/URL tags to measure against the actual script text
                        media_tags = v.get('url', '').replace('-', ' ')
                        score = calculate_semantic_similarity(scene_text, media_tags)
                        
                        if score > highest_score and score >= MIN_SEMANTIC_SCORE:
                            with MEDIA_LOCK:
                                if vid_url not in USED_MEDIA_URLS:
                                    highest_score = score
                                    best_candidate_url = vid_url
            except: pass

    if PIXABAY_KEY and not best_candidate_url:
        for query in search_queries:
            if not query.strip(): continue
            try:
                res = session.get(f"https://pixabay.com/api/videos/?key={PIXABAY_KEY}&q={urllib.parse.quote(query)}&per_page=10&order=popular", timeout=12).json()
                if hits := res.get('hits', []):
                    for hit in hits:
                        # STRICT FILTERING: Check dimensions explicitly 
                        videos_data = hit.get('videos', {}).get('large', {})
                        if videos_data.get('width', 0) < 1080 or videos_data.get('height', 0) < 1920:
                            continue
                            
                        vid_url = videos_data['url']
                        media_tags = hit.get('tags', '')
                        score = calculate_semantic_similarity(scene_text, media_tags)
                        
                        if score > highest_score and score >= MIN_SEMANTIC_SCORE:
                            with MEDIA_LOCK:
                                if vid_url not in USED_MEDIA_URLS:
                                    highest_score = score
                                    best_candidate_url = vid_url
            except: pass

    if best_candidate_url:
        USED_MEDIA_URLS.add(best_candidate_url)
        return best_candidate_url
    return None

def download_media_sequential(i, scene, headers):
    img_prompt = scene.get('image_prompt', scene.get('text', 'cinematic science scene'))
    sq = scene.get('search_query', 'science cinematic 4k')
    scene_text = scene.get('text', '')

    v_url = get_best_stock_video(scene_text, sq, headers)
    if v_url:
        try:
            with open(f"m{i}.mp4", 'wb') as f: f.write(session.get(v_url, timeout=30).content)
            return ("vid", f"m{i}.mp4")
        except: pass
        
    if generate_ai_image(img_prompt, f"m{i}.jpg"): return ("img", f"m{i}.jpg")
    return None

def upload_to_youtube(video_file, data):
    if not os.path.exists("youtube_token.json"): return
    print("🎥 Uploading to YouTube Shorts...")
    try:
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        youtube = build('youtube', 'v3', credentials=creds)
        
        body = {
            'snippet': {
                'title': data.get('youtube_title', 'Science Fact #shorts'),
                'description': data.get('caption', '#shorts #science'),
                'tags': data.get('youtube_tags', ['science', 'education', 'shorts']),
                'categoryId': '28' 
            },
            'status': {
                'privacyStatus': 'public',
                'selfDeclaredMadeForKids': False
            }
        }
        
        media = MediaFileUpload(video_file, chunksize=-1, resumable=True, mimetype="video/mp4")
        request = youtube.videos().insert(part=",".join(body.keys()), body=body, media_body=media)
        res = request.execute()
        print(f"✅ YouTube Success! https://youtu.be/{res['id']}")
    except Exception as e: print(f"❌ YouTube Upload Failed: {e}")

def job():
    print(f"🚀 V62.0 CONTENT ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else []

    try:
        article, data = generate_unified_content(posted)
        if not data or 'scenes' not in data: return

        full_speech = clean_text(" ".join([s['text'] for s in data['scenes']]))
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        
        if not os.path.exists("voice.mp3"): return
        audio = AudioFileClip("voice.mp3")

        if not word_timestamps or len(word_timestamps) == 0:
            words = full_speech.split()
            total_chars = sum(len(w) for w in words)
            curr = 0
            for w in words:
                dur = (len(w) / total_chars) * audio.duration
                word_timestamps.append({"word": w, "start": curr, "end": curr + dur})
                curr += dur

        print("DEBUG: Fetching Media Concurrent I/O...")
        headers = {"Authorization": PEXELS_KEY} if PEXELS_KEY else {}
        media_results = [None] * len(data['scenes'])
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            future_to_idx = {executor.submit(download_media_sequential, i, scene, headers): i for i, scene in enumerate(data['scenes'])}
            for future in concurrent.futures.as_completed(future_to_idx):
                media_results[future_to_idx[future]] = future.result()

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
                dur = (next_start - start_t) + 0.1
                
            curr_idx += num_w
            
            if res is None: clip_params.append((i, "color", None, dur))
            else: clip_params.append((i, res[0], res[1], dur))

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
                    clip = clip.set_position(('center', 'center'))
                
                return clip.crossfadein(0.3) if i > 0 else clip
            except:
                return ColorClip(size=(1080, 1920), color=(0,0,0)).set_duration(dur)

        print("DEBUG: Compiling Video Timeline...")
        media_clips = [None] * len(clip_params)
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            future_to_idx = {executor.submit(build_media_clip, p[0], p[1], p[2], p[3]): p[0] for p in clip_params}
            for future in concurrent.futures.as_completed(future_to_idx):
                media_clips[future_to_idx[future]] = future.result()

        media_clips = [c for c in media_clips if c is not None]
        if not media_clips: raise Exception("Pipeline failed. No valid clips.")

        bg_video = concatenate_videoclips(media_clips, method="compose")
        dark_wash = ColorClip(size=(1080, 1920), color=(0,0,0)).set_opacity(0.15).set_duration(bg_video.duration)
        bg_video_with_wash = CompositeVideoClip([bg_video, dark_wash])

        print("DEBUG: Generating Subtitles...")
        subtitle_chunks = []
        
        # UPGRADE: Force fast-paced, 1-2 word subtitle chunking for Gen-Z style viewing
        for wt in word_timestamps:
            subtitle_chunks.append({
                "word": wt['word'],
                "start": wt['start'],
                "end": wt['end']
            })

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            subs = [s for s in list(executor.map(build_sub, subtitle_chunks)) if s is not None]

        print("DEBUG: Finalizing Audio Mix...")
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")] if os.path.exists("music") else []
        if m_files:
            bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.08)
            final_video = CompositeVideoClip([bg_video_with_wash] + subs, size=(1080, 1920)).set_audio(CompositeAudioClip([audio, bg_m]))
        else:
            final_video = CompositeVideoClip([bg_video_with_wash] + subs, size=(1080, 1920)).set_audio(audio)
            
        print(f"🎬 Rendering final.mp4...")
        final_video.write_videofile("final.mp4", fps=30, codec="libx264", bitrate="15000k", threads=(os.cpu_count() or 4), preset="ultrafast")

        try: Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        except: pass
        
        upload_to_youtube("final.mp4", data)
        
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

    except Exception as e: print(f"❌ Fatal Error: {e}")
    finally:
        for p in ["voice.mp3", "final.mp4", "cover.jpg", "header.png", "m*.jpg", "m*.mp4"]:
            for f in glob.glob(p):
                try: os.remove(f)
                except: pass

if __name__ == "__main__":
    job()
