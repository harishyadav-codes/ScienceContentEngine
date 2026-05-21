# PRO CONTENT CREATOR ENGINE - V65.6 (PRISTINE AUDIO & KINETIC SUBS)
import requests, json, feedparser, ssl, os, random, asyncio, re, platform, sys, urllib.parse, time, glob, threading
import concurrent.futures, subprocess
from datetime import datetime
from io import BytesIO
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# Semantic Matching Imports
try:
    from sentence_transformers import SentenceTransformer, util
    print("🧠 Loading Semantic Embedding Model...")
    SEMANTIC_MODEL = SentenceTransformer('all-MiniLM-L6-v2')
except ImportError:
    print("⚠️ 'sentence-transformers' not found. Falling back to sequence matching.")
    SEMANTIC_MODEL = None
    import difflib

ssl._create_default_https_context = ssl._create_unverified_context

from config import *
from uploaders import upload_to_youtube, upload_to_instagram
from ai_agents import generate_unified_content
from audio_engine import generate_perfect_sync_audio, get_audio_duration, create_ass_subtitles

MEDIA_LOCK = threading.Lock()
USED_MEDIA_URLS = set()

def clean_text(text):
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?]', '', text)
    return " ".join(text.split()).strip()

def calculate_semantic_similarity(script_text, media_tags):
    if not script_text or not media_tags: return 0.0
    if SEMANTIC_MODEL:
        emb1 = SEMANTIC_MODEL.encode(script_text, convert_to_tensor=True)
        emb2 = SEMANTIC_MODEL.encode(media_tags, convert_to_tensor=True)
        return util.cos_sim(emb1, emb2).item()
    else:
        return difflib.SequenceMatcher(None, script_text.lower(), media_tags.lower()).ratio()

def generate_ai_image(prompt, filename):
    style_prefix = "High-end science documentary still, Christopher Nolan lighting, photorealistic editorial illustration, clear educational composition, soft depth of field, vertical portrait 9:16, completely textless, "
    clean_prompt = prompt.replace('"', '').replace("'", "")
    safe_prompt = urllib.parse.quote(style_prefix + clean_prompt)
    url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1080&height=1920&nologo=true&enhance=true"
    
    for _ in range(3):
        try:
            res = requests.get(url, timeout=80)
            if res.status_code == 200:
                with open(filename, 'wb') as f: 
                    f.write(res.content)
                return True
        except: pass
        time.sleep(5)
    return False

def get_best_stock_video(scene_text, keyword, headers):
    search_queries = [keyword, f"{keyword} cinematic"]
    best_candidate_url = None
    highest_score = 0.0

    if PEXELS_KEY:
        for query in search_queries:
            if not query.strip(): continue
            try:
                res = session.get(f"https://api.pexels.com/v1/videos/search?query={query}&per_page=10&orientation=portrait&sort=popular", headers=headers, timeout=12).json()
                if videos := res.get('videos', []):
                    for v in videos:
                        hd_files = [f for f in v.get('video_files', []) if f.get('width', 0) >= 1080 and f.get('height', 0) >= 1920]
                        if not hd_files: continue
                        
                        best_file = sorted(hd_files, key=lambda x: x.get('width', 0), reverse=True)[0]
                        vid_url = best_file['link']
                        media_tags = v.get('url', '').replace('-', ' ')
                        score = calculate_semantic_similarity(scene_text, media_tags)
                        
                        if score > highest_score and score >= MIN_SEMANTIC_SCORE:
                            with MEDIA_LOCK:
                                if vid_url not in USED_MEDIA_URLS:
                                    highest_score = score
                                    best_candidate_url = vid_url
            except: pass

    if PIXABAY_KEY and not best_candidate_url:
        for query in search_queries:
            if not query.strip(): continue
            try:
                res = session.get(f"https://pixabay.com/api/videos/?key={PIXABAY_KEY}&q={urllib.parse.quote(query)}&per_page=10&order=popular", timeout=12).json()
                if hits := res.get('hits', []):
                    for hit in hits:
                        videos_data = hit.get('videos', {}).get('large', {})
                        if videos_data.get('width', 0) < 1080 or videos_data.get('height', 0) < 1920: continue
                            
                        vid_url = videos_data['url']
                        media_tags = hit.get('tags', '')
                        score = calculate_semantic_similarity(scene_text, media_tags)
                        
                        if score > highest_score and score >= MIN_SEMANTIC_SCORE:
                            with MEDIA_LOCK:
                                if vid_url not in USED_MEDIA_URLS:
                                    highest_score = score
                                    best_candidate_url = vid_url
            except: pass

    if best_candidate_url:
        USED_MEDIA_URLS.add(best_candidate_url)
        return best_candidate_url
    return None

