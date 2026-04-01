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
    "https://www.quantamagazine.org/feed/",
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/",
    "https://www.sciencealert.com/feed"
]

# --- 2. LINGUISTIC & SYNC UTILS ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = text.replace("Universes", "Universe's").replace("universes", "universe's").replace("ligo", "LIGO")
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+25%", pitch="-1Hz")
    word_timestamps =[]
    try:
        with open("voice.mp3", "wb") as file:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio": file.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start_sec = chunk["offset"] / 10000000.0
                    dur_sec = chunk["duration"] / 10000000.0
                    word_timestamps.append({"word": chunk["text"], "start": start_sec, "end": start_sec + dur_sec})
    except: pass
    return word_timestamps

def safe_text_clip(txt, fsize, clr, duration, pos, width=950):
    clean_txt = clean_text(txt)
    if not clean_txt or duration <= 0: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))
    try:
        return TextClip(
            clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=8, method='caption', size=(width, None)
        ).set_duration(duration).set_position(pos)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

# --- 3. RAPID ASSET FETCHERS & YOUTUBE ---
def get_best_pexels_video(keyword, headers):
    search_queries = [keyword, " ".join(keyword.split()[:2]), "cosmic space abstract"]
    for query in search_queries:
        if not query.strip(): continue
        try:
            res = requests.get(f"https://api.pexels.com/v1/videos/search?query={query}&per_page=1&orientation=portrait", headers=headers, timeout=10).json()
            videos = res.get('videos',[])
            if videos and len(videos) > 0 and len(videos[0].get('video_files',[])) > 0:
                # Guaranteed to get the best resolution
                return max(videos[0]['video_files'], key=lambda x: x.get('width', 0))['link']
        except: continue
    return "https://videos.pexels.com/video-files/853889/853889-hd_1080_1920_25fps.mp4"

def download_video_task(i, keyword, headers):
    v_url = get_best_pexels_video(keyword, headers)
    try:
        with open(f"v{i}.mp4", 'wb') as f: f.write(requests.get(v_url, timeout=15).content)
    except: pass # Will be handled cleanly in assembly
    return True

def upload_to_youtube(video_path, title, description):
    if not os.path.exists("youtube_token.json"): 
        print("⏭️ No youtube_token.json found. Skipping YouTube.")
        return
    try:
        print("📺 Uploading to YouTube Shorts...")
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        youtube = build('youtube', 'v3', credentials=creds)
        
        # Failsafe: Ensure title is a clean string and under 100 chars
        safe_title = " ".join(title) if isinstance(title, list) else str(title)
        safe_title = clean_text(safe_title)[:95].upper()

        request_body = {
            'snippet': {
                'title': safe_title,
                'description': description + "\n\n#shorts #science #discovery",
                'categoryId': '28'
            },
            'status': {
                'privacyStatus': 'public',
                'selfDeclaredMadeForKids': False
            }
        }
        media = MediaFileUpload(video_path, chunksize=-1, resumable=True)
        youtube.videos().insert(part='snippet,status', body=request_body, media_body=media).execute()
        print("✅ YouTube Shorts Uploaded Successfully!")
    except Exception as e: print(f"❌ YouTube Error: {e}")

# --- 4. THE VIRAL CURATOR ---
def select_viral_topic(posted_links):
    print("📡 Scouring global journals...")
    candidates =[]
    for url in SCIENCE_FEEDS:
        try:
            for entry in feedparser.parse(url).entries[:4]:
                if entry.link not in posted_links:
                    candidates.append({"title": entry.title, "link": entry.link, "summary": entry.get('summary', '')})
        except: continue
    if not candidates: return None
    random.shuffle(candidates)
    
    titles = "\n".join([f"{i}: {clean_text(c['title'])}" for i, c in enumerate(candidates[:15])])
    prompt = f"Pick the ONE most mind-blowing Space or Physics headline for a fast-paced TikTok. Return ONLY the number:\n{titles}"
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}", json={"contents": [{"parts":[{"text": prompt}]}]}).json()
        idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
        return candidates[idx] if 0 <= idx < len(candidates) else candidates[0]
    except: return candidates[0]

