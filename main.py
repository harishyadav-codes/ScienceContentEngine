import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, urllib.parse, time
import concurrent.futures
from io import BytesIO

# --- 1. CORE REPAIRS & SECURITY ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance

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

# --- CREDENTIALS ---
GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
NANO_BANANA_KEY = os.getenv("NANO_BANANA_KEY") # NEW: Added your subscription key
FONT_FILE = "Montserrat-Bold.ttf" 

SCIENCE_FEEDS =[
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://www.quantamagazine.org/feed/",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/"
]

# --- 2. LINGUISTIC & MILLISECOND SYNC UTILS ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = text.replace("Universes", "Universe's").replace("universes", "universe's")
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+25%", pitch="-1Hz")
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

def kinetic_text_clip(txt, fsize, clr, duration, pos='center'):
    clean_txt = clean_text(txt).replace("'", "")
    if not clean_txt or duration <= 0: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))
    try:
        txt_clip = TextClip(
            clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=2, method='label'
        ).set_duration(duration).set_position(pos)
        
        pop_speed = 0.08
        start_scale = 0.75
        def pop_anim(t):
            return start_scale + ((1.0 - start_scale) * (t / max(0.01, pop_speed))) if t < pop_speed else 1.0
            
        return txt_clip.resize(pop_anim)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

# --- 3. DUAL-LAYER VISUAL ENGINE (NANO BANANA -> PEXELS) ---
def fetch_visual_task(i, ai_prompt, fallback_keyword):
    print(f"🎨 Generating Contextual Visuals for Scene {i+1}...")
    filename = f"scene_{i}.png"
    
    # --- MODIFIED: NANO BANANA 2.5 FLASH API INTEGRATION ---
    try:
        print("   ↳ 🍌 Requesting image from Nano Banana 2.5 Flash...")
        
        # Replace this URL with the actual API endpoint provided by your subscription
        nano_url = "https://api.nanobanana.ai/v1/images/generate" 
        
        headers = {
            "Authorization": f"Bearer {NANO_BANANA_KEY}",
            "Content-Type": "application/json"
        }
        
        # Replace this payload if their documentation requires different variable names
        payload = {
            "model": "nano-banana-2.5-flash",
            "prompt": f"{ai_prompt}, highly detailed, vertical video format, 8k resolution, cinematic lighting.",
            "width": 1080,
            "height": 1920
        }
        
        res = requests.post(nano_url, headers=headers, json=payload, timeout=30)
        
        if res.status_code == 200:
            # Assuming the API returns a JSON with an image URL. 
            # Check their docs: it might return raw bytes instead of a URL!
            img_url = res.json()['data'][0]['url'] 
            img_data = requests.get(img_url).content
            
            img = Image.open(BytesIO(img_data)).convert("RGBA")
            img = ImageEnhance.Brightness(img).enhance(0.4) 
            img.save(filename, "PNG")
            print(f"   ↳ ✅ Primary: Nano Banana Image Generated")
            return (i, True, filename)
        else:
            print(f"   ↳ ⚠️ Nano Banana failed with code {res.status_code}. Checking fallback...")
    except Exception as e: 
        print(f"   ↳ ⚠️ Nano Banana Error: {e}")

    # --- FALLBACK TO PEXELS ---
    try:
        print(f"   ↳ 🔄 Initiating Pexels Photo Fallback for '{fallback_keyword}'")
        headers = {"Authorization": PEXELS_KEY}
        p_res = requests.get(f"https://api.pexels.com/v1/search?query={fallback_keyword}&per_page=1&orientation=portrait", headers=headers, timeout=10).json()
        
        img_url = p_res['photos'][0]['src']['large2x'] if p_res.get('photos') else "https://images.pexels.com/photos/2098428/pexels-photo-2098428.jpeg"
        img = Image.open(BytesIO(requests.get(img_url).content)).convert("RGBA").resize((1080, 1920))
        img = ImageEnhance.Brightness(img).enhance(0.4)
        img.save(filename, "PNG")
        print(f"   ↳ ✅ Secondary: Pexels 4K Photo Acquired")
        return (i, True, filename)
    except: return (i, False, None)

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

# --- 4. THE VIRAL CURATOR & GEMINI ROUTER ---
def get_gemini_script(prompt):
    """The Gemini Routing Engine (FIXED MODELS)"""
    
    # --- MODIFIED: REMOVED FAKE MODELS, REPLACED WITH REAL GOOGLE MODELS ---
    models =[
        "gemini-1.5-pro",
        "gemini-1.5-flash",
        "gemini-2.0-flash-exp",
        "gemini-1.0-pro"
    ]
    
    for model in models:
        print(f"🧠 Prompting {model}...")
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_KEY}"
        payload = {"contents": [{"parts":[{"text": prompt}]}], "safetySettings":[{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}]}
        try:
            r = requests.post(g_url, json=payload, timeout=25).json()
            raw_json = r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', '')
            data = json.loads(raw_json)
            print(f"✅ Success with {model}!")
            return data
        except Exception as e:
            print(f"⚠️ {model} failed or busy. Falling back...")
            continue
            
    raise ValueError("All Gemini models failed to respond.")

