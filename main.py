import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, urllib.parse
import concurrent.futures
from io import BytesIO

# --- 1. CORE REPAIRS & SECURITY ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance, ImageFilter, ImageDraw, ImageFont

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

GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "Montserrat-Bold.ttf" 

SCIENCE_FEEDS =[
    "https://www.quantamagazine.org/feed/",
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/",
    "https://www.sciencealert.com/feed",
    "https://www.iflscience.com/rss"
]

# --- 2. LINGUISTIC & SYNC UTILS ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = text.replace("Universes", "Universe's").replace("universes", "universe's").replace("ligo", "LIGO").replace("Nasa", "NASA")
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+20%", pitch="-1Hz")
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

def safe_text_clip(txt, fsize, clr, duration, pos, width=800):
    clean_txt = clean_text(txt)
    if not clean_txt: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))
    try:
        return TextClip(clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE, stroke_color='black', stroke_width=6, method='caption', size=(width, None)).set_duration(duration).set_position(pos)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

# ---> RESTORED: THE MISSING HEADER FUNCTION <---
def create_static_header(headline, filename):
    img = Image.new('RGBA', (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try: f_h = ImageFont.truetype(FONT_FILE, 110)
    except: f_h = ImageFont.load_default()
    h_lines = textwrap.wrap(headline.upper(), width=13)
    y = 500 # Safe Zone for IG Grid
    for line in h_lines:
        draw.text((540, y), line, fill="#FFD700", anchor="mm", font=f_h, stroke_width=8, stroke_fill="black")
        y += 125
    img.save(filename)

# --- 3. HYBRID ASSET ENGINE (WITH DSA PARALLEL FIX) ---
def generate_ai_image(prompt, filename):
    print(f"🎨 Generating AI Image: {prompt[:40]}...")
    style = "Cinematic IMAX documentary shot, hyper-realistic, 8k, scientific concept, dark moody lighting, "
    safe_prompt = urllib.parse.quote(style + prompt)
    url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1400&height=2200&nologo=true"
    try:
        res = requests.get(url, timeout=20)
        if res.status_code == 200:
            with open(filename, 'wb') as f: f.write(res.content)
            return True
    except: pass
    return False

def get_best_pexels_video(keyword, headers):
    search_queries =[keyword, " ".join(keyword.split()[:2]), keyword.split()[0] + " cinematic", "galaxy space"]
    for query in search_queries:
        if not query.strip(): continue
        try:
            res = requests.get(f"https://api.pexels.com/v1/videos/search?query={query}&per_page=1&orientation=portrait", headers=headers, timeout=12).json()
            videos = res.get('videos',[])
            if videos and len(videos) > 0:
                files = videos[0].get('video_files',[])
                if files and len(files) > 0:
                    return max(files, key=lambda x: x.get('width', 0))['link']
        except: continue
    return None

def download_media_task(i, scene, headers):
    """DSA: Thread Worker to download assets in parallel O(1) Time"""
    if scene.get('use_ai'):
        if generate_ai_image(scene['kw'], f"m{i}.jpg"): return (i, "img", f"m{i}.jpg")
    v_url = get_best_pexels_video(scene['kw'], headers)
    if v_url:
        try:
            with open(f"m{i}.mp4", 'wb') as f: f.write(requests.get(v_url, timeout=20).content)
            return (i, "vid", f"m{i}.mp4")
        except: pass
    # Ultimate Fallback
    generate_ai_image(f"cinematic {scene['kw']} space", f"m{i}.jpg")
    return (i, "img", f"m{i}.jpg")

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

# --- 4. THE ULTIMATE CURATOR ---
def fetch_feed_task(url):
    try: return feedparser.parse(url).entries[:4]
    except: return[]

def select_viral_topic(posted_links):
    print("📡 Parallel Scouring of science journals...")
    candidates = []
    boring_words =['knee', 'pain', 'exercise', 'diet', 'health', 'cancer', 'syndrome', 'patient']
    
    with concurrent.futures.ThreadPoolExecutor() as executor:
        results = executor.map(fetch_feed_task, SCIENCE_FEEDS)
        for entries in results:
            for e in entries:
                if e.link not in posted_links and not any(w in e.title.lower() for w in boring_words):
                    candidates.append({"title": e.title, "link": e.link, "summary": e.get('summary', '')})
    
    if not candidates: return None
    random.shuffle(candidates)
    candidates = candidates[:20]

    titles_text = "\n".join([f"{i}: {c['title']}" for i, c in enumerate(candidates)])
    prompt = f"You are a viral YouTube Shorts producer. Pick the ONE most shocking, mind-blowing headline for a young audience. Return ONLY the integer number:\n\n{titles_text}"
    
    try:
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        r = requests.post(g_url, json={"contents": [{"parts":[{"text": prompt}]}]}).json()
        idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
        return candidates[idx] if 0 <= idx < len(candidates) else candidates[0]
    except: return candidates[0]

# --- 5. THE HIGH-PERFORMANCE JOB ---
def job():
    print(f"🚀 V47.0 DSA-LIGHTNING ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else[]

    try:
        # A. AGGREGATE
        article = select_viral_topic(posted)
        if not article: 
            print("⏭️ No fresh topics found. Idling."); return
        print(f"🌟 THE WINNING TOPIC: {article['title']}")

        # B. CASCADING AI BRAIN
        models_to_try =["gemini-3.1-pro-preview", "gemini-3.1-flash-lite-preview", "gemini-3-pro-preview", "gemini-2.5-flash"]
        data = None
        prompt = f"""
        Article: '{article['title']}' | Info: '{article['summary']}'
        Task: 60s viral documentary script (150 words). 
        Rules: 1. Explain Like I'm 15. 2. Hook -> Mechanism -> Revelation.
        Return ONLY JSON:
        {{
          "header": "3-word title",
          "scenes":[
            {{"text": "Sentence 1.", "use_ai": false, "kw": "literal keyword"}},
            {{"text": "Sentence 2.", "use_ai": true, "kw": "cinematic prompt"}},
            {{"text": "Sentence 3.", "use_ai": false, "kw": "literal keyword"}},
            {{"text": "Sentence 4.", "use_ai": true, "kw": "cinematic prompt"}},
            {{"text": "Sentence 5.", "use_ai": false, "kw": "literal keyword"}}
          ],
          "caption": "Viral educational caption"
        }}
        """
        
        for m_name in models_to_try:
            print(f"🧠 Connecting to Model: {m_name}...")
            g_url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_name}:generateContent?key={GEMINI_KEY}"
            try:
                r = requests.post(g_url, json={"contents":[{"parts":[{"text": prompt}]}], "safetySettings":[{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}]}, timeout=20).json()
                if 'candidates' in r:
                    data = json.loads(r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', ''))
                    print(f"✅ Brain active using {m_name}.")
                    break
            except: continue
                
        if not data:
            print("⚠️ All AI Models Failed. Using Hard Fallback.")
            h_words = article['title'].split()[:3]
            data = {"header": " ".join(h_words), "scenes":[{"text": f"Did you know about this? {article['title']}.", "use_ai": False, "kw": "space galaxy"}, {"text": "This discovery is completely changing science history.", "use_ai": True, "kw": "nebula explosion cinematic"}, {"text": "Scientists are stunned by the latest data.", "use_ai": False, "kw": "scientist telescope"}, {"text": "Follow for more daily science drops.", "use_ai": False, "kw": "futuristic technology"}], "caption": f"Mind blowing! 🤯\n\n{article['title']}\n\n#science #space #discovery"}

        # C. AUDIO TIMESTAMPS
        full_speech = clean_text(" ".join([s['text'] for s in data['scenes']]))
        print("🎙️ Generating Voice & Timestamps...")
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        if not word_timestamps or len(word_timestamps) == 0:
            print("⚠️ Microsoft API missed timestamps. Activating Synthetic Math...")
            words = full_speech.split()
            total_chars = sum(len(w) for w in words)
            curr = 0
            for w in words:
                dur = (len(w) / total_chars) * audio.duration
                word_timestamps.append({"word": w, "start": curr, "end": curr + dur})
                curr += dur

        # D. DSA PARALLEL FETCHING
        print("⚡ Concurrent Threading: Downloading Assets in Parallel...")
        headers = {"Authorization": PEXELS_KEY}
        media_results = [None] * len(data['scenes'])
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            futures = {executor.submit(download_media_task, i, scene, headers): i for i, scene in enumerate(data['scenes'])}
            for future in concurrent.futures.as_completed(futures):
                idx, m_type, filename = future.result()
                media_results[idx] = (m_type, filename)

        # E. MOTION ASSEMBLE
        media_clips =[]
        words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
        curr_idx = 0
        
        for i, (m_type, filename) in enumerate(media_results):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            start_t = word_timestamps[curr_idx]['start']
            dur = audio.duration - start_t if i == len(data['scenes'])-1 else max(0.5, word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start'] - start_t)
            curr_idx += num_w
            
            if m_type == "img":
                clip = ImageClip(filename).set_duration(dur).resize(lambda t: 1 + 0.12*t)
                clip = clip.set_position(lambda t: (int(-70 + 35*t), 'center')) if i % 2 == 0 else clip.set_position(lambda t: (int(0 - 35*t), 'center'))
            else:
                clip = VideoFileClip(filename).without_audio().resize(height=1920).crop(x_center=540, width=1080).set_duration(dur)

            media_clips.append(clip.crossfadein(0.5).fx(vfx.colorx, 0.65))

        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        # F. KINETIC TEXT & STATIC HEADER
        subs =[]
        for i in range(0, len(word_timestamps), 2):
            chunk = word_timestamps[i:i+2]
            chunk_text = " ".join([w['word'] for w in chunk])
            start_t = chunk[0]['start']
            duration = max(0.1, (chunk[-1]['end'] - start_t) if i + 2 >= len(word_timestamps) else (word_timestamps[i+2]['start'] - start_t))
            s = safe_text_clip(chunk_text, 105, 'white', duration, ('center', 1300))
            subs.append(s.set_start(start_t))
        
        h_txt = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        
        # ----> FUNCTION RESTORED HERE <----
        create_static_header(h_txt, "header.png")
        header_clip = ImageClip("header.png").set_duration(audio.duration).set_position('center')

        # G. RENDER WITH MULTI-CORE OPTIMIZATION
        m_files =[f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.06)
        
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        print(f"🎬 Multi-Core Rendering final.mp4...")
        threads_count = os.cpu_count() or 4
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="12000k", threads=threads_count, preset="ultrafast")

        # H. UPLOAD
        Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")

        if os.path.exists("youtube_token.json"):
            upload_to_youtube("final.mp4", h_txt, data['caption'])

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: Dual-Platform Post Live & Memory Updated!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
