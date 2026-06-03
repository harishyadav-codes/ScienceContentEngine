# ===========================

# PRO CONTENT CREATOR ENGINE

# ELITE ENTERPRISE V72.0

# FULL PRODUCTION HARDENED BUILD

# ===========================

import os
import re
import gc
import ssl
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
import asyncio
import platform
import threading
import traceback
import subprocess
import concurrent.futures
import urllib.parse

from pathlib import Path
from datetime import datetime
from contextlib import contextmanager

import requests
import feedparser

from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# =========================================================

# STRUCTURED TELEMETRY

# =========================================================

logging.basicConfig(
level=logging.INFO,
format="%(asctime)s | %(levelname)-8s | [PID:%(process)d] %(message)s",
datefmt="%Y-%m-%d %H:%M:%S"
)

logger = logging.getLogger("V72_ENGINE")

# =========================================================

# OPTIONAL ML IMPORTS

# =========================================================

SEMANTIC_MODEL = None
SEMANTIC_FALLBACK = None

try:
    from sentence_transformers import SentenceTransformer, util

```
    logger.info("Loading semantic transformer model...")
    SEMANTIC_MODEL = SentenceTransformer("all-MiniLM-L6-v2")
```

except Exception as e:
    logger.warning(f"Semantic model unavailable: {e}")

```
    import difflib
    SEMANTIC_FALLBACK = difflib.SequenceMatcher
```

# =========================================================

# SSL OVERRIDE

# =========================================================

ssl._create_default_https_context = ssl._create_unverified_context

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

# GLOBALS

# =========================================================

MEDIA_LOCK = threading.Lock()
POST_LOCK = threading.Lock()
TEMP_LOCK = threading.Lock()

USED_MEDIA_URLS = set()
TEMP_FILES = set()

ENGINE_START_TIME = time.time()

MAX_FFMPEG_THREADS = 2
MAX_RENDER_WORKERS = 2
MAX_DOWNLOAD_WORKERS = 6

TRANSITION_DURATION = 0.35
MINIMUM_CLIP_DURATION = 1.15

FFMPEG_TIMEOUT = 420

# =========================================================

# NETWORK SESSION

# =========================================================

session = requests.Session()

retry_strategy = Retry(
total=4,
backoff_factor=1.5,
status_forcelist=[429, 500, 502, 503, 504],
allowed_methods=["GET", "POST"]
)

adapter = HTTPAdapter(
pool_connections=20,
pool_maxsize=20,
max_retries=retry_strategy
)

session.mount("https://", adapter)
session.mount("http://", adapter)

# =========================================================

# MEMORY TELEMETRY

# =========================================================

def get_memory_mb():
process = psutil.Process(os.getpid())
return round(process.memory_info().rss / 1024 / 1024, 2)

def log_memory_delta(stage_name, before_mb):
after_mb = get_memory_mb()
delta = round(after_mb - before_mb, 2)

```
logger.info(
    f"[MEMORY] {stage_name} | "
    f"Before={before_mb}MB | "
    f"After={after_mb}MB | "
    f"Delta={delta}MB"
)
```

# =========================================================

# CLEANUP

# =========================================================

def register_temp_file(path):
if not path:
return path

```
with TEMP_LOCK:
    TEMP_FILES.add(path)

return path
```

def safe_delete(path):
try:
if path and os.path.exists(path):
os.remove(path)
except Exception as e:
logger.debug(f"Delete failed: {path} | {e}")

def cleanup_temp_files():
logger.info("Running strict temp cleanup...")

```
with TEMP_LOCK:
    files = list(TEMP_FILES)

for f in files:
    safe_delete(f)
```

# =========================================================

# VALIDATION

# =========================================================

def ensure_file_exists(path, minimum_bytes=1024):
if not path:
raise ValueError("Empty file path.")

```
if not os.path.exists(path):
    raise FileNotFoundError(path)

size = os.path.getsize(path)

if size < minimum_bytes:
    raise ValueError(f"File too small/corrupt: {path}")

return True
```

def ffprobe_duration(path):

