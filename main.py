import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
from io import BytesIO

# --- 1. CORE REPAIRS ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance, ImageFilter

ssl._create_default_https_context = ssl._create_unverified_context
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip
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
    "https://bigthink.com/feed/",
    "https://www.iflscience.com/rss",
    "https://www.sciencealert.com/feed"
    "https://www.quantamagazine.org/feed/",
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://phys.org/rss-feed/",
    

def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = text.replace("Universes", "Universe's").replace("universes", "universe's")
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

# --- 2. EXACT MILLISECOND SYNC ENGINE ---
async def generate_perfect_sync_audio(text):
    """Generates audio AND exact millisecond timestamps for every word"""
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+20%", pitch="-1Hz")
    
    word_timestamps =[]
    with open("voice.mp3", "wb") as file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                file.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                # edge-tts returns time in 100-nanosecond ticks. Divide by 10,000,000 to get seconds.
                start_sec = chunk["offset"] / 10000000.0
                dur_sec = chunk["duration"] / 10000000.0
                word_timestamps.append({
                    "word": chunk["text"],
                    "start": start_sec,
                    "end": start_sec + dur_sec
                })
    return word_timestamps

def safe_text_clip(txt, fsize, clr, duration, pos, width=850):
    if not txt.strip(): return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(duration)
    try:
        return TextClip(
            txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=6, method='caption', size=(width, None)
        ).set_duration(duration).set_position(pos)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(duration)

# --- 3. THE VIRAL CURATOR ---
def select_best_topic(posted_links):
    print("📡 Scouring for high-signal science...")
    candidates = []
    boring =['knee', 'pain', 'exercise', 'diet', 'health', 'benefit', 'hospital', 'patient']
    for url in SCIENCE_FEEDS:
        try:
            for entry in feedparser.parse(url).entries[:3]:
                if entry.link not in posted_links and not any(w in entry.title.lower() for w in boring):
                    candidates.append({"title": entry.title, "link": entry.link, "summary": entry.get('summary', '')})
        except: continue
    
    if not candidates: return None
    titles = "\n".join([f"{i}: {c['title']}" for i, c in enumerate(candidates[:15])])
    prompt = f"Pick the ONE most mind-blowing science headline. Return ONLY the number:\n{titles}"
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}", json={"contents": [{"parts":[{"text": prompt}]}]}).json()
        idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
        return candidates[idx]
    except: return random.choice(candidates)

# --- 4. THE MASTER JOB ---
def job():
    print(f"🚀 V28.0 PERFECT-SYNC ENGINE: STARTING...")
    if os.path.exists("posted.txt"):
        with open("posted.txt", "r") as f: posted = f.read().splitlines()
    else: posted =[]

    try:
        article = select_best_topic(posted)
        if not article: return
        print(f"🌟 TOPIC: {article['title']}")

        # A. GEMINI (LITERAL VISUAL MAPPING)
        prompt = f"""
        Fact: '{article['title']}' | Context: '{article['summary']}'
        Task: Create a 60-second viral documentary script. 
        RULES:
        1. Script: ~140 words. Explain the 'How' and 'Why'. 
        2. Visuals (kw): MUST BE A LITERAL, BASIC NOUN (e.g., 'galaxy', 'sun', 'moon', 'microscope', 'robot', 'telescope'). NO abstract concepts. NO actions.
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "scenes":[
            {{"text": "Sentence 1.", "kw": "literal noun 1"}},
            {{"text": "Sentence 2.", "kw": "literal noun 2"}},
            {{"text": "Sentence 3.", "kw": "literal noun 3"}},
            {{"text": "Sentence 4.", "kw": "literal noun 4"}},
            {{"text": "Sentence 5.", "kw": "literal noun 5"}}
          ],
          "caption": "Viral caption"
        }}
        """
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}", json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        data = json.loads(r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', ''))

        # B. 100% PERFECT AUDIO SYNC
        full_speech = clean_text(" ".join([s['text'] for s in data['scenes']]))
        print("🎙️ Generating Neural Voice & Extracting Timestamps...")
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        # C. KINETIC SUBTITLES (Grouped by exactly 2 words)
        subs = []
        chunked_words =[]
        for i in range(0, len(word_timestamps), 2):
            chunk = word_timestamps[i:i+2]
            chunk_text = " ".join([w['word'] for w in chunk])
            start_t = chunk[0]['start']
            end_t = chunk[-1]['end']
            duration = end_t - start_t
            
            # If there is a massive pause (like a period), extend the duration slightly to fill the gap
            if i + 2 < len(word_timestamps):
                next_start = word_timestamps[i+2]['start']
                duration = next_start - start_t

            s = safe_text_clip(chunk_text, 105, 'white', duration, ('center', 1300))
            subs.append(s.set_start(start_t))

        # D. PERFECT BACKGROUND TIMING
        print("🎥 Fetching Contextual HD Assets...")
        headers = {"Authorization": PEXELS_KEY}
        video_clips =[]
        
        # Calculate exactly how long each scene should be based on word timestamps
        words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
        
        current_word_idx = 0
        for i, scene in enumerate(data['scenes']):
            num_words = words_per_scene[i]
            
            # Find exact start and end time of this specific scene
            if current_word_idx < len(word_timestamps):
                scene_start = word_timestamps[current_word_idx]['start']
                end_idx = min(current_word_idx + num_words - 1, len(word_timestamps) - 1)
                scene_end = word_timestamps[end_idx]['end']
                
                # If it's the last scene, make it stretch to the end of the audio
                if i == len(data['scenes']) - 1:
                    scene_dur = audio.duration - scene_start
                else:
                    # Stretch to the start of the next scene to fill silences
                    next_start_idx = min(current_word_idx + num_words, len(word_timestamps) - 1)
                    scene_dur = word_timestamps[next_start_idx]['start'] - scene_start
                
                current_word_idx += num_words
                
                # Fetch Literal Video
                p_res = requests.get(f"https://api.pexels.com/v1/videos/search?query={scene['kw']}&per_page=1&orientation=portrait", headers=headers).json()
                if p_res.get('videos'):
                    v_url = max(p_res['videos'][0]['video_files'], key=lambda x: x['width'])['link']
                    with open(f"v{i}.mp4", 'wb') as f: f.write(requests.get(v_url).content)
                    v_clip = VideoFileClip(f"v{i}.mp4").without_audio().resize(height=1920).crop(x_center=540, width=1080).set_duration(scene_dur).crossfadein(0.4)
                    v_clip = v_clip.fx(vfx.colorx, 0.65) # Darken for contrast
                    video_clips.append(v_clip)

        bg_video = concatenate_videoclips(video_clips, method="compose")
        
        # E. STATIC HEADER
        h_txt = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        header_clip = safe_text_clip(h_txt, 110, '#FFD700', audio.duration, ('center', 500))

        # F. MIX & RENDER
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.06)
        
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        print("🎬 Rendering Flawless Sync Video...")
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="12000k")

        # G. THUMBNAIL & UPLOAD
        Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")

        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
        
        if os.path.exists("youtube_token.json"):
            creds = Credentials.from_authorized_user_file('youtube_token.json')
            youtube = build('youtube', 'v3', credentials=creds)
            request_body = {'snippet': {'title': h_txt.upper()[:100], 'description': data['caption'], 'categoryId': '28'}, 'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}}
            youtube.videos().insert(part='snippet,status', body=request_body, media_body=MediaFileUpload("final.mp4", chunksize=-1, resumable=True)).execute()

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: The Perfect Sync Reel is Live!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
