# =========================

# FULL UPDATED main.py

# DROP-IN REPLACEMENT

# NO OTHER FILE CHANGES REQUIRED

# =========================

import os

# =========================

# STABILITY ENVIRONMENT

# =========================

os.environ["HF_HOME"] = "./hf_cache"
os.environ["TRANSFORMERS_CACHE"] = "./hf_cache"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["TOKENIZERS_PARALLELISM"] = "false"
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import requests
import json
import feedparser
import ssl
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
import warnings
import difflib

from datetime import datetime
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# =========================

# LOGGING

# =========================

warnings.filterwarnings("ignore", category=FutureWarning)

logging.basicConfig(
level=logging.INFO,
format='%(asctime)s | %(levelname)-8s | [PID:%(process)d] %(message)s',
datefmt='%Y-%m-%d %H:%M:%S'
)

logger = logging.getLogger("ContentEngine")

logging.getLogger("transformers").setLevel(logging.ERROR)
logging.getLogger("huggingface_hub").setLevel(logging.ERROR)
logging.getLogger("sentence_transformers").setLevel(logging.ERROR)

# =========================

# OPTIONAL TORCH CLEANUP

# =========================

try:
import torch
except:
torch = None

# =========================

# SEMANTIC MODEL

# =========================

SEMANTIC_MODEL = None
SEMANTIC_MODEL_FAILED = False

try:
from sentence_transformers import SentenceTransformer, util
except Exception:
SentenceTransformer = None
util = None

# =========================

# SSL OVERRIDE

# =========================

ssl._create_default_https_context = ssl._create_unverified_context

# =========================

# PROJECT IMPORTS

# =========================

from config import *
from uploaders import upload_to_youtube, upload_to_instagram
from ai_agents import generate_unified_content
from audio_engine import (
generate_perfect_sync_audio,
get_audio_duration,
create_ass_subtitles
)

# =========================

# GLOBAL STATE

# =========================

MEDIA_LOCK = threading.Lock()
USED_MEDIA_URLS = set()
TEMP_FILES = []

# =========================

# REQUEST SESSION

# =========================

session = requests.Session()

retries = Retry(
total=3,
backoff_factor=1,
status_forcelist=[429, 500, 502, 503, 504]
)

session.mount(
'https://',
HTTPAdapter(
pool_connections=10,
pool_maxsize=10,
max_retries=retries
)
)

# =========================

# UTILS

# =========================

def force_memory_cleanup():

```
gc.collect()

try:
    if torch:
        torch.cuda.empty_cache()
except:
    pass
```

def track_temp_file(filepath):

```
if filepath not in TEMP_FILES:
    TEMP_FILES.append(filepath)

return filepath
```

# =========================

# SEMANTIC MODEL LOADER

# =========================

def get_semantic_model():

```
global SEMANTIC_MODEL
global SEMANTIC_MODEL_FAILED

if SEMANTIC_MODEL_FAILED:
    return None

if SEMANTIC_MODEL is not None:
    return SEMANTIC_MODEL

if SentenceTransformer is None:
    SEMANTIC_MODEL_FAILED = True
    return None

try:

    logger.info("🧠 Loading semantic model from local cache...")

    SEMANTIC_MODEL = SentenceTransformer(
        "sentence-transformers/all-MiniLM-L6-v2",
        cache_folder="./hf_cache",
        local_files_only=True
    )

    logger.info("✅ Semantic model loaded offline.")

    os.environ["HF_HUB_OFFLINE"] = "1"

    return SEMANTIC_MODEL

except Exception as offline_error:

    logger.warning(
        f"Offline semantic model unavailable: "
        f"{offline_error}"
    )

    try:

        logger.info("🌐 Downloading semantic model...")

        SEMANTIC_MODEL = SentenceTransformer(
            "sentence-transformers/all-MiniLM-L6-v2",
            cache_folder="./hf_cache"
        )

        logger.info("✅ Semantic model downloaded.")

        return SEMANTIC_MODEL

    except Exception as online_error:

        logger.error(
            f"Semantic model disabled: {online_error}"
        )

        SEMANTIC_MODEL_FAILED = True

        return None
```

# =========================

# FFmpeg EXECUTOR

# =========================

def execute_ffmpeg(cmd, timeout=300):

