# PRO CONTENT CREATOR ENGINE - V65.6 (PRISTINE AUDIO & KINETIC SUBS)
import requests, json, feedparser, ssl, os, random, asyncio, re, platform, sys, urllib.parse, time, glob, threading
import concurrent.futures, subprocess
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

# Whisper Sync Imports
try:
    from faster_whisper import WhisperModel
    WHISPER_AVAILABLE = True
except ImportError:
    print("⚠️ 'faster-whisper' not found. Subtitles will fail. Please update requirements.txt.")
    WHISPER_AVAILABLE = False

ssl._create_default_https_context = ssl._create_unverified_context
from instagrapi import Client

from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.http import MediaFileUpload

GEMINI_KEY = os.getenv("GEMINI_KEY")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
PEXELS_KEY = os.getenv("PEXELS_KEY")
PIXABAY_KEY = os.getenv("PIXABAY_KEY") 
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "THEBOLDFONT-FREEVERSION.ttf" 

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
MIN_SEMANTIC_SCORE = 0.25 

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
        print(f"🚨 Daily API limit reached ({MAX_DAILY_CALLS}). Exiting safely.")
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
            return f"CRITICAL GROWTH DATA - Your past viral topics include: [{', '.join(viral_topics[:5])}]. You MUST prioritize RSS feeds that conceptually align with these proven topics."
    except: pass
    return ""

def ask_gemini_with_retry(prompt_text):
    check_daily_limit()
    wait_for_rate_limit()
    
    # Try GitHub Models First
    if GITHUB_TOKEN:
        github_url = "https://models.inference.ai.azure.com/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {GITHUB_TOKEN}"
        }
        github_payload = {
            "model": "gpt-4o",
            "messages": [
                {"role": "user", "content": prompt_text}
            ],
            "temperature": 0.7
        }
        
        for attempt in range(2):
            try:
                res = session.post(github_url, headers=headers, json=github_payload, timeout=45)
                if res.status_code == 200:
                    data = res.json()
                    if 'choices' in data and len(data['choices']) > 0:
                        return data['choices'][0]['message']['content'].strip()
            except Exception as e:
                pass
            time.sleep(5)
        print("⚠️ GitHub Models API failed or timed out. Falling back to Gemini...")

    # Fallback to Gemini API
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

def extract_safe_json(raw_text):
    if not raw_text: return None
    try:
        clean = re.sub(r'```json\n|```\n?', '', raw_text).strip()
        return json.loads(clean)
    except:
        match = re.search(r'(\{.*\}|\[.*\])', raw_text, re.DOTALL)
        if match:
            try: return json.loads(match.group(1))
            except: pass
    return None

