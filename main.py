# ===========================
# PRO CONTENT CREATOR ENGINE
# ELITE ENTERPRISE V74.2
# CI/CD RUNNER OPTIMIZED (STRICT SEQUENTIAL)
# Fixes applied: 
#   - Explicitly forced -r 30 to fix FFmpeg xfade 25fps mismatch (Error 234)
#   - Hardened Pollinations.ai fallback (Resolution caps, User-Agent, Prompt Truncation)
# ===========================

import os
import re
import gc
import sys
import json
import time
import math
import glob
import queue
import psutil
import signal
import shutil
import random
import logging
import platform
import threading
import traceback
import subprocess
import urllib.parse
import asyncio

from pathlib import Path
from datetime import datetime
from contextlib import contextmanager

import requests
import feedparser

from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# SSL Verification
try:
    import certifi
    _SSL_VERIFY = certifi.where()
except ImportError:
    _SSL_VERIFY = True

# =========================================================
# STRUCTURED TELEMETRY
# =========================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | [PID:%(process)d] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

logger = logging.getLogger("V74_ENGINE")

# =========================================================
# ML IMPORTS
# =========================================================

SEMANTIC_MODEL = None
SEMANTIC_FALLBACK = None

try:
    from sentence_transformers import SentenceTransformer, util
    logger.info("Loading semantic transformer model...")
    SEMANTIC_MODEL = SentenceTransformer("all-MiniLM-L6-v2")
except Exception as e:
    logger.warning(f"Semantic model unavailable: {e}")
    import difflib
    SEMANTIC_FALLBACK = difflib.SequenceMatcher

# =========================================================
# LOCAL IMPORTS
# =========================================================

from config import *
from uploaders import upload_to_youtube, upload_to_instagram
from ai_agents import generate_unified_content
from audio_engine import (
    generate_perfect_sync_audio,
    get_audio_duration,
    create_ass_subtitles
)

# =========================================================
# GLOBALS & RESOURCE LIMITS
# =========================================================

MEDIA_LOCK = threading.Lock()
POST_LOCK = threading.Lock()
TEMP_LOCK = threading.Lock()

USED_MEDIA_URLS = set()
TEMP_FILES = set()

ENGINE_START_TIME = time.time()

# GitHub Actions limit: 2 vCPUs total. 
# We run sequentially in Python, allocating both cores to FFmpeg.
MAX_FFMPEG_THREADS = 2 

TRANSITION_DURATION = 0.35
MINIMUM_CLIP_DURATION = 1.15

FFMPEG_TIMEOUT = 420

# =========================================================
# HTTP ADAPTER
# =========================================================

class TimeoutHTTPAdapter(HTTPAdapter):
    _CONNECT_TIMEOUT = 15   
    _READ_TIMEOUT    = 120   

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def send(self, *args, **kwargs):
        kwargs.setdefault("timeout", (self._CONNECT_TIMEOUT, self._READ_TIMEOUT))
        return super().send(*args, **kwargs)

session = requests.Session()
session.verify = _SSL_VERIFY

retry_strategy = Retry(
    total=5,
    backoff_factor=4.0,
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=["GET", "POST"]
)

adapter = TimeoutHTTPAdapter(
    pool_connections=10,
    pool_maxsize=10,
    max_retries=retry_strategy
)
session.mount("https://", adapter)
session.mount("http://", adapter)

# =========================================================
# MEMORY TELEMETRY
# =========================================================

def get_memory_mb():
    return round(psutil.Process(os.getpid()).memory_info().rss / 1024 / 1024, 2)

def log_memory_delta(stage_name, before_mb):
    after_mb = get_memory_mb()
    logger.info(f"[MEMORY] {stage_name} | Before={before_mb}MB | After={after_mb}MB | Delta={round(after_mb - before_mb, 2)}MB")

# =========================================================
# CLEANUP
# =========================================================

def register_temp_file(path):
    if not path: return path
    with TEMP_LOCK:
        TEMP_FILES.add(path)
    return path

def safe_delete(path):
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except Exception: pass

def cleanup_temp_files():
    logger.info("Running strict temp cleanup...")
    with TEMP_LOCK:
        files = list(TEMP_FILES)
    for f in files:
        safe_delete(f)
    with TEMP_LOCK:
        TEMP_FILES.clear()

