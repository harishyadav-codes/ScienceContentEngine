import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, urllib.parse
import concurrent.futures
from io import BytesIO

# --- 1. CORE REPAIRS ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance, ImageFilter

ssl._create_default_https_context = ssl._create_unverified_context
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip, ImageClip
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
    "https://www.sciencealert.com/feed",
    "https://www.iflscience.com/rss"
]

# --- 2. UTILS ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = text.replace("Universes", "Universe's").replace("universes", "universe's").replace("ligo", "LIGO").replace("Nasa", "NASA")
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+15%", pitch="-1Hz")
    word_timestamps = []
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

def safe_text_clip(txt, fsize, clr, duration, pos, width=800):
    clean_txt = clean_text(txt)
    if not clean_txt: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))
    try:
        return TextClip(
            clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=6, method='caption', size=(width, None)
        ).set_duration(duration).set_position(pos)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

# --- 3. ROBUST ASSET FETCHERS ---
def generate_ai_image(prompt, filename):
    print(f"🎨 Generating AI Image: {prompt[:40]}...")
    style = "IMAX cinematic science documentary, 8k, dark atmospheric lighting, "
    safe_prompt = urllib.parse.quote(style + prompt)
    url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1080&height=1920&nologo=true"
    try:
        res = requests.get(url, timeout=20)
        if res.status_code == 200:
            with open(filename, 'wb') as f: f.write(res.content)
            return True
    except: pass
    return False

def get_best_pexels_video(keyword, headers):
    try:
        res = requests.get(f"https://api.pexels.com/v1/videos/search?query={keyword}&per_page=1&orientation=portrait", headers=headers, timeout=10).json()
        videos = res.get('videos', [])
        if videos:
            files = videos[0].get('video_files', [])
            if files:
                # SAFE SORTING: Replaces max() to prevent empty sequence error
                files.sort(key=lambda x: x.get('width', 0), reverse=True)
                return files[0]['link']
    except: pass
    return None

def upload_to_youtube(video_path, title, description):
    if not os.path.exists("youtube_token.json"): return
    try:
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        youtube = build('youtube', 'v3', credentials=creds)
        youtube.videos().insert(part='snippet,status', body={'snippet': {'title': title[:100].upper(), 'description': description, 'categoryId': '28'}, 'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}}, media_body=MediaFileUpload(video_path, chunksize=-1, resumable=True)).execute()
    except Exception as e: print(f"❌ YouTube Error: {e}")

# --- 4. THE VIRAL CURATOR ---
def select_viral_topic(posted_links):
    print("📡 Scouring journals for unposted news...")
    candidates = []
    for url in SCIENCE_FEEDS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:5]:
                if entry.link not in posted_links:
                    candidates.append({"title": entry.title, "link": entry.link, "summary": entry.get('summary', '')})
        except: continue
    if not candidates: return None
    return candidates[0] # Pick freshest

# --- 5. THE MASTER JOB ---
def job():
    print(f"🚀 V42.0 IMMORTAL ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else []

    try:
        article = select_viral_topic(posted)
        if not article: return
        print(f"🌟 TOPIC: {article['title']}")

        # A. SMART GEMINI CALL
        data = None
        prompt = f"Fact: '{article['title']}'. Create a 60s script (~145 words). Explain Like I'm 15. Return ONLY JSON: {{'header': '3 words', 'scenes': [{{'text': '...', 'kw': '...'}}], 'caption': '...'}}"
        
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        try:
            r = requests.post(g_url, json={"contents": [{"parts":[{"text": prompt}]}], "safetySettings": [{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}]}, timeout=15).json()
            if 'candidates' in r:
                data = json.loads(r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', ''))
        except: pass
        
        if not data:
            print("⚠️ Quota Exceeded/Blocked. Using Contextual Fallback.")
            data = {"header": "SCIENCE REVELATION", "scenes": [{"text": f"Did you know about this? {article['title']}.", "kw": "space galaxy"}, {"text": "This discovery is changing science history.", "kw": "nebula cinematic"}, {"text": "Follow for more daily science drops.", "kw": "technology"}], "caption": "#science"}

        # B. AUDIO & SYNTHETIC SYNC FALLBACK
        full_speech = clean_text(" ".join([s['text'] for s in data['scenes']]))
        print("🎙️ Processing Audio...")
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        if not word_timestamps:
            print("⚠️ Timestamps missing. Calculating Synthetic Math...")
            words = full_speech.split()
            total_chars = sum(len(w) for w in words)
            curr = 0
            for w in words:
                d = (len(w) / total_chars) * audio.duration
                word_timestamps.append({"word": w, "start": curr, "end": curr + d})
                curr += d

        # C. ASSET PRODUCTION
        print("🎥 Fetching Assets...")
        headers = {"Authorization": PEXELS_KEY}
        media_clips = []
        words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
        curr_idx = 0
        
        for i, scene in enumerate(data['scenes']):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            start_t = word_timestamps[curr_idx]['start']
            dur = audio.duration - start_t if i == len(data['scenes'])-1 else max(0.5, word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start'] - start_t)
            curr_idx += num_w
            
            # SAFE FETCH: Video -> AI Image -> Hard Fallback
            v_url = get_best_pexels_video(scene['kw'], headers)
            if v_url:
                with open(f"m{i}.mp4", 'wb') as f: f.write(requests.get(v_url).content)
                clip = VideoFileClip(f"m{i}.mp4").without_audio().resize(height=1920).crop(x_center=540, width=1080).set_duration(dur)
            else:
                generate_ai_image(scene['kw'], f"m{i}.jpg")
                clip = ImageClip(f"m{i}.jpg").set_duration(dur).resize(lambda t: 1 + 0.08*t)
            
            media_clips.append(clip.crossfadein(0.5).fx(vfx.colorx, 0.65))

        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        # D. LAYERS
        h_txt = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        header_clip = safe_text_clip(h_txt, 110, '#FFD700', audio.duration, ('center', 550))
        subs = [safe_text_clip(" ".join([w['word'] for w in word_timestamps[j:j+3]]), 100, 'white', (word_timestamps[j+2]['start'] - word_timestamps[j]['start'] if j+3 < len(word_timestamps) else audio.duration - word_timestamps[j]['start']), ('center', 1250)).set_start(word_timestamps[j]['start']) for j in range(0, len(word_timestamps), 3)]

        # E. RENDER & UPLOAD
        bg_m = AudioFileClip(os.path.join("music", random.choice([f for f in os.listdir("music") if f.endswith(".mp3")]))).fx(vfx.loop, duration=audio.duration).volumex(0.06)
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="12000k", threads=4, preset="ultrafast")

        Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
        upload_to_youtube("final.mp4", h_txt, data['caption'])

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
