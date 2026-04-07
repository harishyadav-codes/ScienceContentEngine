import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, urllib.parse, time, glob
from io import BytesIO
from moviepy.audio.AudioClip import AudioArrayClip
import numpy as np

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

# SECRETS & GLOBALS
GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")

FONT_FILE = "Montserrat-Bold.ttf" 
FONT_TO_USE = FONT_FILE if os.path.exists(FONT_FILE) else "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SCIENCE_FEEDS =[
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://www.quantamagazine.org/feed/",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/",
    "https://www.iflscience.com/rss"
]

# --- 2. LINGUISTIC & MILLISECOND SYNC ENGINE ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = text.replace("Universes", "Universe's").replace("universes", "universe's")
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_scene_audio(text, idx):
    # BrianNeural at +15% pitch +2Hz = High energy, emotional storyteller
    communicate = edge_tts.Communicate(text, "en-US-GuyNeural", rate="+8%", pitch="+0Hz")
    word_timestamps =[]
    audio_filename = f"voice_scene_{idx}.mp3"
    try:
        with open(audio_filename, "wb") as file:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio": file.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start_sec = chunk["offset"] / 10000000.0
                    dur_sec = chunk["duration"] / 10000000.0
                    word_timestamps.append({"word": chunk["text"], "start": start_sec, "end": start_sec + dur_sec})
    except Exception as e: print(f"TTS Error: {e}")
    return audio_filename, word_timestamps

def kinetic_text_clips(txt, fsize, clr, duration, y_pos=960):
    """The 3D Drop-Shadow Text Engine: Eliminates ImageMagick Artifacts"""
    clean_txt = clean_text(txt).replace("'", "")
    if not clean_txt or duration <= 0: return[]
    try:
        # method='label' is essential on Linux to prevent bounds crashing
        fg_txt = TextClip(
        clean_txt.upper(),
        fontsize=fsize,
        color=clr,
        font=FONT_TO_USE,
        method='label',
        size=(1000, 220),
        stroke_color='black',
        stroke_width=2
        )

        bg_txt = TextClip(
        clean_txt.upper(),
        fontsize=fsize,
        color='black',
        font=FONT_TO_USE,
        method='label',
        size=(1000, 220)
        )
        
        pop_speed = 0.08
        def pop_anim(t): return 0.8 + (0.2 * min(t / max(0.01, pop_speed), 1.0))
        
        fg_anim = fg_txt.set_duration(duration).set_position(('center', y_pos)).resize(pop_anim)
        # Shadow offset +6y, +3x
        bg_anim = bg_txt.set_duration(duration).set_position(('center', y_pos + 6)).resize(pop_anim)
        
        return[bg_anim, fg_anim] # Render shadow first, then color
    except Exception as e:
        print(f"Subtitle Render Error: {e}")
        return[]

# --- 3. THE STEALTH OMNI-VISUAL FETCH ENGINE (JPEG FIX) ---
def fetch_stealth_ai_image(i, ai_prompt, fallback_keyword):
    print(f"🎨[Scene {i+1}] Fetching Free AI Art...")
    filename = f"scene_{i}.jpg" # STRICTLY JPG
    
    user_agents =[
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.4 Safari/605.1.15"
    ]
    headers = {"User-Agent": random.choice(user_agents)}
    enhanced_prompt = f"{ai_prompt}, highly detailed, 8k resolution, cinematic lighting, hyper-realistic vertical documentary photography"
    encoded_prompt = urllib.parse.quote(enhanced_prompt)
    
    # THE FIX: The loop is now on the OUTSIDE
    for attempt in range(3):
        print(f"   ↳ ⏳ Attempt {attempt + 1} of 3...")
        
        # Move URL generation inside so it gets a new random seed every single attempt
        url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?width=1080&height=1920&nologo=true&seed={random.randint(1,99999)}&model=flux"
        
        # The Try/Except is now INSIDE the loop. If it fails, it just loops again!
        try:
            res = requests.get(url, headers=headers, timeout=80)
            
            if res.status_code == 200 and 'image' in res.headers.get('content-type', '').lower():
                img = Image.open(BytesIO(res.content)).convert("RGB")
                img = ImageEnhance.Brightness(img).enhance(1.1) 
                img.save(filename, "JPEG") 
                print(f"   ↳ ✅ Success: Flux AI Image Downloaded!")
                return filename
            else:
                print(f"   ↳ ⚠️ Cloudflare/Server issue (Status: {res.status_code}). Retrying in 10s...")
                time.sleep(10)
                
        except Exception as e: 
            print(f"   ↳ ⚠️ Network Error on attempt {attempt + 1}: {e}")
            time.sleep(5)

    print(f"   ↳ 🔄 Initiating Pexels Photo Fallback for '{fallback_keyword}'...")
    try:
        p_headers = {"Authorization": PEXELS_KEY}
        p_res = requests.get(f"https://api.pexels.com/v1/search?query={fallback_keyword}&per_page=1&orientation=portrait", headers=p_headers, timeout=10).json()
        img_url = p_res['photos'][0]['src']['large2x'] if p_res.get('photos') else "https://images.pexels.com/photos/2098428/pexels-photo-2098428.jpg"
        img = Image.open(BytesIO(requests.get(img_url).content)).convert("RGB").resize((1080, 1920)) # MUST BE RGB
        img = ImageEnhance.Brightness(img).enhance(1.1)
        img.save(filename, "JPEG")
        print(f"   ↳ ✅ Success: Pexels 4K Photo Acquired")
        return filename
    except: pass

    img = Image.new('RGB', (1080, 1920), (15, 15, 20))
    img.save(filename, "JPEG")
    return filename