```
process = None

try:

    cmd = [str(x) for x in cmd]

    logger.info("🎬 FFmpeg Execution Started")

    process = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1
    )

    start_time = time.time()

    stderr_buffer = []

    while True:

        if process.stderr:

            line = process.stderr.readline()

            if line:

                stderr_buffer.append(line.strip())

                if (
                    "error" in line.lower()
                    or "invalid" in line.lower()
                    or "failed" in line.lower()
                ):
                    logger.warning(line.strip())

        if process.poll() is not None:
            break

        elapsed = time.time() - start_time

        if elapsed > timeout:

            process.kill()

            raise RuntimeError(
                f"FFmpeg timeout after {timeout}s"
            )

        time.sleep(0.05)

    rc = process.poll()

    if rc != 0:

        error_text = "\n".join(stderr_buffer[-30:])

        raise RuntimeError(
            f"FFmpeg failed:\n{error_text}"
        )

    return True

except Exception as e:

    logger.error(f"FFmpeg failure: {e}")

    raise

finally:

    try:
        if process:
            process.kill()
    except:
        pass

    force_memory_cleanup()
```

# =========================

# MEDIA VALIDATION

# =========================

def is_valid_media(filepath):

```
try:

    if not os.path.exists(filepath):
        return False

    if os.path.getsize(filepath) < 1024:
        return False

    subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            filepath
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=10,
        check=True
    )

    return True

except:
    return False
```

# =========================

# TEXT CLEANER

# =========================

def clean_text(text):

```
if not text:
    return ""

text = re.sub(r'\(.*?\)|\[.*?\]', '', text)

text = re.sub(
    r'[^a-zA-Z0-9 \.,!\?\-]',
    '',
    text
)

return re.sub(r'\s+', ' ', text).strip()
```

# =========================

# SEMANTIC SCORING

# =========================

def calculate_semantic_similarity(
script_text,
media_tags
):

```
if not script_text or not media_tags:
    return 0.0

try:

    model = get_semantic_model()

    if model and util:

        emb1 = model.encode(
            script_text,
            convert_to_tensor=True
        )

        emb2 = model.encode(
            media_tags,
            convert_to_tensor=True
        )

        score = util.cos_sim(
            emb1,
            emb2
        ).item()

        del emb1
        del emb2

        force_memory_cleanup()

        return float(score)

    return difflib.SequenceMatcher(
        None,
        script_text.lower(),
        media_tags.lower()
    ).ratio()

except Exception as e:

    logger.warning(
        f"Semantic fallback activated: {e}"
    )

    return difflib.SequenceMatcher(
        None,
        script_text.lower(),
        media_tags.lower()
    ).ratio()
```

# =========================

# AI IMAGE

# =========================

def generate_ai_image(prompt, filename):

```
style_prefix = (
    "High-end science documentary still, "
    "Christopher Nolan lighting, "
    "photorealistic editorial illustration, "
    "vertical portrait 9:16, "
    "textless, "
)

clean_prompt = (
    prompt.replace('"', '')
    .replace("'", "")
)

safe_prompt = urllib.parse.quote(
    style_prefix + clean_prompt
)

url = (
    f"https://image.pollinations.ai/prompt/"
    f"{safe_prompt}"
    f"?width=1080&height=1920"
    f"&nologo=true&enhance=true"
)

track_temp_file(filename)

for attempt in range(3):

    try:

        with session.get(
            url,
            stream=True,
            timeout=(10, 60)
        ) as res:

            res.raise_for_status()

            content_type = res.headers.get(
                'Content-Type',
                ''
            )

            if 'image' not in content_type:
                continue

            with open(filename, 'wb') as f:

                for chunk in res.iter_content(
                    chunk_size=8192
                ):

                    if chunk:
                        f.write(chunk)

        if (
            os.path.exists(filename)
            and os.path.getsize(filename) > 5000
        ):
            return True

    except Exception as e:

        logger.warning(
            f"AI image generation failed: {e}"
        )

        time.sleep(2)

return False
```

# =========================

# STOCK VIDEO FETCHER

# =========================

def get_best_stock_video(
scene_text,
keyword,
headers
):

