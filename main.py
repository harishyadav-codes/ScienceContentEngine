import requests, json, os, random, asyncio, edge_tts, re, platform, sys, time, glob, hashlib
import concurrent.futures
from io import BytesIO

# --- CORE REPAIRS & SECURITY ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): 
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image

import ssl
from moviepy.editor import (VideoFileClip, AudioFileClip, concatenate_videoclips, concatenate_audioclips,
                            CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip, ImageClip, AudioClip)
from moviepy.config import change_settings

# Automatically detect OS for ImageMagick
if platform.system() == "Windows":
    change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})
else:
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})

GEMINI_KEY = os.getenv("GEMINI_KEY")
HF_TOKEN = os.getenv("HF_TOKEN")  
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")

# --- DSA OPTIMIZATION: HASH CACHING SYSTEM ---
# Caches generation assets to prevent redundant O(N) network calls and speed up regeneration
CACHE_DIR = "engine_cache"
os.makedirs(CACHE_DIR, exist_ok=True)
os.makedirs("music", exist_ok=True)

def get_hash(text):
    return hashlib.md5(text.encode('utf-8')).hexdigest()

def cleanup_workspace():
    print("🧹 Wiping temporary un-cached files...")
    for f in glob.glob("*TEMP_MPY*") + ["final.mp4", "cover.jpg"]:
        try:
            if os.path.exists(f): os.remove(f)
        except: pass

# --- AUDIO PIPELINE (SLOWED DOWN FOR CLARITY) ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    return " ".join(re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text).split()).strip()

async def generate_sentence_audio(text, idx):
    # RATE FIXED: -12% for better viewer comprehension and natural pacing
    communicate = edge_tts.Communicate(text, "en-IN-PrabhatNeural", rate="-12%", pitch="+0Hz")
    word_timestamps = []
    
    # Hashed Audio Cache Check
    audio_hash = get_hash(text)
    audio_file = os.path.join(CACHE_DIR, f"voice_{audio_hash}.mp3")
    
    try:
        if not os.path.exists(audio_file):
            with open(audio_file, "wb") as file:
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio": 
                        file.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        start_sec = chunk["offset"] / 10000000.0
                        dur_sec = chunk["duration"] / 10000000.0
                        word_timestamps.append({"word": chunk["text"], "start": start_sec, "end": start_sec + dur_sec})
            
            # Cache timestamps mapping
            with open(audio_file.replace('.mp3', '.json'), 'w') as f:
                json.dump(word_timestamps, f)
        else:
            with open(audio_file.replace('.mp3', '.json'), 'r') as f:
                word_timestamps = json.load(f)
                
    except Exception as e:
        print(f"⚠️ TTS Error: {e}")
        
    return audio_file, word_timestamps

# --- IMAGE PIPELINE (STRICT HUGGING FACE ROUTER) ---
def generate_ai_image(prompt, filename):
    # STRICT CONSTRAINT: Only using HF Router
    API_URL = "https://router.huggingface.co/hf-inference/models/stabilityai/stable-diffusion-xl-base-1.0"
    
    if not HF_TOKEN:
        print("❌ HF_TOKEN missing!")
        Image.new('RGB', (1080, 1920), color=(20, 20, 25)).save(filename); return False

    headers = {"Authorization": f"Bearer {HF_TOKEN}"}
    style = "Cinematic vertical documentary format, hyper-realistic, 8k resolution, highly detailed. "
    
    payload = {
        "inputs": style + prompt,
        "parameters": {"negative_prompt": "blurry, text, ugly", "width": 768, "height": 1344}
    }
    
    for attempt in range(3):
        try:
            res = requests.post(API_URL, headers=headers, json=payload, timeout=60)
            if res.status_code == 200 and 'image' in res.headers.get('content-type', ''):
                with open(filename, 'wb') as f: f.write(res.content)
                
                # Image processing to strict 1080x1920
                img = Image.open(filename).convert("RGB")
                width, height = img.size
                target_ratio = 9 / 16
                current_ratio = width / height
                
                if current_ratio > target_ratio:
                    new_width = int(height * target_ratio)
                    left = (width - new_width) // 2
                    img = img.crop((left, 0, left + new_width, height))
                elif current_ratio < target_ratio:
                    new_height = int(width / target_ratio)
                    top = (height - new_height) // 2
                    img = img.crop((0, top, width, top + new_height))
                    
                img.resize((1080, 1920), Image.Resampling.LANCZOS).save(filename)
                return True
        except Exception as e:
            pass
        time.sleep(5)
        
    Image.new('RGB', (1080, 1920), color=(20, 20, 25)).save(filename)
    return False

