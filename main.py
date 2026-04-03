import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, base64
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

# --- 3. AI IMAGE GENERATION ---
def generate_ai_image_task(i, prompt):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-001:predict?key={GEMINI_KEY}"
    enhanced_prompt = f"{prompt}. Hyper-realistic, 8k resolution, cinematic lighting, vertical photography."
    payload = {"instances": [{"prompt": enhanced_prompt}], "parameters": {"sampleCount": 1, "aspectRatio": "9:16"}}
    try:
        response = requests.post(url, json=payload, timeout=30).json()
        if 'predictions' in response: img_b64 = response['predictions'][0]['bytesBase64Encoded']
        elif 'generatedImages' in response: img_b64 = response['generatedImages'][0]['image']['imageBytes']
        else: raise ValueError("No image data")
        img = Image.open(BytesIO(base64.b64decode(img_b64))).convert("RGBA")
        img = ImageEnhance.Brightness(img).enhance(0.4)
        img_path = f"scene_{i}.png"
        img.save(img_path, "PNG")
        return (i, True, img_path)
    except: return (i, False, None)

# --- 4. NEW: THE AI ANALYST & FEEDBACK LOOP ---
def get_ai_optimization_rule():
    print("📊 AI ANALYST: Checking past performance...")
    if not os.path.exists("history.json"): return "Be aggressive and highly engaging."
    
    try:
        with open("history.json", "r") as f: history = json.load(f)
        if not history: return "Use a shocking mystery hook."
        
        # Fetch real views from YouTube API for the last 3 videos
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        youtube = build('youtube', 'v3', credentials=creds)
        
        analysis_data = "Here is the performance of my last few videos:\n"
        for post in history[-3:]:
            req = youtube.videos().list(part="statistics", id=post['yt_id']).execute()
            views = req['items'][0]['statistics']['viewCount'] if req['items'] else 0
            analysis_data += f"- Hook Used: '{post['hook']}' -> Views: {views}\n"

        print("🧠 Analyzing Data to optimize today's script...")
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        You are an elite YouTube Shorts Strategist. Review this data:
        {analysis_data}
        Analyze why the higher-view hooks worked, and the lower-view hooks failed. 
        Return ONLY ONE SENTENCE: A new 'Golden Rule' for writing today's video hook to maximize retention.
        """
        r = requests.post(g_url, json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        golden_rule = r['candidates'][0]['content']['parts'][0]['text'].strip()
        print(f"📈 NEW GOLDEN RULE: {golden_rule}")
        return golden_rule
    except Exception as e:
        print(f"⚠️ Analytics error (skipping): {e}")
        return "Use a controversial or highly mysterious hook."

# --- 5. THE AI-CINEMA MASTER JOB ---
def job():
    print(f"🚀 V100.0 SELF-OPTIMIZING ENGINE STARTING...")
    
    # Check old memory file
    if os.path.exists("posted.txt"):
        with open("posted.txt", "r") as f: posted = f.read().splitlines()
    else: posted =[]

    # Load History Database
    history =[]
    if os.path.exists("history.json"):
        with open("history.json", "r") as f: history = json.load(f)

    try:
        # A. SOURCING
        candidates =[]
        for url in SCIENCE_FEEDS:
            try:
                for e in feedparser.parse(url).entries[:4]:
                    if e.link not in posted and not any(w in e.title.lower() for w in ['knee', 'pain', 'diet']):
                        candidates.append(e)
            except: continue
        if not candidates: return
        random.shuffle(candidates)
        article = candidates[0]
        
        # B. SELF-OPTIMIZATION (Run Analytics)
        golden_rule = get_ai_optimization_rule()

        # C. DYNAMIC NARRATIVE ARCHITECT
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Article: '{article.title}'. Info: '{article.get('summary', '')}'
        Task: Create a dynamic script for a 60s viral video.
        CRITICAL RULE FROM ANALYTICS: {golden_rule}
        Rules: 
        1. 8 to 12 sentences. High-energy. Max 15 words per sentence.
        2. The LAST sentence must grammatically loop back into the FIRST sentence.
        3. Write a photorealistic DALL-E prompt for EACH sentence.
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "scenes": [ {{"text": "Sentence 1 hook.", "img_prompt": "visual prompt"}} ],
          "caption": "Viral caption",
          "pinned_comment": "Thought-provoking question"
        }}
        """
        r = requests.post(g_url, json={"contents": [{"parts":[{"text": prompt}]}], "safetySettings":[{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}]}, timeout=20).json()
        raw_json = r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', '')
        data = json.loads(raw_json)

        # D. AUDIO & SYNC
        full_speech = " ".join([clean_text(s['text']) + "." for s in data['scenes']])
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        if not word_timestamps:
            words = full_speech.split()
            total_chars = sum(len(w) for w in words)
            curr_t = 0
            for w in words:
                dur = (len(w) / max(1, total_chars)) * audio.duration
                word_timestamps.append({"word": w, "start": curr_t, "end": curr_t + dur})
                curr_t += dur

        # E. PARALLEL IMAGEN 3 GENERATION
        media_results =[None] * len(data['scenes'])
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            futures = {executor.submit(generate_ai_image_task, i, scene['img_prompt']): i for i, scene in enumerate(data['scenes'])}
            for future in concurrent.futures.as_completed(futures):
                idx, success, filename = future.result()
                if success: media_results[idx] = filename

        # F. SCENE ASSEMBLY (Ken Burns)
        media_clips =[]
        words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
        curr_idx = 0
        
        for i, filename in enumerate(media_results):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            start_t = word_timestamps[curr_idx]['start']
            dur = audio.duration - start_t if i == len(data['scenes']) - 1 else word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start'] - start_t
            curr_idx += num_w
            
            if filename and os.path.exists(filename):
                img_clip = ImageClip(filename).set_duration(dur).resize(height=1920).crop(x_center=540, width=1080).fx(vfx.colorx, 0.6)
                img_clip = img_clip.resize(lambda t: 1 + 0.03*t) if i % 2 == 0 else img_clip.resize(lambda t: 1.1 - 0.03*t)
                media_clips.append(img_clip.crossfadein(0.3))
            else: media_clips.append(ColorClip(size=(1080, 1920), color=(15, 15, 20)).set_duration(dur))

        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        # G. KINETIC TEXT
        hook_text = " ".join(data['header']) if isinstance(data['header'], list) else str(data['header'])
        hook_clip = TextClip(hook_text.upper(), fontsize=150, color='#FFD700', font=FONT_FILE, stroke_color='black', stroke_width=10, method='caption', size=(950, None)).set_duration(2.5).set_position(('center', 350)).crossfadeout(0.3)

        subs =[hook_clip]
        FILLER_WORDS =['THE', 'IS', 'AT', 'WHICH', 'ON', 'IN', 'A', 'AN', 'OF', 'TO', 'AND', 'BUT', 'FOR', 'WITH', 'ARE', 'IT', 'THIS', 'THAT', 'AS', 'BY', 'BE', 'WAS', 'OR', 'IF']
        
        for idx, w_info in enumerate(word_timestamps):
            word = w_info['word'].upper()
            start_t = w_info['start']
            dur = (word_timestamps[idx+1]['start'] - start_t) if idx + 1 < len(word_timestamps) else (audio.duration - start_t)
            clr = '#E0E0E0' if word in FILLER_WORDS else 'white'
            fsize = 120 if word in FILLER_WORDS else 145
            subs.append(pop_text_clip(word, fsize, clr, dur, 'center').set_start(start_t))

        # H. MIX & RENDER
        m_files =[f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.06).audio_fadein(2.0)
        
        final_video = CompositeVideoClip([bg_video] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="10000k", threads=os.cpu_count() or 4, preset="ultrafast")

        # I. UPLOAD & RECORD ANALYTICS
        Image.fromarray(final_video.get_frame(1.0)).convert("RGB").save("cover.jpg")
        
        yt_id = ""
        if os.path.exists("youtube_token.json"):
            try:
                creds = Credentials.from_authorized_user_file('youtube_token.json')
                youtube = build('youtube', 'v3', credentials=creds)
                request_body = {'snippet': {'title': hook_text.upper()[:100], 'description': data['caption'], 'categoryId': '28'}, 'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}}
                req = youtube.videos().insert(part='snippet,status', body=request_body, media_body=MediaFileUpload("final.mp4", chunksize=-1, resumable=True)).execute()
                yt_id = req.get('id', '')
            except Exception as e: print(f"❌ YT Error: {e}")

        try:
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            media = cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
            # AUTO-COMMENT FOR ALGORITHM BOOST
            asyncio.run(asyncio.sleep(5))
            cl.media_comment(media.pk, f"👇 {data['pinned_comment']}")
        except Exception as e: print(f"❌ IG Error: {e}")

        # SAVE THE DATA TO MEMORY FOR TOMORROW'S ANALYSIS
        with open("posted.txt", "a") as f: f.write(article.link + "\n")
        
        history.append({
            "title": article.title,
            "hook": data['scenes'][0]['text'],
            "yt_id": yt_id
        })
        with open("history.json", "w") as f: json.dump(history, f, indent=4)

        print("✅ SUCCESS: Self-Optimized Reel Live!")

    except Exception as e:
        print(f"❌ Fatal Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
