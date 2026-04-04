import requests, json, textwrap, feedparser, ssl, os, random, asyncio, edge_tts, re, platform, sys, urllib.parse, time
from io import BytesIO

# --- 1. CORE REPAIRS & SECURITY ---
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'): PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance, ImageFilter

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
    """Generates ultra-fast neural audio with precise millisecond boundary mapping"""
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
    """Generates the MASSIVE 1-word pop-in animation"""
    clean_txt = clean_text(txt).replace("'", "")
    if not clean_txt or duration <= 0: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))
    try:
        # Stroke width = 4 ensures no black marks inside text
        txt_clip = TextClip(
            clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_FILE,
            stroke_color='black', stroke_width=4, method='label'
        ).set_duration(duration).set_position(pos)
        
        # Pop-In Animation: Scales from 75% to 100% instantly
        pop_speed = 0.08
        start_scale = 0.75
        def pop_anim(t):
            return start_scale + ((1.0 - start_scale) * (t / max(0.01, pop_speed))) if t < pop_speed else 1.0
            
        return txt_clip.resize(pop_anim)
    except: return ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(max(0.1, duration))

# --- 3. 100% STEALTH AI IMAGE GENERATOR (SEQUENTIAL ONLY) ---
def fetch_stealth_ai_image(i, ai_prompt, fallback_keyword):
    print(f"🎨[Scene {i+1}] Stealth Fetching AI Art: '{ai_prompt}'")
    filename = f"scene_{i}.png"
    
    # ADVANCED BROWSER SPOOFING
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Connection": "keep-alive"
    }
    
    # Strip weird characters from the prompt before sending to Pollinations
    safe_prompt = re.sub(r'[^a-zA-Z0-9 \.,]', '', ai_prompt)
    enhanced_prompt = f"{safe_prompt}, highly detailed, 8k resolution, cinematic lighting, hyper-realistic vertical documentary photography"
    encoded_prompt = urllib.parse.quote(enhanced_prompt)
    
    # The random seed forces Pollinations to generate a fresh image, bypassing their cache blocks
    url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?width=1080&height=1920&nologo=true&seed={random.randint(1,99999)}"
    
    # PROGRESSIVE DELAY RETRY LOGIC
    for attempt in range(3):
        try:
            print(f"   ↳ ⏳ Attempt {attempt + 1}...")
            res = requests.get(url, headers=headers, timeout=25)
            
            # Verify we got an actual image and not a Cloudflare HTML block page
            if res.status_code == 200 and 'image' in res.headers.get('content-type', '').lower():
                img = Image.open(BytesIO(res.content)).convert("RGBA")
                # Darken image to make white/yellow subtitles pop
                img = ImageEnhance.Brightness(img).enhance(0.4) 
                img.save(filename, "PNG")
                print(f"   ↳ ✅ Success: Perfect AI Image Downloaded!")
                return filename
            else:
                print(f"   ↳ ⚠️ Cloudflare block detected. Waiting {5 * (attempt + 1)} seconds...")
                time.sleep(5 * (attempt + 1))
        except Exception as e: 
            print(f"   ↳ ⚠️ Network Timeout. Waiting...")
            time.sleep(5 * (attempt + 1))
            
    # IRONCLAD FALLBACK: Pexels 4K Photo (If Pollinations servers are completely down)
    print(f"   ↳ ❌ AI Blocked. Switching to Pexels 4K Photo Fallback for '{fallback_keyword}'...")
    try:
        p_headers = {"Authorization": PEXELS_KEY}
        p_url = f"https://api.pexels.com/v1/search?query={fallback_keyword}&per_page=1&orientation=portrait"
        p_res = requests.get(p_url, headers=p_headers, timeout=10).json()
        if p_res.get('photos'):
            img_url = p_res['photos'][0]['src']['large2x']
            img = Image.open(BytesIO(requests.get(img_url).content)).convert("RGBA").resize((1080, 1920))
            img = ImageEnhance.Brightness(img).enhance(0.4)
            img.save(filename, "PNG")
            print("   ↳ ✅ Success: Pexels Photo acquired.")
            return filename
    except: pass

    # ULTIMATE FAILSAFE (Never crash)
    print("   ↳ ⚠️ Using Dark Background Failsafe.")
    img = Image.new('RGB', (1080, 1920), (15, 15, 20))
    img.save(filename, "PNG")
    return filename

# --- 4. YOUTUBE UPLOADER ---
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