# --- 4. THE AGI ANALYTICS & CURATOR ---
def get_ai_optimization_rule():
    print("📊 AGI ANALYST: Checking past algorithmic performance...")
    if not os.path.exists("history.json") or not os.path.exists("youtube_token.json"): 
        return "Start with an explosive, mind-bending hook."
    
    try:
        with open("history.json", "r") as f: history = json.load(f)
        if not history: return "Start with a controversial science hook."
        
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        youtube = build('youtube', 'v3', credentials=creds)
        analysis_data = "Past video performance:\n"
        for post in history[-3:]:
            if not post.get('yt_id'): continue
            req = youtube.videos().list(part="statistics", id=post['yt_id']).execute()
            views = req['items'][0]['statistics']['viewCount'] if req['items'] else 0
            analysis_data += f"- Hook Used: '{post['hook']}' -> Views: {views}\n"

        prompt = f"Analyze this YouTube data:\n{analysis_data}\nReturn ONLY ONE SENTENCE: A new 'Golden Rule' for today's video hook to maximize viewer retention."
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}", json={"contents": [{"parts":[{"text": prompt}]}]}).json()
        rule = r['candidates'][0]['content']['parts'][0]['text'].strip()
        print(f"📈 AGI RULE INJECTED: {rule}")
        return rule
    except: return "Use a highly controversial or scary science hook."

def select_viral_topic(posted_links):
    print("📡 Scouring global journals for high-signal science...")
    candidates =[]
    boring_words =['knee', 'pain', 'diet', 'health', 'cancer', 'syndrome', 'patient', 'hospital', 'pill']
    for url in SCIENCE_FEEDS:
        try:
            for e in feedparser.parse(url).entries[:3]:
                if e.link not in posted_links and not any(w in e.title.lower() for w in boring_words):
                    candidates.append({"title": e.title, "link": e.link, "summary": e.get('summary', '')})
        except: continue
    if not candidates: return None
    random.shuffle(candidates)
    
    titles = "\n".join([f"{i}: {clean_text(c['title'])}" for i, c in enumerate(candidates[:15])])
    prompt = f"You are a MrBeast-style producer. Pick the ONE most shocking headline. Return ONLY the number:\n\n{titles}"
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}", json={"contents": [{"parts":[{"text": prompt}]}]}).json()
        idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
        return candidates[idx] if 0 <= idx < len(candidates) else candidates[0]
    except: return candidates[0]

def upload_to_youtube(video_path, title, description):
    if not os.path.exists("youtube_token.json"): return None
    try:
        print("📺 Uploading to YouTube Shorts...")
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        youtube = build('youtube', 'v3', credentials=creds)
        req = youtube.videos().insert(part='snippet,status', body={
            'snippet': {'title': title[:100].upper(), 'description': description + "\n#shorts #science", 'categoryId': '28'},
            'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}
        }, media_body=MediaFileUpload(video_path, chunksize=-1, resumable=True)).execute()
        print("✅ YouTube Success!")
        return req.get('id', '')
    except Exception as e: 
        print(f"❌ YouTube Error: {e}")
        return None

