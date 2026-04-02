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

# Smart ImageMagick Routing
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
    "https://bigthink.com/feed/",
    "https://www.sciencealert.com/feed"
]

# --- 2. LINGUISTIC & MILLISECOND SYNC ENGINE ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    """Generates ultra-fast neural audio with precise millisecond boundary mapping"""
    # AndrewNeural at +25% forces the fast-paced, high-retention TikTok style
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

def pop_text_clip(txt, fsize, clr, duration, pos='center'):
    """Generates the MASSIVE 1-word kinetic pop-in animation"""
    clean_txt = clean_text(txt)
    if not clean_txt or duration <= 0: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))
    try:
        txt_clip = TextClip(
            clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=10, method='caption', size=(950, None)
        ).set_duration(duration).set_position(pos)
        
        # POP ANIMATION: Scale from 75% to 100% in the first 0.08 seconds
        pop_speed = 0.08
        start_scale = 0.75
        def pop_anim(t):
            return start_scale + ((1.0 - start_scale) * (t / pop_speed)) if t < pop_speed else 1.0
            
        return txt_clip.resize(pop_anim)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

# --- 3. AI IMAGE GENERATION (GOOGLE IMAGEN 3) ---
def generate_ai_image_task(i, prompt):
    """Uses Google's free Imagen API to generate a bespoke 9:16 cinematic image"""
    print(f"🎨 Generating AI Scene {i+1}...")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-001:predict?key={GEMINI_KEY}"
    
    enhanced_prompt = f"{prompt}. Hyper-realistic, highly detailed, visually striking, 8k resolution, cinematic lighting, vertical photography."
    payload = {"instances": [{"prompt": enhanced_prompt}], "parameters": {"sampleCount": 1, "aspectRatio": "9:16"}}
    
    try:
        response = requests.post(url, json=payload, timeout=30).json()
        
        if 'predictions' in response: img_b64 = response['predictions'][0]['bytesBase64Encoded']
        elif 'generatedImages' in response: img_b64 = response['generatedImages'][0]['image']['imageBytes']
        else: raise ValueError("No image data in response")

        img_data = base64.b64decode(img_b64)
        img = Image.open(BytesIO(img_data)).convert("RGBA")
        
        # Darken image significantly (0.4) so the Pop-Text is extremely legible
        img = ImageEnhance.Brightness(img).enhance(0.4)
        img_path = f"scene_{i}.png"
        img.save(img_path, "PNG")
        return (i, True, img_path)
    except Exception as e:
        print(f"❌ AI Image Error for scene {i}: {e}")
        return (i, False, None)

# --- 4. THE VIRAL CURATOR ---
def select_viral_topic(posted_links):
    print("📡 Scouring global journals for the ultimate topic...")
    candidates = []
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
    prompt = f"Pick the ONE most shocking, mind-blowing headline for a viral video. Return ONLY the number:\n\n{titles}"
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}", json={"contents": [{"parts":[{"text": prompt}]}]}).json()
        idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
        return candidates[idx] if 0 <= idx < len(candidates) else candidates[0]
    except: return candidates[0]

# --- 5. DUAL UPLOADER ---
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