def download_media_sequential(i, scene, headers):
    img_prompt = scene.get('image_prompt', scene.get('text', 'cinematic science scene'))
    sq = scene.get('search_query', 'science cinematic 4k')
    scene_text = scene.get('text', '')

    v_url = get_best_stock_video(scene_text, sq, headers)
    if v_url:
        try:
            with open(f"m{i}.mp4", 'wb') as f: f.write(session.get(v_url, timeout=30).content)
            return ("vid", f"m{i}.mp4")
        except: pass
        
    return ("need_img", img_prompt, f"m{i}.jpg")

def process_clip_ffmpeg(p_data):
    i, m_type, filename, dur = p_data
    out_file = f"processed_{i}.mp4"
    
    # 1. Base Resolution Scale (Fills screen without distortion)
    scale_filter = "scale='max(1080,iw*1920/ih)':'max(1920,ih*1080/iw)',crop=1080:1920"
    
    # 2. Global "Smartphone Pop" Grade & Vignette
    # 15% Contrast Boost, 20% Saturation Boost, Dark Edges for Subtitle Focus
    grade_filter = "eq=contrast=1.15:saturation=1.2,vignette=PI/4"

    if m_type == "color":
        lavfi_bg = f"testsrc=size=1080x1920:rate=30,boxblur=max(iw\\,ih)/10,hue=H=t*0.5,{grade_filter}"
        cmd = ["ffmpeg", "-y", "-f", "lavfi", "-i", lavfi_bg, "-t", str(dur), "-c:v", "libx264", "-r", "30", "-pix_fmt", "yuv420p", out_file]
    
    elif m_type == "img":
        frames = int(dur * 30)
        # 3. ARRAY OF 5 AGGRESSIVE IMAGE KINETICS
        zoompans = [
            f"zoompan=z='min(zoom+0.005,1.5)':x='iw/2-(iw/zoom)/2':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30", # Fast Center Push-In
            f"zoompan=z='if(eq(in,1),1.5,max(1.001,zoom-0.005))':x='iw/2-(iw/zoom)/2':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30", # Fast Center Pull-Out
            f"zoompan=z='1.25':x='(iw-iw/zoom)*(in/d)':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30", # Smooth Time-based Pan Left -> Right
            f"zoompan=z='1.25':x='(iw-iw/zoom)*(1-in/d)':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30", # Smooth Time-based Pan Right -> Left
            f"zoompan=z='if(lt(in,10),min(zoom+0.05,1.5),zoom)':x='iw/2-(iw/zoom)/2':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30" # The Snap Zoom (1 to 1.5 in ~10 frames)
        ]
        kb_filter = f"{scale_filter},{random.choice(zoompans)},{grade_filter}"
        cmd = ["ffmpeg", "-y", "-loop", "1", "-i", filename, "-t", str(dur), "-vf", kb_filter, "-c:v", "libx264", "-r", "30", "-pix_fmt", "yuv420p", out_file]
    
    else:
        # 4. "Never Static" Video Kinetics 
        # Using d=1 for proper video frame-by-frame zoompan rendering + continuous push-in to 1.15x
        vid_kinetic = "zoompan=z='min(max(zoom,pzoom)+0.0015,1.15)':d=1:x='iw/2-(iw/zoom)/2':y='ih/2-(ih/zoom)/2':s=1080x1920"
        vid_filter = f"{scale_filter},{vid_kinetic},{grade_filter}"
        cmd = ["ffmpeg", "-y", "-stream_loop", "-1", "-i", filename, "-t", str(dur), "-vf", vid_filter, "-c:v", "libx264", "-r", "30", "-pix_fmt", "yuv420p", out_file]

    # ADDED check=True to prevent silent failures hiding upstream bugs
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    return out_file, dur

