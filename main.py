import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys
import concurrent.futures
from io import BytesIO

# --- 1. CORE REPAIRS & SECURITY ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance

ssl._create_default_https_context = ssl._create_unverified_context
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, CompositeVideoClip, vfx, TextClip, ColorClip
from moviepy.config import change_settings
from instagrapi import Client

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
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://phys.org/rss-feed/",
    "https://www.space.com/feeds/all",
    "https://bigthink.com/feed/"
]

# --- 2. LINGUISTIC & EXACT SYNC UTILS ---
def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = text.replace("Universes", "Universe's").replace("universes", "universe's")
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

async def generate_perfect_sync_audio(text):
    """Generates audio AND exact millisecond timestamps for perfect subtitle sync"""
    # Slowed down to +12% for better understanding and retention
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural", rate="+12%", pitch="-1Hz")
    word_timestamps =[]
    with open("voice.mp3", "wb") as file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                file.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start_sec = chunk["offset"] / 10000000.0
                dur_sec = chunk["duration"] / 10000000.0
                word_timestamps.append({"word": chunk["text"], "start": start_sec, "end": start_sec + dur_sec})
    return word_timestamps

def safe_text_clip(txt, fsize, clr, duration, pos, width=850):
    if not txt.strip() or duration <= 0: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))
    try:
        return TextClip(txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE, stroke_color='black', stroke_width=6, method='caption', size=(width, None)).set_duration(duration).set_position(pos)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

# --- 3. THE "IDIOT-PROOF" PEXELS FETCHER ---
def get_best_pexels_video(keyword, headers):
    # We force Pexels to look for space/science if the keyword fails
    search_queries =[
        keyword, 
        f"{keyword} space", 
        "galaxy cinematic", 
        "deep space"
    ]
    for query in search_queries:
        if not query.strip(): continue
        try:
            res = requests.get(f"https://api.pexels.com/v1/videos/search?query={query}&per_page=1&orientation=portrait", headers=headers, timeout=10).json()
            videos = res.get('videos', [])
            if videos and videos[0].get('video_files'):
                v_files = videos[0]['video_files']
                if len(v_files) > 0:
                    print(f"🎥 Found Context Video: '{query}'")
                    return max(v_files, key=lambda x: x.get('width', 0))['link']
        except: continue
    return "https://videos.pexels.com/video-files/853889/853889-hd_1080_1920_25fps.mp4" # Fallback nebula

# --- 4. THE VIRAL CURATOR ---
def select_viral_topic(posted_links):
    print("📡 Scouring for the best science topic...")
    candidates = []
    boring_words =['knee', 'pain', 'exercise', 'diet', 'health', 'cancer', 'syndrome']
    
    for url in SCIENCE_FEEDS:
        try:
            feed = feedparser.parse(url)
            for e in feed.entries[:3]:
                if e.link not in posted_links and not any(w in e.title.lower() for w in boring_words):
                    candidates.append({"title": e.title, "link": e.link, "summary": e.get('summary', '')})
        except: continue
    
    if not candidates: return None
    random.shuffle(candidates)
    
    titles_text = "\n".join([f"{i}: {c['title']}" for i, c in enumerate(candidates[:15])])
    prompt = f"Pick the ONE most mind-blowing Space or Physics headline. Return ONLY the integer number:\n\n{titles_text}"
    
    try:
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        r = requests.post(g_url, json={"contents": [{"parts":[{"text": prompt}]}]}).json()
        idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
        return candidates[idx] if 0 <= idx < len(candidates) else candidates[0]
    except: return candidates[0]

