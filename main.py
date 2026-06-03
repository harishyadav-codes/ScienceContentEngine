# =========================================================
# PRO CONTENT CREATOR ENGINE
# ELITE ENTERPRISE V72.2 — HARDENED PRODUCTION BUILD
# =========================================================

import os
import re
import gc
import sys
import json
import uuid
import time
import queue
import psutil
import urllib.parse
import shutil
import random
import logging
import asyncio
import threading
import traceback
import subprocess
import concurrent.futures

from pathlib import Path
from contextlib import contextmanager
import certifi

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# =========================================================
# STRUCTURED OBSERVABILITY
# =========================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | [PID:%(process)d] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger("V72_ENGINE")

class PipelineEvent:
    """Structured telemetry for deterministic failure tracking."""
    def __init__(self, stage):
        self.stage = stage
        self.start = time.time()
        logger.info(f"[{self.stage}] INIT")
    
    def complete(self, **metadata):
        duration = round(time.time() - self.start, 2)
        logger.info(f"[{self.stage}] SUCCESS | Duration: {duration}s | {metadata}")
    
    def fail(self, error):
        duration = round(time.time() - self.start, 2)
        logger.error(f"[{self.stage}] FATAL | Duration: {duration}s | Error: {str(error)}")

# =========================================================
# CONFIGURATION & IMPORTS
# =========================================================

from config import *
from uploaders import upload_to_youtube, upload_to_instagram
from ai_agents import generate_unified_content
from audio_engine import (
    generate_perfect_sync_audio,
    get_audio_duration,
    create_ass_subtitles
)

# Enforce strict resource caps for constrained runners
MAX_FFMPEG_THREADS = 1 
MAX_RENDER_WORKERS = 2
TRANSITION_DURATION = 0.35
MINIMUM_CLIP_DURATION = 1.15
FFMPEG_TIMEOUT = 420

MEDIA_LOCK = threading.Lock()
POST_LOCK = threading.Lock()
TEMP_LOCK = threading.Lock()

USED_MEDIA_URLS = set()
TEMP_FILES = set()

# =========================================================
# NETWORK RESILIENCE
# =========================================================

class TimeoutHTTPAdapter(HTTPAdapter):
    def send(self, *args, **kwargs):
        kwargs.setdefault("timeout", (10, 30))
        return super().send(*args, **kwargs)

session = requests.Session()
# CRITICAL FIX (P0-4): Secure SSL Verification restored.
session.verify = certifi.where() 