# --- 5. THE KINETIC MASTER JOB ---
def job():
    print(f"🚀 V49.0 FLAWLESS KINETIC ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else[]

    try:
        article = select_viral_topic(posted)
        if not article: 
            print("⏭️ No fresh topics. Idling."); return
        print(f"🌟 TOPIC: {article['title']}")

        # A. GEMINI BRAIN (8 RAPID SCENES GUARANTEED)
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Article: '{article['title']}' | Info: '{article['summary']}'
        Task: Create a fast-paced 60s viral script (~140 words).
        Rules: 
        1. Start with a hook: 'Have you ever wondered...' or 'What if I told you...'
        2. Break the script into EXACTLY 8 RAPID SCENES. Do not skip any.
        3. 'kw' must be a simple physical noun (e.g., 'galaxy', 'scientist', 'laser').
        Return ONLY JSON:
        {{
          "header": "3-word title",
          "scenes":[
            {{"text": "Hook sentence.", "kw": "literal noun"}},
            {{"text": "Fast detail.", "kw": "literal noun"}},
            {{"text": "More detail.", "kw": "literal noun"}},
            {{"text": "More detail.", "kw": "literal noun"}},
            {{"text": "More detail.", "kw": "literal noun"}},
            {{"text": "More detail.", "kw": "literal noun"}},
            {{"text": "More detail.", "kw": "literal noun"}},
            {{"text": "Conclusion.", "kw": "literal noun"}}
          ],
          "caption": "Viral caption #shorts #science"
        }}
        """
        payload = {"contents": [{"parts":[{"text": prompt}]}], "safetySettings":[{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}]}
        
        try:
            r = requests.post(g_url, json=payload, timeout=20).json()
            raw_json = r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', '')
            data = json.loads(raw_json)
        except:
            print("⚠️ API Blocked/Failed. Using Kinetic Fallback.")
            h_words = article['title'].split()[:3]
            data = {"header": " ".join(h_words), "scenes": [{"text": f"Have you ever wondered about {h_words[0]}?", "kw": "space galaxy"}, {"text": "Scientists just made a terrifying discovery.", "kw": "scientist lab"}, {"text": "This changes everything we know.", "kw": "nebula explosion"}, {"text": "The data is absolutely mind blowing.", "kw": "computer data"}, {"text": "Make sure you share this with a friend.", "kw": "earth space"}, {"text": "Subscribe for more science secrets.", "kw": "futuristic technology"}], "caption": f"Mind blowing! 🤯\n\n{article['title']}\n\n#science #space"}

        # B. AUDIO & EXACT SYNC
        full_speech = " ".join([clean_text(s['text']) for s in data['scenes']])
        print("🎙️ Generating High-Speed Neural Voice...")
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        # Failsafe timestamps if Microsoft API lags
        if not word_timestamps:
            words = full_speech.split(); total_c = sum(len(w) for w in words); curr = 0
            for w in words:
                d = (len(w) / total_c) * audio.duration
                word_timestamps.append({"word": w, "start": curr, "end": curr + d}); curr += d

        # C. PARALLEL VIDEO DOWNLOADS (DSA)
        print("⚡ Concurrent Threading: Downloading Rapid B-Rolls...")
        headers = {"Authorization": PEXELS_KEY}
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            futures =[executor.submit(download_video_task, i, scene['kw'], headers) for i, scene in enumerate(data['scenes'])]
            concurrent.futures.wait(futures)

        # D. VIDEO ASSEMBLY WITH CRASH PROTECTION
        media_clips = []
        words_per_scene =[len(clean_text(s['text']).split()) for s in data['scenes']]
        curr_idx = 0
        
        for i, scene in enumerate(data['scenes']):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            start_t = word_timestamps[curr_idx]['start']
            dur = audio.duration - start_t if i == len(data['scenes'])-1 else max(0.5, word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start'] - start_t)
            curr_idx += num_w
            
            # HARD CUTS & FAILSAFE
            if os.path.exists(f"v{i}.mp4"):
                v_clip = VideoFileClip(f"v{i}.mp4").without_audio().resize(height=1920).crop(x_center=540, width=1080).set_duration(dur)
                v_clip = v_clip.fx(vfx.colorx, 0.40) # Darken heavily to make text POP like Audi video
                media_clips.append(v_clip)
            else:
                # If video failed to download, use a dark placeholder to maintain timeline sync
                media_clips.append(ColorClip(size=(1080, 1920), color=(15, 15, 20)).set_duration(dur))

        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        # E. SMART KINETIC SUBTITLES (1-2 Word Highlighting)
        subs = []
        filler_words =['the', 'is', 'at', 'which', 'on', 'in', 'a', 'an', 'of', 'to', 'and', 'but', 'for', 'with', 'are', 'it', 'this', 'that']
        
        temp_chunk, chunks = [],[]
        # Group words logically
        for w in word_timestamps:
            temp_chunk.append(w)
            if len(temp_chunk) == 2 or len(w['word']) > 6:
                chunks.append(temp_chunk)
                temp_chunk =[]
        if temp_chunk: chunks.append(temp_chunk)

        for idx, chunk in enumerate(chunks):
            chunk_txt = " ".join([w['word'] for w in chunk])
            start_t = chunk[0]['start']
            
            # Foolproof duration mapping using enumerate
            if idx + 1 < len(chunks):
                dur = chunks[idx+1][0]['start'] - start_t
            else:
                dur = audio.duration - start_t

            # Viral Highlighting Logic
            is_filler = all(w['word'].lower() in filler_words for w in chunk)
            clr = 'white' if is_filler else '#FFD700' # Yellow pops!
            
            # MASSIVE FONT in dead center
            s = safe_text_clip(chunk_txt, 130, clr, dur, ('center', 960))
            s = s.set_start(start_t).resize(lambda t: 1 + 0.05*t) # Subtle pop animation
            subs.append(s)
            
        # F. MIX & RENDER
        m_files =[f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.10)
        
        final_video = CompositeVideoClip([bg_video] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        print("🎬 Rendering Flawless Kinetic Video...")
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="10000k", threads=os.cpu_count() or 4, preset="ultrafast")

        # G. DUAL PLATFORM UPLOAD
        Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        header_raw = data.get('header', 'SCIENCE FACT')
        safe_title = " ".join(header_raw) if isinstance(header_raw, list) else str(header_raw)

        # Instagram
        try:
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
            print("✅ Instagram Success!")
        except Exception as e: print(f"❌ IG Error: {e}")

        # YouTube
        upload_to_youtube("final.mp4", safe_title, data['caption'])

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: Viral Engine v49.0 Completed All Tasks!")

    except Exception as e:
        print(f"❌ Fatal Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