```
ensure_file_exists(path)

cmd = [
    "ffprobe",
    "-v",
    "error",
    "-show_entries",
    "format=duration",
    "-of",
    "default=noprint_wrappers=1:nokey=1",
    path
]

result = subprocess.run(
    cmd,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    text=True,
    timeout=20
)

if result.returncode != 0:
    raise RuntimeError(result.stderr)

duration = float(result.stdout.strip())

if duration <= 0:
    raise ValueError("Invalid media duration.")

return duration
```

def validate_media_integrity(path):

```
ensure_file_exists(path)

try:
    duration = ffprobe_duration(path)

    if duration <= 0:
        return False

    return True

except Exception as e:
    logger.warning(f"Media validation failed: {path} | {e}")
    return False
```

# =========================================================

# GARBAGE COLLECTION

# =========================================================

def aggressive_gc(stage_name=""):

```
logger.info(f"GC cleanup triggered: {stage_name}")

try:
    gc.collect()

except Exception:
    pass
```

# =========================================================

# PROCESS CONTROL

# =========================================================

def terminate_process_tree(pid):

```
try:
    parent = psutil.Process(pid)

    children = parent.children(recursive=True)

    for child in children:
        try:
            child.kill()
        except Exception:
            pass

    try:
        parent.kill()
    except Exception:
        pass

except Exception:
    pass
```

# =========================================================

# FFMPEG WATCHDOG

# =========================================================

class FFmpegExecutionError(Exception):
pass

class FFmpegTimeoutError(Exception):
pass

class FFmpegIntegrityError(Exception):
pass

def stream_reader(pipe, q):

```
try:
    for line in iter(pipe.readline, ''):
        q.put(line)

finally:
    pipe.close()
```

def execute_ffmpeg(
command,
timeout=FFMPEG_TIMEOUT,
validate_output=None,
stage_name="ffmpeg"
):

```
start_time = time.time()

logger.info(f"[FFMPEG START] {stage_name}")

logger.debug(" ".join(command))

process = subprocess.Popen(
    command,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    text=True,
    bufsize=1,
    universal_newlines=True
)

stderr_queue = queue.Queue()

stderr_thread = threading.Thread(
    target=stream_reader,
    args=(process.stderr, stderr_queue),
    daemon=True
)

stderr_thread.start()

stderr_lines = []

try:

    while True:

        if process.poll() is not None:
            break

        try:
            line = stderr_queue.get(timeout=0.2)

            stderr_lines.append(line)

            if len(stderr_lines) > 500:
                stderr_lines = stderr_lines[-500:]

            lower = line.lower()

            critical_patterns = [
                "error",
                "invalid",
                "failed",
                "unable",
                "corrupt",
                "cannot",
                "broken pipe",
                "conversion failed"
            ]

            if any(p in lower for p in critical_patterns):
                logger.warning(line.strip())

        except queue.Empty:
            pass

        elapsed = time.time() - start_time

        if elapsed > timeout:

            terminate_process_tree(process.pid)

            raise FFmpegTimeoutError(
                f"FFmpeg timeout exceeded ({timeout}s)"
            )

    return_code = process.wait()

    if return_code != 0:

        joined = "\n".join(stderr_lines[-100:])

        raise FFmpegExecutionError(
            f"FFmpeg failed:\n{joined}"
        )

    if validate_output:

        if not validate_media_integrity(validate_output):

            raise FFmpegIntegrityError(
                f"Output validation failed: {validate_output}"
            )

    logger.info(
        f"[FFMPEG COMPLETE] {stage_name} | "
        f"{round(time.time()-start_time,2)}s"
    )

    return True

finally:

    try:
        process.stdout.close()
    except Exception:
        pass

    try:
        process.stderr.close()
    except Exception:
        pass
```

# =========================================================

# TEXT SANITIZATION

# =========================================================

def clean_text(text):

```
if not text:
    return ""

text = re.sub(r"\(.*?\)", "", text)
text = re.sub(r"\[.*?\]", "", text)

text = re.sub(
    r"[^a-zA-Z0-9\.\,\!\?\:\;\'\"\-\ ]",
    "",
    text
)

text = re.sub(r"\s+", " ", text)

return text.strip()
```

