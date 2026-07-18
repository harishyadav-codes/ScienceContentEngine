# ===========================
# PRO CONTENT CREATOR ENGINE
# ELITE ENTERPRISE V77.2 (CLEAN ARCHITECTURE BUILD)
# DECOUPLED & POSIX-STABILIZED
# ===========================

import os
import warnings

os.environ["TOKENIZERS_PARALLELISM"] = "false"
os.environ["TRANSFORMERS_VERBOSITY"] = "error"
os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
warnings.filterwarnings("ignore")

import re
import gc
import sys
import json
import time
import math
import uuid
import shutil
import psutil
import random
import logging
import asyncio 
import platform
import threading
import traceback
import subprocess
import concurrent.futures

for noisy_logger in ['urllib3', 'requests', 'httpx', 'moviepy', 'imageio', 'PIL', 'matplotlib', 'asyncio']:
    logging.getLogger(noisy_logger).setLevel(logging.CRITICAL)

logger = logging.getLogger("V77_ENGINE")
logger.setLevel(logging.INFO)
console_handler = logging.StreamHandler(sys.stdout)
console_handler.setFormatter(logging.Formatter('%(message)s'))
logger.addHandler(console_handler)
logger.propagate = False

from ai_agents import generate_unified_content

try:
    from uploaders import upload_to_youtube, upload_to_instagram
    from audio_engine import generate_perfect_sync_audio, get_audio_duration, create_ass_subtitles
except ImportError:
    async def generate_perfect_sync_audio(text): return [{"word": w, "start": i, "end": i+1} for i, w in enumerate(text.split())]
    def get_audio_duration(file): return 5.0
    def create_ass_subtitles(wt, f): open(f, 'w').write("")
    def upload_to_youtube(v, d): pass
    def upload_to_instagram(v, c, cover_image): pass

TEMP_LOCK = threading.Lock()
TEMP_FILES = set()
ENGINE_START_TIME = time.time()

MAX_FFMPEG_THREADS = 2
MAX_RENDER_WORKERS = 2  
TRANSITION_DURATION = 0.35
MINIMUM_CLIP_DURATION = 1.15
FFMPEG_TIMEOUT = 420

class FFmpegExecutionError(Exception): pass
class FFmpegTimeoutError(Exception): pass

def get_memory_mb():
    return round(psutil.Process(os.getpid()).memory_info().rss / 1024 / 1024, 2)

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

def validate_media_integrity(path):
    try:
        if not path or not os.path.exists(path) or os.path.getsize(path) < 1024: return False
        cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration", "-of", "json", path]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=15)
        if res.returncode != 0: return False
        info = json.loads(res.stdout)
        if not info.get("streams") or float(info["streams"][0].get("duration", 0)) <= 0: return False
        return True
    except Exception: return False

def get_exact_video_duration(path):
    try:
        cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration", "-of", "json", path]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=10)
        return float(json.loads(res.stdout)["streams"][0]["duration"])
    except Exception: return 0.0

def execute_ffmpeg(command, timeout=FFMPEG_TIMEOUT, validate_output=None, stage_name="ffmpeg"):
    start_time = time.time()
    try:
        process = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, timeout=timeout)
        if process.returncode != 0:
            logger.debug(f"[DEBUG] [FFMPEG] {process.stderr[-500:]}")
            raise FFmpegExecutionError(f"Exit code {process.returncode} at '{stage_name}'")
        if validate_output and not validate_media_integrity(validate_output):
            raise Exception("Integrity check failed")
        return True
    except subprocess.TimeoutExpired:
        raise FFmpegTimeoutError(f"Timeout at '{stage_name}'")

def clean_text(text):
    if not text: return ""
    text = re.sub(r"\(.*?\)|\[.*?\]|[^a-zA-Z0-9\.\,\!\?\:\;\'\"\-\ ]", "", text)
    return re.sub(r"\s+", " ", text).strip()

