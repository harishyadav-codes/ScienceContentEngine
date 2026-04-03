import requests, json, feedparser, os, random, asyncio, edge_tts, re, platform, time
import concurrent.futures
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, TextClip, CompositeVideoClip, ImageClip
from moviepy.config import change_settings
from instagrapi import Client
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload # <--- Corrected
from google.oauth2.credentials import Credentials
from PIL import Image

# ---------- FIX PIL ANTIALIAS ----------
if not hasattr(Image, "ANTIALIAS"):
    Image.ANTIALIAS = Image.Resampling.LANCZOS

# ---------- CONFIG ----------
TEMP_DIR = "temp"
os.makedirs(TEMP_DIR, exist_ok=True)

GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY") # This will now be used for Pexels Images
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
        # Attempt to clean common Gemini JSON formatting issues
        text = text.replace("```json", "").replace("```", "").strip()
        try:
            return json.loads(text)
        except Exception as e:
            log(f"❌ JSON error: {e}. Raw text: {text[:200]}") # Log a snippet of the problematic text
            return None

def clean_text(text):
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text or "")
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split())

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
    # Ensure temporary file is cleaned up or unique name
    audio_path = os.path.join(TEMP_DIR, "voice.mp3")
    with open(audio_path, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
    return audio_path

# ---------- PEXELS IMAGES (MODIFIED) ----------
def get_image_url(keyword):
    # Pexels API for photos
    queries = [keyword, "science", "discovery", "abstract space", "futuristic"] # Broader keywords if specific fails
    for q in queries:
        url = f"https://api.pexels.com/v1/search?query={q}&orientation=portrait&per_page=1"
        res = safe_request("GET", url, headers={"Authorization": PEXELS_KEY})
        if not res:
            continue
        data = res.json()
        photos = data.get("photos", [])
        if photos:
            # Pexels provides various sizes, 'landscape' or 'original' is usually good
            # 'portrait' is also good for reels
            return photos[0]["src"]["portrait"] # Using portrait size for vertical video
    return None

def download_image(i, keyword):
    url = get_image_url(keyword)
    if not url:
        log(f"❌ No image found for keyword: {keyword}")
        return False
    res = safe_request("GET", url, stream=True)
    if not res:
        return False
    path = os.path.join(TEMP_DIR, f"img_{i}.jpg") # Renamed to img_ for clarity
    try:
        with open(path, "wb") as f:
            for chunk in res.iter_content(1024 * 1024):
                f.write(chunk)
        return True
    except Exception as e:
        log(f"❌ Error downloading image {url}: {e}")
        return False

# ---------- CORE ----------
def select_topic():
    items = []
    for url in SCIENCE_FEEDS:
        try:
            items += feedparser.parse(url).entries[:3]
        except Exception as e:
            log(f"❌ Error parsing feed {url}: {e}")
            pass
    return random.choice(items) if items else None

def generate_script(article):
    best_hooks = get_best_hooks()
    # MODIFIED PROMPT: Ask Gemini to suggest keywords for IMAGES
    prompt = f"""
    Create a viral short video script for a science reel.
    
    RULES:
    - Give 3 different hooks (short, powerful, curiosity-based)
    - Max 10 words per hook
    - Maximum 5 scenes only
    - Each scene short and visually descriptive
    - Each scene MUST include a single, concise keyword or phrase for a related IMAGE. This keyword should be for visual search.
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
     "scenes":[{{"text":"...", "image_kw":"..."}}], # Changed "kw" to "image_kw"
     "caption":"..."
    }}
    
    Topic: {article.title}
    """

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
    res = safe_request("POST", url, json={"contents":[{"parts":[{"text":prompt}]}]})
    if not res:
        log("❌ Gemini script generation failed, no response.")
        return None

    response_json = res.json()
    # Check for errors in the response
    if 'error' in response_json:
        log(f"❌ Gemini API error: {response_json['error']}")
        return None
    
    text = response_json.get('candidates',[{}])[0].get('content',{}).get('parts',[{}])[0].get('text',"")
    return safe_json_load(text)

# ---------- MAIN ----------
def job():
    log("🚀 STARTING SYSTEM - Image Version")

    article = select_topic()
    if not article:
        log("❌ No topic selected.")
        return

    data = generate_script(article)

    if not data or "scenes" not in data:
        log("❌ Invalid script data or 'scenes' missing.")
        return

    # ---------- HOOK SELECTION ----------
    hooks = data.get("hooks", [])
    if hooks:
        best_hook = max(hooks, key=hook_score)
    else:
        best_hook = "Amazing Science Fact"
    data["header"] = best_hook

    speech = " ".join([clean_text(s['text']) for s in data['scenes']])
    audio_path = asyncio.run(generate_audio(speech)) # Get the path from generate_audio
    audio = AudioFileClip(audio_path)

    # Download images
    # Use 'image_kw' field from the script for downloading
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        futures = [ex.submit(download_image, i, s.get('image_kw')) for i,s in enumerate(data['scenes'])]
        concurrent.futures.wait(futures)

    clips = []
    total_duration = 0
    for i in range(len(data['scenes'])):
        image_path = os.path.join(TEMP_DIR, f"img_{i}.jpg")
        scene_text = clean_text(data['scenes'][i]['text'])
        
        # Calculate approximate duration for this scene's audio
        # A very rough estimate: 1 word per 0.5 seconds
        words_in_scene = len(scene_text.split())
        approx_scene_duration = max(3, words_in_scene * 0.4) # Minimum 3 seconds per image

        if not os.path.exists(image_path):
            log(f"❌ Image not found for scene {i} (keyword: {data['scenes'][i].get('image_kw')}). Skipping.")
            continue

        # Load image as ImageClip
        img_clip = ImageClip(image_path)
        
        # Ensure image fits vertical video format (1080x1920)
        # Resize the image to fit the height, then crop to width
        img_clip = img_clip.resize(height=1920)
        if img_clip.w < 1080: # If image is too narrow, resize width instead and center crop
            img_clip = img_clip.resize(width=1080)
        img_clip = img_clip.crop(x_center=img_clip.w/2, width=1080)

        img_clip = img_clip.set_duration(approx_scene_duration) # Set duration for the image
        
        text_clip = TextClip(
            scene_text,
            fontsize=50,
            color="white",
            method="caption",
            size=(900, 300),
            bg_color="transparent" # Changed to transparent for better overlay
        ).set_position(("center", "bottom")).set_duration(approx_scene_duration)

        clip = CompositeVideoClip([img_clip, text_clip])
        clips.append(clip)
        total_duration += approx_scene_duration

    if len(clips) < 2:
        log("❌ Not enough valid image clips to create video.")
        return

    video = concatenate_videoclips(clips)

    # Match video duration to audio duration
    if audio.duration < video.duration:
        video = video.subclip(0, audio.duration)
    elif audio.duration > video.duration:
        # If audio is longer, extend the last image clip
        last_clip = clips[-1]
        remaining_audio_duration = audio.duration - video.duration
        extended_last_clip = last_clip.set_duration(last_clip.duration + remaining_audio_duration)
        clips[-1] = extended_last_clip
        video = concatenate_videoclips(clips) # Re-concatenate with extended last clip
        video = video.set_duration(audio.duration) # Ensure video duration now matches audio
    
    audio = audio.audio_fadein(0.5).audio_fadeout(0.5)
    video = video.set_audio(audio)

    # HEADER TEXT (top)
    header = TextClip(
        data.get("header", ""),
        fontsize=70,
        color="white",
        method="caption",
        size=(900, 200),
        bg_color="transparent" # Changed to transparent
    ).set_position(("center", "top")).set_duration(video.duration)

    video = CompositeVideoClip([video, header])
    
    output_video_path = "final.mp4"
    log(f"Writing final video to {output_video_path}...")
    video.write_videofile(output_video_path, fps=24, preset="medium", threads=4) # Added preset and threads for faster encoding
    log(f"✅ Video created: {output_video_path}")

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
        if INSTA_USER and INSTA_PASS:
            cl = Client()
            time.sleep(random.randint(5,15))
            cl.login(INSTA_USER, INSTA_PASS)
            cl.clip_upload(output_video_path, caption=data.get('caption', 'Follow for more 🔥'))
            log("✅ Instagram uploaded")
        else:
            log("⚠️ Instagram credentials not set, skipping upload.")
    except Exception as e:
        log(f"IG error: {e}")

    # ---------- YOUTUBE ----------
    try:
        if os.path.exists("youtube_token.json"):
            creds = Credentials.from_authorized_user_file('youtube_token.json')
            youtube = build('youtube','v3',credentials=creds)
            
            # Check if token is expired/invalid, try to refresh
            if creds.expired and creds.refresh_token:
                creds.refresh(requests.Request())
                with open("youtube_token.json", "w") as token:
                    token.write(creds.to_json())

            youtube.videos().insert(
                part='snippet,status',
                body={'snippet':{'title':data.get('header','Short Video'), 'description': data.get('caption', 'Follow for more 🔥')},'status':{'privacyStatus':'public'}},
                media_body=MediaFileUpload(output_video_path)
            ).execute()
            log("✅ YouTube uploaded")
        else:
            log("⚠️ YouTube token file not found, skipping upload.")
    except Exception as e:
        log(f"YT error: {e}")

    # ---------- CLEANUP ----------
    log("Cleaning up temporary files...")
    for f in os.listdir(TEMP_DIR):
        try:
            os.remove(os.path.join(TEMP_DIR, f))
        except Exception as e:
            log(f"Error deleting {f}: {e}")

    # Ensure moviepy clips are closed
    for c in clips:
        c.close()
    video.close()
    audio.close()


# ---------- MULTI RUN ----------
def run_multiple():
    for i in range(3):
        log(f"\n" + "="*50 + f"\n🔥 STARTING RUN {i+1}\n" + "="*50)
        try:
            job()
            log(f"💤 Sleeping for {random.randint(300, 900)} seconds before next run...")
            time.sleep(random.randint(300, 900))
        except Exception as e:
            log(f"Run {i+1} failed: {e}")
            # Optionally, add a shorter sleep or specific error handling here
            time.sleep(60) # Short sleep on failure to avoid rapid retries

if __name__ == "__main__":
    run_multiple()