def job():
    print(f"🚀 V65.6 CONTENT ENGINE STARTING (PRISTINE AUDIO & KINETIC SUBS)...")
    posted = open("posted.txt", "r").read().splitlines() if os.path.exists("posted.txt") else []

    try:
        article, data = generate_unified_content(posted)
        if not data or 'scenes' not in data: return

        full_speech = clean_text(" ".join([s['text'] for s in data['scenes']]))
        
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        
        if not os.path.exists("voice.mp3"): return
        audio_dur = get_audio_duration("voice.mp3")

        if not word_timestamps or len(word_timestamps) == 0:
            words = full_speech.split()
            total_chars = sum(len(w) for w in words)
            curr = 0
            for w in words:
                dur = (len(w) / total_chars) * audio_dur
                word_timestamps.append({"word": w, "start": curr, "end": curr + dur})
                curr += dur

        print("DEBUG: Fetching Stock Video Media Concurrent I/O...")
        headers = {"Authorization": PEXELS_KEY} if PEXELS_KEY else {}
        media_results = [None] * len(data['scenes'])
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            future_to_idx = {executor.submit(download_media_sequential, i, scene, headers): i for i, scene in enumerate(data['scenes'])}
            for future in concurrent.futures.as_completed(future_to_idx):
                media_results[future_to_idx[future]] = future.result()

        print("DEBUG: Processing AI Fallback Images Sequentially...")
        for i, res in enumerate(media_results):
            if res and res[0] == "need_img":
                prompt, filename = res[1], res[2]
                if generate_ai_image(prompt, filename):
                    media_results[i] = ("img", filename)
                else:
                    media_results[i] = ("color", None)

        words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
        clip_params = []
        curr_idx = 0
        
        for i, res in enumerate(media_results):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            start_t = word_timestamps[curr_idx]['start']
            
            if i == len(data['scenes']) - 1: 
                dur = audio_dur - start_t
            else:
                next_start = word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start']
                dur = (next_start - start_t) + 0.1
                
            curr_idx += num_w
            
            # Add xfade transition overlap time so Whisper timestamps do NOT drift
            transition_dur = 0.3
            is_last = (i == len(media_results) - 1)
            actual_dur = dur + (transition_dur if not is_last else 0.0)
            
            if res is None or res[0] == "color": 
                clip_params.append((i, "color", None, actual_dur))
            else: 
                clip_params.append((i, res[0], res[1], actual_dur))

        print("DEBUG: Processing & Standardizing Video Clips (FFmpeg)...")
        processed_files = [None] * len(clip_params)
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            for i, result in enumerate(executor.map(process_clip_ffmpeg, clip_params)):
                processed_files[i] = result

        processed_files = [c for c in processed_files if c is not None]
        if not processed_files: raise Exception("Pipeline failed. No valid clips.")

        print("DEBUG: Applying Dynamic xfade Transitions (FFmpeg)...")
        if len(processed_files) > 1:
            inputs = []
            for pf, _ in processed_files:
                inputs.extend(["-i", pf])

            transitions = ["fade", "smoothleft", "smoothright", "slideup", "slidedown"]
            filter_complex = ""
            offset = max(0.0, processed_files[0][1] - 0.3)
            
            t_type = random.choice(transitions)
            filter_complex += f"[0:v][1:v]xfade=transition={t_type}:duration=0.3:offset={offset:.3f}[v1];"
            current_v = "[v1]"

            for i in range(2, len(processed_files)):
                offset += max(0.0, processed_files[i-1][1] - 0.3)
                next_v = f"[v{i}]" if i < len(processed_files) - 1 else "[v_out]"
                t_type = random.choice(transitions)
                filter_complex += f"{current_v}[{i:d}:v]xfade=transition={t_type}:duration=0.3:offset={offset:.3f}{next_v};"
                current_v = next_v

            out_map = current_v if len(processed_files) > 2 else "[v1]"

            # FIX: Strip the trailing semicolon. This was preventing 'bg_video.mp4' from rendering.
            filter_complex = filter_complex.rstrip(';')

            cmd = ["ffmpeg", "-y"] + inputs + ["-filter_complex", filter_complex, "-map", out_map, "-c:v", "libx264", "-r", "30", "-pix_fmt", "yuv420p", "bg_video.mp4"]
            
            # ADDED check=True
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        else:
            # ADDED check=True
            subprocess.run(["ffmpeg", "-y", "-i", processed_files[0][0], "-c", "copy", "bg_video.mp4"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

        print("📝 Generating Native ASS Subtitles...")
        create_ass_subtitles(word_timestamps, "subs.ass")

        print("🔥 Finalizing Audio Mix, Dark Wash, and Subtitle Burn (FFmpeg)...")
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")] if os.path.exists("music") else []
        
        ffmpeg_cmd = [
            "ffmpeg", "-y",
            "-i", "bg_video.mp4",
            "-i", "voice.mp3"
        ]
        
        if m_files:
            bg_m = random.choice(m_files)
            ffmpeg_cmd.extend(["-stream_loop", "-1", "-i", os.path.join("music", bg_m)])
            
            # ADVANCED BROADCAST MIXING:
            # [0:v] Apply dark wash and burn ASS subtitles
            # [1:a] Split Voiceover track into Main Mix [v_mix] and Sidechain Trigger [v_sc]
            # [2:a] Pre-level Background Music [bg_pre]
            # sidechaincompress: Voiceover triggers heavy ducking on the BGM track [bg_duck]
            # amix: Combine ducked BGM and Voiceover. Post-volume boost -> True Peak Limiter
            filter_complex = (
                "[0:v]drawbox=x=0:y=0:w=1080:h=1920:color=black@0.15:t=fill,ass='subs.ass'[v];"
                "[1:a]asplit=2[v_mix][v_sc];"
                "[2:a]volume=0.2[bg_pre];"
                "[bg_pre][v_sc]sidechaincompress=threshold=-20dB:ratio=5:attack=10:release=300[bg_duck];"
                "[v_mix][bg_duck]amix=inputs=2:duration=first:dropout_transition=2[mixed];"
                "[mixed]volume=2.0,alimiter=limit=-1.5dB[a]"
            )
            map_args = ["-map", "[v]", "-map", "[a]"]
        else:
            filter_complex = (
                "[0:v]drawbox=x=0:y=0:w=1080:h=1920:color=black@0.15:t=fill,ass='subs.ass'[v];"
                "[1:a]alimiter=limit=-1.5dB[a]"
            )
            map_args = ["-map", "[v]", "-map", "[a]"]

        ffmpeg_cmd.extend(["-filter_complex", filter_complex])
        ffmpeg_cmd.extend(map_args)
        # Upgraded final audio output to high quality AAC 256k
        ffmpeg_cmd.extend(["-c:v", "libx264", "-preset", "ultrafast", "-b:v", "12M", "-c:a", "aac", "-b:a", "256k", "final.mp4"])
        
        subprocess.run(ffmpeg_cmd, check=True)

        print("📸 Extracting Cover Image...")
        subprocess.run(["ffmpeg", "-y", "-ss", "00:00:01.500", "-i", "final.mp4", "-vframes", "1", "cover.jpg"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        
        upload_to_youtube("final.mp4", data)
        
        upload_to_instagram("final.mp4", data.get('caption', ''))

        with open("posted.txt", "a") as f: f.write(article['link'] + "\n")
        print("✅ SUCCESS: Post Live!")

    except Exception as e: print(f"❌ Fatal Error: {e}")
    finally:
        for p in ["voice_raw.mp3", "voice.mp3", "bg_video.mp4", "concat.txt", "subs.ass", "final.mp4", "cover.jpg", "processed_*.mp4", "m*.jpg", "m*.mp4"]:
            for f in glob.glob(p):
                try: os.remove(f)
                except: pass

if __name__ == "__main__":
    job()