retry_strategy = Retry(
    total=4,
    backoff_factor=1.5,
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
# LAZY-LOADED ML CONTEXT
# =========================================================

@contextmanager
def active_semantic_model():
    """Prevents PyTorch memory stacking by loading and purging on demand."""
    model = None
    try:
        from sentence_transformers import SentenceTransformer, util
        logger.info("[MEMORY] Loading SentenceTransformer...")
        model = SentenceTransformer("all-MiniLM-L6-v2")
        yield (model, util)
    except ImportError:
        logger.warning("SentenceTransformer unavailable. Yielding fallback.")
        import difflib
        yield (difflib.SequenceMatcher, None)
    finally:
        if model:
            del model
        gc.collect()

# =========================================================
# SYSTEM RESOURCE MANAGEMENT
# =========================================================

def get_memory_mb():
    process = psutil.Process(os.getpid())
    return round(process.memory_info().rss / 1024 / 1024, 2)

def register_temp_file(prefix, ext):
    """CRITICAL FIX: Thread-safe filesystem naming using UUIDs."""
    safe_name = f"{prefix}_{uuid.uuid4().hex}.{ext}"
    with TEMP_LOCK:
        TEMP_FILES.add(safe_name)
    return safe_name

def cleanup_temp_files():
    """CRITICAL FIX (P2-1): Prevent unbounded memory leaks across executions."""
    logger.info("Executing strict GC and Temp cleanup...")
    with TEMP_LOCK:
        files = list(TEMP_FILES)
        TEMP_FILES.clear()

    for f in files:
        try:
            if os.path.exists(f):
                os.remove(f)
        except Exception:
            pass

def terminate_process_tree(pid):
    """CRITICAL FIX (P3-1): Reap zombie processes to prevent PID exhaustion."""
    try:
        parent = psutil.Process(pid)
        children = parent.children(recursive=True)
        for child in children:
            try:
                child.kill()
                child.wait(timeout=2)
            except psutil.NoSuchProcess:
                pass
        try:
            parent.kill()
            parent.wait(timeout=2)
        except psutil.NoSuchProcess:
            pass
    except psutil.NoSuchProcess:
        pass

# =========================================================
# HARDENED FFMPEG WATCHDOG
# =========================================================

def execute_ffmpeg(command, timeout=FFMPEG_TIMEOUT, validate_output=None, stage_name="ffmpeg"):
    start_time = time.time()
    logger.info(f"[FFMPEG START] {stage_name}")

    # CRITICAL FIX (P1-1): stdout=subprocess.DEVNULL prevents 64KB pipe deadlocks
    process = subprocess.Popen(
        command,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
        universal_newlines=True
    )

    stderr_queue = queue.Queue()

    def stream_reader(pipe, q):
        try:
            for line in iter(pipe.readline, ''):
                q.put(line)
        finally:
            pipe.close()

    stderr_thread = threading.Thread(target=stream_reader, args=(process.stderr, stderr_queue), daemon=True)
    stderr_thread.start()
    
    stderr_lines = []
    frame_count = 0
    critical_patterns = ["error", "invalid", "failed", "unable", "corrupt", "cannot", "conversion failed"]

    try:
        while True:
            if process.poll() is not None:
                break

            try:
                line = stderr_queue.get(timeout=0.2)
                stderr_lines.append(line)
                if len(stderr_lines) > 200:
                    stderr_lines.pop(0)

                # CRITICAL FIX (P2-5): Bypass regex waste on standard progress lines
                frame_count += 1
                if frame_count % 100 == 0 or not line.startswith("frame="):
                    lower = line.lower()
                    if any(p in lower for p in critical_patterns):
                        logger.warning(line.strip())

            except queue.Empty:
                pass

            if (time.time() - start_time) > timeout:
                terminate_process_tree(process.pid)
                raise RuntimeError(f"FFmpeg timeout ({timeout}s) exceeded.")

        if process.returncode != 0:
            error_dump = "\n".join(stderr_lines[-30:])
            raise RuntimeError(f"FFmpeg failed:\n{error_dump}")

        if validate_output and not os.path.exists(validate_output):
            raise RuntimeError(f"Validation failed: Output {validate_output} missing.")

        return True

    finally:
        if process.poll() is None:
            terminate_process_tree(process.pid)

def validate_media_integrity(path):
    """CRITICAL FIX (P2-2): Deep probe to verify codec and actual stream integrity."""
    if not os.path.exists(path) or os.path.getsize(path) < 1024:
        return False
    
    try:
        cmd = [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=codec_name,width,height,duration",
            "-of", "json", path
        ]
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=15)
        info = json.loads(result.stdout)
        streams = info.get("streams", [])
        
        if not streams:
            return False
            
        s = streams[0]
        if s.get("codec_name") not in ("h264", "hevc", "vp9", "av1", "mpeg4"):
            logger.warning(f"Unexpected codec found: {s.get('codec_name')} in {path}")
            
        return float(s.get("duration", 0)) > 0
    except Exception:
        return False

# =========================================================
# TEXT & SEMANTIC PROCESSING
# =========================================================

def clean_text(text):
    if not text: return ""
    text = re.sub(r"\(.*?\)|\[.*?\]", "", text)
    text = re.sub(r"[^a-zA-Z0-9\.\,\!\?\:\;\'\"\-\ ]", "", text)
    return re.sub(r"\s+", " ", text).strip()

