import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, base64, time
import urllib.parse
import concurrent.futures
from io import BytesIO

# --- 1. CORE REPAIRS & SYSTEM CONFIG ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance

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

# --- CREDENTIALS ---
GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "Montserrat-Bold.ttf" 

SCIENCE_FEEDS =[
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://www.quantamagazine.org/feed/",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/"
]

# --- 2. LINGUISTIC UTILS ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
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

def pop_text_clip(txt, fsize, clr, duration, pos='center'):
    clean_txt = clean_text(txt)
    if not clean_txt or duration <= 0: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))
    try:
        txt_clip = TextClip(clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE, stroke_color='black', stroke_width=8, method='caption', size=(950, None)).set_duration(duration).set_position(pos)
        return txt_clip.resize(lambda t: min(1.0, 0.8 + (t / max(0.01, duration*0.2)) * 0.2))
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

# --- 3. AI IMAGE GENERATION (POLLINATIONS + PEXELS FALLBACK) ---
def pexels_fallback(i, prompt):
    try:
        fallback_kw = " ".join(prompt.split()[:2])
        headers = {"Authorization": PEXELS_KEY}
        p_res = requests.get(f"https://api.pexels.com/v1/search?query={fallback_kw}&per_page=1&orientation=portrait", headers=headers).json()
        img_url = p_res['photos'][0]['src']['large2x'] if p_res.get('photos') else "https://images.pexels.com/photos/2098428/pexels-photo-2098428.jpeg"
        img = Image.open(BytesIO(requests.get(img_url).content)).convert("RGBA").resize((1080, 1920))
        img = ImageEnhance.Brightness(img).enhance(0.4)
        img.save(f"scene_{i}.png", "PNG")
        return (i, True, f"scene_{i}.png")
    except: return (i, False, None)

def generate_ai_image_task(i, prompt):
    img_path = f"scene_{i}.png"
    clean_prompt = re.sub(r'[^a-zA-Z0-9 ]', '', prompt)
    enhanced_prompt = f"{clean_prompt}, cinematic, 8k, highly detailed, vertical"
    safe_prompt = urllib.parse.quote(enhanced_prompt)
    
    user_agents = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"
    ]
    
    url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1080&height=1920&nologo=true&seed={random.randint(1, 99999)}"
    
    for attempt in range(5):
        try:
            print(f"🎨 Attempt {attempt+1}: Generating Image {i}...")
            headers = {"User-Agent": random.choice(user_agents), "Referer": "https://pollinations.ai/"}
            res = requests.get(url, headers=headers, timeout=60)
            
            if res.status_code == 200 and len(res.content) > 5000:
                img = Image.open(BytesIO(res.content)).convert("RGBA")
                img = ImageEnhance.Brightness(img).enhance(0.4)
                img.save(img_path, "PNG")
                print(f"✅ Success: Image {i} generated.")
                return (i, True, img_path)
        except Exception as e:
            print(f"⚠️ Attempt {attempt+1} failed: {e}")
        time.sleep(10)

    print(f"⚠️ Pollinations failed. Using Pexels Fallback...")
    return pexels_fallback(i, prompt)

# --- 4. THE AI ANALYST & JOB ---
def get_ai_optimization_rule():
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

        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"Analyze:\n{analysis_data}\nReturn ONE sentence: Golden Rule for hook."
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        return r['candidates'][0]['content']['parts'][0]['text'].strip()
    except: return "Use a shocking mystery hook."

def job():
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else []
    history = json.load(open("history.json", "r")) if os.path.exists("history.json") else []
    
    # SOURCING
    candidates = []
    for url in SCIENCE_FEEDS:
        try:
            for e in feedparser.parse(url).entries[:4]:
                if e.link not in posted: candidates.append(e)
        except: continue
    if not candidates: return
    article = random.choice(candidates)
    golden_rule = get_ai_optimization_rule()

    # SCRIPT
    g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
    prompt = f"Article: '{article.title}'. Rule: {golden_rule}. Return JSON: {{'header': 'Title', 'scenes': [{'text': '...', 'img_prompt': '...'}], 'caption': '...', 'pinned_comment': '...'}}"
    r = requests.post(g_url, json={"contents": [{"parts":[{"text": prompt}]}], "safetySettings":[{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}]}, timeout=30).json()
    data = json.loads(r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', ''))

    # AUDIO & IMAGE
    full_speech = " ".join([clean_text(s['text']) + "." for s in data['scenes']])
    word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
    audio = AudioFileClip("voice.mp3")

    media_results = [None] * len(data['scenes'])
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        futures = {executor.submit(generate_ai_image_task, i, s['img_prompt']): i for i, s in enumerate(data['scenes'])}
        for future in concurrent.futures.as_completed(futures):
            idx, success, filename = future.result()
            if success: media_results[idx] = filename

    # ASSEMBLY
    media_clips = []
    curr_idx = 0
    words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
    for i, filename in enumerate(media_results):
        num_w = words_per_scene[i]
        start_t = word_timestamps[curr_idx]['start']
        dur = audio.duration - start_t if i == len(data['scenes']) - 1 else word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start'] - start_t
        curr_idx += num_w
        
        if filename and os.path.exists(filename):
            img_clip = ImageClip(filename).set_duration(dur).resize(height=1920).crop(x_center=540, width=1080).fx(vfx.colorx, 0.6)
            img_clip = img_clip.resize(lambda t: 1 + 0.02*t)
            media_clips.append(img_clip.crossfadein(0.3))
        else: media_clips.append(ColorClip(size=(1080, 1920), color=(15, 15, 20)).set_duration(dur))

    bg_video = concatenate_videoclips(media_clips, method="compose")
    
    # TEXT & RENDER
    subs = [TextClip(str(data['header']).upper(), fontsize=150, color='#FFD700', font=FONT_FILE, method='caption', size=(950, None)).set_duration(2.5).set_position(('center', 350))]
    for idx, w_info in enumerate(word_timestamps):
        start_t = w_info['start']
        dur = (word_timestamps[idx+1]['start'] - start_t) if idx + 1 < len(word_timestamps) else (audio.duration - start_t)
        subs.append(pop_text_clip(w_info['word'], 145, 'white', dur, 'center').set_start(start_t))

    final_video = CompositeVideoClip([bg_video] + subs).set_audio(audio)
    final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="10000k", threads=4, preset="ultrafast")

    # UPLOAD & CLEANUP
    # (Insert your YouTube/Insta logic here from previous script)
    with open("posted.txt", "a") as f: f.write(article.link + "\n")

if __name__ == "__main__":
    job()
