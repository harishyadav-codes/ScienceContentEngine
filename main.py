import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, urllib.parse, time, glob
from io import BytesIO

# --- 1. CORE REPAIRS & SECURITY ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance, ImageFilter

ssl._create_default_https_context = ssl._create_unverified_context
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, concatenate_audioclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip, ImageClip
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

# FONT FALLBACK FIX: Prevents subtitles from disappearing if font is missing
FONT_FILE = "Montserrat-Bold.ttf" 
FONT_TO_USE = FONT_FILE if os.path.exists(FONT_FILE) else 'Arial'

SCIENCE_FEEDS =[
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://www.quantamagazine.org/feed/",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/"
]

# --- 2. LINGUISTIC & SYNC UTILS ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = text.replace("Universes", "Universe's").replace("universes", "universe's")
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_scene_audio(text, idx):
    communicate = edge_tts.Communicate(text, "en-US-ChristopherNeural", rate="+0%")
    word_timestamps = []
    audio_filename = f"voice_scene_{idx}.mp3"
    try:
        with open(audio_filename, "wb") as file:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio": file.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start_sec = chunk["offset"] / 10000000.0
                    dur_sec = chunk["duration"] / 10000000.0
                    word_timestamps.append({"word": chunk["text"], "start": start_sec, "end": start_sec + dur_sec})
    except Exception as e: 
        print(f"TTS Error: {e}")
    return audio_filename, word_timestamps

def pop_text_clip(txt, fsize, clr, duration, y_pos):
    clean_txt = clean_text(txt).replace("'", "")
    if not clean_txt or duration <= 0: return []
    
    try:
        try:
            # FIX: Removed `method='caption'` and `size` for single words to prevent invisible/stretched rendering
            main_txt = TextClip(clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_TO_USE)
            shadow_txt = TextClip(clean_txt.upper(), fontsize=fsize, color='black', font=FONT_TO_USE)
        except:
            # FAILSAFE: If FONT_TO_USE fails on your OS, drop the font arg to allow ImageMagick's system default
            main_txt = TextClip(clean_txt.upper(), fontsize=fsize, color=clr)
            shadow_txt = TextClip(clean_txt.upper(), fontsize=fsize, color='black')
        
        pop_speed = 0.08
        start_scale = 0.8
        def pop_anim(t):
            return start_scale + ((1.0 - start_scale) * (t / max(0.01, pop_speed))) if t < pop_speed else 1.0
        
        main_txt = main_txt.resize(lambda t: pop_anim(t)).set_position(('center', y_pos)).set_duration(duration)
        shadow_txt = shadow_txt.resize(lambda t: pop_anim(t)).set_position(('center', y_pos + 6)).set_opacity(0.85).set_duration(duration)
        
        return [shadow_txt, main_txt]
    except Exception as e:
        print(f"Subtitle Render Error on word '{clean_txt}': {e}")
        return []

# --- 3. TRUE 4K AI IMAGE GENERATOR ---
def fetch_stealth_ai_image(i, ai_prompt, fallback_keyword):
    print(f"🎨[Scene {i+1}] Fetching 4K Flux AI Art (60s Tolerance)...")
    filename = f"scene_{i}.png"
    
    user_agents =[
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15"
    ]
    headers = {"User-Agent": random.choice(user_agents)}
    
    enhanced_prompt = f"{ai_prompt}, highly detailed, cinematic lighting, 8k resolution, photorealistic masterpiece"
    encoded_prompt = urllib.parse.quote(enhanced_prompt)
    
    url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?width=2160&height=3840&nologo=true&seed={random.randint(1,99999)}&model=flux"
    
    for attempt in range(3):
        try:
            print(f"   ↳ ⏳ Attempt {attempt + 1}...")
            res = requests.get(url, headers=headers, timeout=80) 
            if res.status_code == 200 and 'image' in res.headers.get('content-type', '').lower():
                img = Image.open(BytesIO(res.content)).convert("RGBA")
                img = ImageEnhance.Brightness(img).enhance(0.85) 
                img.save(filename, "PNG")
                print(f"   ↳ ✅ Success: 4K Flux AI Image Downloaded!")
                return filename
            else:
                print(f"   ↳ ⚠️ Server busy. Retrying in 15 seconds...")
                time.sleep(15)
        except Exception as e: 
            print(f"   ↳ ⚠️ Timeout ({e}). Retrying in 15 seconds...")
            time.sleep(15)
            
    print(f"   ↳ ❌ AI Blocked. Switching to Pexels HD Photo Fallback...")
    try:
        p_headers = {"Authorization": PEXELS_KEY}
        p_url = f"https://api.pexels.com/v1/search?query={fallback_keyword}&per_page=1&orientation=portrait"
        p_res = requests.get(p_url, headers=p_headers, timeout=20).json()
        if p_res.get('photos'):
            img_url = p_res['photos'][0]['src']['large2x']
            img = Image.open(BytesIO(requests.get(img_url).content)).convert("RGBA").resize((2160, 3840))
            img = ImageEnhance.Brightness(img).enhance(0.85)
            img.save(filename, "PNG")
            print("   ↳ ✅ Success: Pexels Photo acquired.")
            return filename
    except: pass

    print("   ↳ ⚠️ Using Dark Background Failsafe.")
    img = Image.new('RGB', (2160, 3840), (15, 15, 20))
    img.save(filename, "PNG")
    return filename