```
search_queries = [
    keyword,
    f"{keyword} cinematic"
]

best_candidate_url = None
highest_score = 0.0

if PEXELS_KEY:

    for query in search_queries:

        try:

            res = session.get(
                (
                    "https://api.pexels.com/v1/videos/search"
                    f"?query={urllib.parse.quote(query)}"
                    "&per_page=10"
                    "&orientation=portrait"
                ),
                headers=headers,
                timeout=(10, 20)
            )

            if res.status_code != 200:
                continue

            data = res.json()

            for v in data.get('videos', []):

                files = [
                    f for f in v.get(
                        'video_files',
                        []
                    )
                    if f.get('width', 0) >= 1080
                ]

                if not files:
                    continue

                best_file = sorted(
                    files,
                    key=lambda x: x.get('width', 0),
                    reverse=True
                )[0]

                vid_url = best_file['link']

                media_tags = (
                    v.get('url', '')
                    .replace('-', ' ')
                )

                score = calculate_semantic_similarity(
                    scene_text,
                    media_tags
                )

                if (
                    score > highest_score
                    and score >= MIN_SEMANTIC_SCORE
                ):

                    with MEDIA_LOCK:

                        if vid_url not in USED_MEDIA_URLS:

                            highest_score = score
                            best_candidate_url = vid_url

        except Exception as e:

            logger.debug(
                f"Pexels warning: {e}"
            )

if best_candidate_url:

    with MEDIA_LOCK:
        USED_MEDIA_URLS.add(best_candidate_url)

    return best_candidate_url

return None
```

# =========================

# MEDIA DOWNLOADER

# =========================

def download_media_sequential(
i,
scene,
headers
):

```
img_prompt = scene.get(
    'image_prompt',
    scene.get(
        'text',
        'science cinematic'
    )
)

sq = scene.get(
    'search_query',
    'science cinematic'
)

scene_text = scene.get('text', '')

filename = track_temp_file(f"m{i}.mp4")

v_url = get_best_stock_video(
    scene_text,
    sq,
    headers
)

if v_url:

    try:

        with session.get(
            v_url,
            stream=True,
            timeout=(10, 30)
        ) as r:

            r.raise_for_status()

            with open(filename, 'wb') as f:

                for chunk in r.iter_content(
                    chunk_size=8192
                ):

                    if chunk:
                        f.write(chunk)

        if is_valid_media(filename):
            return ("vid", filename)

    except Exception as e:

        logger.warning(
            f"Video download failed: {e}"
        )

img_filename = track_temp_file(
    f"m{i}.jpg"
)

return (
    "need_img",
    img_prompt,
    img_filename
)
```

# =========================

# VIDEO PROCESSOR

# =========================

def process_clip_ffmpeg(p_data):

```
i, m_type, filename, dur = p_data

out_file = track_temp_file(
    f"processed_{i}.mp4"
)

scale_filter = (
    "scale=1080:1920:"
    "force_original_aspect_ratio=increase,"
    "crop=1080:1920,"
    "setsar=1,"
    "fps=30,"
    "setpts=PTS-STARTPTS"
)

grade_filter = (
    "eq=contrast=1.08:saturation=1.1"
)

cmd = ["ffmpeg", "-y"]

if m_type == "color":

    lavfi_bg = (
        "color=c=black:s=1080x1920:r=30"
    )

    cmd.extend([
        "-f",
        "lavfi",
        "-i",
        lavfi_bg,
        "-t",
        str(dur)
    ])

    vid_filter = scale_filter

elif m_type == "img":

    frames = int(dur * 30)

    zoompan = (
        f"zoompan="
        f"z='min(zoom+0.002,1.2)':"
        f"d={frames}:"
        f"s=1080x1920:"
        f"fps=30"
    )

    cmd.extend([
        "-loop",
        "1",
        "-i",
        filename,
        "-t",
        str(dur)
    ])

    vid_filter = (
        f"{scale_filter},"
        f"{zoompan},"
        f"{grade_filter}"
    )

else:

    cmd.extend([
        "-stream_loop",
        "-1",
        "-i",
        filename,
        "-t",
        str(dur)
    ])

    vid_filter = (
        f"{scale_filter},"
        f"{grade_filter}"
    )

cmd.extend([
    "-vf",
    vid_filter,
    "-c:v",
    "libx264",
    "-preset",
    "fast",
    "-threads",
    "1",
    "-crf",
    "21",
    "-pix_fmt",
    "yuv420p",
    out_file
])

execute_ffmpeg(cmd)

return out_file, dur
```

# =========================

# MAIN JOB

# =========================

def job():