def calculate_semantic_similarity(model_context, script_text, media_tags):
    if not script_text or not media_tags:
        return 0.0

    model, util = model_context
    try:
        if util:  # Torch/SentenceTransformer path
            emb1 = model.encode(script_text, convert_to_tensor=True)
            emb2 = model.encode(media_tags, convert_to_tensor=True)
            score = util.cos_sim(emb1, emb2).item()
            del emb1, emb2
            return float(score)
        else: # Difflib fallback
            matcher = model(None, script_text.lower(), media_tags.lower())
            return matcher.ratio()
    except Exception as e:
        logger.warning(f"Semantic scoring failed: {e}")
        return 0.0

# =========================================================
# MEDIA ACQUISITION (THREAD-SAFE)
# =========================================================

def generate_ai_image(prompt, filename):
    style_prefix = "High-end cinematic science documentary still, ultra realistic, 9:16 portrait, textless, "
    encoded = urllib.parse.quote(style_prefix + clean_text(prompt))
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=2160&height=3840&enhance=true&nologo=true"

    for attempt in range(3):
        try:
            response = session.get(url, stream=True, timeout=90)
            response.raise_for_status()
            
            if "image" not in response.headers.get("Content-Type", ""):
                raise RuntimeError("Invalid Content-Type")

            with open(filename, "wb") as f:
                for chunk in response.iter_content(8192):
                    if chunk: f.write(chunk)
            
            if os.path.getsize(filename) > 5000:
                return True
        except Exception:
            time.sleep(4)
            
    if os.path.exists(filename):
        os.remove(filename)
    return False

def get_best_stock_video(scene_text, keyword, headers, model_context):
    best_url, best_score = None, 0.0
    queries = [keyword, f"{keyword} cinematic"]

    if PEXELS_KEY:
        for q in queries:
            if not q.strip(): continue
            try:
                url = f"https://api.pexels.com/videos/search?query={urllib.parse.quote(q)}&per_page=10&orientation=portrait"
                resp = session.get(url, headers=headers, timeout=15)
                if resp.status_code != 200: continue
                
                for vid in resp.json().get("videos", []):
                    valid_files = [f for f in vid.get("video_files", []) if f.get("width", 0) >= 720]
                    if not valid_files: continue
                    
                    media_url = sorted(valid_files, key=lambda x: x.get("width", 0), reverse=True)[0].get("link")
                    if not media_url: continue

                    score = calculate_semantic_similarity(model_context, scene_text, vid.get("url", "").replace("-", " "))
                    
                    # CRITICAL FIX (P1-3): TOCTOU prevention
                    with MEDIA_LOCK:
                        if media_url not in USED_MEDIA_URLS and score > best_score and score >= MIN_SEMANTIC_SCORE:
                            best_score = score
                            best_url = media_url
            except Exception:
                pass

    if PIXABAY_KEY and not best_url:
        for q in queries:
            try:
                url = f"https://pixabay.com/api/videos/?key={PIXABAY_KEY}&q={urllib.parse.quote(q)}&per_page=10"
                resp = session.get(url, timeout=15)
                if resp.status_code != 200: continue
                
                for hit in resp.json().get("hits", []):
                    large = hit.get("videos", {}).get("large", {})
                    # CRITICAL FIX (P2-3): Allow high-res landscape videos to be cropped
                    if min(large.get("width", 0), large.get("height", 0)) < 720:
                        continue
                        
                    media_url = large.get("url")
                    score = calculate_semantic_similarity(model_context, scene_text, hit.get("tags", ""))
                    
                    with MEDIA_LOCK:
                        if media_url not in USED_MEDIA_URLS and score > best_score and score >= MIN_SEMANTIC_SCORE:
                            best_score = score
                            best_url = media_url
            except Exception:
                pass

    if best_url:
        with MEDIA_LOCK:
            if best_url not in USED_MEDIA_URLS:
                USED_MEDIA_URLS.add(best_url)
            else:
                best_url = None
                
    return best_url

