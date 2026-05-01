import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, urllib.parse, time, glob
from io import BytesIO
import numpy as np

# --- 1. CORE REPAIRS & SECURITY ---
# UPDATED: Removed deprecated ImageMagick configurations and TextClip
from PIL import Image, ImageEnhance, ImageDraw, ImageFont
import google.generativeai as genai # FIX APPLIED: Upgraded to official Google SDK

ssl._create_default_https_context = ssl._create_unverified_context
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, concatenate_audioclips, CompositeAudioClip, CompositeVideoClip, vfx, ColorClip, ImageClip
from moviepy.audio.AudioClip import AudioArrayClip
from instagrapi import Client
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials

# SECRETS & GLOBALS
GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY")
PIXABAY_KEY = os.getenv("PIXABAY_KEY") # FIX APPLIED: Added Pixabay Key
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")

# FIX APPLIED: Configured Google SDK securely
if GEMINI_KEY:
    genai.configure(api_key=GEMINI_KEY)

FONT_FILE = "Montserrat-Bold.ttf" 
FONT_TO_USE = FONT_FILE if os.path.exists(FONT_FILE) else "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SCIENCE_FEEDS =[
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://www.quantamagazine.org/feed/",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/",
    "https://www.iflscience.com/rss"
]

USED_MEDIA_URLS = set() # FIX APPLIED: Prevents duplicate stock clips

# --- 2. LINGUISTIC & MILLISECOND SYNC ENGINE ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = text.replace("Universes", "Universe's").replace("universes", "universe's")
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_scene_audio(text, idx):
    communicate = edge_tts.Communicate(text, "en-US-GuyNeural", rate="+8%", pitch="+0Hz")
    word_timestamps =[]
    audio_filename = f"voice_scene_{idx}.mp3"
    try:
        with open(audio_filename, "wb") as file:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio": file.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start_sec = chunk["offset"] / 10000000.0
                    dur_sec = chunk["duration"] / 10000000.0
                    word_timestamps.append({"word": chunk["text"], "start": start_sec, "end": start_sec + dur_sec})
    except Exception as e: print(f"TTS Error: {e}")
    return audio_filename, word_timestamps

# FIX APPLIED: Grouped fast-spoken words into readable chunks (Prevents flicker)
def chunk_timestamps(word_timestamps, max_words=3):
    chunks = []
    current_chunk = []
    for wt in word_timestamps:
        current_chunk.append(wt)
        if len(current_chunk) >= max_words or wt['word'].endswith(('.', '?', '!')):
            chunks.append({
                'word': " ".join([w['word'] for w in current_chunk]),
                'start': current_chunk[0]['start'],
                'end': current_chunk[-1]['end']
            })
            current_chunk = []
    if current_chunk:
        chunks.append({
            'word': " ".join([w['word'] for w in current_chunk]),
            'start': current_chunk[0]['start'],
            'end': current_chunk[-1]['end']
        })
    return chunks

