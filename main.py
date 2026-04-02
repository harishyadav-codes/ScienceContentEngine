import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, urllib.parse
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
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials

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

# --- 2. LINGUISTIC & ASYNC AUDIO UTILS ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_sentence_audio(text, idx):
    """Generates audio per sentence to allow precise 0.2s breathing gaps between them."""
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+15%", pitch="-1Hz")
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
    """Processes all sentences asynchronously to build perfectly paced audio tracks."""
    results = []
    for i, s in enumerate(sentences):
        audio_f, w_times = await generate_sentence_audio(s['text'], i)
        results.append((audio_f, w_times))
    return results

# --- 3. HIGH-END VISUAL & TEXT PIPELINE ---
def safe_text_clip(txt, fsize, clr, duration, pos, width=950):
    clean_txt = clean_text(txt)
    if not clean_txt: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))
    try:
        return TextClip(clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE, stroke_color='black', 
                        stroke_width=9, method='caption', size=(width, None)).set_duration(duration).set_position(pos)
    except: 
        return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

def create_hook_thumbnail(headline, duration=2.5):
    """Creates the 2.5s Static Bold Headline acting as the Reel thumbnail/hook."""
    try:
        clip = TextClip(headline.upper(), fontsize=115, color='#FFD700', font=FONT_FILE, 
                        stroke_color='black', stroke_width=12, method='caption', size=(900, None))
        return clip.set_position(('center', 400)).set_duration(duration)
    except:
        return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(duration)

def generate_ai_image(prompt, filename):
    print(f"🎨 Synthesizing AI Visual: {prompt[:45]}...")
    style = "Cinematic IMAX documentary shot, hyper-realistic, 8k, scientific phenomenon, dark moody volumetric lighting, "
    safe_prompt = urllib.parse.quote(style + prompt)
    url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1080&height=1920&nologo=true"
    try:
        res = requests.get(url, timeout=25)
        if res.status_code == 200:
            with open(filename, 'wb') as f: f.write(res.content)
            return True
    except: pass
    return False

def download_image_task(i, scene):
    """Thread Worker to download AI images in parallel"""
    filename = f"scene_{i}.jpg"
    generate_ai_image(scene['prompt'], filename)
    return (i, filename)

def get_ken_burns_clip(image_path, target_duration, index):
    """Applies Advanced Cinematic Ken Burns (Motion) to Static AI Images."""
    clip = ImageClip(image_path).set_duration(target_duration)
    # Ensure baseline size is slightly larger to avoid black borders during pan/zoom
    clip = clip.resize(height=2100) 
    
    # Alternate motion effects sequentially
    if index % 4 == 0:     # Subtle Zoom In
        return clip.resize(lambda t: 1 + 0.05 * (t / target_duration)).set_position(('center', 'center'))
    elif index % 4 == 1:   # Pan Left to Right
        return clip.set_position(lambda t: (-75 + int(150 * (t / target_duration)), 'center'))
    elif index % 4 == 2:   # Subtle Zoom Out
        return clip.resize(lambda t: 1.10 - 0.05 * (t / target_duration)).set_position(('center', 'center'))
    else:                  # Pan Right to Left
        return clip.set_position(lambda t: (75 - int(150 * (t / target_duration)), 'center'))

# --- 4. THE VIRAL CURATOR ---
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

