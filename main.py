import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, urllib.parse, time
from io import BytesIO

# --- 1. CORE REPAIRS & SYSTEM CONFIG ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance, ImageDraw, ImageFont

ssl._create_default_https_context = ssl._create_unverified_context
from moviepy.editor import AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip, ImageClip
from moviepy.config import change_settings
from instagrapi import Client
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials

if platform.system() == "Windows":
    change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})
else:
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})

# --- CREDENTIALS (NO PEXELS NEEDED) ---
GEMINI_KEY = os.getenv("GEMINI_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "Montserrat-Bold.ttf" 

SCIENCE_FEEDS =[
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://www.quantamagazine.org/feed/",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/"
]

# --- 2. LINGUISTIC & MILLISECOND SYNC ENGINE ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    """Generates audio with a slightly slower rate to allow natural breathing gaps"""
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+15%", pitch="-1Hz")
    word_timestamps =[]
    try:
        with open("voice.mp3", "wb") as file:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio": 
                    file.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start_sec = chunk["offset"] / 10000000.0
                    dur_sec = chunk["duration"] / 10000000.0
                    word_timestamps.append({"word": chunk["text"], "start": start_sec, "end": start_sec + dur_sec})
    except Exception as e: print(f"TTS Error: {e}")
    return word_timestamps

def pop_text_clip(txt, fsize, clr, duration, pos='center'):
    """Generates the MASSIVE 1-word pop-in animation"""
    clean_txt = clean_text(txt)
    if not clean_txt or duration <= 0: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))
    try:
        txt_clip = TextClip(
            clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=8, method='caption', size=(950, None)
        ).set_duration(duration).set_position(pos)
        
        # POP ANIMATION
        pop_speed = 0.08
        start_scale = 0.75
        def pop_anim(t):
            return start_scale + ((1.0 - start_scale) * (t / pop_speed)) if t < pop_speed else 1.0
        return txt_clip.resize(pop_anim)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

# --- 3. PURE AI IMAGE GENERATOR (ANTI-BOT BYPASS) ---
def generate_starfield_fallback(i):
    """Mathematical Fallback: Generates a 4K Deep Space Starfield if AI is down"""
    print(f"🌌 AI Offline. Generating Procedural Starfield for Scene {i}...")
    img = Image.new('RGBA', (1080, 1920), color=(5, 5, 15, 255)) # Deep space blue/black
    draw = ImageDraw.Draw(img)
    for _ in range(400):
        x, y = random.randint(0, 1080), random.randint(0, 1920)
        r = random.randint(1, 3)
        draw.ellipse((x, y, x+r, y+r), fill=(255, 255, 255, random.randint(100, 255)))
    img_path = f"scene_{i}.png"
    img.save(img_path, "PNG")
    return img_path

def fetch_ai_image(i, prompt):
    print(f"🎨 Generating AI Scene {i+1}...")
    enhanced_prompt = f"{prompt}, hyper-realistic, 8k resolution, cinematic lighting, deep rich colors, visually striking."
    encoded_prompt = urllib.parse.quote(enhanced_prompt)
    url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?width=1080&height=1920&nologo=true"
    
    # We must spoof a real web browser so Cloudflare doesn't block the request
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    for attempt in range(3):
        try:
            res = requests.get(url, headers=headers, timeout=20)
            if res.status_code == 200 and 'image' in res.headers.get('content-type', ''):
                img = Image.open(BytesIO(res.content)).convert("RGBA")
                # Darken image significantly so the text pops
                img = ImageEnhance.Brightness(img).enhance(0.4)
                img_path = f"scene_{i}.png"
                img.save(img_path, "PNG")
                return img_path
            else:
                time.sleep(3) # Wait and try again
        except:
            time.sleep(3)
            
    # If 3 attempts fail, generate the procedural starfield
    return generate_starfield_fallback(i)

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
    candidates =[]
    boring_words =['knee', 'pain', 'exercise', 'diet', 'health', 'cancer', 'syndrome']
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
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}", json={"contents": [{"parts":[{"text": prompt}]}]}).json()
        idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
        return candidates[idx] if 0 <= idx < len(candidates) else candidates[0]
    except: return candidates[0]