def upload_to_youtube(video_path, title, description):
    if not os.path.exists("youtube_token.json"): return
    try:
        print("📺 Uploading to YouTube Shorts...")
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        youtube = build('youtube', 'v3', credentials=creds)
        youtube.videos().insert(part='snippet,status', body={
            'snippet': {'title': title[:100].upper(), 'description': description + "\n#shorts #science", 'categoryId': '28'},
            'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}
        }, media_body=MediaFileUpload(video_path, chunksize=-1, resumable=True)).execute()
        print("✅ YouTube Success!")
    except Exception as e: print(f"❌ YouTube Error: {e}")

# --- 4. THE VIRAL CURATOR ---
def select_viral_topic(posted_links):
    print("📡 Scouring global journals...")
    candidates = []
    boring_words =['knee', 'pain', 'diet', 'health', 'cancer', 'syndrome', 'patient']
    for url in SCIENCE_FEEDS:
        try:
            for e in feedparser.parse(url).entries[:4]:
                if e.link not in posted_links and not any(w in e.title.lower() for w in boring_words):
                    candidates.append({"title": e.title, "link": e.link, "summary": e.get('summary', '')})
        except: continue
    if not candidates: return None
    random.shuffle(candidates)
    
    titles = "\n".join([f"{i}: {clean_text(c['title'])}" for i, c in enumerate(candidates[:15])])
    prompt = f"Pick the ONE most shocking, mind-blowing headline for a TikTok. Return ONLY the number:\n\n{titles}"
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}", json={"contents": [{"parts":[{"text": prompt}]}]}, timeout=60).json()
        idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
        return candidates[idx] if 0 <= idx < len(candidates) else candidates[0]
    except: return candidates[0]

