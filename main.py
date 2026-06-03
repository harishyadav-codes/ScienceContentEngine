# PRO CONTENT CREATOR ENGINE - ELITE ENTERPRISE V70.0 (STRICT RELIABILITY & KINETIC SUBS)
import requests
import json
import feedparser
import ssl
import os
import random
import asyncio
import re
import platform
import sys
import urllib.parse
import time
import glob
import threading
import concurrent.futures
import subprocess
import logging
import gc
from datetime import datetime
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# Configure Structured Telemetry
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)-8s | [PID:%(process)d] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger("ContentEngine")

# Semantic Matching Imports
try:
    from sentence_transformers import SentenceTransformer, util
    logger.info("🧠 Loading Semantic Embedding Model...")
    SEMANTIC_MODEL = SentenceTransformer('all-MiniLM-L6-v2')
except ImportError:
    logger.warning("⚠️ 'sentence-transformers' not found. Falling back to sequence matching.")
    SEMANTIC_MODEL = None
    import difflib

# Security overrides (Warning: Acceptable for prototype, not recommended for strict corporate sec)
ssl._create_default_https_context = ssl._create_unverified_context

from config import *
from uploaders import upload_to_youtube, upload_to_instagram
from ai_agents import generate_unified_content
from audio_engine import generate_perfect_sync_audio, get_audio_duration, create_ass_subtitles

# Global State & Locks
MEDIA_LOCK = threading.Lock()
USED_MEDIA_URLS = set()
TEMP_FILES = [] # Explicit tracking for guaranteed cleanup

# Robust Session with connection pooling and retries
session = requests.Session()
retries = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
session.mount('https://', HTTPAdapter(pool_connections=20, pool_maxsize=20, max_retries=retries))

def track_temp_file(filepath):
    """Registers a file for mandatory cleanup."""
    if filepath not in TEMP_FILES:
        TEMP_FILES.append(filepath)
    return filepath

def execute_ffmpeg(cmd, timeout=300):
    """
    Production-grade FFmpeg subprocess wrapper.
    Prevents zombie processes, captures strict stderr logging, and enforces timeouts.
    """
    cmd_str = " ".join(cmd)
    logger.debug(f"Executing FFmpeg: {cmd_str}")
    
    try:
        process = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, text=True)
        if process.returncode != 0:
            logger.error(f"FFmpeg Failure (Code {process.returncode}):\n{process.stderr[-2000:]}")
            raise RuntimeError(f"FFmpeg process failed with exit code {process.returncode}")
        return True
    except subprocess.TimeoutExpired:
        logger.error(f"FFmpeg process timed out after {timeout} seconds.")
        raise RuntimeError("FFmpeg Timeout")
    except Exception as e:
        logger.error(f"FFmpeg execution error: {str(e)}")
        raise

def is_valid_media(filepath):
    """Validates that a downloaded file is not zero-byte or a corrupted container."""
    if not os.path.exists(filepath) or os.path.getsize(filepath) < 1024:
        return False
    try:
        cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", filepath]
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=10)
        return True
    except subprocess.CalledProcessError:
        return False
    except Exception:
        return False

def clean_text(text):
    """Sanitizes AI text output for TTS processing."""
    if not text: return ""
    text = re.sub(r'\(.*?\)|\[.*?\]', '', text)
    text = re.sub(r'[^a-zA-Z0-9 \.,!\?\-]', '', text)
    return re.sub(r'\s+', ' ', text).strip()

def calculate_semantic_similarity(script_text, media_tags):
    """Computes cosine similarity to guarantee stock footage visual relevance."""
    if not script_text or not media_tags: return 0.0
    if SEMANTIC_MODEL:
        try:
            emb1 = SEMANTIC_MODEL.encode(script_text, convert_to_tensor=True)
            emb2 = SEMANTIC_MODEL.encode(media_tags, convert_to_tensor=True)
            score = util.cos_sim(emb1, emb2).item()
            return float(score)
        except Exception as e:
            logger.error(f"Semantic encoding error: {e}")
            return 0.0
    else:
        return difflib.SequenceMatcher(None, script_text.lower(), media_tags.lower()).ratio()

def generate_ai_image(prompt, filename):
    """Generates fallback images, validating content types to prevent HTML error saving."""
    style_prefix = "High-end science documentary still, Christopher Nolan lighting, photorealistic editorial illustration, clear educational composition, soft depth of field, vertical portrait 9:16, completely textless, "
    clean_prompt = prompt.replace('"', '').replace("'", "")
    safe_prompt = urllib.parse.quote(style_prefix + clean_prompt)
    url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1080&height=1920&nologo=true&enhance=true"
    
    track_temp_file(filename)
    
    for attempt in range(3):
        try:
            with session.get(url, stream=True, timeout=60) as res:
                res.raise_for_status()
                content_type = res.headers.get('Content-Type', '')
                if 'image' not in content_type:
                    logger.warning(f"Pollinations returned invalid content type: {content_type}")
                    continue
                    
                with open(filename, 'wb') as f:
                    for chunk in res.iter_content(chunk_size=8192):
                        if chunk: f.write(chunk)
                        
            if os.path.exists(filename) and os.path.getsize(filename) > 5000:
                return True
        except Exception as e:
            logger.warning(f"AI Image generation attempt {attempt+1} failed: {e}")
            time.sleep(3)
            
    return False