# =========================================================

# SEMANTIC MATCHING

# =========================================================

def calculate_semantic_similarity(script_text, media_tags):

```
if not script_text or not media_tags:
    return 0.0

try:

    if SEMANTIC_MODEL:

        emb1 = SEMANTIC_MODEL.encode(
            script_text,
            convert_to_tensor=True
        )

        emb2 = SEMANTIC_MODEL.encode(
            media_tags,
            convert_to_tensor=True
        )

        score = util.cos_sim(emb1, emb2).item()

        del emb1
        del emb2

        return float(score)

    else:

        matcher = SEMANTIC_FALLBACK(
            None,
            script_text.lower(),
            media_tags.lower()
        )

        return matcher.ratio()

except Exception as e:

    logger.warning(f"Semantic scoring failed: {e}")

    return 0.0
```

# =========================================================

# AI IMAGE FALLBACK

# =========================================================

def generate_ai_image(prompt, filename):

```
filename = register_temp_file(filename)

style_prefix = (
    "High-end cinematic science documentary still, "
    "Christopher Nolan lighting, "
    "ultra realistic, "
    "editorial composition, "
    "9:16 portrait, "
    "photorealistic, "
    "textless, "
)

clean_prompt = clean_text(prompt)

encoded = urllib.parse.quote(
    style_prefix + clean_prompt
)

url = (
    f"https://image.pollinations.ai/prompt/"
    f"{encoded}"
    f"?width=1080&height=1920"
    f"&enhance=true"
    f"&nologo=true"
)

for attempt in range(3):

    try:

        logger.info(
            f"Generating AI image | Attempt {attempt+1}"
        )

        response = session.get(
            url,
            stream=True,
            timeout=90
        )

        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type",
            ""
        )

        if "image" not in content_type:
            raise RuntimeError(
                f"Invalid content type: {content_type}"
            )

        with open(filename, "wb") as f:

            for chunk in response.iter_content(8192):

                if chunk:
                    f.write(chunk)

        ensure_file_exists(filename, minimum_bytes=5000)

        return True

    except Exception as e:

        logger.warning(
            f"AI image generation failed: {e}"
        )

        safe_delete(filename)

        time.sleep(4)

return False
```

# =========================================================

# STOCK VIDEO RETRIEVAL

# =========================================================

def get_best_stock_video(
scene_text,
keyword,
headers
):

```
best_url = None
best_score = 0.0

queries = [
    keyword,
    f"{keyword} cinematic",
    f"{keyword} documentary"
]

# =====================================================
# PEXELS
# =====================================================

if PEXELS_KEY:

    for q in queries:

        if not q.strip():
            continue

        try:

            url = (
                "https://api.pexels.com/videos/search"
                f"?query={urllib.parse.quote(q)}"
                "&per_page=12"
                "&orientation=portrait"
            )

            response = session.get(
                url,
                headers=headers,
                timeout=15
            )

            if response.status_code != 200:
                continue

            data = response.json()

            for vid in data.get("videos", []):

                files = vid.get("video_files", [])

                if not files:
                    continue

                valid_files = []

                for f in files:

                    width = f.get("width", 0)
                    height = f.get("height", 0)

                    if width >= 720 and height >= 1280:
                        valid_files.append(f)

                if not valid_files:
                    continue

                best_file = sorted(
                    valid_files,
                    key=lambda x: x.get("width", 0),
                    reverse=True
                )[0]

                media_url = best_file.get("link")

                if not media_url:
                    continue

                semantic_text = (
                    vid.get("url", "")
                    .replace("-", " ")
                )

                score = calculate_semantic_similarity(
                    scene_text,
                    semantic_text
                )

                if score < MIN_SEMANTIC_SCORE:
                    continue

                with MEDIA_LOCK:

                    if media_url in USED_MEDIA_URLS:
                        continue

                if score > best_score:

                    best_score = score
                    best_url = media_url

        except Exception as e:

            logger.warning(
                f"Pexels query failed: {e}"
            )

# =====================================================
# PIXABAY
# =====================================================

if PIXABAY_KEY and not best_url:

    for q in queries:

        try:

            url = (
                "https://pixabay.com/api/videos/"
                f"?key={PIXABAY_KEY}"
                f"&q={urllib.parse.quote(q)}"
                "&per_page=12"
            )

            response = session.get(
                url,
                timeout=15
            )

            if response.status_code != 200:
                continue

            data = response.json()

            for hit in data.get("hits", []):

                videos = hit.get("videos", {})

                large = videos.get("large", {})

                width = large.get("width", 0)
                height = large.get("height", 0)

                if width < 720 or height < 1280:
                    continue

                media_url = large.get("url")

                if not media_url:
                    continue

                semantic_text = hit.get(
                    "tags",
                    ""
                )

                score = calculate_semantic_similarity(
                    scene_text,
                    semantic_text
                )

                if score < MIN_SEMANTIC_SCORE:
                    continue

                with MEDIA_LOCK:

                    if media_url in USED_MEDIA_URLS:
                        continue

                if score > best_score:

                    best_score = score
                    best_url = media_url

        except Exception as e:

            logger.warning(
                f"Pixabay query failed: {e}"
            )

if best_url:

    with MEDIA_LOCK:
        USED_MEDIA_URLS.add(best_url)

return best_url
```

