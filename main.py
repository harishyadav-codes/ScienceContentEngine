import requests, json, feedparser, os, random, asyncio, edge_tts, re, platform, time
import concurrent.futures
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, TextClip, CompositeVideoClip, vfx
from moviepy.config import change_settings
from instagrapi import Client
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials
from PIL import Image

# ---------- FIX PIL ANTIALIAS ----------
if not hasattr(Image, "ANTIALIAS"):
    Image.ANTIALIAS = Image.Resampling.LANCZOS

# ---------- CONFIG ----------
TEMP_DIR = "temp"
os.makedirs(TEMP_DIR, exist_ok=True)

GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")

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

def create_word_subtitles(text, duration):
    words = text.split()
    word_duration = duration / max(len(words), 1)

    clips = []
    for i, word in enumerate(words):

        color = "red" if word.lower() in ["not", "never", "secret", "hidden"] else "yellow"

        txt = TextClip(
            word,
            fontsize=60,
            color=color,
            bg_color="black",
            method="caption",
            size=(900, 200)
        ).set_position(("center", "bottom")) \
         .set_start(i * word_duration) \
         .set_duration(word_duration)

        clips.append(txt)

    return clips
    
def hook_score(hook):
    score = 0
    power_words = ["not", "never", "impossible", "secret", "hidden", "break"]

    if len(hook.split()) <= 10:
        score += 1

    if any(word in hook.lower() for word in power_words):
        score += 2

    if "..." in hook or "?" in hook:
        score += 1

    return score
# ---------- LEARNING ----------
def get_best_hooks():
    try:
        with open("data.json", "r") as f:
            data = [json.loads(line) for line in f]
    except:
        return []

    data = [d for d in data if d.get("views")]
    data = sorted(data, key=lambda x: x["views"], reverse=True)[:3]

    return [d["title"] for d in data]

# ---------- AUDIO ----------
async def generate_audio(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural")
    with open("voice.mp3", "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])

# ---------- PEXELS ----------
def get_video(keyword):
    queries = [keyword, keyword + " nature", keyword + " environment"]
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
    best_hooks = get_best_hooks()
    prompt = f"""
    Create a viral short video script.
    
    RULES:
    - Give 3 different hooks (short, powerful, curiosity-based)
    - Max 10 words per hook
    - Maximum 5 scenes only
    - Each scene short and visual
    - Total video under 60 seconds
    
    Caption must:
    - create curiosity
    - include call to action
    - include 3–5 hashtags
    
    Use style similar to:
    {best_hooks}
    
    Return JSON:
    {{
     "hooks": ["...", "...", "..."],
     "scenes":[{{"text":"...", "kw":"..."}}],
     "caption":"..."
    }}
    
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
        return

    data = generate_script(article)

    if not data or "scenes" not in data:
        log("❌ Invalid script")
        return
    # ---------- HOOK SELECTION ----------
    hooks = data.get("hooks", [])

    if hooks:
        best_hook = max(hooks, key=hook_score)
    else:
        best_hook = "Amazing Science Fact"

    data["header"] = best_hook

    speech = " ".join([clean_text(s['text']) for s in data['scenes']])
    asyncio.run(generate_audio(speech))
    audio = AudioFileClip("voice.mp3")

    # Download videos
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        futures = [ex.submit(download_video, i, s['kw']) for i,s in enumerate(data['scenes'])]
        concurrent.futures.wait(futures)

    clips = []
    for i in range(len(data['scenes'])):
        path = os.path.join(TEMP_DIR, f"v{i}.mp4")
        if not os.path.exists(path):
            continue

        clip = VideoFileClip(path).subclip(0, 3)
        clip = clip.resize(lambda t: 1 + 0.05 * t)  # smooth zoom # 🔥 LIMIT LENGTH
        clip = clip.fx(vfx.speedx, 1.1)
        duration = clip.duration

        subs = create_word_subtitles(
        clean_text(data['scenes'][i]['text']),
        duration
        )

        clip = CompositeVideoClip([clip] + subs)
        clip = clip.without_audio().resize(height=1920)
        clip = clip.crop(x_center=clip.w/2, width=1080)
        clips.append(clip)

    if len(clips) < 2:
        log("❌ Not enough clips")
        return

    video = concatenate_videoclips(clips)

    # match durations
    if audio.duration < video.duration:
        video = video.subclip(0, audio.duration)
    else:
        audio = audio.subclip(0, video.duration)
    
    audio = audio.audio_fadein(0.5).audio_fadeout(0.5)
    video = video.set_audio(audio)

    # HEADER TEXT (top)
    header = TextClip(
        data.get("header", ""),
        fontsize=70,
        color="white",
        method="caption",
        size=(900, 200)
    ).set_position(("center", "top")).set_duration(video.duration)

    video = CompositeVideoClip([video, header])
    video.write_videofile("final.mp4", fps=24)

    # ---------- SAVE DATA ----------
    record = {
        "title": data.get('header'),
        "hooks": data.get("hooks"),
        "caption": data.get('caption', 'Follow for more 🔥'),
        "topic": article.title,
        "time": time.time(),
        "views": None
    }
    with open("data.json", "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")

    log(f"DATA SAVED: {record}")

    # ---------- INSTAGRAM ----------
    try:
        cl = Client()
        time.sleep(random.randint(5,15))
        cl.login(INSTA_USER, INSTA_PASS)
        cl.clip_upload("final.mp4", caption=data.get('caption', 'Follow for more 🔥'))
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
                body={'snippet':{'title':data.get('header','Short Video')},'status':{'privacyStatus':'public'}},
                media_body=MediaFileUpload("final.mp4")
            ).execute()
            log("✅ YouTube uploaded")
    except Exception as e:
        log(f"YT error: {e}")

    # ---------- CLEANUP ----------
    for f in os.listdir(TEMP_DIR):
        try:
            os.remove(os.path.join(TEMP_DIR, f))
        except:
            pass

    for c in clips:
        c.close()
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
