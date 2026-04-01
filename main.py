import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
import concurrent.futures
from io import BytesIO

# --- 1. CORE REPAIRS ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance, ImageFilter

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
FONT_FILE = "Montserrat-Bold.ttf" # Must be a thick, bold font

SCIENCE_FEEDS =[
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://www.quantamagazine.org/feed/",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/",
    "https://www.sciencealert.com/feed"
]

# --- 2. LINGUISTIC & EXACT 1-WORD SYNC UTILS ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    # +25% speed is required for the fast Audi-style pacing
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

def kinetic_text_clip(txt, fsize, clr, duration, pos='center'):
    """Generates the MASSIVE, centered 1-word pop style"""
    clean_txt = clean_text(txt)
    if not clean_txt or duration <= 0: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))
    try:
        return TextClip(
            clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=10, method='caption', size=(950, None)
        ).set_duration(duration).set_position(pos)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

# --- 3. RAPID B-ROLL ENGINE (HARD CUTS) ---
def get_best_pexels_video(keyword, headers):
    search_queries =[keyword, " ".join(keyword.split()[:2]), "science lab", "space galaxy"]
    for query in search_queries:
        if not query.strip(): continue
        try:
            res = requests.get(f"https://api.pexels.com/v1/videos/search?query={query}&per_page=1&orientation=portrait", headers=headers, timeout=10).json()
            videos = res.get('videos',[])
            if videos and len(videos) > 0:
                files = videos[0].get('video_files',[])
                if files and len(files) > 0:
                    return max(files, key=lambda x: x.get('width', 0))['link']
        except: continue
    return "https://videos.pexels.com/video-files/853889/853889-hd_1080_1920_25fps.mp4"

def download_media_task(i, keyword, headers):
    v_url = get_best_pexels_video(keyword, headers)
    if v_url:
        try:
            with open(f"v{i}.mp4", 'wb') as f: f.write(requests.get(v_url, timeout=15).content)
            return (i, True, f"v{i}.mp4")
        except: pass
    return (i, False, None)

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