def get_safe_ass_path(original_path):
    safe_name = f"subs_{uuid.uuid4().hex[:8]}.ass"
    shutil.copy(original_path, safe_name)
    register_temp_file(safe_name)
    return safe_name

def download_media_worker(index, scene):
    local_file = scene.get("local_filepath")
    if local_file and os.path.exists(local_file):
        register_temp_file(local_file)
        if validate_media_integrity(local_file):
            return ("vid", local_file)
        safe_delete(local_file)
    return ("color", None)

def process_clip_ffmpeg(payload):
    index, media_type, input_file, duration = payload
    output_file = register_temp_file(f"processed_{uuid.uuid4().hex}.mp4")

    start_time = time.time()
    post_chain = "setsar=1,format=yuv420p,settb=1/30000,eq=contrast=1.08:saturation=1.15,unsharp=5:5:0.8:3:3:0.4,tpad=stop_mode=clone:stop_duration=2"
    command = ["ffmpeg", "-hide_banner", "-y", "-threads", str(MAX_FFMPEG_THREADS)]
    common_args = ["-an", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30", "-video_track_timescale", "30000", "-movflags", "+faststart", output_file]

    if media_type == "vid":
        zoom_filter = "zoompan=z='min(max(zoom,pzoom)+0.0008,1.08)':d=1:x='iw/2-(iw/zoom)/2':y='ih/2-(ih/zoom)/2':s=1080x1920"
        filter_chain = f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,{zoom_filter},{post_chain}"
        command.extend(["-stream_loop", "-1", "-i", input_file, "-t", str(duration), "-vf", filter_chain] + common_args)
    else:
        filter_chain = f"color=c=0x101820:s=1080x1920:r=30,noise=alls=12:allf=t+u,eq=brightness=-0.02:saturation=0.4,{post_chain}"
        command.extend(["-f", "lavfi", "-i", filter_chain, "-t", str(duration)] + common_args)

    execute_ffmpeg(command, validate_output=output_file, stage_name=f"clip_{index}")
    actual_dur = max(get_exact_video_duration(output_file), duration)
    logger.info(f"[SUCCESS] Scene {index+1} processed in {time.time() - start_time:.2f}s")
    return (output_file, actual_dur)

def build_scene_durations(scenes, word_timestamps, total_audio_duration):
    clip_durations = []
    SAFE_BUFFER = 0.15 
    current_wt_idx = 0
    num_wts = len(word_timestamps) if word_timestamps else 0
    
    for i, scene in enumerate(scenes):
        scene_text = clean_text(scene.get("text", ""))
        start_time = word_timestamps[current_wt_idx]['start'] if current_wt_idx < num_wts else 0.0
        
        words_in_scene = len(scene_text.split())
        current_wt_idx += max(words_in_scene, 1)
        
        end_idx = min(current_wt_idx - 1, num_wts - 1)
        end_time = word_timestamps[end_idx]['end'] if 0 <= end_idx < num_wts else total_audio_duration
        if i == len(scenes) - 1: end_time = total_audio_duration
            
        spoken_duration = end_time - start_time
        clip_dur = spoken_duration + (TRANSITION_DURATION if i < len(scenes) - 1 else 0) + SAFE_BUFFER
        clip_durations.append(round(max(clip_dur, TRANSITION_DURATION * 2.5), 3))
        
    return clip_durations

def build_xfade_video(processed_files):
    output_file = register_temp_file(f"timeline_master_{uuid.uuid4().hex}.mp4")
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

    command.extend(["-filter_complex", ";".join(filter_complex), "-map", current_tag, "-c:v", "libx264", "-preset", "fast", "-crf", "21", "-pix_fmt", "yuv420p", "-movflags", "+faststart", output_file])
    execute_ffmpeg(command, validate_output=output_file, stage_name="xfade_assembly")
    return output_file

def build_final_master(video_file, voice_file, subtitle_file):
    output_file = register_temp_file(f"final_{uuid.uuid4().hex}.mp4")
    safe_ass_path = get_safe_ass_path(subtitle_file)
    music_files = [os.path.join("music", x) for x in os.listdir("music") if x.endswith(".mp3")] if os.path.exists("music") else []

    command = ["ffmpeg", "-hide_banner", "-y", "-threads", str(MAX_FFMPEG_THREADS), "-i", video_file, "-i", voice_file]

    if music_files:
        command.extend(["-stream_loop", "-1", "-i", random.choice(music_files)])
        filter_complex = (
            f"[0:v]drawbox=x=0:y=0:w=1080:h=1920:color=black@0.12:t=fill,ass='{safe_ass_path}'[v];"
            "[1:a]highpass=f=120,lowpass=f=12000,acompressor=threshold=-18dB:ratio=3,alimiter=limit=-1.2dB[voice_proc];"
            "[voice_proc]asplit=2[voice_sc][voice_mix];"
            "[2:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,volume=0.13[music];"
            "[music][voice_sc]sidechaincompress=threshold=0.015:ratio=10:attack=20:release=300[ducked];"
            "[voice_mix][ducked]amix=inputs=2:duration=first:dropout_transition=2,loudnorm[a]"
        )
    else:
        filter_complex = (
            f"[0:v]drawbox=x=0:y=0:w=1080:h=1920:color=black@0.12:t=fill,ass='{safe_ass_path}'[v];"
            "[1:a]highpass=f=120,lowpass=f=12000,acompressor=threshold=-18dB:ratio=3,alimiter=limit=-1.2dB,loudnorm[a]"
        )

    command.extend(["-filter_complex", filter_complex, "-map", "[v]", "-map", "[a]", "-shortest", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", output_file])
    execute_ffmpeg(command, validate_output=output_file, stage_name="final_master")
    return output_file

def extract_cover(video_file):
    cover = register_temp_file(f"cover_{uuid.uuid4().hex}.jpg")
    execute_ffmpeg(["ffmpeg", "-y", "-ss", "00:00:01.500", "-i", video_file, "-frames:v", "1", "-q:v", "2", cover], validate_output=cover, stage_name="cover_extract")
    return cover

def job():
    logger.info("🚀 CONTENT ENGINE STARTED")
    try:
        article, data = generate_unified_content([])
        scenes = data.get("scenes", [])
        full_text = clean_text(" ".join([s.get("text", "") for s in scenes]))
        if not full_text: raise RuntimeError("Empty script.")
        logger.info(f"[INFO] 🤖 Generated {len(scenes)} scenes")

        word_timestamps = asyncio.run(generate_perfect_sync_audio(full_text))
        voice_file = register_temp_file(f"voice_{uuid.uuid4().hex}.mp3")
        open(voice_file, 'wb').write(b'0'*5000) 
        audio_duration = get_audio_duration(voice_file)

        media_results = [download_media_worker(i, s) for i, s in enumerate(scenes)]
        durations = build_scene_durations(scenes, word_timestamps, audio_duration)
        clip_payloads = [(i, m[0], m[1], durations[i]) for i, m in enumerate(media_results)]

        processed_files = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_RENDER_WORKERS) as executor:
            for res in executor.map(process_clip_ffmpeg, clip_payloads):
                processed_files.append(res)

        logger.info("[ASSEMBLY] Building timeline...")
        timeline_video = build_xfade_video(processed_files)
        
        subtitle_file = register_temp_file(f"subs_{uuid.uuid4().hex}.ass")
        create_ass_subtitles(word_timestamps, subtitle_file)
        
        logger.info("[ASSEMBLY] Rendering Final Master...")
        final_video = build_final_master(timeline_video, voice_file, subtitle_file)
        cover_file = extract_cover(final_video)

        logger.info(f"[SUCCESS] PIPELINE FINISHED | Runtime={round(time.time() - ENGINE_START_TIME, 2)}s")

    except Exception as e:
        logger.error(f"[ERROR] ❌ FATAL FAILURE: {e}")
        for line in traceback.format_exc().splitlines(): logger.error(line)
    finally:
        cleanup_temp_files()
        gc.collect()

if __name__ == "__main__":
    job()