def get_ken_burns_clip(image_path, target_duration, index):
    clip = ImageClip(image_path).set_duration(target_duration).resize(height=2100) 
    if index % 2 == 0:
        return clip.resize(lambda t: 1 + 0.04 * (t / target_duration)).set_position(('center', 'center'))
    else:
        return clip.resize(lambda t: 1.08 - 0.04 * (t / target_duration)).set_position(('center', 'center'))

# --- DSA: PARALLEL ASSET GENERATION ---
async def generate_assets_concurrently(sentences):
    print("⚡ [Pipeline] Launching Audio & Image generation in parallel...")
    
    # Task 1: Async Audio Generation
    audio_tasks = [generate_sentence_audio(s['text'], i) for i, s in enumerate(sentences)]
    audio_results = await asyncio.gather(*audio_tasks)
    
    # Task 2: ThreadPool Image Generation (Hash Cached)
    image_results = [None] * len(sentences)
    def fetch_img(idx, prompt):
        img_hash = get_hash(prompt)
        filepath = os.path.join(CACHE_DIR, f"scene_{img_hash}.jpg")
        if not os.path.exists(filepath):
            generate_ai_image(prompt, filepath)
        return idx, filepath

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        futures = {executor.submit(fetch_img, i, s['prompt']): i for i, s in enumerate(sentences)}
        for future in concurrent.futures.as_completed(futures):
            idx, filepath = future.result()
            image_results[idx] = filepath

    return audio_results, image_results

# --- MAIN ENGINE ---
def job():
    print(f"🚀 SCIDROP VIRAL ENGINE STARTING...")

    # A. SCRIPT GENERATION (With Hook & CTA logic)
    if not GEMINI_KEY:
        raise ValueError("❌ GEMINI_KEY is missing")
    prompt = f"""
    Create a highly engaging 40s viral documentary script about a fascinating space/science fact.
    Rules:
    1. First sentence MUST be a dramatic hook.
    2. Exactly 6 short sentences.
    3. Sentence 6 MUST EXACTLY BE: "Follow Daily SciDrop to uncover more secrets of the universe."
    4. Provide an AI image prompt for EVERY sentence.
    
    Return strict JSON:
    {{
      "hook_title": "THE 3-WORD TITLE",
      "sentences": [
        {{"text": "Sentence 1...", "prompt": "Image prompt..."}}
      ]
    }}
    """
    g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
    r = requests.post(g_url, json={"contents":[{"parts":[{"text": prompt}]}]}, timeout=20).json()
    raw_text = r['candidates'][0]['content']['parts'][0]['text']
    match = re.search(r'\{.*\}', raw_text.strip(), re.DOTALL)
if not match:
    raise ValueError("Invalid JSON response from Gemini")

data = json.loads(match.group(0))

    # B. PARALLEL GENERATION
    try:
    audio_results, image_results = asyncio.run(generate_assets_concurrently(data['sentences']))