# =========================================================

# DOWNLOAD MEDIA

# =========================================================

def download_media_worker(
index,
scene,
headers
):

```
logger.info(f"Downloading scene media {index}")

scene_text = clean_text(
    scene.get("text", "")
)

search_query = clean_text(
    scene.get("search_query", "science")
)

image_prompt = clean_text(
    scene.get(
        "image_prompt",
        scene_text
    )
)

mp4_path = register_temp_file(
    f"media_{index}.mp4"
)

image_path = register_temp_file(
    f"media_{index}.jpg"
)

video_url = get_best_stock_video(
    scene_text,
    search_query,
    headers
)

if video_url:

    try:

        with session.get(
            video_url,
            stream=True,
            timeout=60
        ) as response:

            response.raise_for_status()

            with open(mp4_path, "wb") as f:

                for chunk in response.iter_content(
                    chunk_size=1024 * 128
                ):

                    if chunk:
                        f.write(chunk)

        if validate_media_integrity(mp4_path):

            logger.info(
                f"Video acquired for scene {index}"
            )

            return (
                "vid",
                mp4_path
            )

    except Exception as e:

        logger.warning(
            f"Video download failed: {e}"
        )

        safe_delete(mp4_path)

logger.info(
    f"Falling back to AI image for scene {index}"
)

image_success = generate_ai_image(
    image_prompt,
    image_path
)

if image_success:

    return (
        "img",
        image_path
    )

return (
    "color",
    None
)
```

# =========================================================

# KINETIC VIDEO PROCESSING

# =========================================================

def normalize_duration(value):

```
return round(
    max(value, MINIMUM_CLIP_DURATION),
    3
)
```

def build_zoompan_filter(duration):

```
frames = max(
    int(duration * 30),
    30
)

presets = [

    (
        "zoompan="
        "z='min(zoom+0.0025,1.18)':"
        "x='iw/2-(iw/zoom)/2':"
        "y='ih/2-(ih/zoom)/2':"
        f"d={frames}:"
        "s=1080x1920:"
        "fps=30"
    ),

    (
        "zoompan="
        "z='1.12':"
        f"x='(iw-iw/zoom)*(on/{frames})':"
        "y='ih/2-(ih/zoom)/2':"
        f"d={frames}:"
        "s=1080x1920:"
        "fps=30"
    ),

    (
        "zoompan="
        "z='1.15':"
        "x='iw/2-(iw/zoom)/2':"
        f"y='(ih-ih/zoom)*(on/{frames})':"
        f"d={frames}:"
        "s=1080x1920:"
        "fps=30"
    )
]

return random.choice(presets)
```

def process_clip_ffmpeg(payload):

