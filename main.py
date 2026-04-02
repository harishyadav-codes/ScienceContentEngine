import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
import concurrent.futures
from io import BytesIO

# --- 1. CORE REPAIRS & SYSTEM CONFIG ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance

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

# STRICTLY Space/Physics Feeds (No business/health news)
SCIENCE_FEEDS =[
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://www.quantamagazine.org/feed/",
    "https://phys.org/rss-feed/",
    "https://www.space.com/feeds/all"
]

# --- 2. LINGUISTIC & MILLISECOND SYNC ENGINE ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+15%", pitch="-1Hz")
    word_timestamps =[]
    try:
        with open("voice.mp3", "wb") as file:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio": 
                    file.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start_sec = chunk["offset"] / 10000000.0
                    dur_sec = chunk["duration"] / 10000000.0
                    word_timestamps.append({"word": chunk["text"], "start": start_sec, "end": start_sec + dur_sec})
    except Exception as e: print(f"TTS Error: {e}")
    return word_timestamps

def pop_text_clip(txt, fsize, clr, duration, pos='center'):
    """Generates the 2-word kinetic pop-in animation (Bug-Free)"""
    clean_txt = clean_text(txt)
    if not clean_txt or duration <= 0: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))
    try:
        # FIX 1: Stroke width reduced to 3 to prevent "Swiss Cheese" font holes
        # FIX 2: Width expanded to 1000px to prevent word-splitting
        txt_clip = TextClip(
            clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=3, method='caption', size=(1000, None)
        ).set_duration(duration).set_position(pos)
        
        # POP ANIMATION
        pop_speed = 0.08
        start_scale = 0.85
        def pop_anim(t):
            return start_scale + ((1.0 - start_scale) * (t / pop_speed)) if t < pop_speed else 1.0
            
        return txt_clip.resize(pop_anim)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

# --- 3. PEXELS VIDEO MATCHER ---
def get_best_pexels_video(keyword, headers):
    search_queries =[keyword, " ".join(keyword.split()[:2]), "galaxy cinematic", "science"]
    for query in search_queries:
        if not query.strip(): continue
        try:
            res = requests.get(f"https://api.pexels.com/v1/videos/search?query={query}&per_page=1&orientation=portrait", headers=headers, timeout=10).json()
            videos = res.get('videos',[])
            if videos and videos[0].get('video_files'):
                v_files = videos[0]['video_files']
                if len(v_files) > 0:
                    print(f"🎥 Found 4K B-Roll for: '{query}'")
                    return max(v_files, key=lambda x: x.get('width', 0))['link']
        except: continue
    return "https://videos.pexels.com/video-files/853889/853889-hd_1080_1920_25fps.mp4"

def download_video_task(i, keyword, headers):
    v_url = get_best_pexels_video(keyword, headers)
    with open(f"v{i}.mp4", 'wb') as f:
        f.write(requests.get(v_url, timeout=15).content)
    return True

# --- 4. THE VIRAL CURATOR ---
def select_viral_topic(posted_links):
    print("📡 Scouring global journals for space/physics...")
    candidates = []
    boring_words =['knee', 'pain', 'exercise', 'diet', 'health', 'cancer', 'syndrome', 'business', 'shark tank']
    for url in SCIENCE_FEEDS:
        try:
            for e in feedparser.parse(url).entries[:4]:
                if e.link not in posted_links and not any(w in e.title.lower() for w in boring_words):
                    candidates.append({"title": e.title, "link": e.link, "summary": e.get('summary', '')})
        except: continue
    if not candidates: return None
    random.shuffle(candidates)
    
    titles = "\n".join([f"{i}: {clean_text(c['title'])}" for i, c in enumerate(candidates[:15])])
    prompt = f"Pick the ONE most shocking space/physics headline. Return ONLY the number:\n\n{titles}"
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}", json={"contents": [{"parts":[{"text": prompt}]}]}).json()
        idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
        return candidates[idx] if 0 <= idx < len(candidates) else candidates[0]
    except: return candidates[0]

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

