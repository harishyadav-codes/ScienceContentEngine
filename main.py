# ===========================
# PRO CONTENT CREATOR ENGINE
# ELITE ENTERPRISE V77.1 (CLEAN ARCHITECTURE BUILD)
# AUDIT-HARDENED & DECOUPLED FROM AI_AGENTS
# ===========================

import os
import warnings

# =========================================================
# ENVIRONMENT VARIABLES FOR SILENCING NOISY LOGS
# =========================================================
os.environ["TOKENIZERS_PARALLELISM"] = "false"
os.environ["TRANSFORMERS_VERBOSITY"] = "error"
os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
os.environ["PYTORCH_ENABLE_MPS_FALLBACK"] = "0"
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"
warnings.filterwarnings("ignore")

import re
import gc
import sys
import json
import time
import math
import queue
import psutil
import shutil
import random
import logging
import asyncio 
import platform
import threading
import traceback
import subprocess
import concurrent.futures

# =========================================================
# STRUCTURED TELEMETRY & CLEAN LOGGING
# =========================================================

# Suppress 3rd party loggers completely
for noisy_logger in ['urllib3', 'requests', 'httpx', 'moviepy', 'imageio', 'PIL', 'matplotlib', 'asyncio', 'instagrapi', 'googleapiclient', 'filelock', 'fsspec']:
    logging.getLogger(noisy_logger).setLevel(logging.CRITICAL)

# Remove default root handlers
for handler in logging.root.handlers[:]:
    logging.root.removeHandler(handler)

class CleanFormatter(logging.Formatter):
    def format(self, record):
        return f"{record.getMessage()}"

logger = logging.getLogger("V77_ENGINE")
logger.setLevel(logging.INFO)
console_handler = logging.StreamHandler(sys.stdout)
console_handler.setFormatter(CleanFormatter())
logger.addHandler(console_handler)
logger.propagate = False

def format_error_log(e, module_name, function_name, scene=None, article=None, provider=None, query=None):
    logger.error("--------------------------------------------------")
    logger.error(f"[ERROR] Exception in {module_name}.{function_name}")
    if scene is not None:
        logger.error(f"Scene       : {scene}")
    if article is not None:
        logger.error(f"Article     : {article}")
    if provider is not None:
        logger.error(f"Provider    : {provider}")
    if query is not None:
        logger.error(f"Search Query: {query}")
    logger.error(f"Type        : {type(e).__name__}")
    logger.error(f"Message     : {str(e)}")
    logger.error("Stack Trace :")
    for line in traceback.format_exc().splitlines():
        logger.error(f"  {line}")
    logger.error("--------------------------------------------------")

# =========================================================
# LOCAL IMPORTS (Microservices)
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
# GLOBALS & LOCKS
# =========================================================

POST_LOCK = threading.Lock()
TEMP_LOCK = threading.Lock()

TEMP_FILES = set()
ENGINE_START_TIME = time.time()

MAX_FFMPEG_THREADS = 2
MAX_RENDER_WORKERS = 2

TRANSITION_DURATION = 0.35
MINIMUM_CLIP_DURATION = 1.15
FFMPEG_TIMEOUT = 420

# =========================================================
# MEMORY & PROCESS UTILS
# =========================================================

def get_memory_mb():
    process = psutil.Process(os.getpid())
    return round(process.memory_info().rss / 1024 / 1024, 2)

def log_memory_delta(stage_name, before_mb):
    after_mb = get_memory_mb()
    logger.debug(f"[DEBUG] [MEMORY] {stage_name} | Delta={round(after_mb - before_mb, 2)}MB")

def register_temp_file(path):
    if not path: return path
    with TEMP_LOCK: TEMP_FILES.add(path)
    return path

def safe_delete(path):
    try:
        if path and os.path.exists(path): os.remove(path)
    except Exception: pass

def cleanup_temp_files():
    with TEMP_LOCK:
        for f in list(TEMP_FILES): safe_delete(f)
        TEMP_FILES.clear()

def aggressive_gc(stage_name=""):
    try: gc.collect()
    except Exception: pass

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
        try: parent.kill()
        except Exception: pass
        try: parent.wait(timeout=5)
        except Exception: pass
    except Exception: pass

