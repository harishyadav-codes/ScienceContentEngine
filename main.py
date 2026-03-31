import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
import concurrent.futures
from io import BytesIO

# --- 1. CORE REPAIRS & SECURITY ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance, ImageFilter

ssl._create_default_https_context = ssl._create_unverified_context
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip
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
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://phys.org/rss-feed/",
    "https://www.space.com/feeds/all",
    "https://bigthink.com/feed/",
    "https://www.sciencealert.com/feed",
    "https://www.iflscience.com/rss"
]

# --- 2. LINGUISTIC & SYNC UTILS ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = text.replace("Universes", "Universe's").replace("universes", "universe's")
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+20%", pitch="-1Hz")
    word_timestamps =[]
    with open("voice.mp3", "wb") as file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                file.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start_sec = chunk["offset"] / 10000000.0
                dur_sec = chunk["duration"] / 10000000.0
                word_timestamps.append({"word": chunk["text"], "start": start_sec, "end": start_sec + dur_sec})
    return word_timestamps

def safe_text_clip(txt, fsize, clr, duration, pos, width=850):
    if not txt.strip() or duration <= 0: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(0.1)
    try:
        return TextClip(txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE, stroke_color='black', stroke_width=6, method='caption', size=(width, None)).set_duration(duration).set_position(pos)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(0.1)

# --- 3. ROBUST PEXELS API WITH FALLBACKS ---
def get_best_pexels_video(keyword, headers):
    search_queries =[keyword, " ".join(keyword.split()[:2]), keyword.split()[0] + " cinematic", "galaxy space"]
    for query in search_queries:
        if not query.strip(): continue
        try:
            res = requests.get(f"https://api.pexels.com/v1/videos/search?query={query}&per_page=1&orientation=portrait", headers=headers, timeout=10).json()
            videos = res.get('videos',[])
            if videos and videos[0].get('video_files'):
                v_files = videos[0]['video_files']
                if len(v_files) > 0:
                    print(f"🎥 Found B-Roll for: '{query}'")
                    return max(v_files, key=lambda x: x.get('width', 0))['link']
        except Exception as e: continue
    
    return "https://videos.pexels.com/video-files/853889/853889-hd_1080_1920_25fps.mp4"

def download_video_task(i, keyword, headers):
    v_url = get_best_pexels_video(keyword, headers)
    with open(f"v{i}.mp4", 'wb') as f:
        f.write(requests.get(v_url, timeout=15).content)
    return True

# --- 4. THE ULTIMATE CURATOR ---
def fetch_feed_task(url):
    try: return feedparser.parse(url).entries[:4]
    except: return[]

def select_viral_topic(posted_links):
    print("📡 Parallel Scouring of science journals...")
    candidates = []
    boring_words =['knee', 'pain', 'exercise', 'diet', 'health', 'cancer', 'syndrome', 'patient']
    
    with concurrent.futures.ThreadPoolExecutor() as executor:
        results = executor.map(fetch_feed_task, SCIENCE_FEEDS)
        for entries in results:
            for e in entries:
                if e.link not in posted_links and not any(w in e.title.lower() for w in boring_words):
                    candidates.append({"title": e.title, "link": e.link, "summary": e.get('summary', '')})
    
    if not candidates: return None
    random.shuffle(candidates)
    candidates = candidates[:20]

    titles_text = "\n".join([f"{i}: {c['title']}" for i, c in enumerate(candidates)])
    prompt = f"Pick the ONE most shocking, mind-blowing headline for a YouTube Short. Return ONLY the integer number:\n\n{titles_text}"
    
    try:
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        r = requests.post(g_url, json={"contents": [{"parts":[{"text": prompt}]}]}).json()
        if 'candidates' in r:
            idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
            return candidates[idx] if 0 <= idx < len(candidates) else candidates[0]
        else: return candidates[0]
    except: return candidates[0]

def upload_to_youtube(video_path, title, description):
    try:
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        youtube = build('youtube', 'v3', credentials=creds)
        request_body = {
            'snippet': {'title': title[:100].upper(), 'description': description + "\n#shorts #science", 'categoryId': '28'},
            'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}
        }
        youtube.videos().insert(part='snippet,status', body=request_body, media_body=MediaFileUpload(video_path, chunksize=-1, resumable=True)).execute()
        print("✅ YouTube Success!")
    except Exception as e: print(f"❌ YouTube Error: {e}")