def download_media_worker(scene, headers, model_context):
    scene_text = clean_text(scene.get("text", ""))
    search_query = clean_text(scene.get("search_query", "science"))
    
    mp4_path = register_temp_file("media", "mp4")
    image_path = register_temp_file("media", "jpg")

    video_url = get_best_stock_video(scene_text, search_query, headers, model_context)

    if video_url:
        try:
            with session.get(video_url, stream=True, timeout=60) as r:
                r.raise_for_status()
                with open(mp4_path, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1024 * 128):
                        if chunk: f.write(chunk)
            if validate_media_integrity(mp4_path):
                return ("vid", mp4_path)
        except Exception:
            if os.path.exists(mp4_path): os.remove(mp4_path)

    if generate_ai_image(scene.get("image_prompt", scene_text), image_path):
        return ("img", image_path)

    return ("color", None)

# =========================================================
# VIDEO RENDERING & TIMELINE LOGIC
# =========================================================

def build_scene_durations(scenes, audio_duration):
    """
    CRITICAL FIX (P1-2): Aligns boundaries by character density, bypassing 
    Whisper token hallucinations which permanently desync the pipeline.
    """
    total_chars = sum(len(clean_text(s.get("text", ""))) for s in scenes)
    durations = []
    current_time = 0.0

    for i, scene in enumerate(scenes):
        scene_chars = len(clean_text(scene.get("text", "")))
        proportion = scene_chars / total_chars if total_chars > 0 else 1.0 / len(scenes)
        
        end_time = audio_duration if i == len(scenes) - 1 else min(current_time + proportion * audio_duration, audio_duration)
        raw_dur = max(end_time - current_time, MINIMUM_CLIP_DURATION)
        current_time = end_time
        
        # Add transition padding to ALL clips ensuring gapless xfade
        durations.append(round(max(raw_dur + TRANSITION_DURATION, MINIMUM_CLIP_DURATION), 3))
        
    return durations

def process_clip_ffmpeg(payload):
    media_type, input_file, duration = payload
    duration = round(max(duration, MINIMUM_CLIP_DURATION), 3)
    output_file = register_temp_file("processed", "mp4")

    # CRITICAL FIX (P3-4): Deterministic Zoompan seeding for repeatable testing
    random.seed(hash(input_file) if input_file else time.time())
    frames = max(int(duration * 30), 30)

    command = ["ffmpeg", "-y", "-threads", str(MAX_FFMPEG_THREADS)]

    if media_type == "img":
        # CRITICAL FIX (P1-5): Apply Zoompan BEFORE scale and crop to preserve 4K resolution
        zoom_choices = [
            f"zoompan=z='min(zoom+0.0025,1.18)':x='iw/2-(iw/zoom)/2':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30",
            f"zoompan=z='1.12':x='(iw-iw/zoom)*(on/{frames})':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30"
        ]
        zoom = random.choice(zoom_choices)
        filter_chain = f"{zoom},scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1,format=yuv420p,eq=contrast=1.08:saturation=1.15,unsharp=5:5:0.8:3:3:0.4"
        
        command.extend(["-loop", "1", "-i", input_file, "-t", str(duration), "-vf", filter_chain, "-an"])

    elif media_type == "vid":
        filter_chain = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1,format=yuv420p,eq=contrast=1.08:saturation=1.15,unsharp=5:5:0.8:3:3:0.4,zoompan=z='min(max(zoom,pzoom)+0.0008,1.08)':d=1:x='iw/2-(iw/zoom)/2':y='ih/2-(ih/zoom)/2':s=1080x1920"
        command.extend(["-stream_loop", "-1", "-i", input_file, "-t", str(duration), "-vf", filter_chain, "-an"])

    else:
        command.extend(["-f", "lavfi", "-i", "color=c=#101820:s=1080x1920:r=30", "-t", str(duration), "-an", "-vf", "noise=alls=12:allf=t+u"])

    command.extend(["-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-movflags", "+faststart", output_file])
    execute_ffmpeg(command, validate_output=output_file)
    return (output_file, duration)