# --- 5. THE MASTER JOB ---
def job():
    print(f"🚀 V34.0 PERFECT-FLOW ENGINE: STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else[]

    try:
        article = select_viral_topic(posted)
        if not article: 
            print("⏭️ No fresh topics found. Idling."); return
        print(f"🌟 THE WINNING TOPIC: {article['title']}")

        # A. GEMINI BRAIN (STRICT VISUAL RULES)
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Fact: '{article['title']}'. Summary: '{article['summary']}'
        Create a 60s viral documentary script.
        CRITICAL VISUAL RULES: 'kw' MUST BE A SINGLE, BASIC PHYSICAL OBJECT (e.g., 'galaxy', 'planet', 'stars', 'telescope', 'astronaut'). NO abstract concepts. NO actions.
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "scenes":[
            {{"text": "Sentence 1 hook.", "kw": "1 literal word"}},
            {{"text": "Sentence 2 detail.", "kw": "1 literal word"}},
            {{"text": "Sentence 3 data.", "kw": "1 literal word"}},
            {{"text": "Sentence 4 impact.", "kw": "1 literal word"}},
            {{"text": "Sentence 5 conclusion.", "kw": "1 literal word"}}
          ],
          "caption": "Viral caption #shorts #science"
        }}
        """
        r = requests.post(g_url, json={"contents": [{"parts":[{"text": prompt}]}]}).json()
        raw_json = r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', '')
        data = json.loads(raw_json)

        # B. AUDIO & TIMESTAMPS (WITH FORCED PAUSES)
        # We add " ... " between scenes so the AI takes a natural breath
        full_speech = " ... ".join([clean_text(s['text']) for s in data['scenes']])
        print("🎙️ Generating Neural Voice & Timestamps...")
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        # Fallback if timestamps fail
        if not word_timestamps:
            print("⚠️ Microsoft API missed timestamps. Activating Synthetic Sync...")
            words = full_speech.replace("...", "").split()
            total_chars = sum(len(w) for w in words)
            curr_t = 0
            for w in words:
                dur = (len(w) / total_chars) * audio.duration
                word_timestamps.append({"word": w, "start": curr_t, "end": curr_t + dur})
                curr_t += dur

        # C. KINETIC SUBTITLES (Gap-Filling Logic)
        subs =[]
        for i in range(0, len(word_timestamps), 2):
            chunk = word_timestamps[i:i+2]
            chunk_text = " ".join([w['word'] for w in chunk])
            start_t = chunk[0]['start']
            
            # Stretch the duration of the text to cover the silence before the next word
            if i + 2 < len(word_timestamps):
                duration = word_timestamps[i+2]['start'] - start_t
            else:
                duration = audio.duration - start_t

            s = safe_text_clip(chunk_text, 105, 'white', duration, ('center', 1300))
            subs.append(s.set_start(start_t))

        # D. CONTEXTUAL BACKGROUND TIMING
        print("🎥 Fetching Contextual HD Assets...")
        headers = {"Authorization": PEXELS_KEY}
        video_clips =[]
        
        # Remove the "..." from counting words per scene
        words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
        current_word_idx = 0
        
        for i, scene in enumerate(data['scenes']):
            num_words = words_per_scene[i]
            if current_word_idx >= len(word_timestamps): break 
            
            scene_start = word_timestamps[current_word_idx]['start']
            
            if i == len(data['scenes']) - 1:
                scene_dur = audio.duration - scene_start
            else:
                next_start_idx = min(current_word_idx + num_words, len(word_timestamps) - 1)
                scene_dur = max(0.5, word_timestamps[next_start_idx]['start'] - scene_start)
            
            current_word_idx += num_words
            
            v_url = get_best_pexels_video(scene['kw'], headers)
            with open(f"v{i}.mp4", 'wb') as f: f.write(requests.get(v_url, timeout=15).content)
            
            v_clip = VideoFileClip(f"v{i}.mp4").without_audio().resize(height=1920).crop(x_center=540, width=1080).set_duration(scene_dur).crossfadein(0.4)
            v_clip = v_clip.fx(vfx.colorx, 0.60) # Darken for contrast
            video_clips.append(v_clip)

        bg_video = concatenate_videoclips(video_clips, method="compose")
        
        # E. STATIC HEADER
        h_txt = " ".join(data['header']) if isinstance(data['header'], list) else data['header']
        header_clip = safe_text_clip(h_txt, 110, '#FFD700', audio.duration, ('center', 500))

        # F. MIX & RENDER
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.06)
        
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        print("🎬 Rendering Cinematic Video...")
        threads_count = os.cpu_count() or 4
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="12000k", threads=threads_count, preset="ultrafast")

        # G. UPLOAD
        Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
        print("✅ Instagram Success!")

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: Post Live & Memory Updated!")

        # --- YOUTUBE UPLOAD (RESTORED) ---
        if os.path.exists("youtube_token.json"):
            upload_to_youtube("final.mp4", h_txt, data['caption'])
        else:
            print("⏭️ youtube_token.json not found! Skipping YouTube.")

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: Dual-Platform Post Live & Memory Updated!")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
