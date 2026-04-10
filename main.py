import requests
import json
import textwrap
import feedparser
import ssl
import os
import random
import asyncio
import edge_tts
import re
import platform
import sys
import urllib.parse
import time
import glob
from io import BytesIO
from contextlib import contextmanager

import numpy as np
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from PIL import Image, ImageEnhance, ImageFilter

ssl._create_default_https_context = ssl._create_unverified_context

from moviepy.editor import (
    VideoFileClip, AudioFileClip, concatenate_videoclips,
    concatenate_audioclips, CompositeAudioClip, CompositeVideoClip,
    vfx, TextClip, ColorClip, ImageClip
)
from moviepy.config import change_settings
from instagrapi import Client
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

# --- PLATFORM CONFIG ---
if platform.system() == "Windows":
    change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})
else:
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})

# --- SECRETS & GLOBALS ---
GEMINI_KEY = os.getenv("GEMINI_KEY")
PEXELS_KEY = os.getenv("PEXELS_KEY")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")

FONT_FILE = "Montserrat-Bold.ttf"
FONT_TO_USE = FONT_FILE if os.path.exists(FONT_FILE) else "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

SCIENCE_FEEDS = [
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://www.quantamagazine.org/feed/",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/",
    "https://www.iflscience.com/rss"
]

# --- UTILITY FUNCTIONS ---
def clean_text(text):
    """Clean text for TTS and display."""
    if not text:
        return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = text.replace("Universes", "Universe's").replace("universes", "universe's")
    text = re.sub(r"[^a-zA-Z0-9 .,!?']", '', text)
    return " ".join(text.split()).strip()

def get_event_loop():
    """Get or create event loop safely."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            raise RuntimeError("Event loop is closed")
        return loop
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        return loop


# --- ROBUST API HELPER (EXPONENTIAL BACKOFF) ---
def ask_gemini_with_retry(prompt_text, config=None):
    """Safely calls Gemini API, auto-retries on rate limits with exponential backoff."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={GEMINI_KEY}"
    payload = {"contents": [{"parts": [{"text": prompt_text}]}]}
    if config:
        payload["generationConfig"] = config

    max_attempts = 4
    for attempt in range(max_attempts):
        try:
            res = requests.post(url, json=payload, timeout=45).json()
            
            if 'error' in res:
                if res['error'].get('code') == 429:
                    # Exponential backoff: 30s, 60s, 90s
                    wait_time = 30 * (attempt + 1)
                    print(f"   ↳ ⏳ Gemini Rate Limit Hit (429). Cooling down for {wait_time}s... (Attempt {attempt+1}/{max_attempts})")
                    time.sleep(wait_time)
                    continue
                else:
                    print(f"   ↳ ❌ Gemini API Error: {res['error'].get('message', 'Unknown error')}")
                    return None
            return res
            
        except requests.exceptions.RequestException as e:
            wait_time = 15 * (attempt + 1)
            print(f"   ↳ ⚠️ Network error contacting Gemini: {e}. Retrying in {wait_time}s...")
            time.sleep(wait_time)
            
    print(f"   ↳ ❌ Failed to get response from Gemini after {max_attempts} attempts.")
    return None


# --- AUDIO GENERATION ---
async def generate_scene_audio(text, idx):
    """Generate TTS audio with word timestamps."""
    communicate = edge_tts.Communicate(text, "en-US-GuyNeural", rate="+8%", pitch="+0Hz")
    word_timestamps = []
    audio_filename = f"voice_scene_{idx}.mp3"
    
    try:
        with open(audio_filename, "wb") as file:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    file.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start_sec = chunk["offset"] / 10_000_000.0
                    dur_sec = chunk["duration"] / 10_000_000.0
                    word_timestamps.append({"word": chunk["text"], "start": start_sec, "end": start_sec + dur_sec})
    except Exception as e:
        print(f"TTS Error for scene {idx}: {e}")
        if not os.path.exists(audio_filename):
            from pydub import AudioSegment
            silent = AudioSegment.silent(duration=2000)
            silent.export(audio_filename, format="mp3")
    
    return audio_filename, word_timestamps

async def generate_all_audio(scenes):
    """Generate all scene audio concurrently."""
    tasks = [generate_scene_audio(scene['text'], i) for i, scene in enumerate(scenes)]
    return await asyncio.gather(*tasks)


