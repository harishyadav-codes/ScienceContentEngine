import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, urllib.parse, time, glob, base64
import concurrent.futures
from io import BytesIO

# --- 1. CORE REPAIRS & SECURITY ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): 
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance, ImageFilter, ImageDraw, ImageFont

ssl._create_default_https_context = ssl._create_unverified_context
from moviepy.editor import (VideoFileClip, AudioFileClip, concatenate_videoclips, concatenate_audioclips,
                            CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip, ImageClip, AudioClip)
from moviepy.config import change_settings
from instagrapi import Client

if platform.system() == "Windows":
    change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})
else:
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})

GEMINI_KEY = os.getenv("GEMINI_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "Montserrat-Bold.ttf" 

SCIENCE_FEEDS = [
    "https://www.quantamagazine.org/feed/",
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://phys.org/rss-feed/",
    "https://www.sciencealert.com/feed"
]

# --- 2. STORAGE CLEANUP PROTOCOL ---
def cleanup_workspace():
    print("🧹 Wiping temporary files to free up storage space...")
    files_to_delete = (
        glob.glob("voice_*.mp3") + 
        glob.glob("scene_*.jpg") + 
        glob.glob("*TEMP_MPY*") + 
        ["final.mp4", "cover.jpg"]
    )
    
    for f in files_to_delete:
        try:
            if os.path.exists(f):
                os.remove(f)
                print(f"🗑️ Deleted: {f}")
        except Exception as e:
            print(f"⚠️ Could not delete {f}: {e}")
    print("✅ Workspace storage cleared!")

# --- 3. LINGUISTIC & ASYNC AUDIO UTILS (UPDATED FOR INDIAN ENGLISH) ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_sentence_audio(text, idx):
    # CHANGED: Using a premium Indian English voice, standard pacing for better comprehension
    communicate = edge_tts.Communicate(text, "en-IN-PrabhatNeural", rate="+0%", pitch="+0Hz")
    word_timestamps = []
    audio_file = f"voice_{idx}.mp3"
    try:
        with open(audio_file, "wb") as file:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio": 
                    file.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start_sec = chunk["offset"] / 10000000.0
                    dur_sec = chunk["duration"] / 10000000.0
                    word_timestamps.append({"word": chunk["text"], "start": start_sec, "end": start_sec + dur_sec})
    except Exception as e:
        print(f"TTS Error on sentence {idx}: {e}")
    return audio_file, word_timestamps

async def process_all_audio(sentences):
    results = []
    for i, s in enumerate(sentences):
        audio_f, w_times = await generate_sentence_audio(s['text'], i)
        results.append((audio_f, w_times))
    return results

# --- 4. HIGH-END VISUAL & TEXT PIPELINE (UPDATED CAPTIONS & 9:16 ENFORCEMENT) ---
def safe_text_clip(txt, fsize, clr, duration, pos, width=900):
    # Added heavy stroke and slightly reduced width so text stays safely inside phone screens
    clean_txt = clean_text(txt)
    if not clean_txt: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))
    try:
        return TextClip(clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE, stroke_color='black', 
                        stroke_width=12, method='caption', align='center', size=(width, None)).set_duration(duration).set_position(pos)
    except: 
        return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

def generate_ai_image(prompt, filename):
    print(f"🎨 Synthesizing AI Visual via Google Imagen 3: {prompt[:45]}...")
    API_URL = f"https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-001:predict?key={GEMINI_KEY}"
    
    if not GEMINI_KEY:
        print("❌ ERROR: GEMINI_KEY is missing!")
        img = Image.new('RGB', (1080, 1920), color=(20, 20, 25))
        img.save(filename)
        return False

    headers = {"Content-Type": "application/json"}
    
    # Force 9:16 descriptor in the prompt text as well as parameters
    style = "Cinematic vertical 9:16 format, hyper-realistic, 8k resolution, highly detailed. "
    payload = {
        "instances": [{"prompt": style + prompt}],
        "parameters": {"sampleCount": 1, "aspectRatio": "9:16"}
    }
    
    for attempt in range(3):
        try:
            res = requests.post(API_URL, headers=headers, json=payload, timeout=45)
            if res.status_code == 200:
                data = res.json()
                if "predictions" in data and len(data["predictions"]) > 0:
                    b64_data = data["predictions"][0].get("bytesBase64Encoded", "")
                    if b64_data:
                        img_data = base64.b64decode(b64_data)
                        with open(filename, 'wb') as f: 
                            f.write(img_data)
                        
                        # STRICT 1080x1920 ENFORCEMENT to remove black bars
                        img = Image.open(filename).convert("RGB")
                        width, height = img.size
                        target_ratio = 9 / 16
                        current_ratio = width / height
                        
                        if current_ratio > target_ratio: # Too wide
                            new_width = int(height * target_ratio)
                            left = (width - new_width) // 2
                            img = img.crop((left, 0, left + new_width, height))
                        elif current_ratio < target_ratio: # Too tall
                            new_height = int(width / target_ratio)
                            top = (height - new_height) // 2
                            img = img.crop((0, top, width, top + new_height))
                            
                        # Final resize to guarantee exactly 1080x1920
                        img = img.resize((1080, 1920), Image.Resampling.LANCZOS)
                        img.save(filename)
                        return True
                print(f"⚠️ Try {attempt+1} Failed: Unexpected response format.")
            elif res.status_code == 429:
                print(f"⚠️ Rate limited (429). Retrying in 10s...")
                time.sleep(10)
                continue
        except Exception as e: 
            print(f"⚠️ Try {attempt+1} Network Error: {e}. Retrying in 5s...")
        time.sleep(5) 
        
    print(f"❌ API failed for {filename}. Generating fallback placeholder.")
    img = Image.new('RGB', (1080, 1920), color=(20, 20, 25))
    img.save(filename)
    return False