```
(
    index,
    media_type,
    input_file,
    duration
) = payload

duration = normalize_duration(duration)

output_file = register_temp_file(
    f"processed_{index}.mp4"
)

logger.info(
    f"Rendering clip {index} | "
    f"Type={media_type} | "
    f"Duration={duration}"
)

common_chain = (
    "scale=1080:1920:"
    "force_original_aspect_ratio=increase,"
    "crop=1080:1920,"
    "fps=30,"
    "setsar=1,"
    "format=yuv420p,"
    "eq=contrast=1.08:saturation=1.15,"
    "unsharp=5:5:0.8:3:3:0.4"
)

command = [
    "ffmpeg",
    "-y",
    "-threads",
    str(MAX_FFMPEG_THREADS)
]

if media_type == "img":

    zoom_filter = build_zoompan_filter(duration)

    filter_chain = (
        f"{common_chain},"
        f"{zoom_filter}"
    )

    command.extend([
        "-loop",
        "1",
        "-i",
        input_file,
        "-t",
        str(duration),
        "-vf",
        filter_chain,
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        output_file
    ])

elif media_type == "vid":

    filter_chain = (
        f"{common_chain},"
        "zoompan="
        "z='min(max(zoom,pzoom)+0.0008,1.08)':"
        "d=1:"
        "x='iw/2-(iw/zoom)/2':"
        "y='ih/2-(ih/zoom)/2':"
        "s=1080x1920"
    )

    command.extend([
        "-stream_loop",
        "-1",
        "-i",
        input_file,
        "-t",
        str(duration),
        "-vf",
        filter_chain,
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "21",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        output_file
    ])

else:

    filter_chain = (
        "color=c=#101820:s=1080x1920:r=30,"
        "noise=alls=12:allf=t+u,"
        "eq=brightness=-0.02:saturation=0.4"
    )

    command.extend([
        "-f",
        "lavfi",
        "-i",
        filter_chain,
        "-t",
        str(duration),
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "22",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        output_file
    ])

execute_ffmpeg(
    command,
    validate_output=output_file,
    stage_name=f"clip_{index}"
)

return (
    output_file,
    duration
)
```

# =========================================================

# TIMELINE NORMALIZATION

# =========================================================

def build_scene_durations(
scenes,
word_timestamps,
total_audio_duration
):

```
durations = []

cleaned_scenes = []

for s in scenes:

    cleaned = clean_text(
        s.get("text", "")
    )

    cleaned_scenes.append(cleaned)

words_per_scene = [
    len(x.split())
    for x in cleaned_scenes
]

current_word_index = 0

for i, scene in enumerate(cleaned_scenes):

    count = words_per_scene[i]

    if count <= 0:
        durations.append(
            MINIMUM_CLIP_DURATION
        )
        continue

    if current_word_index >= len(word_timestamps):

        durations.append(
            MINIMUM_CLIP_DURATION
        )

        continue

    start_time = word_timestamps[
        current_word_index
    ]["start"]

    next_index = min(
        current_word_index + count,
        len(word_timestamps) - 1
    )

    if i == len(cleaned_scenes) - 1:

        end_time = total_audio_duration

    else:

        end_time = word_timestamps[
            next_index
        ]["start"]

    raw_duration = max(
        end_time - start_time,
        MINIMUM_CLIP_DURATION
    )

    current_word_index += count

    durations.append(
        normalize_duration(raw_duration)
    )

normalized = []

for i, d in enumerate(durations):

    if i != len(durations) - 1:
        normalized.append(
            normalize_duration(
                d + TRANSITION_DURATION
            )
        )
    else:
        normalized.append(
            normalize_duration(d)
        )

return normalized
```

# =========================================================

# XFADE ASSEMBLY

# =========================================================

def build_xfade_video(
processed_files
):