# =========================================================
# VALIDATION 
# =========================================================

def ensure_file_exists(path, minimum_bytes=1024):
    if not path or not os.path.exists(path): raise FileNotFoundError(path)
    size = os.path.getsize(path)
    if size < minimum_bytes: raise ValueError(f"File too small/corrupt: {path}")
    return True

def validate_media_integrity(path):
    try:
        ensure_file_exists(path)
        cmd = [
            "ffprobe", "-hide_banner", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=codec_name,width,height,duration",
            "-of", "json", path
        ]
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=15)
        if result.returncode != 0: return False
        info = json.loads(result.stdout)
        streams = info.get("streams", [])
        if not streams: return False
        if float(streams[0].get("duration", 0)) <= 0: return False
        return True
    except Exception:
        return False

def get_exact_video_duration(path):
    ensure_file_exists(path)
    try:
        cmd = ["ffprobe", "-hide_banner", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration", "-of", "json", path]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=10)
        return float(json.loads(res.stdout)["streams"][0]["duration"])
    except Exception:
        try:
            cmd2 = ["ffprobe", "-hide_banner", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path]
            return float(subprocess.run(cmd2, stdout=subprocess.PIPE, text=True, timeout=10).stdout.strip())
        except Exception:
            return 0.0

# =========================================================
# FFMPEG WATCHDOG & HELPERS
# =========================================================

class FFmpegExecutionError(Exception): pass
class FFmpegTimeoutError(Exception): pass

def stream_reader(pipe, q):
    try:
        for line in iter(pipe.readline, ''): q.put(line)
    finally: pipe.close()

def execute_ffmpeg(command, timeout=FFMPEG_TIMEOUT, validate_output=None, stage_name="ffmpeg"):
    start_time = time.time()
    process = subprocess.Popen(
        command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, bufsize=1, universal_newlines=True
    )
    stderr_queue = queue.Queue()
    threading.Thread(target=stream_reader, args=(process.stderr, stderr_queue), daemon=True).start()
    
    line_counter = 0
    critical = ["error", "invalid", "failed", "corrupt", "cannot", "broken pipe"]
    try:
        while True:
            if process.poll() is not None: break
            try:
                line = stderr_queue.get(timeout=0.2)
                line_counter += 1
                if not (line.startswith("frame=") or line.startswith("size=")) or line_counter % 100 == 0:
                    if any(p in line.lower() for p in critical): 
                        logger.debug(f"[DEBUG] [FFMPEG] {line.strip()}")
            except queue.Empty: pass
            if time.time() - start_time > timeout:
                terminate_process_tree(process.pid)
                raise FFmpegTimeoutError(f"Timeout at '{stage_name}'")
        if process.wait() != 0: raise FFmpegExecutionError(f"Exit code {process.returncode} at '{stage_name}'")
        if validate_output and not validate_media_integrity(validate_output):
            raise Exception("Integrity check failed")
        return True
    finally:
        try: process.stderr.close()
        except Exception: pass

def clean_text(text):
    if not text: return ""
    text = re.sub(r"\(.*?\)", "", text)
    text = re.sub(r"\[.*?\]", "", text)
    text = re.sub(r"[^a-zA-Z0-9\.\,\!\?\:\;\'\"\-\ ]", "", text)
    return re.sub(r"\s+", " ", text).strip()

def escape_ass_path(path):
    abs_path = os.path.abspath(path)
    if platform.system() == "Windows":
        abs_path = abs_path.replace("\\", "/")
        if len(abs_path) >= 2 and abs_path[1] == ":":
            abs_path = abs_path[0] + "\\:" + abs_path[2:]
    else: abs_path = abs_path.replace("\\", "\\\\")
    return abs_path.replace(":", "\\:").replace("'", "\\'").replace(" ", "\\ ")

# =========================================================
# ASSET HANDLER (DECOUPLED FROM AI_AGENTS)
# =========================================================

def download_media_worker(index, scene):
    """
    Checks if ai_agents.py successfully retrieved and provided a VLM segmented 
    video file via 'local_filepath'. If not, defaults to the stylistic fallback.
    """
    search_query = clean_text(scene.get("search_query", "science"))
    local_file = scene.get("local_filepath")

    logger.info(f"[ASSET] Scene {index+1} | Retrieving asset for '{search_query}'...")
    
    if local_file and os.path.exists(local_file):
        # Register the file generated by ai_agents to ensure main cleans it up on exit
        register_temp_file(local_file)
        
        if validate_media_integrity(local_file):
            logger.info(f"[SUCCESS] Scene {index+1} | VLM Segment assigned successfully.")
            return ("vid", local_file)
        else:
            logger.error(f"[ERROR] Scene {index+1} | VLM Segment failed FFmpeg integrity check.")
            safe_delete(local_file)

    logger.warning(f"[WARNING] Scene {index+1} | Asset missing/invalid. Using stylistic fallback.")
    return ("color", None)

# =========================================================
# KINETIC VIDEO PROCESSING
# =========================================================

def build_zoompan_filter(duration, seed_value=None):
    frames = max(math.ceil(duration * 30), 30)
    presets = [
        f"zoompan=z='min(zoom+0.0025,1.18)':x='iw/2-(iw/zoom)/2':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30",
        f"zoompan=z='1.12':x='(iw-iw/zoom)*(on/{frames})':y='ih/2-(ih/zoom)/2':d={frames}:s=1080x1920:fps=30",
        f"zoompan=z='1.15':x='iw/2-(iw/zoom)/2':y='(ih-ih/zoom)*(on/{frames})':d={frames}:s=1080x1920:fps=30"
    ]
    return (random.Random(seed_value) if seed_value is not None else random).choice(presets)

def process_clip_ffmpeg(payload):
    (index, media_type, input_file, duration) = payload
    output_file = register_temp_file(f"processed_{index}.mp4")

    logger.info(f"[RENDER] Scene {index+1} | Started FFmpeg processing")
    start_time = time.time()

    post_chain = "setsar=1,format=yuv420p,settb=1/30000,eq=contrast=1.08:saturation=1.15,unsharp=5:5:0.8:3:3:0.4,tpad=stop_mode=clone:stop_duration=2"
    command = ["ffmpeg", "-hide_banner", "-y", "-threads", str(MAX_FFMPEG_THREADS)]
    
    common_args = ["-an", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30", "-video_track_timescale", "30000", "-movflags", "+faststart", output_file]

    if media_type == "img":
        zoom_filter = build_zoompan_filter(duration)
        filter_chain = f"scale=1620:2880:force_original_aspect_ratio=increase:flags=lanczos,crop=1620:2880,fps=30,{zoom_filter},{post_chain}"
        command.extend(["-loop", "1", "-i", input_file, "-t", str(duration), "-vf", filter_chain] + common_args)
    elif media_type == "vid":
        zoom_filter_vid = "zoompan=z='min(max(zoom,pzoom)+0.0008,1.08)':d=1:x='iw/2-(iw/zoom)/2':y='ih/2-(ih/zoom)/2':s=1080x1920"
        filter_chain = f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,{zoom_filter_vid},{post_chain}"
        command.extend(["-stream_loop", "-1", "-fflags", "+genpts", "-i", input_file, "-t", str(duration), "-vf", filter_chain] + common_args)
    else:
        filter_chain = f"color=c=#101820:s=1080x1920:r=30,noise=alls=12:allf=t+u,eq=brightness=-0.02:saturation=0.4,{post_chain}"
        command.extend(["-f", "lavfi", "-i", filter_chain, "-t", str(duration), "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-pix_fmt", "yuv420p", "-r", "30", "-video_track_timescale", "30000", "-movflags", "+faststart", output_file])

    try:
        execute_ffmpeg(command, validate_output=output_file, stage_name=f"clip_{index}")
        actual_duration = get_exact_video_duration(output_file)
        if actual_duration < TRANSITION_DURATION * 2:
            actual_duration = duration 
        dur = time.time() - start_time
        logger.info(f"[SUCCESS] Scene {index+1} | Processing completed in {dur:.2f}s")
        return (output_file, actual_duration)
    except Exception as e:
        format_error_log(e, "main", "process_clip_ffmpeg", scene=index+1)
        raise

# =========================================================
# TIMELINE & MASTERING
# =========================================================

def build_scene_durations(scenes, word_timestamps, total_audio_duration):
    clip_durations = []
    SAFE_BUFFER = 0.15 
    
    if not word_timestamps:
        scene_texts = [clean_text(s.get("text", "")) for s in scenes]
        char_counts = [max(len(t), 1) for t in scene_texts]
        total_chars = sum(char_counts)
        cumulative = 0
        
        for i, char_count in enumerate(char_counts):
            start_time = (cumulative / total_chars) * total_audio_duration
            cumulative += char_count
            end_time = (cumulative / total_chars) * total_audio_duration
            if i == len(scenes) - 1: end_time = total_audio_duration
            
            spoken_dur = end_time - start_time
            if i < len(scenes) - 1:
                clip_dur = spoken_dur + TRANSITION_DURATION + SAFE_BUFFER
            else:
                clip_dur = spoken_dur + SAFE_BUFFER
                
            clip_dur = max(clip_dur, TRANSITION_DURATION * 2.5) 
            clip_durations.append(round(clip_dur, 3))
        return clip_durations

    current_wt_idx = 0
    num_wts = len(word_timestamps)
    
    for i, scene in enumerate(scenes):
        scene_text = clean_text(scene.get("text", ""))
        
        start_time = word_timestamps[current_wt_idx]['start'] if current_wt_idx < num_wts else 0.0
        words_in_scene = len(scene_text.split())
        current_wt_idx += max(words_in_scene, 1)
        
        end_idx = min(current_wt_idx - 1, num_wts - 1)
        if end_idx < num_wts and end_idx >= 0:
            end_time = word_timestamps[end_idx]['end']
        else:
            end_time = total_audio_duration
            
        if i == len(scenes) - 1:
            end_time = total_audio_duration
            
        spoken_duration = end_time - start_time
        
        if i < len(scenes) - 1:
            clip_dur = spoken_duration + TRANSITION_DURATION + SAFE_BUFFER
        else:
            clip_dur = spoken_duration + SAFE_BUFFER
            
        clip_dur = max(clip_dur, TRANSITION_DURATION * 2.5) 
        clip_durations.append(round(clip_dur, 3))
        
    return clip_durations


def build_xfade_video(processed_files):
    output_file = register_temp_file("timeline_master.mp4")
    if len(processed_files) == 1:
        shutil.copy(processed_files[0][0], output_file)
        return output_file

    transitions = ["fade", "smoothleft", "smoothright", "slideup", "slideright"]
    command = ["ffmpeg", "-hide_banner", "-y", "-threads", str(MAX_FFMPEG_THREADS)]
    for clip, _ in processed_files: command.extend(["-i", clip])

    filter_complex = []
    
    accumulated_duration = processed_files[0][1]
    first_offset = max(0.1, accumulated_duration - TRANSITION_DURATION)
    filter_complex.append(f"[0:v][1:v]xfade=transition={random.choice(transitions)}:duration={TRANSITION_DURATION}:offset={first_offset}[v1]")
    
    accumulated_duration += processed_files[1][1] - TRANSITION_DURATION
    current_tag = "[v1]"

    for i in range(2, len(processed_files)):
        offset = max(0.1, accumulated_duration - TRANSITION_DURATION)
        next_tag = f"[v{i}]" if i < len(processed_files) - 1 else "[vout]"
        filter_complex.append(f"{current_tag}[{i}:v]xfade=transition={random.choice(transitions)}:duration={TRANSITION_DURATION}:offset={offset}{next_tag}")
        current_tag = next_tag
        accumulated_duration += processed_files[i][1] - TRANSITION_DURATION

    command.extend(["-filter_complex", ";".join(filter_complex), "-map", current_tag, "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-r", "30", "-video_track_timescale", "30000", "-movflags", "+faststart", output_file])
    try:
        execute_ffmpeg(command, validate_output=output_file, stage_name="xfade_assembly")
        return output_file
    except Exception as e:
        format_error_log(e, "main", "build_xfade_video")
        raise

def build_final_master(video_file, voice_file, subtitle_file):
    output_file = register_temp_file("final.mp4")
    music_files = [os.path.join("music", x) for x in os.listdir("music") if x.endswith(".mp3")] if os.path.exists("music") else []

    command = ["ffmpeg", "-hide_banner", "-y", "-threads", str(MAX_FFMPEG_THREADS), "-i", video_file, "-i", voice_file]
    subtitle_path = escape_ass_path(subtitle_file)

    if music_files:
        command.extend(["-stream_loop", "-1", "-i", random.choice(music_files)])
        filter_complex = (
            f"[0:v]drawbox=x=0:y=0:w=1080:h=1920:color=black@0.12:t=fill,ass='{subtitle_path}'[v];"
            "[1:a]highpass=f=120,lowpass=f=12000,acompressor=threshold=-18dB:ratio=3,alimiter=limit=-1.2dB[voice_proc];"
            "[voice_proc]asplit=2[voice_sc][voice_mix];"
            "[2:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,volume=0.13[music];"
            "[music][voice_sc]sidechaincompress=threshold=0.015:ratio=10:attack=20:release=300[ducked];"
            "[voice_mix][ducked]amix=inputs=2:duration=first:dropout_transition=2,loudnorm[a]"
        )
    else:
        filter_complex = (
            f"[0:v]drawbox=x=0:y=0:w=1080:h=1920:color=black@0.12:t=fill,ass='{subtitle_path}'[v];"
            "[1:a]highpass=f=120,lowpass=f=12000,acompressor=threshold=-18dB:ratio=3,alimiter=limit=-1.2dB,loudnorm[a]"
        )

    command.extend(["-filter_complex", filter_complex, "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-maxrate", "8M", "-bufsize", "16M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", output_file])
    try:
        execute_ffmpeg(command, validate_output=output_file, stage_name="final_master")
        return output_file
    except Exception as e:
        format_error_log(e, "main", "build_final_master")
        raise

def extract_cover(video_file):
    cover = register_temp_file("cover.jpg")
    try:
        execute_ffmpeg(["ffmpeg", "-hide_banner", "-y", "-ss", "00:00:01.500", "-i", video_file, "-frames:v", "1", "-q:v", "2", cover], validate_output=cover, stage_name="cover_extract")
        return cover
    except Exception as e:
        format_error_log(e, "main", "extract_cover")
        raise

# =========================================================
# STATE LOGGING
# =========================================================

def load_posted_links():
    path = "posted.txt"
    return [x.strip() for x in open(path, "r", encoding="utf-8").readlines() if x.strip()] if os.path.exists(path) else []

def append_posted_link(link):
    if link:
        with POST_LOCK:
            open("posted.txt", "a", encoding="utf-8").write(link + "\n")

# =========================================================
# MAIN JOB
# =========================================================

def job():
    boot_memory = get_memory_mb()
    logger.info("==================================================")
    logger.info("🚀 CONTENT ENGINE STARTED")
    logger.info("==================================================")

    try:
        # 1. Content Generation (Delegated to ai_agents.py)
        logger.info("[INFO] 📰 Fetching RSS feeds & Starting Content Generation...")
        start_content = time.time()
        posted_links = load_posted_links()
        
        # 'generate_unified_content' handles VLM retrieval and populates 'local_filepath'
        result = generate_unified_content(posted_links)
        article, data = result if isinstance(result, tuple) and len(result) == 2 else (None, result)
        
        scenes = data.get("scenes", [])
        full_text = clean_text(" ".join([s.get("text", "") for s in scenes]))
        if not full_text: raise RuntimeError("Empty generated script.")
        
        logger.info(f"[SUCCESS] Content Generation completed in {time.time() - start_content:.2f}s")
        logger.info(f"[INFO] 📄 Selected Article: {article.get('title', 'Unknown') if article else 'Unknown'}")
        logger.info(f"[INFO] 🤖 Generated {len(scenes)} scenes")

        # 2. Audio Generation 
        logger.info("[TTS] 🎙️ Generating Voice...")
        start_tts = time.time()
        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_text))
        
        voice_file = register_temp_file("voice.mp3")
        ensure_file_exists(voice_file, minimum_bytes=5000)
        audio_duration = get_audio_duration(voice_file)
        
        if not word_timestamps:
            logger.warning("[WARNING] Whisper timestamps empty. Using character-proportion fallback.")
            words = full_text.split()
            total_chars = sum(len(w) for w in words)
            current = 0.0
            word_timestamps = []
            for word in words:
                duration = (len(word) / total_chars) * audio_duration
                word_timestamps.append({"word": word, "start": current, "end": current + duration})
                current += duration
                
        logger.info(f"[SUCCESS] Voice generated in {time.time() - start_tts:.2f}s (Duration: {audio_duration:.2f}s)")

        # 3. Media Asset Assignment
        logger.info(f"[ASSET] 📥 Processing VLM assets for {len(scenes)} scenes...")
        media_results = [None] * len(scenes)
        for i, scene in enumerate(scenes):
            media_results[i] = download_media_worker(i, scene)

        # 4. Dynamic Timeline Architecture
        durations = build_scene_durations(scenes, word_timestamps, audio_duration)
        clip_payloads = [(i, m[0], m[1], durations[i]) if m else (i, "color", None, durations[i]) for i, m in enumerate(media_results)]

        # 5. Parallel FFmpeg Renders
        processed_files = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_RENDER_WORKERS) as executor:
            for result in executor.map(process_clip_ffmpeg, clip_payloads):
                processed_files.append(result)

        # 6. Assembly & Finishing
        logger.info("[ASSEMBLY] Building XFade timeline video...")
        start_xfade = time.time()
        timeline_video = build_xfade_video(processed_files)
        logger.info(f"[SUCCESS] XFade timeline built in {time.time() - start_xfade:.2f}s")

        logger.info("[ASSEMBLY] Generating ASS subtitles...")
        start_subs = time.time()
        subtitle_file = register_temp_file("subs.ass")
        create_ass_subtitles(word_timestamps, subtitle_file)
        logger.info(f"[SUCCESS] Subtitles generated in {time.time() - start_subs:.2f}s")
        
        logger.info("[ASSEMBLY] Rendering Final Master Video...")
        start_master = time.time()
        final_video = build_final_master(timeline_video, voice_file, subtitle_file)
        logger.info(f"[SUCCESS] Final Master Video rendered in {time.time() - start_master:.2f}s")
        
        cover_file = extract_cover(final_video)

        # 7. Upload
        logger.info("[UPLOAD] 📤 Uploading to YouTube...")
        start_yt = time.time()
        try:
            upload_to_youtube(final_video, data)
            logger.info(f"[SUCCESS] YouTube Upload completed in {time.time() - start_yt:.2f}s")
        except Exception as e:
            format_error_log(e, "uploaders", "upload_to_youtube")
            
        logger.info("[UPLOAD] 📤 Uploading to Instagram...")
        start_ig = time.time()
        try:
            upload_to_instagram(final_video, data.get("caption", ""), cover_image=cover_file)
            logger.info(f"[SUCCESS] Instagram Upload completed in {time.time() - start_ig:.2f}s")
        except Exception as e:
            format_error_log(e, "uploaders", "upload_to_instagram")
        
        if article and isinstance(article, dict) and article.get("link"):
            append_posted_link(article["link"])

        logger.info("==================================================")
        logger.info(f"[SUCCESS] PIPELINE FINISHED SUCCESSFULLY | Runtime={round(time.time() - ENGINE_START_TIME, 2)}s")
        logger.info("==================================================")

    except Exception as e:
        logger.error("==================================================")
        logger.error("[ERROR] ❌ FATAL PIPELINE FAILURE")
        logger.error("==================================================")
        logger.error(f"Type        : {type(e).__name__}")
        logger.error(f"Message     : {str(e)}")
        logger.error("Stack Trace :")
        for line in traceback.format_exc().splitlines():
            logger.error(f"  {line}")
    finally:
        cleanup_temp_files()
        aggressive_gc("shutdown")

if __name__ == "__main__":
    job()