# =========================================================
# VALIDATION
# =========================================================

def ensure_file_exists(path, minimum_bytes=1024):
    if not path or not os.path.exists(path): raise FileNotFoundError(path)
    if os.path.getsize(path) < minimum_bytes: raise ValueError(f"File too small: {path}")
    return True

def get_audio_duration_ffprobe(path):
    ensure_file_exists(path)
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=20
    )
    if result.returncode != 0: raise RuntimeError(result.stderr)
    return float(result.stdout.strip())

def validate_media_integrity(path):
    ensure_file_exists(path)
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name,duration", "-of", "json", path],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=15
        )
        if result.returncode != 0: return False
        info = json.loads(result.stdout)
        if not info.get("streams"): return False
        if float(info["streams"][0].get("duration", 0)) <= 0: return False
        return True
    except Exception: return False

def aggressive_gc(stage_name=""):
    logger.info(f"GC cleanup triggered: {stage_name}")
    gc.collect()

# =========================================================
# PROCESS CONTROL
# =========================================================

def terminate_process_tree(pid):
    try:
        parent = psutil.Process(pid)
        children = parent.children(recursive=True)
        for child in children:
            try: child.kill()
            except Exception: pass
        for child in children:
            try: child.wait(timeout=3)
            except Exception: pass
        try:
            parent.kill()
            parent.wait(timeout=5)
        except Exception: pass
    except Exception: pass

# =========================================================
# FFMPEG WATCHDOG
# =========================================================

class FFmpegExecutionError(Exception): pass

def stream_reader(pipe, q):
    try:
        for line in iter(pipe.readline, ''): q.put(line)
    finally: pipe.close()

def execute_ffmpeg(command, timeout=FFMPEG_TIMEOUT, validate_output=None, stage_name="ffmpeg"):
    start_time = time.time()
    logger.info(f"[FFMPEG START] {stage_name}")
    
    process = subprocess.Popen(
        command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, bufsize=1, universal_newlines=True
    )

    stderr_queue = queue.Queue()
    threading.Thread(target=stream_reader, args=(process.stderr, stderr_queue), daemon=True).start()
    
    stderr_lines = []
    line_counter = 0
    critical_patterns = ["error", "invalid", "failed", "unable", "corrupt", "cannot", "broken pipe", "conversion failed"]

    try:
        while True:
            if process.poll() is not None: break
            try:
                line = stderr_queue.get(timeout=0.2)
                stderr_lines.append(line)
                if len(stderr_lines) > 200: stderr_lines = stderr_lines[-200:]
                
                line_counter += 1
                is_progress = line.startswith("frame=") or line.startswith("size=")
                if not is_progress or line_counter % 100 == 0:
                    if any(p in line.lower() for p in critical_patterns):
                        logger.warning(line.strip())
            except queue.Empty: pass

            if time.time() - start_time > timeout:
                terminate_process_tree(process.pid)
                raise RuntimeError(f"FFmpeg timeout exceeded ({timeout}s)")

        if process.wait() != 0:
            raise FFmpegExecutionError(f"FFmpeg exit ({process.returncode}):\n" + "\n".join(stderr_lines[-30:]))
        
        if validate_output and not validate_media_integrity(validate_output):
            raise RuntimeError(f"Output integrity check failed: {validate_output}")

        logger.info(f"[FFMPEG COMPLETE] {stage_name} | {round(time.time() - start_time, 2)}s")
        return True
    finally:
        try: process.stderr.close()
        except Exception: pass

# =========================================================
# TEXT & SEMANTIC MATCHING
# =========================================================

def clean_text(text):
    if not text: return ""
    text = re.sub(r"\(.*?\)|\[.*?\]", "", text)
    text = re.sub(r"[^a-zA-Z0-9\.\,\!\?\:\;\'\"\-\ ]", "", text)
    return re.sub(r"\s+", " ", text).strip()

def calculate_semantic_similarity(script_text, media_tags):
    if not script_text or not media_tags: return 0.0
    try:
        if SEMANTIC_MODEL:
            emb1 = SEMANTIC_MODEL.encode(script_text, convert_to_tensor=True)
            emb2 = SEMANTIC_MODEL.encode(media_tags, convert_to_tensor=True)
            return float(util.cos_sim(emb1, emb2).item())
        return SEMANTIC_FALLBACK(None, script_text.lower(), media_tags.lower()).ratio()
    except Exception: return 0.0