def get_best_stock_video(scene_text, keyword, headers):
    """Fetches high-quality vertical B-roll from Pexels/Pixabay via semantic scoring."""
    search_queries = [keyword, f"{keyword} cinematic"]
    best_candidate_url = None
    highest_score = 0.0

    if PEXELS_KEY:
        for query in search_queries:
            if not query.strip(): continue
            try:
                res = session.get(f"https://api.pexels.com/v1/videos/search?query={urllib.parse.quote(query)}&per_page=15&orientation=portrait&sort=popular", headers=headers, timeout=15)
                if res.status_code == 200:
                    data = res.json()
                    for v in data.get('videos', []):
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
            except Exception as e:
                logger.debug(f"Pexels search warning: {e}")

    if PIXABAY_KEY and not best_candidate_url:
        for query in search_queries:
            if not query.strip(): continue
            try:
                res = session.get(f"https://pixabay.com/api/videos/?key={PIXABAY_KEY}&q={urllib.parse.quote(query)}&per_page=15&order=popular", timeout=15)
                if res.status_code == 200:
                    hits = res.json().get('hits', [])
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
            except Exception as e:
                logger.debug(f"Pixabay search warning: {e}")

    if best_candidate_url:
        with MEDIA_LOCK:
            USED_MEDIA_URLS.add(best_candidate_url)
        return best_candidate_url
    return None

def download_media_sequential(i, scene, headers):
    """Worker function for streaming large media files to disk without RAM bloat."""
    img_prompt = scene.get('image_prompt', scene.get('text', 'cinematic science scene'))
    sq = scene.get('search_query', 'science cinematic 4k')
    scene_text = scene.get('text', '')
    filename = track_temp_file(f"m{i}.mp4")

    v_url = get_best_stock_video(scene_text, sq, headers)
    if v_url:
        try:
            with session.get(v_url, stream=True, timeout=30) as r:
                r.raise_for_status()
                with open(filename, 'wb') as f:
                    for chunk in r.iter_content(chunk_size=8192):
                        if chunk: f.write(chunk)
            
            if is_valid_media(filename):
                return ("vid", filename)
            else:
                logger.warning(f"Downloaded video {filename} is corrupt. Falling back.")
        except Exception as e: 
            logger.warning(f"Media stream failed for scene {i}: {e}")
            
    img_filename = track_temp_file(f"m{i}.jpg")
    return ("need_img", img_prompt, img_filename)

def process_clip_ffmpeg(p_data):
    """
    Transforms raw inputs into broadcast-ready, homogeneous clips.
    Forces strict timebase, framerate (30), and SAR to guarantee seamless xfade merging.
    """
    i, m_type, filename, dur = p_data
    out_file = track_temp_file(f"processed_{i}.mp4")
    
    # Strict homogenization: Force 1080x1920, 30fps, 1:1 SAR, YUV420P. Set PTS to 0.
    scale_filter = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,setpts=PTS-STARTPTS"
    grade_filter = "eq=contrast=1.15:saturation=1.2,vignette=PI/4"

    cmd = ["ffmpeg", "-y"]

    if m_type == "color":
        # Cinematic dark blue/grey gradient noise fallback
        lavfi_bg = f"color=c=black:s=1080x1920:r=30,geq=r='r(X,Y)':a='0.5',hue=H=t*0.5,{grade_filter}"
        cmd.extend(["-f", "lavfi", "-i", lavfi_bg, "-t", str(dur)])
        vid_filter = f"{scale_filter}"
        
    elif m_type == "img":
        frames = int(dur * 30)
        zoompans = [
            f"zoompan=z='min(zoom+0.003,1.5)':x='iw/2-(iw/zoom)/2':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30", 
            f"zoompan=z='1.2':x='(iw-iw/zoom)*(in/{frames})':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30" 
        ]
        cmd.extend(["-loop", "1", "-i", filename, "-t", str(dur)])
        vid_filter = f"{scale_filter},{random.choice(zoompans)},{grade_filter}"
        
    else:
        # Subtle kinetic push for static video stock
        cmd.extend(["-stream_loop", "-1", "-i", filename, "-t", str(dur)])
        vid_filter = f"{scale_filter},zoompan=z='min(max(zoom,pzoom)+0.001,1.10)':d=1:x='iw/2-(iw/zoom)/2':y='ih/2-(ih/zoom)/2':s=1080x1920,{grade_filter}"

    cmd.extend([
        "-vf", vid_filter, 
        "-c:v", "libx264", 
        "-preset", "fast", 
        "-crf", "20", 
        "-pix_fmt", "yuv420p", 
        "-video_track_timescale", "30000", # Guarantees exact timebase for xfade
        out_file
    ])

    execute_ffmpeg(cmd, timeout=300)
    return out_file, dur