```
logger.info(
    "🚀 ENTERPRISE ENGINE STARTED"
)

posted_file = "posted.txt"

posted = []

if os.path.exists(posted_file):

    with open(
        posted_file,
        "r",
        encoding="utf-8"
    ) as f:

        posted = f.read().splitlines()

try:

    # =========================
    # CONTENT GENERATION
    # =========================

    article, data = generate_unified_content(
        posted
    )

    if (
        not data
        or 'scenes' not in data
    ):

        logger.error(
            "Content generation failed."
        )

        return

    full_speech = clean_text(
        " ".join([
            s['text']
            for s in data['scenes']
        ])
    )

    # =========================
    # AUDIO
    # =========================

    logger.info(
        "🎙️ Generating narration..."
    )

    try:

        word_timestamps = asyncio.run(
            generate_perfect_sync_audio(
                full_speech
            )
        )

    except Exception as e:

        logger.error(
            f"TTS pipeline failed: {e}"
        )

        word_timestamps = []

    voice_file = track_temp_file(
        "voice.mp3"
    )

    if (
        not os.path.exists(voice_file)
        or os.path.getsize(voice_file) < 2048
    ):

        logger.warning(
            "Creating fallback silent audio..."
        )

        execute_ffmpeg([
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=stereo",
            "-t",
            "15",
            "-q:a",
            "9",
            "-acodec",
            "libmp3lame",
            voice_file
        ])

    audio_dur = get_audio_duration(
        voice_file
    )

    if not word_timestamps:

        words = full_speech.split()

        total_words = max(
            1,
            len(words)
        )

        avg = audio_dur / total_words

        curr = 0

        word_timestamps = []

        for w in words:

            word_timestamps.append({
                "word": w,
                "start": curr,
                "end": curr + avg
            })

            curr += avg

    force_memory_cleanup()

    # =========================
    # MEDIA ACQUISITION
    # =========================

    logger.info(
        "📡 Fetching media..."
    )

    headers = (
        {"Authorization": PEXELS_KEY}
        if PEXELS_KEY
        else {}
    )

    media_results = [
        None
    ] * len(data['scenes'])

    safe_workers = min(
        4,
        max(2, os.cpu_count() or 2)
    )

    with concurrent.futures.ThreadPoolExecutor(
        max_workers=safe_workers
    ) as executor:

        future_to_idx = {

            executor.submit(
                download_media_sequential,
                i,
                scene,
                headers
            ): i

            for i, scene in enumerate(
                data['scenes']
            )
        }

        for future in concurrent.futures.as_completed(
            future_to_idx
        ):

            idx = future_to_idx[future]

            try:
                media_results[idx] = future.result()
            except Exception as e:
                logger.warning(
                    f"Media task failed: {e}"
                )

    for i, res in enumerate(media_results):

        if (
            res
            and res[0] == "need_img"
        ):

            prompt = res[1]
            filename = res[2]

            if generate_ai_image(
                prompt,
                filename
            ):

                media_results[i] = (
                    "img",
                    filename
                )

            else:

                media_results[i] = (
                    "color",
                    None
                )

    force_memory_cleanup()

    # =========================
    # TIMING
    # =========================

    logger.info(
        "⚙️ Rendering clips..."
    )

    words_per_scene = [

        len(
            clean_text(
                s['text']
            ).split()
        )

        for s in data['scenes']
    ]

    clip_params = []

    curr_idx = 0

    transition_dur = 0.3

    for i, res in enumerate(media_results):

        num_w = words_per_scene[i]

        if curr_idx >= len(word_timestamps):
            break

        start_t = word_timestamps[curr_idx]['start']

        if i == len(data['scenes']) - 1:

            dur = audio_dur - start_t

        else:

            next_start = word_timestamps[
                min(
                    curr_idx + num_w,
                    len(word_timestamps)-1
                )
            ]['start']

            dur = next_start - start_t

        curr_idx += num_w

        actual_dur = max(
            dur + transition_dur,
            1.0
        )

        if (
            res is None
            or res[0] == "color"
        ):

            clip_params.append(
                (
                    i,
                    "color",
                    None,
                    actual_dur
                )
            )

        else:

            clip_params.append(
                (
                    i,
                    res[0],
                    res[1],
                    actual_dur
                )
            )

    cpu_bound_workers = min(
        2,
        max(
            1,
            (os.cpu_count() or 2) - 1
        )
    )

    processed_files = []

    with concurrent.futures.ThreadPoolExecutor(
        max_workers=cpu_bound_workers
    ) as executor:

        for result in executor.map(
            process_clip_ffmpeg,
            clip_params
        ):

            processed_files.append(result)

    if not processed_files:

        raise RuntimeError(
            "No processed clips generated."
        )

    force_memory_cleanup()

    # =========================
    # ASSEMBLY
    # =========================

    logger.info(
        "🎬 Assembling timeline..."
    )

    bg_video_file = track_temp_file(
        "bg_video.mp4"
    )

    concat_txt = track_temp_file(
        "concat.txt"
    )

    with open(
        concat_txt,
        "w",
        encoding="utf-8"
    ) as f:

        for pf, _ in processed_files:

            f.write(
                f"file '{os.path.abspath(pf)}'\n"
            )

    execute_ffmpeg([
        "ffmpeg",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        concat_txt,
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-threads",
        "1",
        "-crf",
        "22",
        "-pix_fmt",
        "yuv420p",
        bg_video_file
    ])

    force_memory_cleanup()

    # =========================
    # SUBTITLES
    # =========================

    logger.info(
        "🔥 Finalizing video..."
    )

    ass_file = track_temp_file(
        "subs.ass"
    )

    create_ass_subtitles(
        word_timestamps,
        ass_file
    )

    final_file = track_temp_file(
        "final.mp4"
    )

    music_files = []

    if os.path.exists("music"):

        music_files = [
            f for f in os.listdir("music")
            if f.endswith(".mp3")
        ]

    ffmpeg_cmd = [
        "ffmpeg",
        "-y",
        "-i",
        bg_video_file,
        "-i",
        voice_file
    ]

    if music_files:

        bg_music = random.choice(
            music_files
        )

        ffmpeg_cmd.extend([
            "-stream_loop",
            "-1",
            "-i",
            os.path.join(
                "music",
                bg_music
            )
        ])

        filter_complex = (
            f"[0:v]"
            f"drawbox="
            f"x=0:y=0:w=1080:h=1920:"
            f"color=black@0.12:t=fill,"
            f"ass='{ass_file}'[v];"

            "[1:a]asplit=2[v1][v2];"

            "[2:a]volume=0.12[bg];"

            "[bg][v2]"
            "sidechaincompress="
            "threshold=-24dB:"
            "ratio=6:"
            "attack=15:"
            "release=300"
            "[duck];"

            "[v1][duck]"
            "amix=inputs=2:"
            "duration=first"
            "[a]"
        )

    else:

        filter_complex = (
            f"[0:v]"
            f"drawbox="
            f"x=0:y=0:w=1080:h=1920:"
            f"color=black@0.12:t=fill,"
            f"ass='{ass_file}'[v];"

            "[1:a]anull[a]"
        )

    ffmpeg_cmd.extend([

        "-filter_complex",
        filter_complex,

        "-map",
        "[v]",

        "-map",
        "[a]",

        "-c:v",
        "libx264",

        "-preset",
        "fast",

        "-threads",
        "1",

        "-crf",
        "22",

        "-pix_fmt",
        "yuv420p",

        "-c:a",
        "aac",

        "-b:a",
        "192k",

        final_file
    ])

    execute_ffmpeg(ffmpeg_cmd)

    # =========================
    # COVER
    # =========================

    logger.info(
        "📸 Creating cover..."
    )

    cover_file = track_temp_file(
        "cover.jpg"
    )

    execute_ffmpeg([
        "ffmpeg",
        "-y",
        "-ss",
        "00:00:01",
        "-i",
        final_file,
        "-vframes",
        "1",
        "-q:v",
        "2",
        "-threads",
        "1",
        cover_file
    ])

    # =========================
    # UPLOADS
    # =========================

    logger.info(
        "🚀 Uploading..."
    )

    upload_to_youtube(
        final_file,
        data
    )

    upload_to_instagram(
        final_file,
        data.get('caption', ''),
        cover_image=cover_file
    )

    with open(
        posted_file,
        "a",
        encoding="utf-8"
    ) as f:

        f.write(
            article['link'] + "\n"
        )

    logger.info(
        "✅ PIPELINE SUCCESS"
    )

except Exception as e:

    logger.error(
        f"❌ PIPELINE FAILURE: {e}"
    )

finally:

    logger.info(
        "🧹 Cleaning resources..."
    )

    for file_path in list(set(TEMP_FILES)):

        try:

            if (
                file_path
                and os.path.exists(file_path)
            ):

                os.remove(file_path)

        except Exception as cleanup_error:

            logger.debug(
                f"Cleanup failed: "
                f"{cleanup_error}"
            )

    try:
        USED_MEDIA_URLS.clear()
    except:
        pass

    force_memory_cleanup()
```

# =========================

# ENTRY

# =========================

if **name** == "**main**":
job()