# --- 5. THE KINETIC MASTER JOB ---
def job():
    print(f"🚀 V50.1 PURE KINETIC ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else[]

    try:
        article = select_viral_topic(posted)
        if not article: return
        print(f"🌟 THE WINNING TOPIC: {article['title']}")

        # A. GEMINI BRAIN (RAPID 10-SCENE HOOK FORMAT)
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Article: '{article['title']}'. Info: '{article['summary']}'
        Task: Create a fast-paced 60s viral script (~140 words).
        Rules: 
        1. Start with a hook: 'Have you ever wondered...' or 'What if I told you...'
        2. Break the script into exactly 10 RAPID SCENES.
        3. 'kw' must be a simple physical noun (e.g., 'galaxy', 'scientist', 'laser').
        Return ONLY JSON:
        {{
          "header": "3-word title",
          "scenes":[
            {{"text": "Hook sentence.", "kw": "literal keyword"}},
            {{"text": "Fast detail.", "kw": "literal keyword"}},
            {{"text": "More detail.", "kw": "literal keyword"}},
            {{"text": "More detail.", "kw": "literal keyword"}},
            {{"text": "More detail.", "kw": "literal keyword"}},
            {{"text": "More detail.", "kw": "literal keyword"}},
            {{"text": "More detail.", "kw": "literal keyword"}},
            {{"text": "More detail.", "kw": "literal keyword"}},
            {{"text": "More detail.", "kw": "literal keyword"}},
            {{"text": "Conclusion.", "kw": "literal keyword"}}
          ],
          "caption": "Viral caption #shorts #science"
        }}
        """
        payload = {"contents": [{"parts":[{"text": prompt}]}], "safetySettings":[{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}]}
        
        try:
            r = requests.post(g_url, json=payload, timeout=20).json()
            raw_json = r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', '')
            data = json.loads(raw_json)
        except:
            print("⚠️ API Blocked. Using Kinetic Fallback.")
            h_words = article['title'].split()[:3]
            data = {"header": " ".join(h_words), "scenes": [{"text": f"Have you ever wondered about {h_words[0]}?", "kw": "space galaxy"}, {"text": "Scientists just made a terrifying discovery.", "kw": "scientist lab"}, {"text": "This changes everything we know.", "kw": "nebula explosion"}, {"text": "The data is absolutely mind blowing.", "kw": "computer data"}, {"text": "Make sure you share this.", "kw": "earth space"}, {"text": "Subscribe for more secrets.", "kw": "futuristic technology"}], "caption": f"Mind blowing! 🤯\n\n{article['title']}\n\n#science #space"}

        # B. AUDIO & 1-WORD SYNC
        full_speech = " ".join([clean_text(s['text']) for s in data['scenes']])
        print("🎙️ Generating High-Speed Neural Voice & Timestamps...")
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        if not word_timestamps:
            words = full_speech.split(); total_c = sum(len(w) for w in words); curr = 0
            for w in words:
                d = (len(w) / total_c) * audio.duration
                word_timestamps.append({"word": w, "start": curr, "end": curr + d}); curr += d

        # C. PARALLEL VIDEO DOWNLOADS (HARD CUTS)
        print("⚡ Concurrent Threading: Downloading Rapid B-Rolls...")
        headers = {"Authorization": PEXELS_KEY}
        media_results = [None] * len(data['scenes'])
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            futures = {executor.submit(download_media_task, i, scene['kw'], headers): i for i, scene in enumerate(data['scenes'])}
            for future in concurrent.futures.as_completed(futures):
                idx, success, filename = future.result()
                if success: media_results[idx] = filename

        # D. RAPID HARD-CUT SCENES
        media_clips =[]
        words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
        curr_idx = 0
        
        for i, filename in enumerate(media_results):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            start_t = word_timestamps[curr_idx]['start']
            dur = audio.duration - start_t if i == len(data['scenes'])-1 else max(0.1, word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start'] - start_t)
            curr_idx += num_w
            
            if filename and os.path.exists(filename):
                # NO CROSSFADE! Hard cuts only.
                v_clip = VideoFileClip(filename).without_audio().resize(height=1920).crop(x_center=540, width=1080).set_duration(dur)
                # Heavy darkening (0.35) so the yellow text explodes off the screen
                v_clip = v_clip.fx(vfx.colorx, 0.35) 
                media_clips.append(v_clip)
            else:
                media_clips.append(ColorClip(size=(1080, 1920), color=(15, 15, 20)).set_duration(dur))

        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        # E. THE AUDI-STYLE 1-WORD POP ENGINE (FIXED FUNCTION CALL)
        subs =[]
        filler_words =['THE', 'IS', 'AT', 'WHICH', 'ON', 'IN', 'A', 'AN', 'OF', 'TO', 'AND', 'BUT', 'FOR', 'WITH', 'ARE', 'IT', 'THIS', 'THAT', 'AS', 'BY', 'BE', 'WAS', 'OR', 'IF']
        
        for idx, w_info in enumerate(word_timestamps):
            word = w_info['word'].upper()
            start_t = w_info['start']
            
            if idx + 1 < len(word_timestamps):
                dur = word_timestamps[idx+1]['start'] - start_t
            else:
                dur = audio.duration - start_t

            clr = 'white' if word in filler_words else '#FFD700' 
            
            # FIXED: Calls kinetic_text_clip with massive 140 font
            s = kinetic_text_clip(word, 140, clr, dur, 'center')
            s = s.set_start(start_t).resize(lambda t: 1 + 0.05*t) 
            subs.append(s)

        # F. MIX & RENDER
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.12)
        
        final_video = CompositeVideoClip([bg_video] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        print("🎬 Rendering Kinetic Fast-Cut Video...")
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="10000k", threads=os.cpu_count() or 4, preset="ultrafast")

        # G. DUAL UPLOAD
        Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        title_str = " ".join(data['header']) if isinstance(data['header'], list) else str(data['header'])
        
        try:
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
            print("✅ Instagram Success!")
        except Exception as e: print(f"❌ IG Error: {e}")

        if os.path.exists("youtube_token.json"):
            upload_to_youtube("final.mp4", title_str, data['caption'])

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: Kinetic Reel Live!")

    except Exception as e:
        print(f"❌ Fatal Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