FALLBACK_SCRIPT = {"caption": "Mind-blowing universe facts! 🤯 #science", "youtube_title": "Black Holes Explained! #shorts", "youtube_tags": ["science"], "scenes": [{"text": "What happens in a black hole?", "use_ai": True, "search_query": "black hole absorbing light cinematic", "image_prompt": "cinematic highly detailed view of a supermassive black hole consuming a star"}, {"text": "Time slows down.", "use_ai": True, "search_query": "galaxy fast motion animation", "image_prompt": "surreal visualization of time bending in deep space glowing"}]}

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

    # =================================================================
    # AGENT 1: THE ANALYST (Selection & Angle)
    # =================================================================
    print("🧠 API CALL 1/4: The Analyst (Topic & Angle)...")
    selection_prompt = f"You are a viral YouTube Shorts data analyst. \n{viral_context}\n\nReview these recent science articles:\n"
    for i, c in enumerate(candidates): selection_prompt += f"[{i}] {c['title']} - {c['summary'][:150]}...\n"
    selection_prompt += """
TASK: Select the ONE topic with the absolute highest viral potential. If YouTube growth data was provided, you MUST pick an article that matches the themes of those past viral videos. Find a crazy 'Viral Angle' (curiosity gap, pattern interrupt, or shock value).
Return ONLY VALID JSON:
{"index": 0, "viral_angle": "Start by proving a common belief wrong, then explain..."}"""

    agent_1_out = extract_safe_json(ask_gemini_with_retry(selection_prompt))
    if not agent_1_out or 'index' not in agent_1_out: return candidates[0], FALLBACK_SCRIPT
    
    idx = min(max(int(agent_1_out['index']), 0), len(candidates) - 1)
    selected_article = candidates[idx]
    angle = agent_1_out.get('viral_angle', 'Make it mind-blowing.')
    print(f"🎯 Selected Topic: {selected_article['title']}")

    # =================================================================
    # AGENT 2: THE SCRIPTWRITER (Narrative & Pacing - GenZ Optimized)
    # =================================================================
    print("✍️ API CALL 2/4: The Scriptwriter (GenZ Pacing, Retention & TTS Prosody)...")
    script_prompt = f"""Write a fast-paced, high-retention 60-second YouTube Shorts script tailored for a GenZ audience based on this:
TITLE: {selected_article['title']}
SUMMARY: {selected_article['summary']}
VIRAL ANGLE: {angle}

STRICT GEN-Z RETENTION & TTS PROSODY RULES:
1. Sentence 1 MUST be a massive pattern-interrupt hook (e.g., "Wait... everything you know about X is a lie?!").
2. Write 12 to 16 extremely short, punchy sentences. Maximum 4-8 words per sentence.
3. ENFORCE EXPRESSIVE NARRATION: Use conversational fillers ("Wait...", "Look...", "Boom.", "Crazy, right?!") to make it sound natural and unscripted.
4. AGGRESSIVE PUNCTUATION FOR TTS: You MUST manipulate the text-to-speech engine using punctuation. Use ellipses ("...") for dramatic pauses. Use multiple exclamation marks ("!!!") for hype. Use question marks followed by exclamation marks ("?!") to force a pitch raise.
5. Build rapid tension. No fluff, no boring intros. Keep the energy extremely high.
6. End with a loopable or thought-provoking statement.
7. No cringey slang. Just pure, fast-paced curiosity.
8. No visual instructions, no titles. ONLY the spoken words.

Return ONLY A VALID JSON ARRAY of strings. Example format:
["Wait...", "Everything you know about space?!", "It's completely wrong!!!", "Look...", "Time actually stops..."]"""

    script_array = extract_safe_json(ask_gemini_with_retry(script_prompt))
    if not script_array or not isinstance(script_array, list): return selected_article, FALLBACK_SCRIPT
    script_text_full = " ".join(script_array)

    # =================================================================
    # AGENT 3: THE VISUAL DIRECTOR (Cinematic Documentary Framing)
    # =================================================================
    print("🎬 API CALL 3/4: The Visual Director (Documentary Framing)...")
    visual_prompt = f"""You are an elite Science Documentary Storyboard Artist. Map visual prompts to these script scenes.
{json.dumps(script_array)}

RULES FOR IMAGE PROMPTS:
1. NO GENERIC WALLPAPER: Focus on high-end, cinematic, Christopher Nolan-esque lighting, Oppenheimer-style physical effects, and ultra-realistic textures. 
2. COMPOSITIONAL ARCHETYPES: You MUST begin every image_prompt with one of these exact framing styles:
   - "Cross-section cutaway view:" 
   - "Extreme macro photography:" 
   - "Scale comparison:" 
   - "Process visualization:" 
   - "Environmental documentary shot:" 
3. PROMPT STRUCTURE: [Archetype]. Foreground: [Physical subject]. Background: [Environment]. [Cinematic lighting/style details].
4. "search_query" should be a simple B-roll keyword (e.g., "dark space clouds 4k").

Return ONLY VALID JSON mapping each scene exactly:
{{ "scenes": [ {{"text": "exact scene text", "use_ai": true, "search_query": "keyword", "image_prompt": "[Archetype]..."}} ] }}"""

    agent_3_out = extract_safe_json(ask_gemini_with_retry(visual_prompt))
    if not agent_3_out or 'scenes' not in agent_3_out: return selected_article, FALLBACK_SCRIPT

    # =================================================================
    # AGENT 4: THE PACKAGER (Metadata)
    # =================================================================
    print("📦 API CALL 4/4: The Packager (SEO & Metadata)...")
    packager_prompt = f"""Generate viral metadata for this script:
{script_text_full}
Return ONLY VALID JSON:
{{"caption": "Viral hook here 🤯 #shorts", "youtube_title": "Mind Blowing Fact! #shorts", "youtube_tags": ["science", "space"]}}"""

    agent_4_out = extract_safe_json(ask_gemini_with_retry(packager_prompt))
    if not agent_4_out: agent_4_out = {"caption": "#science", "youtube_title": "Fact #shorts", "youtube_tags": ["science"]}

    # MERGE DATA
    final_data = agent_3_out
    final_data.update(agent_4_out)
    return selected_article, final_data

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
    VOICE_NAME = "en-US-GuyNeural" 
    speed_factor = 1.15
    
    try:
        print("🎙️ Synthesizing Voiceover...")
        communicate = edge_tts.Communicate(text, VOICE_NAME)
        await communicate.save("voice_raw.mp3")
            
        print("⚡ Processing Pristine Audio Dynamics via FFmpeg...")
        
        # ADVANCED BROADCAST MASTERING CHAIN:
        # 1. highpass: Cuts low frequency rumble (sub-bass mud)
        # 2. equalizer (200Hz): Adds warmth and body to the narrator
        # 3. equalizer (3000Hz): Boosts presence and clarity
        # 4. treble cut: Acts as a rudimentary de-esser for sharp 'S' sounds
        # 5. acompressor: Tightly controls dynamic range (radio-style compression)
        # 6. alimiter: True peak limiter to prevent any digital clipping
        audio_filter_chain = (
            f"atempo={speed_factor},"
            "highpass=f=80,"
            "equalizer=f=200:width_type=o:width=2:g=2,"
            "equalizer=f=3000:width_type=o:width=2:g=2,"
            "treble=g=-2,"
            "acompressor=threshold=-18dB:ratio=4:attack=5:release=50:makeup=3.5,"
            "alimiter=limit=-1dB"
        )
        
        subprocess.run([
            "ffmpeg", "-y", "-i", "voice_raw.mp3", 
            "-filter:a", audio_filter_chain, 
            "voice.mp3"
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        
        if os.path.exists("voice_raw.mp3"): os.remove("voice_raw.mp3")
            
        print("🧠 Running Faster-Whisper Acoustic Alignment...")
        word_timestamps = []
        
        if WHISPER_AVAILABLE:
            whisper_model = WhisperModel("base", device="cpu", compute_type="int8")
            segments, _ = whisper_model.transcribe("voice.mp3", word_timestamps=True)
            for segment in segments:
                for word in segment.words:
                    clean_word = word.word.strip()
                    if clean_word:  # Strict empty filter
                        word_timestamps.append({
                            "word": clean_word,
                            # Force flooring to 0.0 to handle leading silences safely
                            "start": max(0.0, word.start),
                            "end": max(0.0, word.end)
                        })
            del whisper_model 
        else:
            print("🚨 Whisper not found. Subtitles will be empty!")
            
        return word_timestamps
        
    except Exception as e:
        print(f"DEBUG: Audio Generation Failed: {e}")
        return []

def get_audio_duration(filename):
    try:
        cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", filename]
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return float(res.stdout.strip())
    except Exception:
        return 60.0

def format_ass_time(seconds):
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    centiseconds = int((seconds * 100) % 100)
    return f"{hours}:{minutes:02}:{secs:02}.{centiseconds:02}"

# =================================================================
# FULLY REDESIGNED SUBTITLE RENDERING (Kinetic Pop, Cinematic Style)
# =================================================================
def create_ass_subtitles(word_timestamps, filename="subs.ass"):
    ass_header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 1

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,The Bold Font,85,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,4,5,80,80,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    with open(filename, "w", encoding="utf-8") as f:
        f.write(ass_header)
        
        valid_wts = []
        for wt in word_timestamps:
            clean = re.sub(r"[^A-Z0-9\.,!\?'\s]", '', wt['word'].upper()).strip()
            if clean:
                valid_wts.append({'word': clean, 'start': wt['start'], 'end': wt['end']})
        
        chunks = []
        current_chunk = []
        for wt in valid_wts:
            current_chunk.append(wt)
            if len(current_chunk) >= 3:
                chunks.append(current_chunk)
                current_chunk = []
        if current_chunk: chunks.append(current_chunk)

        for chunk_idx, chunk in enumerate(chunks):
            words_text = [w['word'] for w in chunk]
            
            for i, active_wt in enumerate(chunk):
                start = format_ass_time(active_wt['start'])
                
                if i < len(chunk) - 1:
                    end_time = chunk[i+1]['start']
                else:
                    if chunk_idx < len(chunks) - 1:
                        next_chunk_start = chunks[chunk_idx+1][0]['start']
                        end_time = min(active_wt['end'] + 0.2, next_chunk_start)
                    else:
                        end_time = active_wt['end'] + 0.2
                
                end = format_ass_time(end_time)

                line_parts = []
                for j, word_str in enumerate(words_text):
                    if j == i:
                        line_parts.append(f"{{\\c&H0000FFFF&\\fscx115\\fscy115}}{word_str}{{\\r}}")
                    else:
                        line_parts.append(word_str)

                full_text = " ".join(line_parts)
                
                f.write(f"Dialogue: 0,{start},{end},Main,,0,0,0,,{{\\pos(540,1400)}}{full_text}\n")
# =================================================================
def generate_ai_image(prompt, filename):
    style_prefix = "High-end science documentary still, Christopher Nolan lighting, photorealistic editorial illustration, clear educational composition, soft depth of field, vertical portrait 9:16, completely textless, "
    clean_prompt = prompt.replace('"', '').replace("'", "")
    safe_prompt = urllib.parse.quote(style_prefix + clean_prompt)
    url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1080&height=1920&nologo=true&enhance=true"
    
    for _ in range(3):
        try:
            res = requests.get(url, timeout=80)
            if res.status_code == 200:
                with open(filename, 'wb') as f: 
                    f.write(res.content)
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
                        hd_files = [f for f in v.get('video_files', []) if f.get('width', 0) >= 1080 and f.get('height', 0) >= 1920]
                        if not hd_files: continue
                        
                        best_file = sorted(hd_files, key=lambda x: x.get('width', 0), reverse=True)[0]
                        vid_url = best_file['link']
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
                        videos_data = hit.get('videos', {}).get('large', {})
                        if videos_data.get('width', 0) < 1080 or videos_data.get('height', 0) < 1920: continue
                            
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
        
    return ("need_img", img_prompt, f"m{i}.jpg")

def process_clip_ffmpeg(p_data):
    i, m_type, filename, dur = p_data
    out_file = f"processed_{i}.mp4"
    
    scale_filter = "scale='max(1080,iw*1920/ih)':'max(1920,ih*1080/iw)',crop=1080:1920"

    if m_type == "color":
        lavfi_bg = "testsrc=size=1080x1920:rate=30,boxblur=max(iw\\,ih)/10,hue=H=t*0.5"
        cmd = ["ffmpeg", "-y", "-f", "lavfi", "-i", lavfi_bg, "-t", str(dur), "-c:v", "libx264", "-r", "30", "-pix_fmt", "yuv420p", out_file]
    elif m_type == "img":
        frames = int(dur * 30)
        # ARRAY OF 4 ADVANCED CINEMATIC IMAGE KINETICS
        zoompans = [
            f"zoompan=z='min(zoom+0.002,1.2)':x='iw/2-(iw/zoom)/2':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30", # Slow Center Zoom In
            f"zoompan=z='if(lte(zoom,1.0),1.2,max(1.001,zoom-0.002))':x='iw/2-(iw/zoom)/2':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30", # Slow Center Zoom Out
            f"zoompan=z='1.2':x='px+2':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30", # Slow Pan Left to Right
            f"zoompan=z='1.2':x='if(eq(in,1),iw*0.2,px-2)':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30" # Slow Pan Right to Left
        ]
        kb_filter = f"{scale_filter},{random.choice(zoompans)}"
        cmd = ["ffmpeg", "-y", "-loop", "1", "-i", filename, "-t", str(dur), "-vf", kb_filter, "-c:v", "libx264", "-r", "30", "-pix_fmt", "yuv420p", out_file]
    else:
        cmd = ["ffmpeg", "-y", "-stream_loop", "-1", "-i", filename, "-t", str(dur), "-vf", scale_filter, "-c:v", "libx264", "-r", "30", "-pix_fmt", "yuv420p", out_file]

    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out_file, dur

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
    print(f"🚀 V65.6 CONTENT ENGINE STARTING (PRISTINE AUDIO & KINETIC SUBS)...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else []

    try:
        article, data = generate_unified_content(posted)
        if not data or 'scenes' not in data: return

        full_speech = clean_text(" ".join([s['text'] for s in data['scenes']]))
        
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        
        if not os.path.exists("voice.mp3"): return
        audio_dur = get_audio_duration("voice.mp3")

        if not word_timestamps or len(word_timestamps) == 0:
            words = full_speech.split()
            total_chars = sum(len(w) for w in words)
            curr = 0
            for w in words:
                dur = (len(w) / total_chars) * audio_dur
                word_timestamps.append({"word": w, "start": curr, "end": curr + dur})
                curr += dur

        print("DEBUG: Fetching Stock Video Media Concurrent I/O...")
        headers = {"Authorization": PEXELS_KEY} if PEXELS_KEY else {}
        media_results = [None] * len(data['scenes'])
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            future_to_idx = {executor.submit(download_media_sequential, i, scene, headers): i for i, scene in enumerate(data['scenes'])}
            for future in concurrent.futures.as_completed(future_to_idx):
                media_results[future_to_idx[future]] = future.result()

        print("DEBUG: Processing AI Fallback Images Sequentially...")
        for i, res in enumerate(media_results):
            if res and res[0] == "need_img":
                prompt, filename = res[1], res[2]
                if generate_ai_image(prompt, filename):
                    media_results[i] = ("img", filename)
                else:
                    media_results[i] = ("color", None)

        words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
        clip_params = []
        curr_idx = 0
        
        for i, res in enumerate(media_results):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            start_t = word_timestamps[curr_idx]['start']
            
            if i == len(data['scenes']) - 1: 
                dur = audio_dur - start_t
            else:
                next_start = word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start']
                dur = (next_start - start_t) + 0.1
                
            curr_idx += num_w
            
            # Add xfade transition overlap time so Whisper timestamps do NOT drift
            transition_dur = 0.3
            is_last = (i == len(media_results) - 1)
            actual_dur = dur + (transition_dur if not is_last else 0.0)
            
            if res is None or res[0] == "color": 
                clip_params.append((i, "color", None, actual_dur))
            else: 
                clip_params.append((i, res[0], res[1], actual_dur))

        print("DEBUG: Processing & Standardizing Video Clips (FFmpeg)...")
        processed_files = [None] * len(clip_params)
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            for i, result in enumerate(executor.map(process_clip_ffmpeg, clip_params)):
                processed_files[i] = result

        processed_files = [c for c in processed_files if c is not None]
        if not processed_files: raise Exception("Pipeline failed. No valid clips.")

        print("DEBUG: Applying Dynamic xfade Transitions (FFmpeg)...")
        if len(processed_files) > 1:
            inputs = []
            for pf, _ in processed_files:
                inputs.extend(["-i", pf])

            transitions = ["fade", "smoothleft", "smoothright", "slideup", "slidedown"]
            filter_complex = ""
            offset = max(0.0, processed_files[0][1] - 0.3)
            
            t_type = random.choice(transitions)
            filter_complex += f"[0:v][1:v]xfade=transition={t_type}:duration=0.3:offset={offset:.3f}[v1];"
            current_v = "[v1]"

            for i in range(2, len(processed_files)):
                offset += max(0.0, processed_files[i-1][1] - 0.3)
                next_v = f"[v{i}]" if i < len(processed_files) - 1 else "[v_out]"
                t_type = random.choice(transitions)
                filter_complex += f"{current_v}[{i:d}:v]xfade=transition={t_type}:duration=0.3:offset={offset:.3f}{next_v};"
                current_v = next_v

            out_map = current_v if len(processed_files) > 2 else "[v1]"

            cmd = ["ffmpeg", "-y"] + inputs + ["-filter_complex", filter_complex, "-map", out_map, "-c:v", "libx264", "-r", "30", "-pix_fmt", "yuv420p", "bg_video.mp4"]
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.run(["ffmpeg", "-y", "-i", processed_files[0][0], "-c", "copy", "bg_video.mp4"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        print("📝 Generating Native ASS Subtitles...")
        create_ass_subtitles(word_timestamps, "subs.ass")

        print("🔥 Finalizing Audio Mix, Dark Wash, and Subtitle Burn (FFmpeg)...")
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")] if os.path.exists("music") else []
        
        ffmpeg_cmd = [
            "ffmpeg", "-y",
            "-i", "bg_video.mp4",
            "-i", "voice.mp3"
        ]
        
        if m_files:
            bg_m = random.choice(m_files)
            ffmpeg_cmd.extend(["-stream_loop", "-1", "-i", os.path.join("music", bg_m)])
            
            # ADVANCED BROADCAST MIXING:
            # [0:v] Apply dark wash and burn ASS subtitles
            # [1:a] Split Voiceover track into Main Mix [v_mix] and Sidechain Trigger [v_sc]
            # [2:a] Pre-level Background Music [bg_pre]
            # sidechaincompress: Voiceover triggers heavy ducking on the BGM track [bg_duck]
            # amix: Combine ducked BGM and Voiceover. Post-volume boost -> True Peak Limiter
            filter_complex = (
                "[0:v]drawbox=x=0:y=0:w=1080:h=1920:color=black@0.15:t=fill,ass='subs.ass'[v];"
                "[1:a]asplit=2[v_mix][v_sc];"
                "[2:a]volume=0.2[bg_pre];"
                "[bg_pre][v_sc]sidechaincompress=threshold=-20dB:ratio=5:attack=10:release=300[bg_duck];"
                "[v_mix][bg_duck]amix=inputs=2:duration=first:dropout_transition=2[mixed];"
                "[mixed]volume=2.0,alimiter=limit=-1.5dB[a]"
            )
            map_args = ["-map", "[v]", "-map", "[a]"]
        else:
            filter_complex = (
                "[0:v]drawbox=x=0:y=0:w=1080:h=1920:color=black@0.15:t=fill,ass='subs.ass'[v];"
                "[1:a]alimiter=limit=-1.5dB[a]"
            )
            map_args = ["-map", "[v]", "-map", "[a]"]

        ffmpeg_cmd.extend(["-filter_complex", filter_complex])
        ffmpeg_cmd.extend(map_args)
        # Upgraded final audio output to high quality AAC 256k
        ffmpeg_cmd.extend(["-c:v", "libx264", "-preset", "ultrafast", "-b:v", "12M", "-c:a", "aac", "-b:a", "256k", "final.mp4"])
        
        subprocess.run(ffmpeg_cmd, check=True)

        print("📸 Extracting Cover Image...")
        subprocess.run(["ffmpeg", "-y", "-ss", "00:00:01.500", "-i", "final.mp4", "-vframes", "1", "cover.jpg"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        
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
        for p in ["voice_raw.mp3", "voice.mp3", "bg_video.mp4", "concat.txt", "subs.ass", "final.mp4", "cover.jpg", "processed_*.mp4", "m*.jpg", "m*.mp4"]:
            for f in glob.glob(p):
                try: os.remove(f)
                except: pass

if __name__ == "__main__":
    job()