# --- 5. THE APEX ENGINE JOB ---
def job():
    print(f"🚀 V300.1 APEX GROWTH ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else[]
    history = json.load(open("history.json", "r")) if os.path.exists("history.json") else[]

    try:
        article = select_viral_topic(posted)
        if not article: return
        print(f"🌟 WINNING TOPIC: {article['title']}")

        golden_rule = get_ai_optimization_rule()

        # A. DYNAMIC NARRATIVE ARCHITECT (The Loop & The Emotion)
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Article: '{article['title']}'. Info: '{article['summary']}'
        Task: Create a highly-dense script for a 60s viral video.
        CRITICAL RULE FROM ANALYTICS: {golden_rule}
        Rules: 
        1. THE HOOK: Sentence 1 MUST be a 3-5 word explosive statement ending in an exclamation point (!).
        2. THE LOOP: The LAST sentence MUST grammatically loop perfectly back into the hook.
        3. PACING: 8 to 10 sentences. Explain the science clearly. Max 15 words per sentence.
        4. VISUAL PROMPTS: Descriptive prompt for AI Image Gen (NO HUMANS, NO TEXT).
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "scenes":[
            {{"text": "EXPLOSIVE HOOK HERE!", "ai_prompt": "visual prompt", "fallback_kw": "noun"}},
            {{"text": "Sentence 2 detail.", "ai_prompt": "visual prompt", "fallback_kw": "noun"}}
          ],
          "caption": "Viral caption #shorts #science",
          "pinned_comment": "Thought-provoking question?"
        }}
        """
        payload = {"contents": [{"parts":[{"text": prompt}]}], "safetySettings":[{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}]}
        
        r = requests.post(g_url, json=payload, timeout=25).json()
        raw_json = r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', '')
        data = json.loads(raw_json)

        # B. AUDIO & 0.2s BREATHING GAP SYNC
        print("🎙️ Generating Emotion-Rich Neural Voice & Sync Data...")
        audio_clips = []
        global_word_timestamps =[]
        current_time_offset = 0.0
        gap_duration = 0.0

        if gap_duration > 0:
            gap = AudioArrayClip(
                np.zeros((int(44100 * gap_duration), 1)),
                fps=44100
            )
        else:
            gap = None
        
        for i, scene in enumerate(data['scenes']):
            audio_file, w_times = asyncio.run(generate_scene_audio(scene['text'] + ".", i))

            clip = AudioFileClip(audio_file)

            # Create padded clip FIRST
            padded_clip = clip
            if gap:
                audio_clips.append(concatenate_audioclips([padded_clip, gap]))
            else:
                audio_clips.append(padded_clip)
            scene['duration'] = padded_clip.duration + (gap.duration if gap else 0)

            # ✅ NOW fallback works
            if not w_times:
                words = clean_text(scene["text"]).split()
                per_word = clip.duration / max(len(words), 1)

                for j, word in enumerate(words):
                    global_word_timestamps.append({
                        "word": word,
                        "start": current_time_offset + j * per_word,
                        "end": current_time_offset + (j + 1) * per_word
                    })

            # normal timestamps
            OFFSET_FIX = 0.09  # 🔥 tweak between 0.05–0.12

            for w in w_times:
                start = max(0, w['start'] + current_time_offset - OFFSET_FIX)
                end = max(start + 0.06, w['end'] + current_time_offset - OFFSET_FIX)

                global_word_timestamps.append({
                    "word": w["word"],
                    "start": start,
                    "end": end
                })

            current_time_offset += padded_clip.duration + (gap.duration if gap else 0)
        final_voice = concatenate_audioclips(audio_clips)
        print("TOTAL WORDS:", len(global_word_timestamps))

        # C. SEQUENTIAL OMNI-VISUAL FETCHING (Anti-Ban)
        print(f"⚡ Fetching {len(data['scenes'])} Contextual Images safely...")
        media_results =[]
        for i, scene in enumerate(data['scenes']):
            img_file = fetch_stealth_ai_image(i, scene['ai_prompt'], scene['fallback_kw'])
            media_results.append(img_file)
            time.sleep(15) # Protects against Cloudflare bans

        # D. ADVANCED KEN BURNS SCENE ASSEMBLY
        media_clips =[]
        for i, filename in enumerate(media_results):
            dur = data['scenes'][i]['duration']
            if filename and os.path.exists(filename):
                img_clip = ImageClip(filename).set_duration(dur).resize(height=1920).crop(x_center=540, width=1080).fx(vfx.colorx, 1.1)
                zoom_dir = 1 if i % 2 == 0 else -1
                if zoom_dir == 1: img_clip = img_clip.resize(lambda t: 1 + 0.03*t)
                else: img_clip = img_clip.resize(lambda t: 1.15 - 0.03*t)
                media_clips.append(img_clip.crossfadein(0.4))
            else:
                media_clips.append(ColorClip(size=(1080, 1920), color=(15, 15, 20)).set_duration(dur))

        bg_video = concatenate_videoclips(media_clips, method="compose")

        # E. KINETIC TEXT (CENTER SCREEN)
        subs = []
        FILLER_WORDS =['THE', 'IS', 'AT', 'WHICH', 'ON', 'IN', 'A', 'AN', 'OF', 'TO', 'AND', 'BUT', 'FOR', 'WITH', 'ARE', 'IT', 'THIS', 'THAT', 'AS', 'BY', 'BE', 'WAS', 'OR', 'IF', 'HAVE', 'HAS']
        
        for idx, w_info in enumerate(global_word_timestamps):
            word = w_info['word'].upper()
            start_t = w_info['start']
            dur = w_info['end'] - w_info['start']

            # THE HOOK: First 2.5s is Massive Neon Yellow. Rest is normal kinetic style.
            if start_t < 2.5:
                clr = '#FFD700'
                fsize = 145
            else:
                clr = '#E0E0E0' if word in FILLER_WORDS else 'white'
                fsize = 110 if word in FILLER_WORDS else 135
            
            y_shift = 1200 - (idx % 2) * 40
            clips = kinetic_text_clips(word, fsize, clr, dur, y_pos=y_shift)
            for c in clips: subs.append(c.set_start(start_t))

        # F. MIX & RENDER
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")] if os.path.exists("music") else []
        # Audio Ducking: Phonk hits at 10%, fades into 100% volume in the final 2 seconds
        if m_files:
            bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))) \
            .fx(vfx.loop, duration=final_voice.duration) \
            .volumex(0.10) \
            .audio_fadein(2.0)
        else:
            bg_m = final_voice.volumex(0)  # silent fallback
        final_video = CompositeVideoClip([bg_video] + subs).set_audio(CompositeAudioClip([final_voice, bg_m]))
        print("🎬 Rendering Apex Engine Video...")
        # Highest quality settings for algorithm clarity
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", audio_codec="aac", audio_fps=44100, bitrate="10000k", threads=os.cpu_count() or 4, preset="ultrafast")

        # G. UPLOAD & ALGORITHM TRIGGERS
        Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        
        try:
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            media = cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
            
            # The Algorithmic Engagement Trigger
            time.sleep(5)
            cl.media_comment(media.pk, f"👇 {data.get('pinned_comment', 'What do you think?')}")
            print("✅ Instagram Success & Comment Posted!")
        except Exception as e: print(f"❌ IG Error: {e}")

        yt_title = " ".join(data['scenes'][0]['text'].split()[:3]).replace(".", "").replace("!", "")
        yt_id = upload_to_youtube("final.mp4", yt_title, data['caption'])

        # H. AGI MEMORY LOGGING
        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        history.append({"title": article['title'], "hook": data['scenes'][0]['text'], "yt_id": yt_id})
        with open("history.json", "w") as f: json.dump(history, f, indent=4)

        print("✅ SUCCESS: The Apex Growth Engine is Complete!")

    except Exception as e:
        print(f"❌ Fatal Error: {e}")
        sys.exit(1)
        
    finally:
        # CLEANUP STORAGE
        for f in glob.glob("voice_scene_*.mp3") + glob.glob("scene_*.jpg") + ["voice.mp3", "final.mp4", "cover.jpg"]:
            try:
                if os.path.exists(f): os.remove(f)
            except: pass

if __name__ == "__main__":
    job()