# --- 5. THE VIRAL CURATOR & ANALYST ---
def get_ai_optimization_rule():
    print("📊 AI ANALYST: Checking past performance...")
    if not os.path.exists("history.json") or not os.path.exists("youtube_token.json"): 
        return "Start with an aggressive, mind-bending question."
    try:
        with open("history.json", "r") as f: history = json.load(f)
        if not history: return "Start with an aggressive, mind-bending question."
        
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        youtube = build('youtube', 'v3', credentials=creds)
        analysis_data = "Past performance:\n"
        for post in history[-3:]:
            if not post.get('yt_id'): continue
            req = youtube.videos().list(part="statistics", id=post['yt_id']).execute()
            views = req['items'][0]['statistics']['viewCount'] if req['items'] else 0
            analysis_data += f"- Hook: '{post['hook']}' -> Views: {views}\n"

        prompt = f"Analyze this YouTube data:\n{analysis_data}\nReturn ONLY ONE SENTENCE: A new 'Golden Rule' for today's video hook to maximize retention."
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}", json={"contents": [{"parts": [{"text": prompt}]}]}).json()
        rule = r['candidates'][0]['content']['parts'][0]['text'].strip()
        print(f"📈 AI ANALYST RULE: {rule}")
        return rule
    except: return "Use a highly controversial science hook."