def escape_ass_path(path):
    abs_path = os.path.abspath(path).replace("\\", "/")
    if platform.system() == "Windows" and len(abs_path) >= 2 and abs_path[1] == ":":
        abs_path = abs_path[0] + "\\:" + abs_path[2:]
    return abs_path.replace(":", "\\:").replace("'", "\\'").replace(" ", "\\ ")

# =========================================================
# AI IMAGE FALLBACK
# =========================================================

def generate_ai_image(prompt, filename):
    filename = register_temp_file(filename)
    
    # FIX: Truncate prompt to 150 chars to avoid Free-tier 400 Bad Request/500 errors
    safe_prompt = clean_text(prompt)[:150]
    encoded = urllib.parse.quote(f"Cinematic science documentary still, ultra realistic, 9:16 portrait, textless, {safe_prompt}")
    
    # FIX: Dropped to stable 1080x1920 to prevent free-tier GPU overload timeouts
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=1080&height=1920&nologo=true"
    
    # FIX: Added User-Agent. Free endpoints often block generic python-requests.
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    for attempt in range(3):
        try:
            logger.info(f"Generating AI image | Attempt {attempt+1}")
            response = session.get(url, headers=headers, stream=True, timeout=120)
            response.raise_for_status()
            with open(filename, "wb") as f:
                for chunk in response.iter_content(8192):
                    if chunk: f.write(chunk)
            ensure_file_exists(filename, minimum_bytes=5000)
            return True
        except Exception as e: 
            logger.warning(f"AI image generation error: {e}")
            time.sleep(15)
    return False

# =========================================================
# STOCK VIDEO RETRIEVAL
# =========================================================

def get_best_stock_video(scene_text, keyword, headers):
    best_url, best_score = None, 0.0
    queries = [keyword, f"{keyword} cinematic"]

    if PEXELS_KEY:
        for q in queries:
            try:
                response = session.get(f"https://api.pexels.com/videos/search?query={urllib.parse.quote(q)}&per_page=12&orientation=portrait", headers=headers, timeout=25)
                if response.status_code != 200: continue
                for vid in response.json().get("videos", []):
                    valid_files = [f for f in vid.get("video_files", []) if f.get("width", 0) >= 720]
                    if not valid_files: continue
                    media_url = sorted(valid_files, key=lambda x: x.get("width", 0), reverse=True)[0].get("link")
                    if not media_url: continue
                    score = calculate_semantic_similarity(scene_text, vid.get("url", "").replace("-", " "))
                    if score < MIN_SEMANTIC_SCORE or media_url in USED_MEDIA_URLS: continue
                    
                    if score > best_score:
                        best_score, best_url = score, media_url
            except Exception: pass

    if PIXABAY_KEY and not best_url:
        for q in queries:
            try:
                response = session.get(f"https://pixabay.com/api/videos/?key={PIXABAY_KEY}&q={urllib.parse.quote(q)}&per_page=12", timeout=25)
                if response.status_code != 200: continue
                for hit in response.json().get("hits", []):
                    large = hit.get("videos", {}).get("large", {})
                    if min(large.get("width", 0), large.get("height", 0)) < 720: continue
                    media_url = large.get("url")
                    score = calculate_semantic_similarity(scene_text, hit.get("tags", ""))
                    if score < MIN_SEMANTIC_SCORE or media_url in USED_MEDIA_URLS: continue
                    
                    if score > best_score:
                        best_score, best_url = score, media_url
            except Exception: pass

    if best_url: USED_MEDIA_URLS.add(best_url)
    return best_url

def download_media_worker(index, scene, headers):
    logger.info(f"Downloading scene media {index}")
    scene_text = clean_text(scene.get("text", ""))
    search_query = clean_text(scene.get("search_query", "science"))
    
    mp4_path = register_temp_file(f"media_{index}.mp4")
    image_path = register_temp_file(f"media_{index}.jpg")

    video_url = get_best_stock_video(scene_text, search_query, headers)
    if video_url:
        try:
            with session.get(video_url, stream=True, timeout=60) as r:
                r.raise_for_status()
                with open(mp4_path, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1024 * 128):
                        if chunk: f.write(chunk)
            if validate_media_integrity(mp4_path): return ("vid", mp4_path)
        except Exception as e:
            logger.warning(f"Video download failed: {e}")
            safe_delete(mp4_path)

    logger.info(f"Falling back to AI image for scene {index}")
    if generate_ai_image(clean_text(scene.get("image_prompt", scene_text)), image_path): 
        return ("img", image_path)
    return ("color", None)