# --- TEXT CLIPS ---
def kinetic_text_clips(txt, fsize, clr, duration, y_pos=960):
    clean_txt = clean_text(txt).replace("'", "")
    if not clean_txt or duration <= 0: return []
    
    try:
        fg_txt = TextClip(clean_txt.upper(), fontsize=fsize, color=clr, font=FONT_TO_USE, method='label', size=(1000, 220), stroke_color='black', stroke_width=2)
        bg_txt = TextClip(clean_txt.upper(), fontsize=fsize, color='black', font=FONT_TO_USE, method='label', size=(1000, 220))
        pop_speed = 0.08
        def pop_anim(t): return 0.8 + (0.2 * min(t / max(0.01, pop_speed), 1.0))
        fg_anim = fg_txt.set_duration(duration).set_position(('center', y_pos)).resize(pop_anim)
        bg_anim = bg_txt.set_duration(duration).set_position(('center', y_pos + 6)).resize(pop_anim)
        return [bg_anim, fg_anim]
    except Exception as e:
        print(f"Subtitle Render Error: {e}")
        return []


# --- IMAGE FETCHING ---
def fetch_stealth_ai_image(i, ai_prompt, fallback_keyword):
    print(f"🎨 [Scene {i+1}] Fetching image...")
    filename = f"scene_{i}.jpg"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    encoded_prompt = urllib.parse.quote(f"{ai_prompt}, highly detailed, 8k resolution, cinematic lighting, hyper-realistic vertical")
    
    for attempt in range(3):
        print(f"   ↳ Attempt {attempt + 1}/3...")
        seed = random.randint(1, 99999)
        url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?width=1080&height=1920&nologo=true&seed={seed}&model=flux"
        try:
            res = requests.get(url, headers=headers, timeout=90)
            if res.status_code == 200 and 'image' in res.headers.get('content-type', '').lower():
                img = Image.open(BytesIO(res.content)).convert("RGB")
                img = ImageEnhance.Brightness(img).enhance(1.1)
                img.save(filename, "JPEG", quality=95)
                print(f"   ↳ ✅ AI image downloaded")
                return filename
            time.sleep(10)
        except Exception as e:
            time.sleep(5)
    
    print(f"   ↳ 🔄 Falling back to Pexels for '{fallback_keyword}'...")
    if PEXELS_KEY:
        try:
            p_res = requests.get(f"https://api.pexels.com/v1/search?query={urllib.parse.quote(fallback_keyword)}&per_page=5&orientation=portrait", headers={"Authorization": PEXELS_KEY}, timeout=15).json()
            if photos := p_res.get('photos', []):
                img_url = random.choice(photos)['src']['large2x']
                img = Image.open(BytesIO(requests.get(img_url, timeout=15).content)).convert("RGB").resize((1080, 1920), Image.LANCZOS)
                ImageEnhance.Brightness(img).enhance(1.1).save(filename, "JPEG", quality=95)
                return filename
        except: pass
    
    img = Image.new('RGB', (1080, 1920), (15, 15, 20))
    img.save(filename, "JPEG")
    return filename


# --- AI ANALYTICS ---
def get_ai_optimization_rule():
    print("📊 Checking past performance...")
    if not os.path.exists("history.json") or not os.path.exists("youtube_token.json"):
        return "Start with an explosive, mind-bending hook that creates curiosity."
    
    try:
        with open("history.json", "r") as f: history = json.load(f)
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            with open('youtube_token.json', 'w') as f: f.write(creds.to_json())
        
        youtube = build('youtube', 'v3', credentials=creds)
        analysis_data = "Past video performance:\n"
        for post in history[-5:]:
            yt_id = post.get('yt_id')
            if not yt_id: continue
            try:
                stats = youtube.videos().list(part="statistics", id=yt_id).execute().get('items', [])[0]['statistics']
                analysis_data += f"- Hook: '{post.get('hook', 'N/A')}' -> Views: {stats.get('viewCount', 0)}\n"
            except: pass
        
        prompt = f"Analyze this YouTube Shorts performance data:\n{analysis_data}\nBased on patterns, return ONLY ONE SENTENCE: A specific 'Golden Rule' for today's video hook to maximize viewer retention and engagement."
        r = ask_gemini_with_retry(prompt)
        if r and 'candidates' in r:
            rule = r['candidates'][0]['content']['parts'][0]['text'].strip()
            print(f"📈 Golden Rule: {rule}")
            return rule
            
    except Exception as e: pass
    return "Use a highly controversial or scary science hook to grab attention."