# --- 5. THE AI-CINEMA MASTER JOB ---
def job():
    print(f"🚀 V63.0 FLAWLESS CINEMA ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else[]

    try:
        article = select_viral_topic(posted)
        if not article: return
        print(f"🌟 WINNING TOPIC: {article['title']}")

        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Article: '{article['title']}'. Info: '{article['summary']}'
        Task: Create a highly-dense script for a 60s viral video.
        Rules: 
        1. DYNAMIC LENGTH: Exactly 8 to 10 sentences.
        2. PACING: High-energy. Max 15 words per sentence.
        3. KEYWORDS: 'kw' MUST be a 2-word literal physical noun for Pexels Video Search (e.g. 'black hole', 'planet', 'laboratory'). NO abstract words.
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "scenes":[
            {{"text": "Sentence 1 hook.", "kw": "literal noun"}},
            {{"text": "Sentence 2 detail.", "kw": "literal noun"}}
          ],
          "caption": "Viral caption #shorts #science"
        }}
        """
        payload = {"contents": [{"parts":[{"text": prompt}]}], "safetySettings":[{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}]}
        
        r = requests.post(g_url, json=payload, timeout=20).json()
        raw_json = r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', '')
        data = json.loads(raw_json)

        full_speech = " ".join([clean_text(s['text']) + "." for s in data['scenes']])
        print("🎙️ Generating Neural Voice & Sync Data...")
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        # SYNTHETIC FALLBACK (If MS API fails)
        if not word_timestamps or len(word_timestamps) == 0:
            words = full_speech.split()
            total_chars = sum(len(w) for w in words)
            curr_t = 0
            for w in words:
                dur = (len(w) / max(1, total_chars)) * audio.duration
                word_timestamps.append({"word": w, "start": curr_t, "end": curr_t + dur})
                curr_t += dur

        print(f"⚡ Concurrent Threading: Fetching {len(data['scenes'])} Cinematic Videos...")
        headers = {"Authorization": PEXELS_KEY}
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            futures = [executor.submit(download_video_task, i, scene['kw'], headers) for i, scene in enumerate(data['scenes'])]
            concurrent.futures.wait(futures)

        media_clips =[]
        words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
        curr_idx = 0
        
        for i, scene in enumerate(data['scenes']):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            start_t = word_timestamps[curr_idx]['start']
            dur = audio.duration - start_t if i == len(data['scenes']) - 1 else word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start'] - start_t
            curr_idx += num_w
            
            try:
                # Format B-Roll
                v_clip = VideoFileClip(f"v{i}.mp4").without_audio().resize(height=1920)
                v_clip = v_clip.crop(x_center=v_clip.w/2, width=1080).set_duration(dur).crossfadein(0.4)
                v_clip = v_clip.fx(vfx.colorx, 0.5) # Darken for contrast
                media_clips.append(v_clip)
            except Exception as e: print(f"Skipping bad video {i}: {e}")

        if not media_clips: raise ValueError("No video clips rendered.")
        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        # E. THE STATIC HEADER
        hook_text = " ".join(data['header']) if isinstance(data['header'], list) else str(data['header'])
        hook_clip = TextClip(hook_text.upper(), fontsize=120, color='#FFD700', font=FONT_FILE, stroke_color='black', stroke_width=4, method='caption', size=(950, None))
        hook_clip = hook_clip.set_duration(audio.duration).set_position(('center', 400))

        # F. KINETIC TEXT (2-WORD CHUNKS)
        subs =[hook_clip]
        FILLER_WORDS =['THE', 'IS', 'AT', 'WHICH', 'ON', 'IN', 'A', 'AN', 'OF', 'TO', 'AND', 'BUT', 'FOR', 'WITH', 'ARE', 'IT', 'THIS', 'THAT', 'AS', 'BY', 'BE', 'WAS', 'OR', 'IF']
        
        for i in range(0, len(word_timestamps), 2):
            chunk = word_timestamps[i:i+2]
            chunk_text = " ".join([w['word'] for w in chunk])
            start_t = chunk[0]['start']
            end_t = chunk[-1]['end']
            
            # Duration stretches to next word to avoid flickering empty frames
            if i + 2 < len(word_timestamps): duration = word_timestamps[i+2]['start'] - start_t
            else: duration = audio.duration - start_t

            # Highlight logic
            clr = '#E0E0E0' if all(w['word'].upper() in FILLER_WORDS for w in chunk) else 'white'
            fsize = 100 if clr == '#E0E0E0' else 115
            
            s = pop_text_clip(chunk_text, fsize, clr, duration, ('center', 1150)).set_start(start_t)
            subs.append(s)

        # G. MIX & RENDER
        m_files =[f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.12)
        
        final_video = CompositeVideoClip([bg_video] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        print("🎬 Rendering Cinema-AI Architect Video...")
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="10000k", threads=os.cpu_count() or 4, preset="ultrafast")

        # H. UPLOAD PIPELINE
        Image.fromarray(final_video.get_frame(1.0)).convert("RGB").save("cover.jpg")
        
        try:
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
            print("✅ Instagram Success!")
        except Exception as e: print(f"❌ IG Error: {e}")

        upload_to_youtube("final.mp4", hook_text, data['caption'])

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: Flawless Reel Live!")

    except Exception as e:
        print(f"❌ Fatal Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