# =========================================================
# KINETIC VIDEO PROCESSING
# =========================================================

def normalize_duration(value):
    return round(max(value, MINIMUM_CLIP_DURATION), 3)

def build_zoompan_filter(duration, seed_value=None):
    frames = max(int(duration * 30), 30)
    presets = [
        f"zoompan=z='min(zoom+0.0025,1.18)':x='iw/2-(iw/zoom)/2':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30",
        f"zoompan=z='1.12':x='(iw-iw/zoom)*(on/{frames})':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30",
        f"zoompan=z='1.15':x='iw/2-(iw/zoom)/2':y='(ih-ih/zoom)*(on/{frames})':d={frames}:s=1080x1920:fps=30"
    ]
    return random.Random(seed_value).choice(presets) if seed_value else random.choice(presets)

def process_clip_ffmpeg(payload):
    (index, media_type, input_file, duration) = payload
    duration = normalize_duration(duration)
    output_file = register_temp_file(f"processed_{index}.mp4")

    logger.info(f"Rendering clip {index} | Type={media_type} | Duration={duration}")

    post_chain = (
        "fps=30,"
        "setsar=1,"
        "format=yuv420p,"
        "eq=contrast=1.08:saturation=1.15,"
        "unsharp=5:5:0.8:3:3:0.4,"
        "settb=1/90000"
    )

    command = ["ffmpeg", "-y", "-threads", str(MAX_FFMPEG_THREADS)]

    if media_type == "img":
        zoom_filter = build_zoompan_filter(duration)
        filter_chain = f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,{zoom_filter},{post_chain}"
        command.extend(["-loop", "1", "-i", input_file, "-t", str(duration), "-vf", filter_chain, "-an"])
    elif media_type == "vid":
        pre_chain = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"
        zoom_filter_vid = "zoompan=z='min(max(zoom,pzoom)+0.0008,1.08)':d=1:x='iw/2-(iw/zoom)/2':y='ih/2-(ih/zoom)/2':s=1080x1920"
        command.extend(["-stream_loop", "-1", "-i", input_file, "-t", str(duration), "-vf", f"{pre_chain},{zoom_filter_vid},{post_chain}", "-an"])
    else:
        command.extend(["-f", "lavfi", "-i", f"color=c=#101820:s=1080x1920:r=30,noise=alls=12:allf=t+u,eq=brightness=-0.02:saturation=0.4,{post_chain}", "-t", str(duration), "-an"])

    # FIX: Explicitly forcing -r 30 on the output container ensures Pixabay's native 25fps 
    # doesn't bypass the filtergraph and break the final xfade assembly.
    command.extend([
        "-c:v", "libx264", "-preset", "medium", "-crf", "21", 
        "-pix_fmt", "yuv420p", "-r", "30", "-video_track_timescale", "90000", 
        "-movflags", "+faststart", output_file
    ])

    execute_ffmpeg(command, validate_output=output_file, stage_name=f"clip_{index}")
    return (output_file, duration)

# =========================================================
# TIMELINE MATH & XFADE
# =========================================================

def build_scene_durations(scenes, word_timestamps, total_audio_duration):
    if not scenes: return []
    char_counts = [max(len(clean_text(s.get("text", ""))), 1) for s in scenes]
    total_chars, cumulative, durations = sum(char_counts), 0, []

    for i, char_count in enumerate(char_counts):
        start_time = (cumulative / total_chars) * total_audio_duration
        cumulative += char_count
        end_time = total_audio_duration if i == len(scenes) - 1 else (cumulative / total_chars) * total_audio_duration
        
        raw_duration = max(end_time - start_time, MINIMUM_CLIP_DURATION)
        if i < len(scenes) - 1: raw_duration += TRANSITION_DURATION
        durations.append(normalize_duration(raw_duration))
    return durations