# --- TOPIC SELECTION ---
def select_viral_topic(posted_links):
    print("📡 Scanning science feeds...")
    candidates, boring_words = [], ['knee', 'pain', 'diet', 'health', 'cancer', 'patient', 'hospital', 'pill', 'treatment']
    
    for url in SCIENCE_FEEDS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:5]:
                if entry.link not in posted_links and not any(w in entry.title.lower() for w in boring_words):
                    candidates.append({"title": entry.title, "link": entry.link, "summary": entry.get('summary', entry.get('description', ''))[:500]})
        except: continue
    
    if not candidates: return None
    random.shuffle(candidates)
    titles = "\n".join([f"{i}: {clean_text(c['title'])}" for i, c in enumerate(candidates[:15])])
    prompt = f"You are a viral content producer for YouTube Shorts. Pick the ONE most shocking, mind-blowing headline. Return ONLY the number (0-{min(14, len(candidates)-1)}):\n\n{titles}"
    
    r = ask_gemini_with_retry(prompt)
    if r and 'candidates' in r:
        if match := re.search(r'\d+', r['candidates'][0]['content']['parts'][0]['text']):
            idx = int(match.group())
            if 0 <= idx < len(candidates): return candidates[idx]
                
    return candidates[0]


# --- SCRIPT GENERATION ---
def generate_script(article, golden_rule):
    print("🧠 Generating script...")
    prompt = f"""You are a viral science content creator for YouTube Shorts.
Article Title: '{article['title']}'
Article Summary: '{article['summary']}'
OPTIMIZATION RULE: {golden_rule}

Create a viral 60-second video script.
STRICT REQUIREMENTS:
- Exactly 8 scenes
- Each scene: MAX 12 words (spoken text)
- Scene 1 MUST be an explosive hook
- NO humans in visual descriptions
Return ONLY valid JSON (no markdown):
{{ "scenes": [ {{ "text": "...", "ai_prompt": "...", "fallback_kw": "..." }} ], "caption": "...", "pinned_comment": "..." }}"""
    
    config = {"temperature": 0.9, "topP": 0.95, "maxOutputTokens": 2048}
    r = ask_gemini_with_retry(prompt, config)
    if not r or 'candidates' not in r: return None
        
    try:
        text = r['candidates'][0]['content']['parts'][0]['text'].strip()
        if text.startswith("```json"): text = text[7:]
        if text.startswith("```"): text = text[3:]
        if text.endswith("```"): text = text[:-3]
        
        data = json.loads(text.strip())
        if 'scenes' not in data or len(data['scenes']) < 5: return None
        if 'caption' not in data: data['caption'] = f"🤯 {article['title']} #science #facts"
        if 'pinned_comment' not in data: data['pinned_comment'] = "What do you think? 🤔"
        
        print(f"   ↳ Generated {len(data['scenes'])} scenes")
        return data
    except Exception as e:
        print(f"   ↳ Parse error: {e}")
        return None


# --- UPLOADING ---
def upload_to_youtube(video_path, title, description):
    if not os.path.exists("youtube_token.json"): return None
    for attempt in range(3):
        try:
            print(f"📺 YouTube upload attempt {attempt + 1}/3...")
            creds = Credentials.from_authorized_user_file('youtube_token.json')
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                with open('youtube_token.json', 'w') as f: f.write(creds.to_json())
            
            youtube = build('youtube', 'v3', credentials=creds)
            body = {
                'snippet': {'title': title[:100] or "Science Facts", 'description': description[:5000], 'tags': ['science', 'shorts'], 'categoryId': '28'},
                'status': {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}
            }
            media = MediaFileUpload(video_path, mimetype='video/mp4', resumable=True, chunksize=1024*1024)
            request = youtube.videos().insert(part='snippet,status', body=body, media_body=media)
            
            response = None
            while response is None:
                status, response = request.next_chunk()
                if status: print(f"   ↳ Upload progress: {int(status.progress() * 100)}%")
            
            if video_id := response.get('id'):
                print(f"   ↳ ✅ Uploaded: https://youtube.com/shorts/{video_id}")
                return video_id
        except Exception as e:
            print(f"   ↳ ❌ Upload error: {e}")
            time.sleep(10)
    return None