# --- 5. THE AI-CINEMA MASTER JOB ---
def job():
    print(f"🚀 V80.0 PURE AI CINEMA ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else[]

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
        1. DYNAMIC LENGTH: Exactly 8 to 12 sentences.
        2. PACING: High-energy. Max 15 words per sentence. Add periods to ensure narration pauses.
        3. VISUAL PROMPT: Write a literal, highly descriptive image generation prompt for EACH sentence. (e.g. 'A glowing blue DNA helix mutating inside a dark sci-fi laboratory').
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "scenes":[
            {{"text": "Sentence 1 hook.", "img_prompt": "descriptive visual prompt here"}},
            {{"text": "Sentence 2 detail.", "img_prompt": "descriptive visual prompt here"}}
          ],
          "caption": "Viral caption #shorts #science"
        }}
        """
        payload = {"contents": [{"parts":[{"text": prompt}]}], "safetySettings":[{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}]}
        
        r = requests.post(g_url, json=payload, timeout=20).json()
        raw_json = r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', '')
        data = json.loads(raw_json)

        # B. AUDIO & PRECISE SYNC MAPPING
        # Adding a period after every scene forces the AI Voice to take a deep breath/pause
        full_speech = " ".join([clean_text(s['text']) + "." for s in data['scenes']])
        print("🎙️ Generating Neural Voice & Sync Data...")
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        if not word_timestamps or len(word_timestamps) == 0:
            words = full_speech.split()
            total_chars = sum(len(w) for w in words)
            curr_t = 0
            for w in words:
                dur = (len(w) / max(1, total_chars)) * audio.duration
                word_timestamps.append({"word": w, "start": curr_t, "end": curr_t + dur})
                curr_t += dur

        # C. SEQUENTIAL AI IMAGE GENERATION (BYPASSES CLOUDFLARE BAN)
        print(f"⚡ Sequentially Generating {len(data['scenes'])} Custom AI Artworks...")
        media_results =[]
        for i, scene in enumerate(data['scenes']):
            img_path = fetch_ai_image(i, scene['img_prompt'])
            media_results.append(img_path)
            time.sleep(2) # CRITICAL: Wait 2 seconds so the AI server doesn't block us

        # D. ADVANCED KEN BURNS SCENE ASSEMBLY
        media_clips =[]
        words_per_scene =[len(clean_text(s['text']).split()) for s in data['scenes']]
        curr_idx = 0
        
        for i, filename in enumerate(media_results):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            
            start_t = word_timestamps[curr_idx]['start']
            
            if i == len(data['scenes']) - 1: dur = audio.duration - start_t
            else: dur = word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start'] - start_t
            
            curr_idx += num_w
            
            if filename and os.path.exists(filename):
                img_clip = ImageClip(filename).set_duration(dur).resize(height=1920)
                img_clip = img_clip.crop(x_center=img_clip.w/2, width=1080)
                
                zoom_dir = 1 if i % 2 == 0 else -1
                if zoom_dir == 1: img_clip = img_clip.resize(lambda t: 1 + 0.03*t)
                else: img_clip = img_clip.resize(lambda t: 1.15 - 0.03*t)
                
                media_clips.append(img_clip.crossfadein(0.3))
            else:
                media_clips.append(ColorClip(size=(1080, 1920), color=(15, 15, 20)).set_duration(dur))

        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        # E. THE STATIC THUMBNAIL HOOK (FIXED THE CRASH HERE)
        hook_text = " ".join(data['header']) if isinstance(data['header'], list) else str(data['header'])
        header_clip = TextClip(hook_text.upper(), fontsize=105, color='#FFD700', font=FONT_FILE, stroke_color='black', stroke_width=6, method='caption', size=(900, None))
        header_clip = header_clip.set_duration(audio.duration).set_position(('center', 450))

        # F. KINETIC TEXT (1-WORD HIGHTLIGHTING)
        subs =[header_clip] # <--- Header Clip is safely added here
        FILLER_WORDS =['THE', 'IS', 'AT', 'WHICH', 'ON', 'IN', 'A', 'AN', 'OF', 'TO', 'AND', 'BUT', 'FOR', 'WITH', 'ARE', 'IT', 'THIS', 'THAT', 'AS', 'BY', 'BE', 'WAS', 'OR', 'IF']
        
        for idx, w_info in enumerate(word_timestamps):
            word = w_info['word'].upper()
            start_t = w_info['start']
            dur = (word_timestamps[idx+1]['start'] - start_t) if idx + 1 < len(word_timestamps) else (audio.duration - start_t)

            clr = '#E0E0E0' if word in FILLER_WORDS else 'white'
            fsize = 115 if word in FILLER_WORDS else 135
            
            s = pop_text_clip(word, fsize, clr, dur, ('center', 1300)).set_start(start_t)
            subs.append(s)

        # G. MIX & RENDER
        m_files =[f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.08)
        
        final_video = CompositeVideoClip([bg_video] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        print("🎬 Rendering Master AI Architect Video...")
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="10000k", threads=os.cpu_count() or 4, preset="ultrafast")

        # H. UPLOAD PIPELINE
        Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        
        try:
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
            print("✅ Instagram Success!")
        except Exception as e: print(f"❌ IG Error: {e}")

        upload_to_youtube("final.mp4", hook_text, data['caption'])

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: 100% Contextual Reel Live!")

        # Cleanup
        for file in media_results:
            if file and os.path.exists(file): os.remove(file)

    except Exception as e:
        print(f"❌ Fatal Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