def build_xfade_video(processed_files):
    output_file = register_temp_file("timeline_master.mp4")
    if len(processed_files) == 1:
        shutil.copy(processed_files[0][0], output_file)
        return output_file

    transitions = ["fade", "smoothleft", "smoothright", "slideup", "slideright"]
    command = ["ffmpeg", "-y", "-threads", str(MAX_FFMPEG_THREADS)]
    for clip, _ in processed_files: command.extend(["-i", clip])

    filter_complex = []
    first_offset = round(processed_files[0][1] - TRANSITION_DURATION, 3)
    filter_complex.append(f"[0:v][1:v]xfade=transition={random.choice(transitions)}:duration={TRANSITION_DURATION}:offset={first_offset}[v1]")

    current_tag = "[v1]"
    accumulated = (processed_files[0][1] + processed_files[1][1] - 2 * TRANSITION_DURATION)

    for i in range(2, len(processed_files)):
        next_tag = f"[v{i}]" if i < len(processed_files) - 1 else "[vout]"
        filter_complex.append(f"{current_tag}[{i}:v]xfade=transition={random.choice(transitions)}:duration={TRANSITION_DURATION}:offset={round(accumulated, 3)}{next_tag}")
        current_tag = next_tag
        accumulated += processed_files[i][1] - TRANSITION_DURATION

    command.extend([
        "-filter_complex", ";".join(filter_complex), "-map", current_tag,
        "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-movflags", "+faststart", output_file
    ])

    execute_ffmpeg(command, validate_output=output_file, stage_name="xfade_assembly")
    return output_file

# =========================================================
# FINAL MASTERING
# =========================================================

def build_final_master(video_file, voice_file, subtitle_file):
    output_file = register_temp_file("final.mp4")
    music_files = [os.path.join("music", x) for x in os.listdir("music") if x.endswith(".mp3")] if os.path.exists("music") else []
    subtitle_path = escape_ass_path(subtitle_file)

    command = ["ffmpeg", "-y", "-threads", str(MAX_FFMPEG_THREADS), "-i", video_file, "-i", voice_file]

    if music_files:
        command.extend(["-stream_loop", "-1", "-i", random.choice(music_files)])
        filter_complex = (
            f"[0:v]drawbox=x=0:y=0:w=1080:h=1920:color=black@0.12:t=fill,ass='{subtitle_path}'[v];"
            "[1:a]highpass=f=120,lowpass=f=12000,acompressor=threshold=-18dB:ratio=3,alimiter=limit=-1.2dB[voice_proc];"
            "[voice_proc]asplit=2[voice_sc][voice_mix];"
            "[2:a]volume=0.13[music];"
            "[music][voice_sc]sidechaincompress=threshold=0.015:ratio=10:attack=20:release=300[ducked];"
            "[voice_mix][ducked]amix=inputs=2:duration=first:dropout_transition=2,loudnorm[a]"
        )
    else:
        filter_complex = (
            f"[0:v]drawbox=x=0:y=0:w=1080:h=1920:color=black@0.12:t=fill,ass='{subtitle_path}'[v];"
            "[1:a]highpass=f=120,lowpass=f=12000,acompressor=threshold=-18dB:ratio=3,alimiter=limit=-1.2dB,loudnorm[a]"
        )

    command.extend([
        "-filter_complex", filter_complex, "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-maxrate", "8M", "-bufsize", "16M",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", output_file
    ])

    execute_ffmpeg(command, validate_output=output_file, stage_name="final_master")
    return output_file

def extract_cover(video_file):
    cover = register_temp_file("cover.jpg")
    execute_ffmpeg(["ffmpeg", "-y", "-ss", "00:00:01.500", "-i", video_file, "-frames:v", "1", "-q:v", "2", cover], validate_output=cover, stage_name="cover_extract")
    return cover

# =========================================================
# ORCHESTRATION
# =========================================================

def load_posted_links():
    if not os.path.exists("posted.txt"): return []
    with open("posted.txt", "r", encoding="utf-8") as f: return [x.strip() for x in f.readlines() if x.strip()]

def append_posted_link(link):
    if not link: return
    with POST_LOCK:
        with open("posted.txt", "a", encoding="utf-8") as f: f.write(link + "\n")