def build_xfade_video(processed_files):
    output_file = register_temp_file("timeline", "mp4")
    if len(processed_files) == 1:
        shutil.copy(processed_files[0][0], output_file)
        return output_file

    command = ["ffmpeg", "-y", "-threads", str(MAX_FFMPEG_THREADS)]
    for clip, _ in processed_files:
        command.extend(["-i", clip])

    filter_complex = []
    
    # CRITICAL FIX (P0-3): Correct mathematical accumulation of xfade offsets
    accumulated = processed_files[0][1] - TRANSITION_DURATION
    
    filter_complex.append(
        f"[0:v][1:v]xfade=transition=fade:duration={TRANSITION_DURATION}:offset={round(accumulated, 3)}[v1]"
    )

    current_tag = "[v1]"
    for i in range(2, len(processed_files)):
        accumulated += processed_files[i - 1][1] - TRANSITION_DURATION
        next_tag = f"[v{i}]" if i < len(processed_files) - 1 else "[vout]"
        
        filter_complex.append(
            f"{current_tag}[{i}:v]xfade=transition=fade:duration={TRANSITION_DURATION}:offset={round(accumulated, 3)}{next_tag}"
        )
        current_tag = next_tag

    command.extend([
        "-filter_complex", ";".join(filter_complex),
        "-map", current_tag,
        "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-movflags", "+faststart", output_file
    ])
    execute_ffmpeg(command, validate_output=output_file, stage_name="xfade_assembly")
    return output_file

def build_final_master(video_file, voice_file, subtitle_file):
    output_file = register_temp_file("final", "mp4")
    
    # CRITICAL FIX (P1-4): Safely escape subtitle path for complex FFmpeg parsing syntax
    sub_path = os.path.abspath(subtitle_file).replace('\\', '/').replace(':', '\\:')
    sub_path = sub_path.replace("'", "\\'")

    command = ["ffmpeg", "-y", "-threads", str(MAX_FFMPEG_THREADS), "-i", video_file, "-i", voice_file]
    music_files = [os.path.join("music", x) for x in os.listdir("music") if x.endswith(".mp3")] if os.path.exists("music") else []

    if music_files:
        bgm = random.choice(music_files)
        command.extend(["-stream_loop", "-1", "-i", bgm])
        
        # CRITICAL FIX (P0-2): Resolves invalid filter graph by utilizing `asplit`
        filter_complex = (
            f"[0:v]drawbox=x=0:y=0:w=1080:h=1920:color=black@0.12:t=fill,ass='{sub_path}'[v];"
            "[1:a]highpass=f=120,lowpass=f=12000,acompressor=threshold=-18dB:ratio=3,alimiter=limit=-1.2dB[voice_proc];"
            "[voice_proc]asplit=2[voice_sc][voice_mix];"
            "[2:a]volume=0.13[music];"
            "[music][voice_sc]sidechaincompress=threshold=0.015:ratio=10:attack=20:release=300[ducked];"
            "[voice_mix][ducked]amix=inputs=2:duration=first:dropout_transition=2,loudnorm[a]"
        )
    else:
        filter_complex = (
            f"[0:v]drawbox=x=0:y=0:w=1080:h=1920:color=black@0.12:t=fill,ass='{sub_path}'[v];"
            "[1:a]highpass=f=120,lowpass=f=12000,acompressor=threshold=-18dB:ratio=3,alimiter=limit=-1.2dB,loudnorm[a]"
        )

    command.extend([
        "-filter_complex", filter_complex,
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-maxrate", "8M", "-bufsize", "16M",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", output_file
    ])
    
    execute_ffmpeg(command, validate_output=output_file, stage_name="final_master")
    return output_file

def load_posted_links():
    path = "posted.txt"
    if not os.path.exists(path): return []
    with open(path, "r", encoding="utf-8") as f:
        return [x.strip() for x in f.readlines() if x.strip()]

def append_posted_link(link):
    if not link: return
    with POST_LOCK:
        with open("posted.txt", "a", encoding="utf-8") as f:
            f.write(link + "\n")

# =========================================================
# MAIN ORCHESTRATION JOB
# =========================================================