# --- 5. THE MAIN ENGINE JOB ---
def job():
    print(f"🚀 V48.0 DYNAMIC-CINEMATIC ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else []

    try:
        # A. AGGREGATE TOPIC
        article = select_viral_topic(posted)
        if not article: 
            print("⏭️ No fresh topics. Idling."); return
        print(f"🌟 TOPIC AQUIRED: {article['title']}")

        # B. DYNAMIC SCRIPTING (AI BRAIN)
        prompt = f"""
        Article: '{article['title']}' | Info: '{article['summary']}'
        Task: Create a highly engaging 60s viral documentary script.
        Rules:
        1. Tone must be 'Social Media Optimized'—informative but simple enough for a 5th grader.
        2. Generate exactly 8 to 12 clear, impactful short sentences.
        3. Narrative Arc Must Follow: Hook -> Problem -> Educational Insight -> Transformation -> Call to Action (CTA).
        4. Provide an AI image prompt for EVERY sentence (Cinematic IMAX 16:9 descriptor).

        Return ONLY strict JSON:
        {{
          "headline": "3 TO 5 WORD BOLD HOOK",
          "sentences": [
            {{"text": "Sentence 1...", "prompt": "Hyper-realistic rendering of..."}},
            {{"text": "Sentence 2...", "prompt": "..."}}
          ],
          "caption": "Viral caption with hashtags"
        }}
        """
        
        data = None
        m_name = "gemini-2.5-flash"
        print("🧠 Injecting prompt into Gemini LLM...")
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_name}:generateContent?key={GEMINI_KEY}"
        
        try:
            r = requests.post(g_url, json={"contents":[{"parts":[{"text": prompt}]}]}, timeout=20).json()
            raw_text = r['candidates'][0]['content']['parts'][0]['text']
            data = json.loads(raw_text.strip().replace('```json', '').replace('```', ''))
        except Exception as e:
            print(f"⚠️ AI Failure: {e}")
            sys.exit(1)

        # C. TIMESTAMPS & 0.2s BREATHING GAPS
        print("🎙️ Generating Paced Voice & Extracting Timestamps...")
        audio_results = asyncio.run(process_all_audio(data['sentences']))
        
        global_word_timestamps = []
        audio_clips = []
        scene_durations = []
        current_time = 0.0
        gap_duration = 0.2 # Essential breathing gap for rhythmic flow

        for i, (audio_file, w_times) in enumerate(audio_results):
            a_clip = AudioFileClip(audio_file)
            
            # Map word timestamps relative to the global timeline
            for w in w_times:
                global_word_timestamps.append({
                    "word": w["word"],
                    "start": w["start"] + current_time,
                    "end": w["end"] + current_time
                })
            
            # Record total duration for this visual scene (audio + the gap)
            scene_duration = a_clip.duration + gap_duration
            scene_durations.append(scene_duration)
            
            # Append audio and silence gap
            audio_clips.append(a_clip)
            silence = AudioClip(lambda t: [0, 0], duration=gap_duration)
            audio_clips.append(silence)
            
            current_time += scene_duration

        final_voice_track = concatenate_audioclips(audio_clips)

        # D. PARALLEL AI VISUAL SYNTHESIS
        print("⚡ Threading: Synthesizing AI Visuals in Parallel...")
        media_results = [None] * len(data['sentences'])
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            futures = {executor.submit(download_image_task, i, scene): i for i, scene in enumerate(data['sentences'])}
            for future in concurrent.futures.as_completed(futures):
                idx, filename = future.result()
                media_results[idx] = filename

        # E. MOTION ASSEMBLY (KEN BURNS)
        print("🎥 Applying Advanced Cinematic Ken Burns Motion...")
        media_clips = []
        for i, filename in enumerate(media_results):
            dur = scene_durations[i]
            clip = get_ken_burns_clip(filename, dur, i)
            # Add subtle fade in between generated clips for smoothness
            clip = clip.crossfadein(0.3).fx(vfx.colorx, 0.85) # Colorx slightly darkens for text pop
            media_clips.append(clip)

        bg_video = concatenate_videoclips(media_clips, method="compose")

        # F. DYNAMIC SUBTITLES (POP-IN STYLE)
        print("🔠 Generating 'Pop-In' Dynamic Typography...")
        subs = []
        
        # Group words into 1-to-2 word dynamic chunks
        chunks = []
        w_idx = 0
        while w_idx < len(global_word_timestamps):
            chunk = [global_word_timestamps[w_idx]]
            # If next word comes quickly, group them for better reading flow
            if w_idx + 1 < len(global_word_timestamps):
                gap = global_word_timestamps[w_idx+1]['start'] - global_word_timestamps[w_idx]['end']
                if gap < 0.15 and random.random() > 0.4:
                    chunk.append(global_word_timestamps[w_idx+1])
                    w_idx += 1
            chunks.append(chunk)
            w_idx += 1

        colors = ['white', '#FFD700', '#00FFFF', 'white', 'white']
        for i, chunk in enumerate(chunks):
            text = " ".join([w['word'] for w in chunk])
            start_t = chunk[0]['start']
            end_t = chunk[-1]['end']
            duration = max(0.15, end_t - start_t + 0.1) # Pad end slightly so text doesn't flicker
            
            col = random.choice(colors) if i % 3 == 0 else 'white' # Highlight important cadence words
            txt_clip = safe_text_clip(text, 120, col, duration, ('center', 1100)) # Center-bottom placement
            subs.append(txt_clip.set_start(start_t))

        # G. INSTAGRAM HOOK & MUSIC MIXDOWN
        hook_clip = create_hook_thumbnail(data['headline'])
        
        # Backing Track
        try:
            m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
            bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=final_voice_track.duration).volumex(0.08)
            final_audio = CompositeAudioClip([final_voice_track, bg_m])
        except:
            final_audio = final_voice_track

        # H. FINAL RENDERING
        final_video = CompositeVideoClip([bg_video, hook_clip] + subs).set_audio(final_audio)
        print(f"🎬 Multi-Core Rendering final.mp4...")
        threads_count = os.cpu_count() or 4
        
        # Render using ultrafast for MoviePy lambda efficiency
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="10000k", threads=threads_count, preset="ultrafast")

        # I. UPLOAD PIPELINE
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
        print("✅ SUCCESS: Advanced Dynamic Post is Live!")

    except Exception as e:
        print(f"❌ Critical Pipeline Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