def select_viral_topic(posted_links):
    print("📡 Scouring global journals...")
    candidates =[]
    boring_words =['knee', 'pain', 'exercise', 'diet', 'health', 'cancer', 'syndrome', 'patient']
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
        data = get_gemini_script(prompt) 
        idx = int(re.search(r'\d+', str(data)).group())
        return candidates[idx] if 0 <= idx < len(candidates) else candidates[0]
    except: return candidates[0]

# --- 5. THE MASTER JOB ---
def job():
    print(f"🚀 ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else[]

    try:
        article = select_viral_topic(posted)
        if not article: return
        print(f"🌟 WINNING TOPIC: {article['title']}")

        prompt = f"""
        Article: '{article['title']}'. Info: '{article['summary']}'
        Task: Create a highly-dense script for a 60s viral video.
        Rules: 
        1. DYNAMIC LENGTH: Exactly 8 to 12 sentences based on complexity.
        2. PACING: 5th-grade reading level. High-energy. Max 15 words per sentence. Add a period '.' at the end of each.
        3. NARRATIVE ARC: Sentence 1 (Hook) -> Sentences 2-3 (Problem/Mystery) -> Middle (Educational Insight) -> Second to last (Transformation) -> Last (Call to Action).
        4. VISUAL PROMPTS: 
           - 'ai_prompt': A highly descriptive prompt (e.g. 'A glowing blue DNA helix mutating').
           - 'fallback_kw': A literal 1-2 word physical noun for Pexels Photo search (e.g. 'DNA', 'microscope').
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "scenes":[
            {{"text": "Sentence 1 hook.", "ai_prompt": "descriptive prompt", "fallback_kw": "noun"}}
          ],
          "caption": "Viral caption #shorts #science",
          "pinned_comment": "Thought-provoking question"
        }}
        """
        data = get_gemini_script(prompt)

        full_speech = " ".join([clean_text(s['text']) + "." for s in data['scenes']])
        print("🎙️ Generating Neural Voice & Sync Data...")
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        print(f"⚡ Threading: Fetching {len(data['scenes'])} Contextual Images...")
        media_results =[None] * len(data['scenes'])
        
        for i, scene in enumerate(data['scenes']):
            idx, success, filename = fetch_visual_task(i, scene['ai_prompt'], scene['fallback_kw'])
            if success: media_results[idx] = filename
            time.sleep(1)

        media_clips =[]
        words_per_scene =[len(clean_text(s['text']).split()) for s in data['scenes']]
        curr_idx = 0
        
        for i, filename in enumerate(media_results):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            
            start_t = word_timestamps[curr_idx]['start']
            if i == len(data['scenes']) - 1: dur = audio.duration - start_t
            else: 
                next_start = word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start']
                dur = next_start - start_t
            curr_idx += num_w
            
            if filename and os.path.exists(filename):
                img_clip = ImageClip(filename).set_duration(dur).resize(height=1920)
                img_clip = img_clip.crop(x_center=img_clip.w/2, width=1080)
                zoom_dir = 1 if i % 2 == 0 else -1
                if zoom_dir == 1: img_clip = img_clip.resize(lambda t: 1 + 0.04*t)
                else: img_clip = img_clip.resize(lambda t: 1.15 - 0.04*t)
                media_clips.append(img_clip.crossfadein(0.4))
            else:
                media_clips.append(ColorClip(size=(1080, 1920), color=(15, 15, 20)).set_duration(dur))

        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        hook_text = " ".join(data['header']) if isinstance(data['header'], list) else str(data['header'])
        
        try:
            hook_clip = TextClip(hook_text.upper(), fontsize=120, color='#FFD700', font=FONT_FILE, stroke_color='black', stroke_width=3, method='caption', size=(900, None)).set_duration(2.5).set_position(('center', 400)).crossfadeout(0.3)
        except:
            hook_clip = ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(2.5)

        subs =[hook_clip]
        FILLER_WORDS =['THE', 'IS', 'AT', 'WHICH', 'ON', 'IN', 'A', 'AN', 'OF', 'TO', 'AND', 'BUT', 'FOR', 'WITH', 'ARE', 'IT', 'THIS', 'THAT', 'AS', 'BY', 'BE', 'WAS', 'OR', 'IF']
        
        for idx, w_info in enumerate(word_timestamps):
            word = w_info['word'].upper()
            start_t = w_info['start']
            dur = (word_timestamps[idx+1]['start'] - start_t) if idx + 1 < len(word_timestamps) else (audio.duration - start_t)

            clr = '#E0E0E0' if word in FILLER_WORDS else 'white'
            fsize = 110 if word in FILLER_WORDS else 135
            
            s = kinetic_text_clip(word, fsize, clr, dur, ('center', 1150)).set_start(start_t)
            subs.append(s)

        m_files =[f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.08)
        
        final_video = CompositeVideoClip([bg_video] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        print("🎬 Rendering Final Growth-Engine Video...")
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="10000k", threads=os.cpu_count() or 4, preset="ultrafast")

        Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        
        try:
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            media = cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
            
            time.sleep(5)
            cl.media_comment(media.pk, f"👇 {data['pinned_comment']}")
            print("✅ Instagram Success & Comment Posted!")
        except Exception as e: print(f"❌ IG Error: {e}")

        upload_to_youtube("final.mp4", hook_text, data['caption'])

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: 100% Contextual Pro Reel Live!")

        for file in media_results:
            if file and os.path.exists(file): os.remove(file)

    except Exception as e:
        print(f"❌ Fatal Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