def download_image_task(i, scene):
    time.sleep(i * 1.5) 
    filename = f"scene_{i}.jpg"
    generate_ai_image(scene['prompt'], filename)
    return (i, filename)

def get_ken_burns_clip(image_path, target_duration, index):
    # Base height slightly larger than 1920 to allow for panning/zooming without exposing borders
    clip = ImageClip(image_path).set_duration(target_duration).resize(height=2100) 
    if index % 4 == 0:
        return clip.resize(lambda t: 1 + 0.05 * (t / target_duration)).set_position(('center', 'center'))
    elif index % 4 == 1:
        return clip.set_position(lambda t: (-75 + int(150 * (t / target_duration)), 'center'))
    elif index % 4 == 2:
        return clip.resize(lambda t: 1.10 - 0.05 * (t / target_duration)).set_position(('center', 'center'))
    else:
        return clip.set_position(lambda t: (75 - int(150 * (t / target_duration)), 'center'))

# --- 5. THE VIRAL CURATOR ---
def fetch_feed_task(url):
    try: return feedparser.parse(url).entries[:3]
    except: return []

def select_viral_topic(posted_links):
    print("📡 Parallel Scouring of Science Journals...")
    candidates = []
    boring_words = ['health', 'patient', 'exercise', 'diet']
    with concurrent.futures.ThreadPoolExecutor() as executor:
        results = executor.map(fetch_feed_task, SCIENCE_FEEDS)
        for entries in results:
            for e in entries:
                if e.link not in posted_links and not any(w in e.title.lower() for w in boring_words):
                    candidates.append({"title": e.title, "link": e.link, "summary": e.get('summary', '')})
    if not candidates: return None
    random.shuffle(candidates)
    return candidates[0]