# --- 5. THE IRONCLAD JOB ---
def job():
    print(f"🚀 V33.0 IRONCLAD ENGINE: STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else[]

    try:
        # A. AGGREGATE
        article = select_viral_topic(posted)
        if not article: 
            print("⏭️ No fresh topics found. Idling."); return
        print(f"🌟 THE WINNING TOPIC: {article['title']}")

        # B. GEMINI BRAIN WITH SAFETY OVERRIDES
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Fact: '{article['title']}'. Summary: '{article['summary']}'
        Task: Create a 60s viral script with EXACT visual action prompts.
        RULES: 'kw' MUST be a 2-3 word physical action (e.g., 'asteroid hitting', 'glowing DNA'). NO abstract words.
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "scenes":[
            {{"text": "Sentence 1.", "kw": "literal noun keyword"}},
            {{"text": "Sentence 2.", "kw": "literal noun keyword"}},
            {{"text": "Sentence 3.", "kw": "literal noun keyword"}},
            {{"text": "Sentence 4.", "kw": "literal noun keyword"}},
            {{"text": "Sentence 5.", "kw": "literal noun keyword"}},
            {{"text": "Sentence 6.", "kw": "literal noun keyword"}}
          ],
          "caption": "Viral caption #shorts #science"
        }}
        """
        
        # WE DISABLE THE SAFETY FILTERS TO PREVENT CRASHES ON SCIENCE TOPICS
        payload = {
            "contents": [{"parts":[{"text": prompt}]}],
            "safetySettings":[
                {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
                {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
                {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
                {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}
            ]
        }
        
        r = requests.post(g_url, json=payload).json()

        # CRITICAL FALLBACK: IF GEMINI STILL FAILS, WE AUTO-GENERATE THE DATA
        if 'candidates' not in r:
            print(f"⚠️ Gemini AI Blocked. Using Smart Context Fallback.")
            header_words = article['title'].split()[:3]
            data = {
                "header": " ".join(header_words),
                "scenes": [
                    {"text": f"Did you know about this? {article['title']}.", "kw": "space galaxy"},
                    {"text": "Scientists just made a massive discovery.", "kw": "scientist laboratory"},
                    {"text": "This changes everything we know.", "kw": "microscope glowing"},
                    {"text": "The universe is full of mysteries.", "kw": "stars night sky"},
                    {"text": "What do you think about this?", "kw": "cinematic earth"},
                    {"text": "Subscribe for more daily science drops.", "kw": "futuristic technology"}
                ],
                "caption": f"Mind blowing discovery! 🤯\n\n{article['title']}\n\n#science #space #discovery #shorts"
            }
        else:
            raw_json = r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', '')
            data = json.loads(raw_json)

        # C. AUDIO TIMESTAMPS
        full_speech = clean_text(" ".join([s['text'] for s in data['scenes']]))
        print("🎙️ Generating Voice & Timestamps...")
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        # SYNTHETIC NEURAL FALLBACK (If MS Edge fails timestamps)
        if not word_timestamps or len(word_timestamps) == 0:
            print("⚠️ Microsoft API missed timestamps. Activating Synthetic Sync Math...")
            words = full_speech.split()
            total_chars = sum(len(w) for w in words)
            curr_t = 0
            for w in words:
                dur = (len(w) / total_chars) * audio.duration
                word_timestamps.append({"word": w, "start": curr_t, "end": curr_t + dur})
                curr_t += dur

        # D. PARALLEL VIDEO DOWNLOADS
        print("⚡ Concurrent Threading: Downloading 6 B-Rolls simultaneously...")
        headers = {"Authorization": PEXELS_KEY}
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            futures = [executor.submit(download_video_task, i, scene['kw'], headers) for i, scene in enumerate(data['scenes'])]
            concurrent.futures.wait(futures)

        # E. VIDEO ASSEMBLY & SYNC
        video_clips =[]
        words_per_scene =[len(clean_text(s['text']).split()) for s in data['scenes']]
        current_word_idx = 0
        
        for i, scene in enumerate(data['scenes']):
            num_words = words_per_scene[i]
            if current_word_idx >= len(word_timestamps): break 
            
            scene_start = word_timestamps[current_word_idx]['start']
            
            if i == len(data['scenes']) - 1:
                scene_dur = audio.duration - scene_start
            else:
                next_start_idx = min(current_word_idx + num_words, len(word_timestamps) - 1)
                scene_dur = max(0.5, word_timestamps[next_start_idx]['start'] - scene_start)
            
            current_word_idx += num_words
            
            # CRITICAL FALLBACK: If a video failed to download, use a black screen so it doesn't crash
            if not os.path.exists(f"v{i}.mp4"):
                v_clip = ColorClip(size=(1080, 1920), color=(20, 20, 40)).set_duration(scene_dur)
            else:
                v_clip = VideoFileClip(f"v{i}.mp4").without_audio().resize(height=1920).crop(x_center=540, width=1080).set_duration(scene_dur).crossfadein(0.4)
                v_clip = v_clip.fx(vfx.colorx, 0.60) 
            video_clips.append(v_clip)

        bg_video = concatenate_videoclips(video_clips, method="compose")

        # F. KINETIC TEXT
        subs =[]
        for i in range(0, len(word_timestamps), 2):
            chunk = word_timestamps[i:i+2]
            chunk_text = " ".join([w['word'] for w in chunk])
            start_t = chunk[0]['start']
            duration = max(0.1, (chunk[-1]['end'] - start_t) if i + 2 >= len(word_timestamps) else (word_timestamps[i+2]['start'] - start_t))
            s = safe_text_clip(chunk_text, 105, 'white', duration, ('center', 1300))
            subs.append(s.set_start(start_t))
        
        h_txt = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        header_clip = safe_text_clip(h_txt, 110, '#FFD700', audio.duration, ('center', 500))

        # G. RENDER WITH MULTI-CORE OPTIMIZATION
        m_files =[f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.06)
        
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        print(f"🎬 Multi-Core Rendering final.mp4...")
        threads_count = os.cpu_count() or 4
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="12000k", threads=threads_count, preset="ultrafast")

        # H. UPLOAD
        Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")

        if os.path.exists("youtube_token.json"):
            upload_to_youtube("final.mp4", h_txt, data['caption'])

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: Dual-Platform Post Live & Memory Updated!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