# --- 5. THE MAIN ENGINE ---
def job():
    print(f"🚀 V126.0 REFERENCE-MATCH ENGINE (WITH HOOK) STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else []

    try:
        article = select_viral_topic(posted)
        if not article: return
        print(f"🌟 WINNING TOPIC: {article['title']}")

        # A. DYNAMIC NARRATIVE ARCHITECT
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Article: '{article['title']}'. Info: '{article['summary']}'
        Task: Create a highly-dense script for a 60s viral video.
        Rules: 
        1. DYNAMIC LENGTH: Exactly 6 to 9 sentences.
        2. PACING: 5th-grade reading level. High-energy. Max 15 words per sentence.
        3. ENDING CTA: The very last sentence MUST be exactly: "Follow Daily Sci Drop for more!".
        4. VISUAL PROMPTS: Write a short, physical, highly descriptive prompt for AI Image Generation.
        
        Return ONLY valid JSON format exactly like this:
        {{
          "header": "3-word shocking title",
          "scenes":[
            {{"text": "Sentence 1 hook.", "ai_prompt": "descriptive visual prompt here", "fallback_kw": "noun"}}
          ],
          "caption": "Viral caption #shorts #science",
          "pinned_comment": "Thought-provoking question"
        }}
        """
        payload = {"contents": [{"parts":[{"text": prompt}]}], "safetySettings":[{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}]}
        
        r = requests.post(g_url, json=payload, timeout=60).json()
        raw_text = r['candidates'][0]['content']['parts'][0]['text']
        
        json_match = re.search(r'\{.*\}', raw_text.strip(), re.DOTALL)
        data = json.loads(json_match.group(0))

        # B. PRECISE SYNC (SCENE-BY-SCENE AUDIO MAPPING)
        print("🎙️ Generating Neural Voice & Scene Timestamps...")
        audio_clips = []
        global_word_timestamps = []
        current_time_offset = 0.0
        
        for i, scene in enumerate(data['scenes']):
            audio_file, w_times = asyncio.run(generate_scene_audio(scene['text'] + ".", i))
            clip = AudioFileClip(audio_file)
            audio_clips.append(clip)
            scene['duration'] = clip.duration
            
            for w in w_times:
                w['start'] += current_time_offset
                w['end'] += current_time_offset
                global_word_timestamps.append(w)
            
            current_time_offset += clip.duration

        final_voice = concatenate_audioclips(audio_clips)

        # C. SEQUENTIAL IMAGE FETCHING
        print(f"⚡ SEQUENTIAL MODE: Safely Fetching {len(data['scenes'])} 4K AI Artworks...")
        media_results = []
        for i, scene in enumerate(data['scenes']):
            img_file = fetch_stealth_ai_image(i, scene['ai_prompt'], scene['fallback_kw'])
            media_results.append(img_file)
            
            if i < len(data['scenes']) - 1:
                print("   ↳ ⏸️ Pausing 15 seconds to prevent rate-limit bans...")
                time.sleep(15) 

        # D. ADVANCED KEN BURNS SCENE ASSEMBLY
        media_clips = []
        for i, filename in enumerate(media_results):
            dur = data['scenes'][i]['duration']
            if filename and os.path.exists(filename):
                img_clip = ImageClip(filename).set_duration(dur).resize(height=1920).crop(x_center=540, width=1080)
                zoom_dir = 1 if i % 2 == 0 else -1
                if zoom_dir == 1: img_clip = img_clip.resize(lambda t: 1 + 0.03*t)
                else: img_clip = img_clip.resize(lambda t: 1.15 - 0.03*t)
                media_clips.append(img_clip.crossfadein(0.4))
            else:
                media_clips.append(ColorClip(size=(1080, 1920), color=(15, 15, 20)).set_duration(dur))

        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        # E. THE 2.5s THUMBNAIL HOOK MODULE (RESTORED)
        hook_text = " ".join(data['header']) if isinstance(data['header'], list) else str(data['header'])
        try:
            try:
                h_main = TextClip(hook_text.upper(), fontsize=90, color='#FFD700', font=FONT_TO_USE, method='caption', size=(900, None), align='center')
                h_shadow = TextClip(hook_text.upper(), fontsize=90, color='black', font=FONT_TO_USE, method='caption', size=(900, None), align='center')
            except:
                # Failsafe if system misses the exact FONT_TO_USE
                h_main = TextClip(hook_text.upper(), fontsize=90, color='#FFD700', method='caption', size=(900, None), align='center')
                h_shadow = TextClip(hook_text.upper(), fontsize=90, color='black', method='caption', size=(900, None), align='center')
            
            h_main = h_main.set_position(('center', 450)).set_duration(2.5).crossfadeout(0.3)
            h_shadow = h_shadow.set_position(('center', 456)).set_opacity(0.85).set_duration(2.5).crossfadeout(0.3)
            header_clips = [h_shadow, h_main]
        except Exception as e: 
            print(f"Hook Render Error: {e}")
            header_clips = []

        # F. KINETIC TEXT (REFERENCE MATCH)
        subs = header_clips.copy() 
        
        FILLER_WORDS = ['THE', 'IS', 'AT', 'WHICH', 'ON', 'IN', 'A', 'AN', 'OF', 'TO', 'AND', 'BUT', 'FOR', 'WITH', 'ARE', 'IT', 'THIS', 'THAT', 'AS', 'BY', 'BE', 'WAS', 'OR', 'IF', 'HAVE', 'HAS']
        
        for idx, w_info in enumerate(global_word_timestamps):
            word = w_info['word'].upper()
            start_t = w_info['start']
            dur = (global_word_timestamps[idx+1]['start'] - start_t) if idx + 1 < len(global_word_timestamps) else (final_voice.duration - start_t)

            clr = 'white' if word in FILLER_WORDS else '#FFD700'
            fsize = 80 if word in FILLER_WORDS else 95
            
            clips = pop_text_clip(word, fsize, clr, dur, y_pos=960)
            for c in clips:
                subs.append(c.set_start(start_t)) 

        # G. MIX & RENDER
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=final_voice.duration).volumex(0.03).audio_fadein(2.0)
        
        final_video = CompositeVideoClip([bg_video] + subs).set_audio(CompositeAudioClip([final_voice, bg_m]))
        print("🎬 Rendering Audi-Style Video with Hook...")
        
        # FIX: `audio_fps=44100` and `audio_codec="aac"` stops the Audio mixing sample-rate mismatch which caused "Slow Audio" 
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", audio_codec="aac", audio_fps=44100, bitrate="10000k", threads=os.cpu_count() or 4, preset="ultrafast")

        # H. UPLOAD PIPELINE
        Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        
        try:
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            media = cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
            
            time.sleep(5)
            cl.media_comment(media.pk, f"👇 {data.get('pinned_comment', 'What do you think?')}")
            print("✅ Instagram Success & Comment Posted!")
        except Exception as e: print(f"❌ IG Error: {e}")

        upload_to_youtube("final.mp4", hook_text, data['caption'])

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: 100% Contextual Pro Reel Live!")

    except Exception as e:
        print(f"❌ Fatal Error: {e}")
        sys.exit(1)
        
    finally:
        # CLEANUP STORAGE
        for f in glob.glob("voice_scene_*.mp3") + glob.glob("scene_*.png") + ["voice.mp3", "final.mp4", "cover.jpg"]:
            try:
                if os.path.exists(f): os.remove(f)
            except: pass

if __name__ == "__main__":
    job()