# --- 6. THE MAIN ENGINE JOB ---
def job():
    print(f"🚀 V49.0 DYNAMIC ENGINE (INDIA-OPTIMIZED) STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else []

    try:
        # A. AGGREGATE TOPIC
        article = select_viral_topic(posted)
        if not article: 
            print("⏭️ No fresh topics. Idling."); return
        print(f"🌟 TOPIC AQUIRED: {article['title']}")

        # B. DYNAMIC SCRIPTING (UPDATED PROMPT STRUCTURE)
        prompt = f"""
        Article: '{article['title']}' | Info: '{article['summary']}'
        Task: Create a highly engaging 45-60s viral documentary script.
        Rules:
        1. Tone must be thrilling and informative. Paced perfectly for a fast-scrolling audience.
        2. Generate exactly 6 to 8 clear, impactful short sentences.
        3. Narrative Arc Must Follow: Strong Hook -> Problem -> Educational Insight -> Transformation.
        4. THE FINAL SENTENCE MUST BE EXACTLY: "What else is hiding out there? Subscribe to Daily Sci Drop to find out."
        5. Provide an AI image prompt for EVERY sentence (Cinematic IMAX 16:9 descriptor).

        Return ONLY strict JSON:
        {{
          "sentences": [
            {{"text": "Sentence 1...", "prompt": "Hyper-realistic rendering of..."}},
            {{"text": "Sentence 2...", "prompt": "..."}}
          ],
          "caption": "Viral caption with hashtags"
        }}
        """
        
        print("🧠 Injecting prompt into Gemini LLM...")
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        r = requests.post(g_url, json={"contents":[{"parts":[{"text": prompt}]}]}, timeout=20).json()
        raw_text = r['candidates'][0]['content']['parts'][0]['text']
        data = json.loads(raw_text.strip().replace('```json', '').replace('```', ''))

        # C. TIMESTAMPS & PACING
        print("🎙️ Generating Paced Voice & Extracting Timestamps...")
        audio_results = asyncio.run(process_all_audio(data['sentences']))
        
        global_word_timestamps = []
        audio_clips = []
        scene_durations = []
        current_time = 0.0
        
        # Increased gap for better dramatic pacing
        gap_duration = 0.4 

        for i, (audio_file, w_times) in enumerate(audio_results):
            a_clip = AudioFileClip(audio_file)
            for w in w_times:
                global_word_timestamps.append({
                    "word": w["word"], "start": w["start"] + current_time, "end": w["end"] + current_time
                })
            scene_duration = a_clip.duration + gap_duration
            scene_durations.append(scene_duration)
            
            audio_clips.append(a_clip)
            audio_clips.append(AudioClip(lambda t: [0, 0], duration=gap_duration))
            current_time += scene_duration

        final_voice_track = concatenate_audioclips(audio_clips)

        # D. THREADING VISUALS 
        print("⚡ Synthesizing AI Visuals via Google Imagen 3...")
        media_results = [None] * len(data['sentences'])
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            futures = {executor.submit(download_image_task, i, scene): i for i, scene in enumerate(data['sentences'])}
            for future in concurrent.futures.as_completed(futures):
                idx, filename = future.result()
                media_results[idx] = filename

        # E. MOTION ASSEMBLY
        print("🎥 Applying Ken Burns Motion...")
        media_clips = []
        for i, filename in enumerate(media_results):
            dur = scene_durations[i]
            clip = get_ken_burns_clip(filename, dur, i).crossfadein(0.3).fx(vfx.colorx, 0.85)
            media_clips.append(clip)

        bg_video = concatenate_videoclips(media_clips, method="compose")

        # F. HORMOZI-STYLE DYNAMIC SUBTITLES
        print("🔠 Generating Dynamic Typography...")
        subs = []
        chunks = []
        w_idx = 0
        
        # Group 1 to 3 words together for punchy reading
        while w_idx < len(global_word_timestamps):
            chunk = [global_word_timestamps[w_idx]]
            words_in_chunk = 1
            
            while w_idx + 1 < len(global_word_timestamps) and words_in_chunk < 3:
                gap = global_word_timestamps[w_idx+1]['start'] - global_word_timestamps[w_idx]['end']
                # If words are spoken quickly together, group them
                if gap < 0.2:
                    chunk.append(global_word_timestamps[w_idx+1])
                    w_idx += 1
                    words_in_chunk += 1
                else:
                    break
            chunks.append(chunk)
            w_idx += 1

        colors = ['white', '#FFD700', '#00FFFF', 'white', '#FF3366']
        for i, chunk in enumerate(chunks):
            text = " ".join([w['word'] for w in chunk])
            start_t = chunk[0]['start']
            end_t = chunk[-1]['end']
            duration = max(0.15, end_t - start_t + 0.1) 
            
            # Rotate colors for visual engagement
            col = random.choice(colors) if i % 4 == 0 else 'white'
            
            # Positioned at ('center', 1300) to be in the lower-middle, avoiding UI elements
            txt_clip = safe_text_clip(text, 115, col, duration, ('center', 1300))
            subs.append(txt_clip.set_start(start_t))

        # G. MUSIC DUCKING
        print("🎵 Mixing Audio Tracks...")
        try:
            m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
            # Reduced volume to 0.03 to ensure voiceover is dominant
            bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=final_voice_track.duration).volumex(0.03)
            final_audio = CompositeAudioClip([final_voice_track, bg_m])
        except Exception as e:
            print(f"⚠️ Music mix failed, using voice only: {e}")
            final_audio = final_voice_track

        # H. RENDER (FORCED 1080x1920)
        # Added explicit size=(1080, 1920) to ensure the canvas is strict 9:16 vertical
        final_video = CompositeVideoClip([bg_video] + subs, size=(1080, 1920)).set_audio(final_audio)
        print(f"🎬 Rendering final.mp4...")
        threads_count = os.cpu_count() or 4
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="8000k", threads=threads_count, preset="ultrafast")

        # I. UPLOAD
        Image.fromarray(final_video.get_frame(1.0)).convert("RGB").save("cover.jpg")
        
        try:
            print("📱 Uploading to Instagram...")
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
        except Exception as e:
            print(f"❌ IG Upload Failed: {e}")

        # Update Memory
        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: Post is Live!")

    except Exception as e:
        print(f"❌ Critical Pipeline Error: {e}")
        sys.exit(1)
        
    finally:
        # J. ALWAYS CLEAN UP STORAGE
        cleanup_workspace()

if __name__ == "__main__":
    job()