# FIX APPLIED: Removed ImageMagick. Uses fast, reliable PIL rendering to NumPy arrays.
def generate_pil_subtitle(text, is_hook=False):
    canvas_w, canvas_h = 1000, 300
    img = Image.new('RGBA', (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    fsize = 120 if is_hook else 95
    try: font = ImageFont.truetype(FONT_TO_USE, fsize)
    except: font = ImageFont.load_default()

    lines = textwrap.wrap(text.upper(), width=18)
    current_y = 50
    for line in lines:
        try: text_w = draw.textlength(line, font=font)
        except: text_w = font.getsize(line)[0]
        x = (canvas_w - text_w) / 2
        
        # Heavy Stroke / Shadow for extreme visibility
        fill_color = "yellow" if is_hook else "white"
        draw.text((x, current_y), line, font=font, fill=fill_color, stroke_width=6, stroke_fill="black")
        current_y += (fsize + 10)
        
    return np.array(img)

# --- 3. THE STRICT MEDIA PIPELINE (Pixabay -> Pexels -> AI) ---
def fit_to_vertical(clip):
    clip_ratio = clip.w / clip.h
    target_ratio = 1080 / 1920
    if clip_ratio > target_ratio: 
        clip = clip.resize(height=1920)
        clip = clip.crop(x_center=clip.w/2, width=1080)
    else: 
        clip = clip.resize(width=1080)
        clip = clip.crop(y_center=clip.h/2, height=1920)
    return clip.resize((1080, 1920))

def fetch_media_sequential(i, search_query, ai_prompt):
    print(f"🎬 [Scene {i+1}] Sourcing Media for: '{search_query}'")
    filename = f"scene_{i}.mp4"
    
    # 1. PIXABAY VIDEO
    if PIXABAY_KEY:
        try:
            print("   ↳ 🔍 Searching Pixabay...")
            res = requests.get(f"https://pixabay.com/api/videos/?key={PIXABAY_KEY}&q={urllib.parse.quote(search_query)}&per_page=5&video_type=film", timeout=12).json()
            for hit in res.get('hits', []):
                url = hit['videos'].get('large', {}).get('url') or hit['videos'].get('medium', {}).get('url')
                if url and url not in USED_MEDIA_URLS:
                    USED_MEDIA_URLS.add(url)
                    with open(filename, 'wb') as f: f.write(requests.get(url, timeout=30).content)
                    print("   ↳ ✅ Success: Pixabay Video")
                    return "vid", filename
        except Exception as e: print(f"   ↳ ⚠️ Pixabay fail: {e}")

    # 2. PEXELS VIDEO
    if PEXELS_KEY:
        try:
            print("   ↳ 🔍 Searching Pexels...")
            p_headers = {"Authorization": PEXELS_KEY}
            res = requests.get(f"https://api.pexels.com/v1/videos/search?query={urllib.parse.quote(search_query)}&per_page=5&orientation=portrait", headers=p_headers, timeout=12).json()
            for v in res.get('videos', []):
                hd_files = sorted([f for f in v.get('video_files', []) if f.get('width', 0) >= 1080], key=lambda x: x.get('width', 0), reverse=True)
                if hd_files and hd_files[0]['link'] not in USED_MEDIA_URLS:
                    url = hd_files[0]['link']
                    USED_MEDIA_URLS.add(url)
                    with open(filename, 'wb') as f: f.write(requests.get(url, timeout=30).content)
                    print("   ↳ ✅ Success: Pexels Video")
                    return "vid", filename
        except Exception as e: print(f"   ↳ ⚠️ Pexels fail: {e}")

    # 3. POLLINATIONS AI IMAGE FALLBACK
    print("   ↳ 🎨 Stock failed. Generating cinematic AI Fallback...")
    img_filename = f"scene_{i}.jpg"
    safe_prompt = urllib.parse.quote(f"{ai_prompt}, highly detailed, 8k resolution, cinematic lighting, masterpiece")
    url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1080&height=1920&nologo=true&seed={random.randint(1,9999)}"
    try:
        res = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=40)
        if res.status_code == 200:
            with open(img_filename, 'wb') as f: f.write(res.content)
            print("   ↳ ✅ Success: Pollinations AI Image")
            return "img", img_filename
    except Exception as e: print(f"   ↳ ⚠️ Pollinations fail: {e}")
    
    return None, None

# --- 4. THE AGI ANALYTICS & CURATOR ---
# FIX APPLIED: Upgraded ALL Gemini calls to use the official google.generativeai SDK cascade
def ask_gemini(prompt, is_json=False):
    models = ["gemini-3.1-flash-lite-preview", "gemini-2.5-flash"]
    for model_name in models:
        try:
            model = genai.GenerativeModel(model_name)
            res = model.generate_content(prompt)
            text = res.text.strip()
            if is_json:
                return json.loads(text.replace('```json', '').replace('```', '').strip())
            return text
        except Exception as e:
            print(f"DEBUG: Gemini SDK {model_name} Error - {e}")
            time.sleep(3)
    return None

def get_ai_optimization_rule():
    print("📊 AGI ANALYST: Checking past algorithmic performance...")
    if not os.path.exists("history.json") or not os.path.exists("youtube_token.json"): 
        return "Start with an explosive, mind-bending hook."
    
    try:
        with open("history.json", "r") as f: history = json.load(f)
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        youtube = build('youtube', 'v3', credentials=creds)
        analysis_data = "Past video performance:\n"
        for post in history[-3:]:
            if not post.get('yt_id'): continue
            req = youtube.videos().list(part="statistics", id=post['yt_id']).execute()
            views = req['items'][0]['statistics']['viewCount'] if req['items'] else 0
            analysis_data += f"- Hook Used: '{post['hook']}' -> Views: {views}\n"

        prompt = f"Analyze this YouTube data:\n{analysis_data}\nReturn ONLY ONE SENTENCE: A new 'Golden Rule' for today's video hook to maximize viewer retention."
        rule = ask_gemini(prompt)
        print(f"📈 AGI RULE INJECTED: {rule}")
        return rule if rule else "Use a highly controversial or scary science hook."
    except: return "Use a highly controversial or scary science hook."

# FIX APPLIED: Removed 'boring_words'. Replaced with data-driven AI Topic Analyzer
def select_viral_topic(posted_links):
    print("📡 Scouring global journals for high-signal science...")
    candidates = []
    for url in SCIENCE_FEEDS:
        try:
            for e in feedparser.parse(url).entries[:4]:
                if e.link not in posted_links:
                    candidates.append({"title": e.title, "link": e.link, "summary": e.get('summary', '')[:300]})
        except: continue
    
    if not candidates: return None
    random.shuffle(candidates)
    
    prompt = f"""
    You are an elite YouTube Shorts Viral Analyzer.
    Evaluate these topics:
    {json.dumps(candidates[:15])}
    
    Score them based on: Curiosity gap, Shock factor, Visual potential, Western audience relevance.
    Return ONLY VALID JSON representing the winning index.
    {{ "best_index": 0 }}
    """
    try:
        data = ask_gemini(prompt, is_json=True)
        idx = data.get("best_index", 0)
        return candidates[idx] if 0 <= idx < len(candidates) else candidates[0]
    except: return candidates[0]

def upload_to_youtube(video_path, title, description):
    if not os.path.exists("youtube_token.json"): return None
    try:
        print("📺 Uploading to YouTube Shorts...")
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        youtube = build('youtube', 'v3', credentials=creds)
        req = youtube.videos().insert(part='snippet,status', body={
            'snippet': {'title': title[:100].upper(), 'description': description + "\n#shorts #science", 'categoryId': '28'},
            'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}
        }, media_body=MediaFileUpload(video_path, chunksize=-1, resumable=True)).execute()
        print("✅ YouTube Success!")
        return req.get('id', '')
    except Exception as e: 
        print(f"❌ YouTube Error: {e}")
        return None

# --- 5. THE APEX ENGINE JOB ---
def job():
    print(f"🚀 V300.2 APEX GROWTH ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else []
    history = json.load(open("history.json", "r")) if os.path.exists("history.json") else []

    try:
        article = select_viral_topic(posted)
        if not article: return
        print(f"🌟 WINNING TOPIC: {article['title']}")

        golden_rule = get_ai_optimization_rule()

        # FIX APPLIED: Advanced Media Search Query Generator Instructions Added
        prompt = f"""
        Article: '{article['title']}'. Info: '{article['summary']}'
        Task: Create a highly-dense script for a 60s viral video.
        CRITICAL RULE FROM ANALYTICS: {golden_rule}
        Rules: 
        1. THE HOOK: Sentence 1 MUST be a 3-5 word explosive statement ending in an exclamation point.
        2. THE LOOP: The LAST sentence MUST grammatically loop perfectly back into the hook.
        3. PACING: 8 to 10 sentences. Explain the science clearly. Max 15 words per sentence.
        4. "search_query" MUST be exactly 3-4 words combining Subject+Action+Style+Quality (e.g. 'black hole accretion 4k', 'neurons firing macro'). NO single generic words like 'space'.
        5. "ai_prompt": Descriptive prompt for an AI Image fallback.
        
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "scenes":[
            {{"text": "EXPLOSIVE HOOK HERE!", "search_query": "galaxy collision cinematic 4k", "ai_prompt": "visual prompt"}}
          ],
          "caption": "Viral caption #shorts #science",
          "pinned_comment": "Thought-provoking question?"
        }}
        """
        data = ask_gemini(prompt, is_json=True)
        if not data: raise Exception("Gemini JSON Failure")

        print("🎙️ Generating Emotion-Rich Neural Voice & Sync Data...")
        audio_clips = []
        global_word_timestamps = []
        current_time_offset = 0.0
        
        for i, scene in enumerate(data['scenes']):
            audio_file, w_times = asyncio.run(generate_scene_audio(scene['text'] + ".", i))
            clip = AudioFileClip(audio_file)
            audio_clips.append(clip)
            scene['duration'] = clip.duration

            if not w_times:
                words = clean_text(scene["text"]).split()
                per_word = clip.duration / max(len(words), 1)
                for j, word in enumerate(words):
                    global_word_timestamps.append({"word": word, "start": current_time_offset + j * per_word, "end": current_time_offset + (j + 1) * per_word})
            else:
                OFFSET_FIX = 0.09
                for w in w_times:
                    start = max(0, w['start'] + current_time_offset - OFFSET_FIX)
                    end = max(start + 0.06, w['end'] + current_time_offset - OFFSET_FIX)
                    global_word_timestamps.append({"word": w["word"], "start": start, "end": end})

            current_time_offset += clip.duration
            
        final_voice = concatenate_audioclips(audio_clips)

        # C. SEQUENTIAL OMNI-VISUAL FETCHING (Pixabay > Pexels > AI)
        print(f"⚡ Fetching {len(data['scenes'])} Video/Image Assets...")
        media_clips = []
        for i, scene in enumerate(data['scenes']):
            m_type, filename = fetch_media_sequential(i, scene['search_query'], scene['ai_prompt'])
            dur = scene['duration']
            
            # FIX APPLIED: Proper Vertical Handling for MP4s and JPGs
            if m_type == "vid":
                vid_clip = VideoFileClip(filename).without_audio()
                vid_clip = vid_clip.fx(vfx.loop, duration=dur) if vid_clip.duration < dur else vid_clip.subclip(0, dur)
                vid_clip = fit_to_vertical(vid_clip)
                media_clips.append(vid_clip.crossfadein(0.3))
            elif m_type == "img":
                img_clip = ImageClip(filename).set_duration(dur)
                img_clip = fit_to_vertical(img_clip)
                zoom_dir = 1 if i % 2 == 0 else -1
                if zoom_dir == 1: img_clip = img_clip.resize(lambda t: 1 + 0.03*t)
                else: img_clip = img_clip.resize(lambda t: 1.15 - 0.03*t)
                media_clips.append(img_clip.crossfadein(0.4))
            else:
                media_clips.append(ColorClip(size=(1080, 1920), color=(15, 15, 20)).set_duration(dur))

        bg_video = concatenate_videoclips(media_clips, method="compose")
        dark_wash = ColorClip(size=(1080, 1920), color=(0,0,0)).set_opacity(0.15).set_duration(bg_video.duration)
        bg_video = CompositeVideoClip([bg_video, dark_wash])

        # E. SUBTITLES (NumPy Image Array - NO ImageMagick)
        subs = []
        chunked_timestamps = chunk_timestamps(global_word_timestamps)
        
        for w_info in chunked_timestamps:
            is_hook = w_info['start'] < 2.5
            # Create duration with 0.05 pad to prevent subtitle flickering between chunks
            dur = max(0.1, (w_info['end'] - w_info['start']) + 0.05) 
            img_arr = generate_pil_subtitle(w_info['word'], is_hook=is_hook)
            sub_clip = ImageClip(img_arr).set_start(w_info['start']).set_duration(dur).set_position(('center', 1150))
            
            # Add subtle pop animation to the hook
            if is_hook: sub_clip = sub_clip.resize(lambda t: 0.9 + (0.1 * min(t / 0.1, 1.0)))
            subs.append(sub_clip)

        # F. MIX & RENDER
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")] if os.path.exists("music") else []
        if m_files:
            bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=final_voice.duration).volumex(0.10).audio_fadein(2.0)
        else:
            bg_m = final_voice.volumex(0)
            
        final_video = CompositeVideoClip([bg_video] + subs).set_audio(CompositeAudioClip([final_voice, bg_m]))
        print("🎬 Rendering Apex Engine Video...")
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", audio_codec="aac", audio_fps=44100, bitrate="10000k", threads=os.cpu_count() or 4, preset="ultrafast")

        # G. UPLOAD & ALGORITHM TRIGGERS
        try: Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        except: pass
        
        try:
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            media = cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg" if os.path.exists("cover.jpg") else None)
            time.sleep(5)
            cl.media_comment(media.pk, f"👇 {data.get('pinned_comment', 'What do you think?')}")
            print("✅ Instagram Success!")
        except Exception as e: print(f"❌ IG Error: {e}")

        yt_title = " ".join(data['scenes'][0]['text'].split()[:3]).replace(".", "").replace("!", "")
        yt_id = upload_to_youtube("final.mp4", yt_title, data['caption'])

        # H. AGI MEMORY LOGGING
        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        history.append({"title": article['title'], "hook": data['scenes'][0]['text'], "yt_id": yt_id})
        with open("history.json", "w") as f: json.dump(history, f, indent=4)

        print("✅ SUCCESS: The Apex Growth Engine is Complete!")

    except Exception as e:
        print(f"❌ Fatal Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
        
    finally:
        for f in glob.glob("voice_scene_*.mp3") + glob.glob("scene_*.jpg") + glob.glob("scene_*.mp4") + ["final.mp4", "cover.jpg"]:
            try:
                if os.path.exists(f): os.remove(f)
            except: pass

if __name__ == "__main__":
    job()