except RuntimeError:
    loop = asyncio.get_event_loop()
    audio_results, image_results = loop.run_until_complete(
        generate_assets_concurrently(data['sentences'])
    )

    # C. ASSEMBLY & TIMING
    global_words, audio_clips, scene_durs = [], [], []
    current_time, gap = 0.0, 0.2 

    for i, (audio_file, w_times) in enumerate(audio_results):
        a_clip = AudioFileClip(audio_file)
        for w in w_times:
            global_words.append({"word": w["word"], "start": w["start"] + current_time, "end": w["end"] + current_time})
        
        dur = a_clip.duration + gap
        scene_durs.append(dur)
        audio_clips.extend([a_clip, AudioClip(lambda t: [0, 0], duration=gap)])
        current_time += dur

    final_voice = concatenate_audioclips(audio_clips)

    # D. VISUALS & CROSSFADES
    media_clips = []
    for i, filename in enumerate(image_results):
        clip = get_ken_burns_clip(filename, scene_durs[i], i).crossfadein(0.3)
        media_clips.append(clip)
    bg_video = concatenate_videoclips(media_clips, method="compose")

    # E. HORMOZI SUBTITLES & HEADER HOOK
    subs = []
    
    # 1. Static Hook Header (First 3.5 seconds)
    try:
        header = TextClip(data['hook_title'].upper(), fontsize=80, color='white', font='Arial-Bold' if platform.system() == "Windows" else 'DejaVu-Sans-Bold', bg_color='red', size=(900, None), method='caption').set_position(('center', 150)).set_duration(3.5).crossfadeout(0.5)
        subs.append(header)
    except: pass

    # 2. Dynamic Center Subtitles (1-2 words per chunk)
    for w in global_words:
        dur = max(0.15, w['end'] - w['start'] + 0.1)
        # Bold Yellow Text, thick black stroke
        try:
            txt_clip = TextClip(w['word'].upper(), fontsize=110, color='yellow', font='Arial-Bold' if platform.system() == "Windows" else 'DejaVu-Sans-Bold', stroke_color='black', stroke_width=6).set_position(('center', 'center')).set_duration(dur).set_start(w['start'])
            subs.append(txt_clip)
        except: pass

    # F. AUDIO DUCKING (Strict Music Suppression)
    m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
    if m_files:
        bg_m = AudioFileClip(os.path.join("music", m_files[0])).fx(vfx.loop, duration=final_voice.duration).volumex(0.02) # MASSIVE REDUCTION
        final_audio = CompositeAudioClip([final_voice, bg_m])
    else:
        final_audio = final_voice

    # G. RENDER WITH MULTITHREADING
    final_video = CompositeVideoClip([bg_video] + subs, size=(1080, 1920)).set_audio(final_audio)
    threads_count = os.cpu_count() or 4
    final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="8000k", threads=threads_count, preset="ultrafast")
  
    # --- MISSING INSTAGRAM UPLOAD BLOCK START ---
    print("📸 Extracting thumbnail...")
    # Grabs a frame at the 1-second mark to use as the reel cover
    Image.fromarray(final_video.get_frame(1.0)).convert("RGB").save("cover.jpg")
    
    try:
        if not INSTA_USER or not INSTA_PASS:
            print("⚠️ Instagram credentials missing. Skipping upload.")
        else:
            print("📱 Uploading to Instagram Reels...")
            from instagrapi import Client
            cl = Client()
            
            # Load session to avoid repeated login blocks from Instagram
            if os.path.exists("session.json"): 
                cl.load_settings("session.json")
                
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            
            # Create an engaging caption using the generated hook title
            caption = f"{data['hook_title']} 🌌\n\nFollow @DailySciDrop for daily secrets of the universe! 🚀\n\n#science #space #astronomy #facts #documentary"
            
            cl.clip_upload(
                "final.mp4", 
                caption=caption, 
                thumbnail="cover.jpg"
            )
            print("✅ SUCCESS: Post is Live on Instagram!")
            
    except Exception as e:
        print(f"❌ IG Upload Failed: {e}")
    # --- MISSING INSTAGRAM UPLOAD BLOCK END ---

    cleanup_workspace()
    print("✅ SUCCESS: Optimized Video Rendered and Pipeline Completed!")

if __name__ == "__main__":
    job()