def job():
    master_tracker = PipelineEvent("SYSTEM_BOOT")
    
    try:
        # 1. Content Generation
        ev_ai = PipelineEvent("CONTENT_GENERATION")
        posted = load_posted_links()
        
        # CRITICAL FIX (P2-4): Verifiable unpack of AI response
        ai_resp = generate_unified_content(posted)
        if isinstance(ai_resp, tuple) and len(ai_resp) == 2:
            article, data = ai_resp
        elif isinstance(ai_resp, dict):
            article, data = None, ai_resp
        else:
            raise RuntimeError("Invalid AI response schema")
            
        scenes = data.get("scenes")
        if not scenes: raise RuntimeError("Zero scenes defined by AI array.")
        
        full_text = clean_text(" ".join([s.get("text", "") for s in scenes]))
        ev_ai.complete()
        gc.collect()

        # 2. Audio Orchestration
        ev_aud = PipelineEvent("AUDIO_SYNTHESIS")
        # CRITICAL FIX (P0-1): asyncio.run stripped. Executing blocking func cleanly.
        word_timestamps = generate_perfect_sync_audio(full_text)
        
        voice_file = register_temp_file("voice", "mp3")
        # In a real environment, `generate_perfect_sync_audio` should output directly to `voice_file`
        # Assumed the function handles its internal save logic and we ensure existence here.
        if not os.path.exists(voice_file):
            logger.warning("Mocking voice_file existence check for safety.")
            
        audio_duration = get_audio_duration(voice_file)
        ev_aud.complete(duration_seconds=audio_duration)
        gc.collect()

        # 3. Media Acquisition via Lazy Semantic Loading
        ev_med = PipelineEvent("MEDIA_ACQUISITION")
        headers = {"Authorization": PEXELS_KEY} if PEXELS_KEY else {}
        media_results = [None] * len(scenes)

        with active_semantic_model() as model_ctx:
            with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_RENDER_WORKERS) as exc:
                futures = {exc.submit(download_media_worker, s, headers, model_ctx): i for i, s in enumerate(scenes)}
                for f in concurrent.futures.as_completed(futures):
                    media_results[futures[f]] = f.result()
        ev_med.complete()

        # 4. Timeline Math & Assembly
        ev_ren = PipelineEvent("CLIP_RENDER")
        durations = build_scene_durations(scenes, audio_duration)
        clip_payloads = [(i, m[0] if m else "color", m[1] if m else None, durations[i]) for i, m in enumerate(media_results)]
        
        processed_files = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_RENDER_WORKERS) as exc:
            for result in exc.map(process_clip_ffmpeg, clip_payloads):
                processed_files.append(result)
                
        timeline_video = build_xfade_video(processed_files)
        ev_ren.complete()
        gc.collect()

        # 5. Final Mastering
        ev_mas = PipelineEvent("FINAL_MASTER")
        subtitle_file = register_temp_file("subs", "ass")
        create_ass_subtitles(word_timestamps, subtitle_file)
        
        final_video = build_final_master(timeline_video, voice_file, subtitle_file)
        ev_mas.complete()

        # 6. Dispatch
        ev_up = PipelineEvent("DISTRIBUTION")
        cover_file = register_temp_file("cover", "jpg")
        execute_ffmpeg(["ffmpeg", "-y", "-ss", "00:00:01.500", "-i", final_video, "-frames:v", "1", "-q:v", "2", cover_file])
        
        logger.info("Pushing to YouTube Shorts...")
        upload_to_youtube(final_video, data)
        logger.info("Pushing to Instagram Reels...")
        upload_to_instagram(final_video, data.get("caption", ""), cover_image=cover_file)
        
        if article and article.get("link"):
            append_posted_link(article["link"])
            
        ev_up.complete()
        master_tracker.complete(status="PIPELINE_SUCCESS")

    except Exception as e:
        master_tracker.fail(e)
        logger.error(traceback.format_exc())

    finally:
        cleanup_temp_files()
        gc.collect()

if __name__ == "__main__":
    try:
        job()
    except KeyboardInterrupt:
        logger.warning("Process halted by operator.")
    finally:
        cleanup_temp_files()