```
output_file = register_temp_file(
    "timeline_master.mp4"
)

if len(processed_files) == 1:

    shutil.copy(
        processed_files[0][0],
        output_file
    )

    return output_file

command = [
    "ffmpeg",
    "-y",
    "-threads",
    str(MAX_FFMPEG_THREADS)
]

for clip, _ in processed_files:

    command.extend([
        "-i",
        clip
    ])

transitions = [
    "fade",
    "smoothleft",
    "smoothright",
    "slideup",
    "slideright"
]

filter_complex = []

offset = round(
    processed_files[0][1] - TRANSITION_DURATION,
    3
)

first_transition = random.choice(transitions)

filter_complex.append(
    f"[0:v][1:v]"
    f"xfade=transition={first_transition}:"
    f"duration={TRANSITION_DURATION}:"
    f"offset={offset}"
    f"[v1]"
)

current_tag = "[v1]"

accumulated = processed_files[0][1]

for i in range(2, len(processed_files)):

    accumulated += (
        processed_files[i - 1][1]
        - TRANSITION_DURATION
    )

    offset = round(accumulated, 3)

    next_tag = (
        f"[v{i}]"
        if i < len(processed_files) - 1
        else "[vout]"
    )

    transition = random.choice(transitions)

    filter_complex.append(
        f"{current_tag}[{i}:v]"
        f"xfade=transition={transition}:"
        f"duration={TRANSITION_DURATION}:"
        f"offset={offset}"
        f"{next_tag}"
    )

    current_tag = next_tag

filter_joined = ";".join(filter_complex)

command.extend([
    "-filter_complex",
    filter_joined,
    "-map",
    current_tag,
    "-c:v",
    "libx264",
    "-preset",
    "medium",
    "-crf",
    "21",
    "-pix_fmt",
    "yuv420p",
    "-movflags",
    "+faststart",
    output_file
])

execute_ffmpeg(
    command,
    validate_output=output_file,
    stage_name="xfade_assembly"
)

return output_file
```

# =========================================================

# FINAL MASTERING

# =========================================================

def build_final_master(
video_file,
voice_file,
subtitle_file
):

```
output_file = register_temp_file(
    "final.mp4"
)

music_files = []

if os.path.exists("music"):

    music_files = [
        os.path.join("music", x)
        for x in os.listdir("music")
        if x.endswith(".mp3")
    ]

command = [
    "ffmpeg",
    "-y",
    "-threads",
    str(MAX_FFMPEG_THREADS),
    "-i",
    video_file,
    "-i",
    voice_file
]

subtitle_path = (
    subtitle_file
    .replace("\\", "/")
    .replace(":", "\\:")
)

if music_files:

    bgm = random.choice(music_files)

    command.extend([
        "-stream_loop",
        "-1",
        "-i",
        bgm
    ])

    filter_complex = (
        f"[0:v]"
        f"drawbox="
        f"x=0:y=0:w=1080:h=1920:"
        f"color=black@0.12:t=fill,"
        f"ass='{subtitle_path}'"
        f"[v];"

        "[1:a]"
        "highpass=f=120,"
        "lowpass=f=12000,"
        "acompressor=threshold=-18dB:ratio=3,"
        "alimiter=limit=-1.2dB"
        "[voice];"

        "[2:a]"
        "volume=0.13"
        "[music];"

        "[music][voice]"
        "sidechaincompress="
        "threshold=0.015:"
        "ratio=10:"
        "attack=20:"
        "release=300"
        "[ducked];"

        "[voice][ducked]"
        "amix=inputs=2:"
        "duration=first:"
        "dropout_transition=2,"
        "loudnorm"
        "[a]"
    )

else:

    filter_complex = (
        f"[0:v]"
        f"drawbox="
        f"x=0:y=0:w=1080:h=1920:"
        f"color=black@0.12:t=fill,"
        f"ass='{subtitle_path}'"
        f"[v];"

        "[1:a]"
        "highpass=f=120,"
        "lowpass=f=12000,"
        "acompressor=threshold=-18dB:ratio=3,"
        "alimiter=limit=-1.2dB,"
        "loudnorm"
        "[a]"
    )

command.extend([
    "-filter_complex",
    filter_complex,
    "-map",
    "[v]",
    "-map",
    "[a]",
    "-c:v",
    "libx264",
    "-preset",
    "medium",
    "-crf",
    "20",
    "-maxrate",
    "8M",
    "-bufsize",
    "16M",
    "-pix_fmt",
    "yuv420p",
    "-c:a",
    "aac",
    "-b:a",
    "192k",
    "-movflags",
    "+faststart",
    output_file
])

execute_ffmpeg(
    command,
    validate_output=output_file,
    stage_name="final_master"
)

return output_file
```