# --- 6. THE AI-CINEMA MASTER JOB ---
def job():
    print(f"🚀 V100.0 CINEMA-AI ARCHITECT STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else[]

    try:
        article = select_viral_topic(posted)
        if not article: return
        print(f"🌟 WINNING TOPIC: {article['title']}")

        # A. DYNAMIC NARRATIVE ARCHITECT (GEMINI)
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Article: '{article['title']}'. Info: '{article['summary']}'
        Task: Create a dynamic script for a 60s viral video.
        Rules: 
        1. DYNAMIC LENGTH: Exactly 8 to 12 sentences based on topic complexity.
        2. PACING: 5th-grade reading level. High-energy. Max 15 words per sentence.
        3. NARRATIVE ARC: Sentence 1 (Hook) -> Sentences 2-3 (Problem/Mystery) -> Middle (Educational Insight) -> Second to last (Transformation) -> Last (Call to Action).
        4. VISUAL PROMPT: Write a highly detailed, photorealistic prompt for an AI Image Generator for EACH sentence.
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "scenes":[
            {{"text": "Sentence 1 hook.", "img_prompt": "hyper-detailed visual prompt here"}},
            {{"text": "Sentence 2 detail.", "img_prompt": "hyper-detailed visual prompt here"}}
          ],
          "caption": "Viral caption #shorts #science"
        }}
        """
        r = requests.post(g_url, json={"contents": [{"parts":[{"text": prompt}]}], "safetySettings":[{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}]}, timeout=20).json()
        data = json.loads(r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', ''))

        # B. AUDIO & 0.2s BREATHING GAP
        # Adding periods ensures Edge-TTS adds natural 'breathing gaps' between scenes
        full_speech = " ".join([clean_text(s['text']) + "." for s in data['scenes']])
        print("🎙️ Generating Neural Voice & Extracting Timestamps...")
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        if not word_timestamps: raise ValueError("TTS failed to return timestamps.")

        # C. PARALLEL AI IMAGE GENERATION (Imagen 3)
        print(f"⚡ Concurrent Threading: Generating {len(data['scenes'])} Bespoke AI Images...")
        media_results =[None] * len(data['scenes'])
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            futures = {executor.submit(generate_ai_image_task, i, scene['img_prompt']): i for i, scene in enumerate(data['scenes'])}
            for future in concurrent.futures.as_completed(futures):
                idx, success, filename = future.result()
                if success: media_results[idx] = filename

        # D. ADVANCED KEN BURNS SCENE ASSEMBLY
        media_clips =[]
        words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
        curr_idx = 0
        
        for i, filename in enumerate(media_results):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            
            start_t = word_timestamps[curr_idx]['start']
            # Duration logic covers the sentence + the natural TTS breathing gap
            dur = audio.duration - start_t if i == len(data['scenes']) - 1 else word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start'] - start_t
            curr_idx += num_w
            
            if filename and os.path.exists(filename):
                # Advanced Ken Burns: Alternating Zoom In / Zoom Out
                img_clip = ImageClip(filename).set_duration(dur).resize(height=1920).crop(x_center=540, width=1080)
                
                zoom_dir = 1 if i % 2 == 0 else -1
                if zoom_dir == 1: img_clip = img_clip.resize(lambda t: 1 + 0.03*t) # Slow zoom in
                else: img_clip = img_clip.resize(lambda t: 1.1 - 0.03*t)           # Slow zoom out
                
                media_clips.append(img_clip.crossfadein(0.3))
            else:
                media_clips.append(ColorClip(size=(1080, 1920), color=(15, 15, 20)).set_duration(dur))

        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        # E. THE 2.5s THUMBNAIL HOOK MODULE
        hook_text = " ".join(data['header']) if isinstance(data['header'], list) else str(data['header'])
        # Massive, thick, static text for the first 2.5 seconds
        hook_clip = TextClip(hook_text.upper(), fontsize=150, color='#FFD700', font=FONT_FILE, stroke_color='black', stroke_width=12, method='caption', size=(950, None))
        hook_clip = hook_clip.set_duration(2.5).set_position(('center', 350)).crossfadeout(0.3)

        # F. KINETIC TEXT (POP-ANIMATION & FILLER HIGHLIGHTING)
        subs =[hook_clip]
        FILLER_WORDS =['THE', 'IS', 'AT', 'WHICH', 'ON', 'IN', 'A', 'AN', 'OF', 'TO', 'AND', 'BUT', 'FOR', 'WITH', 'ARE', 'IT', 'THIS', 'THAT', 'AS', 'BY', 'BE', 'WAS', 'OR', 'IF']
        
        for idx, w_info in enumerate(word_timestamps):
            word = w_info['word'].upper()
            start_t = w_info['start']
            dur = (word_timestamps[idx+1]['start'] - start_t) if idx + 1 < len(word_timestamps) else (audio.duration - start_t)

            # Highlighting Logic: Important words are Yellow and Huge. Fillers are White and slightly smaller.
            clr = 'white' if word in FILLER_WORDS else '#FFD700'
            fsize = 120 if word in FILLER_WORDS else 145
            
            s = pop_text_clip(word, fsize, clr, dur, 'center').set_start(start_t)
            subs.append(s)

        # G. MIX & RENDER
        m_files =[f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.12)
        
        final_video = CompositeVideoClip([bg_video] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        print("🎬 Rendering Cinema-AI Architect Video...")
        # Multi-core ultra-fast render
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="10000k", threads=os.cpu_count() or 4, preset="ultrafast")

        # H. UPLOAD PIPELINE
        Image.fromarray(final_video.get_frame(1.0)).convert("RGB").save("cover.jpg")
        
        try:
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
            print("✅ Instagram Success!")
        except Exception as e: print(f"❌ IG Error: {e}")

        upload_to_youtube("final.mp4", hook_text, data['caption'])

        # I. MEMORY & CLEANUP
        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        for file in media_results:
            if file and os.path.exists(file): os.remove(file)
            
        print("✅ SUCCESS: 100% Automated Faceless Cinema Reel is Live!")

    except Exception as e:
        print(f"❌ Fatal Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