def upload_to_instagram(video_path, caption, pinned_comment, cover_path=None):
    if not INSTA_USER or not INSTA_PASS: return None
    try:
        print("📱 Uploading to Instagram...")
        cl = Client()
        if os.path.exists("session.json"):
            try:
                cl.load_settings("session.json")
                cl.login(INSTA_USER, INSTA_PASS)
            except:
                cl.login(INSTA_USER, INSTA_PASS)
        else: cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        
        kwargs = {"path": video_path, "caption": caption[:2200]}
        if cover_path and os.path.exists(cover_path): kwargs["thumbnail"] = cover_path
        media = cl.clip_upload(**kwargs)
        time.sleep(5)
        try: cl.media_comment(media.pk, f"👇 {pinned_comment}")
        except: pass
        print(f"   ↳ ✅ Instagram upload complete")
        return media.pk
    except Exception as e:
        print(f"   ↳ ❌ Instagram error: {e}")
        return None

def cleanup_files():
    for p in ["voice_scene_*.mp3", "scene_*.jpg", "voice.mp3", "final.mp4", "cover.jpg"]:
        for f in glob.glob(p):
            try: os.remove(f)
            except: pass


# --- MAIN PIPELINE ARCHITECTURE ---
def job():
    print("🚀 CONTENT ENGINE STARTING...")
    print("=" * 50)
    
    if not GEMINI_KEY:
        print("❌ GEMINI_KEY not set in environment.")
        return
    
    posted = [line.strip() for line in open("posted.txt")] if os.path.exists("posted.txt") else []
    history = json.load(open("history.json")) if os.path.exists("history.json") else []
    audio_clips, media_clips = [], []
    
    try:
        # STEP 1: AI TOPIC SELECTION
        article = select_viral_topic(posted)
        if not article: return
        print(f"\n🌟 SELECTED: {article['title']}")
        
        # --- PROACTIVE PACING ---
        print("\n⏳ [Pacing] Waiting 20 seconds before analyzing history...")
        time.sleep(20)
        
        # STEP 2: AI OPTIMIZATION RULE
        golden_rule = get_ai_optimization_rule()
        
        # --- PROACTIVE PACING ---
        print("\n⏳ [Pacing] Waiting 20 seconds before generating script...")
        time.sleep(20)
        
        # STEP 3: AI SCRIPT GENERATION
        data = generate_script(article, golden_rule)
        if not data: return
        
        # STEP 4: AUDIO GENERATION
        print("\n🎙️ Generating audio...")
        audio_results = get_event_loop().run_until_complete(generate_all_audio(data['scenes']))
        
        global_word_timestamps, current_time_offset = [], 0.0
        for i, (audio_file, timestamps_all) in enumerate(audio_results):
            if not os.path.exists(audio_file): continue
            clip = AudioFileClip(audio_file)
            audio_clips.append(clip)
            
            if timestamps_all:
                for w in timestamps_all:
                    start = max(0, w['start'] + current_time_offset - 0.09)
                    global_word_timestamps.append({"word": w["word"], "start": start, "end": max(start + 0.06, w['end'] + current_time_offset - 0.09)})
            else:
                words = clean_text(data['scenes'][i]['text']).split()
                per_word = clip.duration / max(len(words), 1)
                for j, word in enumerate(words):
                    global_word_timestamps.append({"word": word, "start": current_time_offset + j * per_word, "end": current_time_offset + (j + 1) * per_word})
            
            data['scenes'][i]['duration'] = clip.duration
            current_time_offset += clip.duration
        
        if not audio_clips: return
        final_voice = concatenate_audioclips(audio_clips)
        
        # STEP 5: MEDIA FETCHING
        print(f"\n⚡ Fetching images...")
        media_results = []
        for i, scene in enumerate(data['scenes']):
            media_results.append(fetch_stealth_ai_image(i, scene.get('ai_prompt', scene.get('text', '')), scene.get('fallback_kw', 'space')))
            time.sleep(2) 
        
        # STEP 6: VIDEO BUILD
        print("\n🎬 Building video...")
        for i, filename in enumerate(media_results):
            dur = data['scenes'][i].get('duration', 3.0)
            if filename and os.path.exists(filename):
                try:
                    img_clip = ImageClip(filename).set_duration(dur).resize(height=1920)
                    if img_clip.w > 1080: img_clip = img_clip.crop(x_center=img_clip.w/2, width=1080)
                    img_clip = img_clip.resize(lambda t: 1 + 0.03 * t) if i % 2 == 0 else img_clip.resize(lambda t: 1.15 - 0.03 * t)
                    img_clip = img_clip.fx(vfx.colorx, 1.1)
                    if i > 0: img_clip = img_clip.crossfadein(0.4)
                    media_clips.append(img_clip)
                except: media_clips.append(ColorClip(size=(1080, 1920), color=(15, 15, 20)).set_duration(dur))
            else: media_clips.append(ColorClip(size=(1080, 1920), color=(15, 15, 20)).set_duration(dur))
        
        bg_video = concatenate_videoclips(media_clips, method="compose")
        
        # STEP 7: KINETIC TEXT
        print("   ↳ Adding text overlays...")
        subs = []
        FILLER_WORDS = {'THE', 'IS', 'AT', 'WHICH', 'ON', 'IN', 'A', 'AN', 'OF', 'TO', 'AND', 'BUT', 'FOR', 'WITH', 'ARE', 'IT', 'THIS'}
        for idx, w_info in enumerate(global_word_timestamps):
            w = w_info['word'].upper()
            st, dur = w_info['start'], max(0.1, w_info['end'] - w_info['start'])
            clr = '#FFD700' if st < 2.5 else ('#E0E0E0' if w in FILLER_WORDS else 'white')
            fsize = 145 if st < 2.5 else (110 if w in FILLER_WORDS else 135)
            for c in kinetic_text_clips(w, fsize, clr, dur, y_pos=1200 - (idx % 2) * 40):
                subs.append(c.set_start(st))
        
        # STEP 8: RENDER
        bg_music = None
        if os.path.exists("music") and (m_files := [f for f in os.listdir("music") if f.endswith(('.mp3', '.wav'))]):
            bg_music = AudioFileClip(os.path.join("music", random.choice(m_files))).fx(vfx.loop, duration=final_voice.duration).volumex(0.10).audio_fadein(2.0)
        
        final_video = CompositeVideoClip([bg_video] + subs).set_audio(CompositeAudioClip([final_voice, bg_music] if bg_music else [final_voice]))
        
        print("\n🎬 Rendering final video...")
        output_path = "final.mp4"
        final_video.write_videofile(output_path, fps=24, codec="libx264", audio_codec="aac", audio_fps=44100, bitrate="8000k", threads=os.cpu_count() or 4, preset="fast", logger=None)
        
        cover_path = "cover.jpg"
        try: Image.fromarray(final_video.get_frame(1.5)).convert("RGB").save(cover_path, "JPEG", quality=95)
        except: cover_path = None
        
        final_video.close()
        for clip in audio_clips + media_clips + ([bg_music] if bg_music else []): 
            try: clip.close() 
            except: pass
        
        # STEP 9: UPLOAD
        print("\n📤 Uploading...")
        yt_id = upload_to_youtube(output_path, clean_text(data['scenes'][0]['text'])[:100] or clean_text(article['title'])[:100], data['caption'])
        ig_id = upload_to_instagram(output_path, data['caption'], data.get('pinned_comment', 'What do you think?'), cover_path)
        
        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        history.append({"title": article['title'], "hook": data['scenes'][0]['text'], "yt_id": yt_id, "ig_id": str(ig_id) if ig_id else None, "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")})
        with open("history.json", "w") as f: json.dump(history, f, indent=2)
        
        print("\n" + "=" * 50 + "\n✅ CONTENT ENGINE COMPLETE!\n" + "=" * 50)
        
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        
    finally:
        time.sleep(2)
        cleanup_files()

if __name__ == "__main__":
    job()