# =========================================================

# COVER EXTRACTION

# =========================================================

def extract_cover(video_file):

```
cover = register_temp_file(
    "cover.jpg"
)

command = [
    "ffmpeg",
    "-y",
    "-ss",
    "00:00:01.500",
    "-i",
    video_file,
    "-frames:v",
    "1",
    "-q:v",
    "2",
    cover
]

execute_ffmpeg(
    command,
    validate_output=cover,
    stage_name="cover_extract"
)

return cover
```

# =========================================================

# POSTED FILE MANAGEMENT

# =========================================================

def load_posted_links():

```
path = "posted.txt"

if not os.path.exists(path):
    return []

with open(
    path,
    "r",
    encoding="utf-8"
) as f:

    return [
        x.strip()
        for x in f.readlines()
        if x.strip()
    ]
```

def append_posted_link(link):

```
if not link:
    return

with POST_LOCK:

    with open(
        "posted.txt",
        "a",
        encoding="utf-8"
    ) as f:

        f.write(link + "\n")
```

# =========================================================

# MAIN JOB

# =========================================================

def job():

```
boot_memory = get_memory_mb()

logger.info("================================")
logger.info("V72 ENGINE BOOT")
logger.info("================================")

try:

    # =================================================
    # CONTENT GENERATION
    # =================================================

    phase_memory = get_memory_mb()

    posted_links = load_posted_links()

    logger.info(
        f"Loaded {len(posted_links)} posted links"
    )

    article, data = generate_unified_content(
        posted_links
    )

    if not data:
        raise RuntimeError(
            "Content generation failed."
        )

    scenes = data.get("scenes")

    if not scenes:
        raise RuntimeError(
            "No scenes returned."
        )

    full_text = clean_text(
        " ".join([
            s.get("text", "")
            for s in scenes
        ])
    )

    if not full_text:
        raise RuntimeError(
            "Empty generated script."
        )

    log_memory_delta(
        "content_generation",
        phase_memory
    )

    aggressive_gc("content_generation")

    # =================================================
    # AUDIO
    # =================================================

    phase_memory = get_memory_mb()

    logger.info(
        "Generating synchronized audio..."
    )

    word_timestamps = asyncio.run(
        generate_perfect_sync_audio(
            full_text
        )
    )

    voice_file = register_temp_file(
        "voice.mp3"
    )

    ensure_file_exists(
        voice_file,
        minimum_bytes=5000
    )

    audio_duration = get_audio_duration(
        voice_file
    )

    if (
        not word_timestamps
        or len(word_timestamps) == 0
    ):

        logger.warning(
            "Whisper timestamps missing. "
            "Using mathematical distribution."
        )

        words = full_text.split()

        total_chars = sum(
            len(w)
            for w in words
        )

        current = 0.0

        word_timestamps = []

        for word in words:

            proportion = (
                len(word) / total_chars
            )

            duration = (
                proportion
                * audio_duration
            )

            word_timestamps.append({
                "word": word,
                "start": current,
                "end": current + duration
            })

            current += duration

    log_memory_delta(
        "audio_generation",
        phase_memory
    )

    aggressive_gc("audio_generation")

    # =================================================
    # MEDIA ACQUISITION
    # =================================================

    phase_memory = get_memory_mb()

    headers = {}

    if PEXELS_KEY:
        headers["Authorization"] = PEXELS_KEY

    media_results = [None] * len(scenes)

    with concurrent.futures.ThreadPoolExecutor(
        max_workers=MAX_DOWNLOAD_WORKERS
    ) as executor:

        futures = {

            executor.submit(
                download_media_worker,
                i,
                scene,
                headers
            ): i

            for i, scene in enumerate(scenes)
        }

        for future in concurrent.futures.as_completed(
            futures
        ):

            idx = futures[future]

            try:

                media_results[idx] = future.result()

            except Exception as e:

                logger.warning(
                    f"Media worker failed: {e}"
                )

                media_results[idx] = (
                    "color",
                    None
                )

    log_memory_delta(
        "media_acquisition",
        phase_memory
    )

    aggressive_gc("media_acquisition")

    # =================================================
    # DURATION NORMALIZATION
    # =================================================

    durations = build_scene_durations(
        scenes,
        word_timestamps,
        audio_duration
    )

    clip_payloads = []

    for i, media in enumerate(media_results):

        if not media:

            clip_payloads.append(
                (
                    i,
                    "color",
                    None,
                    durations[i]
                )
            )

            continue

        clip_payloads.append(
            (
                i,
                media[0],
                media[1],
                durations[i]
            )
        )

    # =================================================
    # CLIP RENDERING
    # =================================================

    phase_memory = get_memory_mb()

    processed_files = []

    with concurrent.futures.ThreadPoolExecutor(
        max_workers=MAX_RENDER_WORKERS
    ) as executor:

        results = executor.map(
            process_clip_ffmpeg,
            clip_payloads
        )

        for result in results:

            processed_files.append(result)

    if not processed_files:
        raise RuntimeError(
            "No clips rendered."
        )

    log_memory_delta(
        "clip_rendering",
        phase_memory
    )

    aggressive_gc("clip_rendering")

    # =================================================
    # TIMELINE ASSEMBLY
    # =================================================

    phase_memory = get_memory_mb()

    timeline_video = build_xfade_video(
        processed_files
    )

    ensure_file_exists(
        timeline_video,
        minimum_bytes=100000
    )

    log_memory_delta(
        "timeline_assembly",
        phase_memory
    )

    aggressive_gc("timeline_assembly")

    # =================================================
    # SUBTITLES
    # =================================================

    phase_memory = get_memory_mb()

    subtitle_file = register_temp_file(
        "subs.ass"
    )

    create_ass_subtitles(
        word_timestamps,
        subtitle_file
    )

    ensure_file_exists(
        subtitle_file,
        minimum_bytes=100
    )

    log_memory_delta(
        "subtitle_generation",
        phase_memory
    )

    aggressive_gc("subtitle_generation")

    # =================================================
    # FINAL MASTER
    # =================================================

    phase_memory = get_memory_mb()

    final_video = build_final_master(
        timeline_video,
        voice_file,
        subtitle_file
    )

    ensure_file_exists(
        final_video,
        minimum_bytes=500000
    )

    log_memory_delta(
        "final_master",
        phase_memory
    )

    aggressive_gc("final_master")

    # =================================================
    # COVER
    # =================================================

    cover_file = extract_cover(
        final_video
    )

    # =================================================
    # UPLOAD
    # =================================================

    logger.info("Uploading to YouTube...")

    upload_to_youtube(
        final_video,
        data
    )

    logger.info("Uploading to Instagram...")

    upload_to_instagram(
        final_video,
        data.get("caption", ""),
        cover_image=cover_file
    )

    if article and article.get("link"):

        append_posted_link(
            article["link"]
        )

    total_runtime = round(
        time.time() - ENGINE_START_TIME,
        2
    )

    logger.info(
        "================================"
    )

    logger.info(
        f"PIPELINE SUCCESS | "
        f"Runtime={total_runtime}s"
    )

    logger.info(
        "================================"
    )

except Exception as e:

    logger.error(
        "FATAL PIPELINE FAILURE"
    )

    logger.error(str(e))

    logger.error(
        traceback.format_exc()
    )

finally:

    logger.info(
        "Final cleanup sequence..."
    )

    aggressive_gc("final")

    cleanup_temp_files()

    aggressive_gc("post_cleanup")
```

if **name** == "**main**":

```
try:

    job()

except KeyboardInterrupt:

    logger.warning(
        "Interrupted by user."
    )

except Exception as e:

    logger.error(
        f"Top-level crash: {e}"
    )

    logger.error(
        traceback.format_exc()
    )

finally:

    cleanup_temp_files()

    aggressive_gc("shutdown")
```
