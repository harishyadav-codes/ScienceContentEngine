import requests, json, feedparser, os, random, asyncio, edge_tts, re, platform, time
import concurrent.futures
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, TextClip, CompositeVideoClip, ImageClip
from moviepy.config import change_settings
from instagrapi import Client
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload # Corrected typo here
from google.oauth2.credentials import Credentials
from PIL import Image
from bs4 import BeautifulSoup # New import for HTML parsing
from urllib.parse import urljoin, urlparse # For handling relative URLs

# ---------- FIX PIL ANTIALIAS ----------
if not hasattr(Image, "ANTIALIAS"):
    Image.ANTIALIAS = Image.Resampling.LANCZOS

# ---------- CONFIG ----------
TEMP_DIR = "temp"
os.makedirs(TEMP_DIR, exist_ok=True)

GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY") # Still here for potential fallback or future use, not directly used now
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
            res = requests.request(method, url, timeout=timeout) # Changed to not use **kwargs initially to avoid conflicts with 'stream'
            if res.status_code == 200:
                return res
            else:
                log(f"⚠️ Request failed with status {res.status_code} for {url}")
        except Exception as e:
            log(f"⚠️ Request error: {e} for {url}")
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
            log(f"❌ JSON error: {e}. Raw text: {text[:200]}")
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
    audio_path = os.path.join(TEMP_DIR, "voice.mp3")
    with open(audio_path, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
    return audio_path

# ---------- IMAGE EXTRACTION & DOWNLOAD (MODIFIED) ----------
def extract_images_from_article(article_url):
    """Fetches article HTML and extracts absolute URLs of images."""
    log(f"Fetching article content from: {article_url}")
    res = safe_request("GET", article_url)
    if not res:
        log(f"❌ Failed to fetch article content for {article_url}")
        return []

    soup = BeautifulSoup(res.text, 'html.parser')
    img_urls = []
    for img_tag in soup.find_all('img', src=True):
        src = img_tag.get('src')
        if src:
            # Convert relative URLs to absolute URLs
            abs_url = urljoin(article_url, src)
            # Basic filtering for common non-content images or very small ones
            if not any(f"/{ext}" in abs_url for ext in ["gif", "svg", "icon", "logo", "avatar"]) and \
               not (img_tag.get('width') and int(img_tag['width']) < 100) and \
               not (img_tag.get('height') and int(img_tag['height']) < 100):
                img_urls.append(abs_url)
    log(f"Found {len(img_urls)} candidate images in article.")
    return list(set(img_urls)) # Remove duplicates

def download_specific_image(i, image_url):
    """Downloads a specific image from a given URL."""
    if not image_url or not image_url.startswith("http"):
        log(f"❌ Invalid or empty image URL provided for scene {i}: {image_url}")
        return False
    
    log(f"Attempting to download image for scene {i} from: {image_url}")
    res = safe_request("GET", image_url, stream=True)
    if not res:
        return False
    
    # Infer file extension from URL
    parsed_url = urlparse(image_url)
    filename = os.path.basename(parsed_url.path)
    if '.' not in filename: # Fallback if no extension in path
        ext = 'jpg' # Default to jpg
    else:
        ext = filename.split('.')[-1].lower()
        if ext not in ['jpg', 'jpeg', 'png', 'webp']: # Only allow common image formats
            ext = 'jpg'
    
    path = os.path.join(TEMP_DIR, f"img_{i}.{ext}")
    try:
        with open(path, "wb") as f:
            for chunk in res.iter_content(1024 * 1024):
                f.write(chunk)
        log(f"✅ Downloaded image for scene {i} to {path}")
        return True
    except Exception as e:
        log(f"❌ Error downloading image {image_url}: {e}")
        return False

# ---------- CORE (MODIFIED) ----------
def select_topic():
    items = []
    for url in SCIENCE_FEEDS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries:
                # Prioritize entries with a link that can be fetched
                if hasattr(entry, 'link') and entry.link:
                    items.append(entry)
                    if len(items) >= 9: # Limit entries to avoid huge lists
                        break
            if len(items) >= 9:
                break
        except Exception as e:
            log(f"❌ Error parsing feed {url}: {e}")
    return random.choice(items) if items else None

def generate_script(article_title, article_url, candidate_image_urls):
    best_hooks = get_best_hooks()
    # MODIFIED PROMPT: Ask Gemini to select image URLs from the provided list
    # or return "NONE" if no suitable image is found for the scene.
    prompt = f"""
    Create a viral short video script for a science reel based on the topic.
    For each scene, suggest the best image URL from the provided `candidate_images` list that visually represents the scene's text.
    If no image in the list is suitable for a scene, return "NONE" for `image_url`.
    
    RULES:
    - Give 3 different hooks (short, powerful, curiosity-based)
    - Max 10 words per hook
    - Maximum 5 scenes only
    - Each scene short and visually descriptive
    - Each scene MUST include an "image_url" field, which is a direct URL from the `candidate_images` list, or "NONE".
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
     "scenes":[{{"text":"...", "image_url":"..."}}], # Changed from "image_kw" to "image_url"
     "caption":"..."
    }}
    
    Topic: {article_title}
    Candidate Images: {json.dumps(candidate_image_urls)}
    """

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
    res = safe_request("POST", url, json={"contents":[{"parts":[{"text":prompt}]}]})
    if not res:
        log("❌ Gemini script generation failed, no response.")
        return None

    response_json = res.json()
    if 'error' in response_json:
        log(f"❌ Gemini API error: {response_json['error']}")
        return None
    
    text = response_json.get('candidates',[{}])[0].get('content',{}).get('parts',[{}])[0].get('text',"")
    return safe_json_load(text)

# ---------- MAIN ----------
def job():
    log("🚀 STARTING SYSTEM - Direct Image Download Version")

    article = select_topic()
    if not article or not hasattr(article, 'link'):
        log("❌ No valid topic with a link selected.")
        return

    article_url = article.link
    log(f"Selected article: {article.title} ({article_url})")

    # STEP 1: Extract candidate image URLs from the selected article
    candidate_image_urls = extract_images_from_article(article_url)
    if not candidate_image_urls:
        log(f"❌ No suitable images found in the article for {article_url}. Aborting.")
        return

    # STEP 2: Generate script, asking Gemini to pick images from candidates
    data = generate_script(article.title, article_url, candidate_image_urls)

    if not data or "scenes" not in data:
        log("❌ Invalid script data or 'scenes' missing after Gemini generation.")
        return

    # Filter out scenes where Gemini returned "NONE" for image_url
    valid_scenes = [s for s in data['scenes'] if s.get('image_url') and s['image_url'] != "NONE"]
    if not valid_scenes:
        log("❌ Gemini did not suggest any valid image URLs for scenes. Aborting.")
        return
    data['scenes'] = valid_scenes # Update scenes to only include those with images

    # ---------- HOOK SELECTION ----------
    hooks = data.get("hooks", [])
    if hooks:
        best_hook = max(hooks, key=hook_score)
    else:
        best_hook = "Amazing Science Fact"
    data["header"] = best_hook

    speech = " ".join([clean_text(s['text']) for s in data['scenes']])
    audio_path = asyncio.run(generate_audio(speech))
    audio = AudioFileClip(audio_path)

    # Download specific images identified by Gemini
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        futures = [ex.submit(download_specific_image, i, s.get('image_url')) for i,s in enumerate(data['scenes'])]
        concurrent.futures.wait(futures)

    clips = []
    for i in range(len(data['scenes'])):
        scene_data = data['scenes'][i]
        image_url = scene_data.get('image_url')
        scene_text = clean_text(scene_data['text'])
        
        # Determine image file extension from URL, default to jpg
        ext = 'jpg'
        if image_url:
            parsed_url = urlparse(image_url)
            filename = os.path.basename(parsed_url.path)
            if '.' in filename:
                ext_from_url = filename.split('.')[-1].lower()
                if ext_from_url in ['jpg', 'jpeg', 'png', 'webp']:
                    ext = ext_from_url

        image_path = os.path.join(TEMP_DIR, f"img_{i}.{ext}")
        
        words_in_scene = len(scene_text.split())
        approx_scene_duration = max(3, words_in_scene * 0.4)

        if not os.path.exists(image_path):
            log(f"❌ Downloaded image file not found for scene {i} (URL: {image_url}). Skipping scene.")
            continue

        img_clip = ImageClip(image_path)
        img_clip = img_clip.resize(height=1920)
        if img_clip.w < 1080:
            img_clip = img_clip.resize(width=1080)
        img_clip = img_clip.crop(x_center=img_clip.w/2, width=1080)
        img_clip = img_clip.set_duration(approx_scene_duration)
        
        text_clip = TextClip(
            scene_text,
            fontsize=50,
            color="white",
            method="caption",
            size=(900, 300),
            bg_color="transparent"
        ).set_position(("center", "bottom")).set_duration(approx_scene_duration)

        clip = CompositeVideoClip([img_clip, text_clip])
        clips.append(clip)

    if len(clips) < 2:
        log("❌ Not enough valid image clips to create video after processing. Aborting.")
        return

    video = concatenate_videoclips(clips)

    if audio.duration < video.duration:
        video = video.subclip(0, audio.duration)
    elif audio.duration > video.duration:
        # Extend the last image clip if audio is longer
        last_clip = clips[-1]
        remaining_audio_duration = audio.duration - video.duration
        extended_last_clip = last_clip.set_duration(last_clip.duration + remaining_audio_duration)
        clips[-1] = extended_last_clip
        video = concatenate_videoclips(clips)
        video = video.set_duration(audio.duration)
    
    audio = audio.audio_fadein(0.5).audio_fadeout(0.5)
    video = video.set_audio(audio)

    header = TextClip(
        data.get("header", ""),
        fontsize=70,
        color="white",
        method="caption",
        size=(900, 200),
        bg_color="transparent"
    ).set_position(("center", "top")).set_duration(video.duration)

    video = CompositeVideoClip([video, header])
    
    output_video_path = os.path.join(TEMP_DIR, "final.mp4") # Save to TEMP_DIR before moving/uploading
    log(f"Writing final video to {output_video_path}...")
    video.write_videofile(output_video_path, fps=24, preset="medium", threads=4)
    log(f"✅ Video created: {output_video_path}")

    # ---------- SAVE DATA ----------
    record = {
        "title": data.get('header'),
        "hooks": data.get("hooks"),
        "caption": data.get('caption', 'Follow for more 🔥'),
        "topic": article.title,
        "article_url": article_url, # Add original article URL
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

    for c in clips:
        if c.audio: c.audio.close() # Ensure audio is closed if present
        if c.reader: c.reader.close() # Ensure video reader is closed
        c.close()
    if 'video' in locals() and video: video.close()
    if 'audio' in locals() and audio: audio.close()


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
            time.sleep(60)

if __name__ == "__main__":
    run_multiple()