def job():
    boot_memory = get_memory_mb()
    logger.info("================================")
    logger.info("V74.2 ENGINE BOOT (STRICT SEQUENTIAL)")
    logger.info("================================")

    try:
        # 1. AI Generation
        phase_memory = get_memory_mb()
        posted_links = load_posted_links()
        result = generate_unified_content(posted_links)

        article, data = result if isinstance(result, tuple) and len(result) == 2 else (None, result)
        if not data or not data.get("scenes"): raise RuntimeError("Invalid AI generated data.")
        
        scenes = data["scenes"]
        full_text = clean_text(" ".join([s.get("text", "") for s in scenes]))
        if not full_text: raise RuntimeError("Empty generated script.")

        log_memory_delta("content_generation", phase_memory)
        aggressive_gc("content_generation")

        # 2. Audio Generation
        phase_memory = get_memory_mb()
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_text))

        voice_file = register_temp_file("voice.mp3")
        ensure_file_exists(voice_file, minimum_bytes=5000)
        audio_duration = get_audio_duration_ffprobe(voice_file)

        if not word_timestamps:
            words = full_text.split()
            total_chars = sum(len(w) for w in words)
            current = 0.0
            word_timestamps = []
            for word in words:
                duration = (len(word) / total_chars) * audio_duration
                word_timestamps.append({"word": word, "start": current, "end": current + duration})
                current += duration

        log_memory_delta("audio_generation", phase_memory)
        aggressive_gc("audio_generation")

        # 3. Media Acquisition (STRICTLY SEQUENTIAL WITH POLITE JITTER)
        phase_memory = get_memory_mb()
        headers = {"Authorization": PEXELS_KEY} if PEXELS_KEY else {}
        media_results = [None] * len(scenes)

        for i, scene in enumerate(scenes):
            try:
                media_results[i] = download_media_worker(i, scene, headers)
            except Exception as e:
                logger.warning(f"Media worker failed for scene {i}: {e}")
                media_results[i] = ("color", None)
            
            # Polite Jitter: Ensures we do not fire off consecutive network requests 
            # too quickly, preventing API bans on free tiers.
            time.sleep(2)

        log_memory_delta("media_acquisition", phase_memory)
        aggressive_gc("media_acquisition")

        # 4. Clip Rendering (STRICTLY SEQUENTIAL)
        phase_memory = get_memory_mb()
        durations = build_scene_durations(scenes, word_timestamps, audio_duration)
        clip_payloads = [(i, m[0] if m else "color", m[1] if m else None, durations[i]) for i, m in enumerate(media_results)]
        
        processed_files = []
        for payload in clip_payloads:
            processed_files.append(process_clip_ffmpeg(payload))

        if not processed_files: raise RuntimeError("No clips were rendered.")

        log_memory_delta("clip_rendering", phase_memory)
        aggressive_gc("clip_rendering")

        # 5. Timeline Assembly
        phase_memory = get_memory_mb()
        timeline_video = build_xfade_video(processed_files)
        log_memory_delta("timeline_assembly", phase_memory)
        aggressive_gc("timeline_assembly")

        # 6. Final Mastering
        phase_memory = get_memory_mb()
        subtitle_file = register_temp_file("subs.ass")
        create_ass_subtitles(word_timestamps, subtitle_file)
        
        final_video = build_final_master(timeline_video, voice_file, subtitle_file)
        log_memory_delta("final_master", phase_memory)
        aggressive_gc("final_master")

        # 7. Upload
        cover_file = extract_cover(final_video)
        logger.info("Uploading to YouTube...")
        upload_to_youtube(final_video, data)

        logger.info("Uploading to Instagram...")
        upload_to_instagram(final_video, data.get("caption", ""), cover_image=cover_file)

        if article and isinstance(article, dict) and article.get("link"):
            append_posted_link(article["link"])

        logger.info("================================")
        logger.info(f"PIPELINE SUCCESS | Runtime={round(time.time() - ENGINE_START_TIME, 2)}s")
        logger.info("================================")

    except Exception as e:
        logger.error("FATAL PIPELINE FAILURE")
        logger.error(traceback.format_exc())
    finally:
        logger.info("Final cleanup sequence...")
        cleanup_temp_files()
        aggressive_gc("shutdown")

if __name__ == "__main__":
    try: job()
    except Exception as e: logger.error(traceback.format_exc())
    finally: cleanup_temp_files()
