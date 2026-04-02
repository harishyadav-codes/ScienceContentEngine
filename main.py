import requests, json, feedparser, os, random, asyncio, edge_tts, re, platform, time
import concurrent.futures
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip
from moviepy.config import change_settings
from instagrapi import Client
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials
from PIL import Image

if not hasattr(Image, "ANTIALIAS"):
    Image.ANTIALIAS = Image.Resampling.LANCZOS

# ---------- CONFIG ----------
TEMP_DIR = "temp"
os.makedirs(TEMP_DIR, exist_ok=True)

GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "Montserrat-Bold.ttf"

if platform.system() == "Windows":
    change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})
else:
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})

SCIENCE_FEEDS = [
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://www.quantamagazine.org/feed/",
    "https://phys.org/rss-feed/",
    "https://www.space.com/feeds/all"
]

# ---------- UTIL ----------
def log(msg):
    print(msg)
    with open("log.txt", "a", encoding="utf-8") as f:
        f.write(msg + "\n")

def safe_request(method, url, retries=3, timeout=15, **kwargs):
    for attempt in range(retries):
        try:
            res = requests.request(method, url, timeout=timeout, **kwargs)
            if res.status_code == 200:
                return res
        except Exception as e:
            log(f"⚠️ Request error: {e}")
        time.sleep(2 * (attempt + 1))
    return None

def safe_json_load(text):
    try:
        return json.loads(text)
    except:
        text = text.replace("```json", "").replace("```", "").strip()
        try:
            return json.loads(text)
        except Exception as e:
            log(f"❌ JSON error: {e}")
            return None

def clean_text(text):
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text or "")
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split())

# ---------- AUDIO ----------
async def generate_audio(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural")
    timestamps = []
    with open("voice.mp3", "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 1e7
                end = start + chunk["duration"] / 1e7
                timestamps.append({"word": chunk["text"], "start": start, "end": end})
    return timestamps

# ---------- PEXELS ----------
def get_video(keyword):
    queries = [keyword, "space", "galaxy"]
    for q in queries:
        url = f"https://api.pexels.com/v1/videos/search?query={q}&orientation=portrait&per_page=1"
        res = safe_request("GET", url, headers={"Authorization": PEXELS_KEY})
        if not res:
            continue
        data = res.json()
        videos = data.get("videos", [])
        if videos:
            return videos[0]["video_files"][-1]["link"]
    return None

def download_video(i, keyword):
    url = get_video(keyword)
    if not url:
        return False
    res = safe_request("GET", url, stream=True)
    if not res:
        return False
    path = os.path.join(TEMP_DIR, f"v{i}.mp4")
    with open(path, "wb") as f:
        for chunk in res.iter_content(1024 * 1024):
            f.write(chunk)
    return True

# ---------- CORE ----------
def select_topic():
    items = []
    for url in SCIENCE_FEEDS:
        try:
            items += feedparser.parse(url).entries[:3]
        except:
            pass
    return random.choice(items) if items else None

def generate_script(article):
    prompt = f"""
    Create a viral 60s script.

    RULES:
    - First sentence must be shocking (hook)
    - Max 10 words per sentence
    - Simple language
    - Return JSON with:
        header, scenes(text, kw), caption
    Topic: {article.title}
    """

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
    res = safe_request("POST", url, json={"contents":[{"parts":[{"text":prompt}]}]})
    if not res:
        return None

    text = res.json().get('candidates',[{}])[0].get('content',{}).get('parts',[{}])[0].get('text',"")
    return safe_json_load(text)

# ---------- MAIN ----------
def job():
    log("🚀 STARTING SYSTEM")

    article = select_topic()
    if not article:
        log("❌ No article")
        return

    data = generate_script(article)
    if not data:
        return

    speech = " ".join([clean_text(s['text']) for s in data['scenes']])
    timestamps = asyncio.run(generate_audio(speech))
    audio = AudioFileClip("voice.mp3")

    # Download videos
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        futures = [ex.submit(download_video, i, s['kw']) for i,s in enumerate(data['scenes'])]
        concurrent.futures.wait(futures)

    clips = []
    for i, scene in enumerate(data['scenes']):
        path = os.path.join(TEMP_DIR, f"v{i}.mp4")
        if not os.path.exists(path):
            continue
        clip = VideoFileClip(path).without_audio().resize(height=1920)
        clip = clip.crop(x_center=clip.w/2, width=1080)
        clips.append(clip)

    if not clips:
        log("❌ No clips")
        return

    video = concatenate_videoclips(clips).set_audio(audio)
    video.write_videofile("final.mp4", fps=24)

    # ---------- SAVE DATA (ANALYTICS) ----------
    with open("data.json", "a", encoding="utf-8") as f:
        record = {
            "title": data.get('header'),
            "caption": data.get('caption'),
            "time": time.time()
        }
        f.write(json.dumps(record) + "\n")

    # ---------- INSTAGRAM ----------
    try:
        cl = Client()
        time.sleep(random.randint(5,15))
        cl.login(INSTA_USER, INSTA_PASS)
        cl.clip_upload("final.mp4", caption=data['caption'])
        log("✅ Instagram uploaded")
    except Exception as e:
        log(f"IG error: {e}")

    # ---------- YOUTUBE ----------
    try:
        if os.path.exists("youtube_token.json"):
            creds = Credentials.from_authorized_user_file('youtube_token.json')
            youtube = build('youtube','v3',credentials=creds)
            youtube.videos().insert(
                part='snippet,status',
                body={'snippet':{'title':data['header']},'status':{'privacyStatus':'public'}},
                media_body=MediaFileUpload("final.mp4")
            ).execute()
            log("✅ YouTube uploaded")
    except Exception as e:
        log(f"YT error: {e}")

    video.close()
    audio.close()

# ---------- MULTI RUN ----------
def run_multiple():
    for i in range(3):
        log(f"🔥 RUN {i+1}")
        try:
            job()
            time.sleep(random.randint(300, 900))
        except Exception as e:
            log(f"Run failed: {e}")

if __name__ == "__main__":
    run_multiple()