def select_viral_topic(posted_links):
    print("📡 Scouring global journals for high-signal science...")
    candidates =[]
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
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}", json={"contents": [{"parts":[{"text": prompt}]}]}).json()
        idx = int(re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']).group())
        return candidates[idx] if 0 <= idx < len(candidates) else candidates[0]
    except: return candidates[0]

# --- 6. THE AI-CINEMA MASTER JOB ---
def job():
    print(f"🚀 V110.0 STEALTH-SEQUENTIAL ENGINE STARTING...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else[]
    history = json.load(open("history.json", "r")) if os.path.exists("history.json") else[]

    try:
        article = select_viral_topic(posted)
        if not article: return
        print(f"🌟 WINNING TOPIC: {article['title']}")

        golden_rule = get_ai_optimization_rule()

        # A. DYNAMIC NARRATIVE ARCHITECT
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        prompt = f"""
        Article: '{article['title']}'. Info: '{article['summary']}'
        Task: Create a highly-dense script for a 60s viral video.
        CRITICAL RULE FROM ANALYTICS: {golden_rule}
        Rules: 
        1. DYNAMIC LENGTH: Exactly 8 to 12 sentences. High-energy. Max 15 words per sentence.
        2. VISUAL PROMPTS: Write a photorealistic AI Image prompt for EACH sentence. 
           - STRICT: NO HUMANS. NO FACES. Focus on space, macro science, or environments.
        3. FALLBACK KW: A literal 1-2 word physical noun for stock search (e.g. 'DNA', 'microscope').
        Return ONLY JSON:
        {{
          "header": "3-word shocking title",
          "scenes":[
            {{"text": "Sentence 1 hook.", "ai_prompt": "visual prompt", "fallback_kw": "noun"}}
          ],
          "caption": "Viral caption",
          "pinned_comment": "Thought-provoking question"
        }}
        """
        r = requests.post(g_url, json={"contents": [{"parts":[{"text": prompt}]}], "safetySettings":[{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"}]}, timeout=20).json()
        raw_json = r['candidates'][0]['content']['parts'][0]['text'].strip().replace('```json', '').replace('```', '')
        data = json.loads(raw_json)

        # B. AUDIO & 0.2s BREATHING GAP SYNC
        full_speech = " ".join([clean_text(s['text']) + "." for s in data['scenes']])
        print("🎙️ Generating Neural Voice & Sync Data...")
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        audio = AudioFileClip("voice.mp3")

        # Fallback if timestamps fail
        if not word_timestamps:
            words = full_speech.split(); total_chars = sum(len(w) for w in words); curr_t = 0
            for w in words:
                dur = (len(w) / max(1, total_chars)) * audio.duration
                word_timestamps.append({"word": w, "start": curr_t, "end": curr_t + dur}); curr_t += dur

        # C. STRICTLY SEQUENTIAL IMAGE FETCHING (Anti-DDoS)
        print(f"⚡ SEQUENTIAL MODE: Fetching {len(data['scenes'])} AI Artworks safely...")
        media_results =[]
        for i, scene in enumerate(data['scenes']):
            img_file = fetch_stealth_ai_image(i, scene['ai_prompt'], scene['fallback_kw'])
            media_results.append(img_file)
            
            # HARD 5-SECOND PAUSE BETWEEN REQUESTS (Do not remove this!)
            if i < len(data['scenes']) - 1:
                print("   ↳ ⏸️ Pausing for 5 seconds to prevent rate limits...")
                time.sleep(5) 

        # D. ADVANCED KEN BURNS SCENE ASSEMBLY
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
                img_clip = ImageClip(filename).set_duration(dur).resize(height=1920).crop(x_center=540, width=1080).fx(vfx.colorx, 0.6)
                zoom_dir = 1 if i % 2 == 0 else -1
                if zoom_dir == 1: img_clip = img_clip.resize(lambda t: 1 + 0.03*t)
                else: img_clip = img_clip.resize(lambda t: 1.15 - 0.03*t)
                media_clips.append(img_clip.crossfadein(0.3))
            else:
                media_clips.append(ColorClip(size=(1080, 1920), color=(15, 15, 20)).set_duration(dur))

        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        # E. THE 2.5s THUMBNAIL HOOK MODULE
        hook_text = " ".join(data['header']) if isinstance(data['header'], list) else str(data['header'])
        try:
            hook_clip = TextClip(
                hook_text.upper(), fontsize=130, color='#FFD700', font=FONT_FILE, 
                stroke_color='black', stroke_width=4, method='caption', size=(900, None)
            ).set_duration(2.5).set_position(('center', 450)).crossfadeout(0.3)
        except: hook_clip = ColorClip(size=(1,1), color=(0,0,0)).set_opacity(0).set_duration(2.5)

        # F. KINETIC TEXT (1-WORD POP ANIMATION)
        subs =[hook_clip]
        FILLER_WORDS =['THE', 'IS', 'AT', 'WHICH', 'ON', 'IN', 'A', 'AN', 'OF', 'TO', 'AND', 'BUT', 'FOR', 'WITH', 'ARE', 'IT', 'THIS', 'THAT', 'AS', 'BY', 'BE', 'WAS', 'OR', 'IF']
        
        for idx, w_info in enumerate(word_timestamps):
            word = w_info['word'].upper()
            start_t = w_info['start']
            dur = (word_timestamps[idx+1]['start'] - start_t) if idx + 1 < len(word_timestamps) else (audio.duration - start_t)

            clr = '#E0E0E0' if word in FILLER_WORDS else 'white'
            fsize = 115 if word in FILLER_WORDS else 135
            
            s = pop_text_clip(word, fsize, clr, dur, ('center', 1250)).set_start(start_t)
            subs.append(s)

        # G. MIX & RENDER
        m_files =[f for f in os.listdir("music") if f.endswith(".mp3")]
        bg_m = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=audio.duration).volumex(0.06).audio_fadein(2.0)
        
        final_video = CompositeVideoClip([bg_video, header_clip] + subs).set_audio(CompositeAudioClip([audio, bg_m]))
        print("🎬 Rendering Cinema-AI Architect Video...")
        # Since images are fetched sequentially, we make up time here by using all CPU cores for the final render
        final_video.write_videofile("final.mp4", fps=24, codec="libx264", bitrate="10000k", threads=os.cpu_count() or 4, preset="ultrafast")

        # H. UPLOAD PIPELINE
        Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save("cover.jpg")
        
        yt_id = ""
        if os.path.exists("youtube_token.json"):
            try:
                creds = Credentials.from_authorized_user_file('youtube_token.json')
                youtube = build('youtube', 'v3', credentials=creds)
                req = youtube.videos().insert(part='snippet,status', body={'snippet': {'title': hook_text.upper()[:100], 'description': data['caption'] + "\n#shorts #science", 'categoryId': '28'}, 'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}}, media_body=MediaFileUpload("final.mp4", chunksize=-1, resumable=True)).execute()
                yt_id = req.get('id', '')
                print("✅ YT Upload Success!")
            except Exception as e: print(f"❌ YT Error: {e}")

        try:
            cl = Client()
            if os.path.exists("session.json"): cl.load_settings("session.json")
            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")
            media = cl.clip_upload("final.mp4", caption=data['caption'], thumbnail="cover.jpg")
            
            # AUTO-COMMENT FOR ALGORITHM BOOST
            time.sleep(5)
            cl.media_comment(media.pk, f"👇 {data.get('pinned_comment', 'What do you think?')}")
            print("✅ Instagram Success & Comment Posted!")
        except Exception as e: print(f"❌ IG Error: {e}")

        # UPDATE MEMORY
        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        history.append({"title": article['title'], "hook": data['scenes'][0]['text'], "yt_id": yt_id})
        with open("history.json", "w") as f: json.dump(history, f, indent=4)

        # CLEANUP
        for file in media_results:
            if file and os.path.exists(file): os.remove(file)

        print("✅ SUCCESS: 100% Contextual Pro Reel Live!")

    except Exception as e:
        print(f"❌ Fatal Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    job()