def job():
    logger.info(f"🚀 ENTERPRISE V70.0 ENGINE INITIALIZED")
    
    posted_file = "posted.txt"
    posted = open(posted_file, "r").read().splitlines() if os.path.exists(posted_file) else []

    try:
        # =========================================================
        # PHASE 1: GENERATION & AUDIO SYNTHESIS
        # =========================================================
        article, data = generate_unified_content(posted)
        if not data or 'scenes' not in data: 
            logger.error("Data generation failed. Aborting pipeline.")
            return

        full_speech = clean_text(" ".join([s['text'] for s in data['scenes']]))
        
        logger.info("🎙️ Synthesizing Voiceover & Subs...")
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_speech))
        voice_file = track_temp_file("voice.mp3")
        
        if not os.path.exists(voice_file): 
            raise FileNotFoundError("Voice synthesis failed to output an MP3.")
        
        audio_dur = get_audio_duration(voice_file)

        # Mathematical fallback if whisper fails
        if not word_timestamps or len(word_timestamps) == 0:
            logger.warning("Whisper alignment failed. Using mathematical string distribution.")
            words = full_speech.split()
            total_chars = sum(len(w) for w in words)
            curr = 0
            for w in words:
                w_dur = (len(w) / total_chars) * audio_dur
                word_timestamps.append({"word": w, "start": curr, "end": curr + w_dur})
                curr += w_dur

        # =========================================================
        # PHASE 2: MEDIA ACQUISITION (I/O BOUND)
        # =========================================================
        logger.info("📡 Fetching B-Roll Media Concurrent I/O...")
        headers = {"Authorization": PEXELS_KEY} if PEXELS_KEY else {}
        media_results = [None] * len(data['scenes'])
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            future_to_idx = {executor.submit(download_media_sequential, i, scene, headers): i for i, scene in enumerate(data['scenes'])}
            for future in concurrent.futures.as_completed(future_to_idx):
                media_results[future_to_idx[future]] = future.result()

        for i, res in enumerate(media_results):
            if res and res[0] == "need_img":
                prompt, filename = res[1], res[2]
                if generate_ai_image(prompt, filename):
                    media_results[i] = ("img", filename)
                else:
                    media_results[i] = ("color", None)

        # Force Memory cleanup post I/O
        gc.collect()

        # =========================================================
        # PHASE 3: TIMING & VIDEO RENDER (CPU BOUND)
        # =========================================================
        logger.info("⚙️ Calculating Transitions & Rendering Clips...")
        words_per_scene = [len(clean_text(s['text']).split()) for s in data['scenes']]
        clip_params = []
        curr_idx = 0
        transition_dur = 0.3
        
        for i, res in enumerate(media_results):
            num_w = words_per_scene[i]
            if curr_idx >= len(word_timestamps): break
            start_t = word_timestamps[curr_idx]['start']
            
            if i == len(data['scenes']) - 1: 
                dur = audio_dur - start_t
            else:
                next_start = word_timestamps[min(curr_idx + num_w, len(word_timestamps)-1)]['start']
                dur = (next_start - start_t)
                
            curr_idx += num_w
            
            is_last = (i == len(media_results) - 1)
            # Add absolute precision padding to accommodate the xfade consumption
            actual_dur = dur + (transition_dur if not is_last else 0.1)
            
            # Ensure clip meets absolute minimum duration for xfade logic
            actual_dur = max(actual_dur, transition_dur + 0.1)
            
            if res is None or res[0] == "color": 
                clip_params.append((i, "color", None, actual_dur))
            else: 
                clip_params.append((i, res[0], res[1], actual_dur))

        # Safe Threading: Limit to prevents CPU starvation/OOM
        cpu_bound_workers = max(1, os.cpu_count() - 1) if os.cpu_count() else 2
        processed_files = [None] * len(clip_params)
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=cpu_bound_workers) as executor:
            for i, result in enumerate(executor.map(process_clip_ffmpeg, clip_params)):
                processed_files[i] = result

        processed_files = [c for c in processed_files if c is not None]
        if not processed_files: raise Exception("Pipeline failed. No valid clips rendered.")

        # =========================================================
        # PHASE 4: XFADE ASSEMBLY
        # =========================================================
        logger.info("🎬 Assembling Timeline with xfade...")
        bg_video_file = track_temp_file("bg_video.mp4")
        
        if len(processed_files) > 1:
            inputs = []
            for pf, _ in processed_files:
                inputs.extend(["-i", pf])

            transitions = ["fade", "smoothleft", "smoothright", "slideup"]
            filter_complex = ""
            
            # Precise offset math: Previous accumulated duration minus the overlap
            offset = processed_files[0][1] - transition_dur
            
            t_type = random.choice(transitions)
            filter_complex += f"[0:v][1:v]xfade=transition={t_type}:duration={transition_dur}:offset={offset:.3f}[v1];"
            current_v = "[v1]"

            for i in range(2, len(processed_files)):
                # Accumulate actual written duration, minus overlap
                offset += (processed_files[i-1][1] - transition_dur)
                next_v = f"[v{i}]" if i < len(processed_files) - 1 else "[v_out]"
                t_type = random.choice(transitions)
                filter_complex += f"{current_v}[{i:d}:v]xfade=transition={t_type}:duration={transition_dur}:offset={offset:.3f}{next_v};"
                current_v = next_v

            out_map = current_v if len(processed_files) > 2 else "[v1]"

            cmd = ["ffmpeg", "-y"] + inputs + [
                "-filter_complex", filter_complex, 
                "-map", out_map, 
                "-c:v", "libx264", 
                "-preset", "fast", 
                "-crf", "22",
                "-pix_fmt", "yuv420p", 
                bg_video_file
            ]
            execute_ffmpeg(cmd)
        else:
            execute_ffmpeg(["ffmpeg", "-y", "-i", processed_files[0][0], "-c", "copy", bg_video_file])

        # =========================================================
        # PHASE 5: MASTERING & BURN-IN
        # =========================================================
        logger.info("🔥 Finalizing Audio Mix, Dark Wash, and Subtitle Burn...")
        ass_file = track_temp_file("subs.ass")
        create_ass_subtitles(word_timestamps, ass_file)
        
        final_file = track_temp_file("final.mp4")
        m_files = [f for f in os.listdir("music") if f.endswith(".mp3")] if os.path.exists("music") else []
        
        ffmpeg_cmd = ["ffmpeg", "-y", "-i", bg_video_file, "-i", voice_file]
        
        if m_files:
            bg_m = random.choice(m_files)
            ffmpeg_cmd.extend(["-stream_loop", "-1", "-i", os.path.join("music", bg_m)])
            filter_complex = (
                f"[0:v]drawbox=x=0:y=0:w=1080:h=1920:color=black@0.15:t=fill,ass='{ass_file}'[v];"
                "[1:a]asplit=2[v_mix][v_sc];"
                "[2:a]volume=0.15[bg_pre];"
                "[bg_pre][v_sc]sidechaincompress=threshold=-24dB:ratio=6:attack=10:release=250[bg_duck];"
                "[v_mix][bg_duck]amix=inputs=2:duration=first:dropout_transition=2[mixed];"
                "[mixed]volume=2.0,alimiter=limit=-1.5dB[a]"
            )
        else:
            filter_complex = (
                f"[0:v]drawbox=x=0:y=0:w=1080:h=1920:color=black@0.15:t=fill,ass='{ass_file}'[v];"
                "[1:a]alimiter=limit=-1.5dB[a]"
            )

        ffmpeg_cmd.extend([
            "-filter_complex", filter_complex,
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", 
            "-preset", "fast", 
            "-crf", "22",          # Optimal visual quality 
            "-maxrate", "8M",      # Caps bitrate for smooth social media uploads
            "-bufsize", "16M", 
            "-c:a", "aac", 
            "-b:a", "192k",        # HQ audio standard
            final_file
        ])
        
        execute_ffmpeg(ffmpeg_cmd)

        logger.info("📸 Extracting Cover Image & Uploading...")
        cover_file = track_temp_file("cover.jpg")
        execute_ffmpeg(["ffmpeg", "-y", "-ss", "00:00:01.500", "-i", final_file, "-vframes", "1", "-q:v", "2", cover_file])
        
        upload_to_youtube(final_file, data)
        upload_to_instagram(final_file, data.get('caption', ''), cover_image=cover_file)

        with open(posted_file, "a") as f: 
            f.write(article['link'] + "\n")
            
        logger.info("✅ SUCCESS: Post Live Pipeline Complete!")

    except Exception as e: 
        logger.error(f"❌ FATAL ERROR IN PIPELINE: {str(e)}")
        
    finally:
        logger.info("🧹 Initiating Strict Resource Cleanup...")
        for file_path in set(TEMP_FILES):
            try:
                if os.path.exists(file_path):
                    os.remove(file_path)
            except Exception as e:
                logger.debug(f"Could not delete temp file {file_path}: {e}")
                
        # Force garbage collection to free Tensors and Image arrays
        gc.collect()

if __name__ == "__main__":
    job()
