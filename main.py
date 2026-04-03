import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, base64, time
import urllib.parse
import concurrent.futures
from io import BytesIO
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

# --- CONFIG ---
GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "Montserrat-Bold.ttf" 

# --- IMAGE & AUDIO UTILS ---
def generate_ai_image_task(i, prompt):
    img_path = f"scene_{i}.png"
    safe_prompt = urllib.parse.quote(f"{prompt}, cinematic, 8k, highly detailed, vertical")
    url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1080&height=1920&nologo=true&seed={random.randint(1, 99999)}"
    
    for attempt in range(3):
        try:
            res = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=45)
            if res.status_code == 200 and len(res.content) > 5000:
                img = Image.open(BytesIO(res.content)).convert("RGBA")
                ImageEnhance.Brightness(img).enhance(0.4).save(img_path, "PNG")
                return (i, True, img_path)
        except: time.sleep(5)
    return (i, False, None)

async def generate_perfect_sync_audio(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+25%", pitch="-1Hz")
    word_timestamps = []
    with open("voice.mp3", "wb") as file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio": file.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                word_timestamps.append({"word": chunk["text"], "start": chunk["offset"]/10000000.0})
    return word_timestamps

# --- MAIN JOB ---
def job():
    # 1. Fetch
    article = random.choice([e for url in ["https://phys.org/rss-feed/"] for e in feedparser.parse(url).entries[:3]])
    
    # 2. Scripting (WITH DOUBLE BRACES)
    g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
    prompt = f"""
    Article: '{article.title}'. 
    Return ONLY JSON in this exact structure:
    {{
      "header": "Title",
      "scenes": [ {{"text": "Sentence", "img_prompt": "Visuals"}} ],
      "caption": "Viral caption",
      "pinned_comment": "Question"
    }}
    """
    r = requests.post(g_url, json={"contents": [{"parts":[{"text": prompt}]}]}).json()
    data = json.loads(r['candidates'][0]['content']['parts'][0]['text'].replace('```json', '').replace('```', ''))

    # 3. Audio & Images
    full_speech = " ".join([re.sub(r'[^a-zA-Z0-9 ]', '', s['text']) for s in data['scenes']])
    word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
    audio = AudioFileClip("voice.mp3")

    media_results = [None] * len(data['scenes'])
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        futures = {executor.submit(generate_ai_image_task, i, s['img_prompt']): i for i, s in enumerate(data['scenes'])}
        for future in concurrent.futures.as_completed(futures):
            idx, success, filename = future.result()
            if success: media_results[idx] = filename

    # 4. Assemble
    clips = []
    for i, filename in enumerate(media_results):
        dur = 5 # Simplified duration logic for stability
        if filename and os.path.exists(filename):
            clips.append(ImageClip(filename).set_duration(dur).resize(height=1920).crop(x_center=540, width=1080))
        else:
            clips.append(ColorClip(size=(1080, 1920), color=(20,20,20)).set_duration(dur))
            
    final_video = concatenate_videoclips(clips, method="compose").set_audio(audio)
    final_video.write_videofile("final.mp4", fps=24, codec="libx264", preset="ultrafast")
    print("✅ Build Finished.")

if __name__ == "__main__":
    job()
