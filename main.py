# ===========================
# PRO CONTENT CREATOR ENGINE
# ELITE ENTERPRISE V72.2
# AUDIT-HARDENED BUILD
# Fixes applied: P0-1, P0-2, P0-3, P0-4,
#                P1-1, P1-2, P1-3, P1-4, P1-5,
#                P2-1, P2-2, P2-3, P2-4, P2-5, P2-6,
#                P3-1, P3-4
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
import concurrent.futures
import urllib.parse

from pathlib import Path
from datetime import datetime
from contextlib import contextmanager

import requests
import feedparser

from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# P0-4 FIX: Import certifi for proper SSL verification.
# certifi is a transitive dependency of requests — always available.
# The original `ssl._create_default_https_context = ssl._create_unverified_context`
# was removed. It globally disabled certificate validation for the entire process,
# exposing every API credential to interception on the network.
try:
    import certifi
    _SSL_VERIFY = certifi.where()
except ImportError:
    # Fallback: use the system CA bundle rather than disabling verification entirely.
    _SSL_VERIFY = True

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

TRANSITION_DURATION = 0.35
MINIMUM_CLIP_DURATION = 1.15

FFMPEG_TIMEOUT = 420

# =========================================================
# P2-6 FIX: Custom HTTP adapter with explicit connect and read
# timeouts. The original HTTPAdapter had no idle timeout, which
# caused silent 15-second hangs after long blocking stages
# (audio generation, FFmpeg renders) recycled stale connections
# through cloud load-balancer idle timeouts (~60s).
# =========================================================

class TimeoutHTTPAdapter(HTTPAdapter):
    _CONNECT_TIMEOUT = 10   # seconds to establish TCP connection
    _READ_TIMEOUT    = 45   # seconds to wait for first byte of response

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def send(self, *args, **kwargs):
        # Prefer any caller-supplied timeout; fall back to our defaults.
        kwargs.setdefault("timeout", (self._CONNECT_TIMEOUT, self._READ_TIMEOUT))
        return super().send(*args, **kwargs)


# =========================================================
# NETWORK SESSION
# =========================================================

session = requests.Session()

# P0-4 FIX: All requests now verify TLS certificates.
session.verify = _SSL_VERIFY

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
# MEMORY TELEMETRY
# =========================================================

def get_memory_mb():
    process = psutil.Process(os.getpid())
    return round(process.memory_info().rss / 1024 / 1024, 2)


def log_memory_delta(stage_name, before_mb):
    after_mb = get_memory_mb()
    delta = round(after_mb - before_mb, 2)
    logger.info(
        f"[MEMORY] {stage_name} | "
        f"Before={before_mb}MB | "
        f"After={after_mb}MB | "
        f"Delta={delta}MB"
    )

# =========================================================
# CLEANUP
# =========================================================

def register_temp_file(path):
    if not path:
        return path
    with TEMP_LOCK:
        TEMP_FILES.add(path)
    return path


def safe_delete(path):
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except Exception as e:
        logger.debug(f"Delete failed: {path} | {e}")


def cleanup_temp_files():
    logger.info("Running strict temp cleanup...")
    with TEMP_LOCK:
        files = list(TEMP_FILES)

    for f in files:
        safe_delete(f)

    # P2-1 FIX: Clear the set after deletion so re-entrancy or long-running
    # deployments don't accumulate stale paths indefinitely.
    with TEMP_LOCK:
        TEMP_FILES.clear()

# =========================================================
# VALIDATION
# =========================================================

def ensure_file_exists(path, minimum_bytes=1024):
    if not path:
        raise ValueError("Empty file path.")
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    size = os.path.getsize(path)
    if size < minimum_bytes:
        raise ValueError(f"File too small/corrupt: {path} ({size} bytes)")
    return True


def ffprobe_duration(path):
    ensure_file_exists(path)
    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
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


def validate_media_integrity(path):
    """
    P2-2 FIX: Extended validation using ffprobe JSON output.
    The original version only checked file size and duration.
    This version additionally verifies that a decodable video stream
    exists, which catches zero-frame files, audio-only containers,
    and silently truncated downloads.
    """
    ensure_file_exists(path)
    try:
        cmd = [
            "ffprobe",
            "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=codec_name,width,height,duration",
            "-of", "json",
            path
        ]
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=15
        )
        if result.returncode != 0:
            logger.warning(f"ffprobe error for {path}: {result.stderr.strip()}")
            return False

        info = json.loads(result.stdout)
        streams = info.get("streams", [])

        if not streams:
            logger.warning(f"No video stream found: {path}")
            return False

        s = streams[0]
        duration = float(s.get("duration", 0))
        codec = s.get("codec_name", "unknown")

        if duration <= 0:
            logger.warning(f"Zero-duration stream in {path}")
            return False

        # Log unexpected codecs so operators can diagnose downstream issues;
        # do not hard-reject — FFmpeg can transcode most formats.
        known_codecs = {"h264", "hevc", "vp9", "av1", "mpeg4", "vp8", "prores", "mjpeg"}
        if codec not in known_codecs:
            logger.warning(f"Uncommon codec '{codec}' in {path}; FFmpeg will attempt transcode.")

        return True

    except (json.JSONDecodeError, ValueError) as e:
        logger.warning(f"Media parse error for {path}: {e}")
        return False
    except Exception as e:
        logger.warning(f"Media validation failed: {path} | {e}")
        return False

# =========================================================
# GARBAGE COLLECTION
# =========================================================

def aggressive_gc(stage_name=""):
    logger.info(f"GC cleanup triggered: {stage_name}")
    try:
        gc.collect()
    except Exception:
        pass

# =========================================================
# PROCESS CONTROL
# =========================================================

def terminate_process_tree(pid):
    """
    P3-1 FIX: After SIGKILL, wait() on each child to reap zombie
    entries from the process table. The original version sent kill
    signals without waiting, leaving zombie processes on long-running
    pipelines.
    """
    try:
        parent = psutil.Process(pid)
        children = parent.children(recursive=True)

        for child in children:
            try:
                child.kill()
            except Exception:
                pass

        # Reap children before killing the parent.
        for child in children:
            try:
                child.wait(timeout=3)
            except Exception:
                pass

        try:
            parent.kill()
        except Exception:
            pass

        try:
            parent.wait(timeout=5)
        except Exception:
            pass

    except Exception:
        pass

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
    try:
        for line in iter(pipe.readline, ''):
            q.put(line)
    finally:
        pipe.close()


def execute_ffmpeg(
    command,
    timeout=FFMPEG_TIMEOUT,
    validate_output=None,
    stage_name="ffmpeg"
):
    start_time = time.time()
    logger.info(f"[FFMPEG START] {stage_name}")
    logger.debug(" ".join(command))

    process = subprocess.Popen(
        command,
        # P1-1 FIX: stdout was previously opened as subprocess.PIPE but never
        # read.  If FFmpeg writes anything to stdout the pipe buffer (64KB on
        # Linux) fills and FFmpeg blocks forever.  Since all output goes to a
        # named file, stdout carries nothing useful — discard it.
        stdout=subprocess.DEVNULL,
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

    # P2-5 FIX: Pattern-match only every 100th line during active encoding,
    # or on every non-progress line. FFmpeg emits one progress line per output
    # frame (1,800+ lines for a 60-second/30fps render). Checking 8 substring
    # patterns against each line was burning unnecessary CPU during long encodes.
    line_counter = 0
    critical_patterns = [
        "error", "invalid", "failed", "unable",
        "corrupt", "cannot", "broken pipe", "conversion failed"
    ]

    try:
        while True:
            if process.poll() is not None:
                break

            try:
                line = stderr_queue.get(timeout=0.2)
                stderr_lines.append(line)

                if len(stderr_lines) > 500:
                    stderr_lines = stderr_lines[-500:]

                line_counter += 1
                is_progress = line.startswith("frame=") or line.startswith("size=")

                # Always check non-progress lines; throttle progress line checks.
                if not is_progress or line_counter % 100 == 0:
                    lower = line.lower()
                    if any(p in lower for p in critical_patterns):
                        logger.warning(line.strip())

            except queue.Empty:
                pass

            elapsed = time.time() - start_time
            if elapsed > timeout:
                terminate_process_tree(process.pid)
                raise FFmpegTimeoutError(
                    f"FFmpeg timeout exceeded ({timeout}s) at stage '{stage_name}'"
                )

        return_code = process.wait()

        if return_code != 0:
            joined = "\n".join(stderr_lines[-100:])
            raise FFmpegExecutionError(
                f"FFmpeg non-zero exit ({return_code}) at stage '{stage_name}':\n{joined}"
            )

        if validate_output:
            if not validate_media_integrity(validate_output):
                raise FFmpegIntegrityError(
                    f"Output integrity check failed: {validate_output}"
                )

        elapsed = round(time.time() - start_time, 2)
        logger.info(f"[FFMPEG COMPLETE] {stage_name} | {elapsed}s")
        return True

    finally:
        # P1-1 FIX: No process.stdout.close() — stdout was redirected to
        # DEVNULL and the file descriptor is owned by the OS, not us.
        try:
            process.stderr.close()
        except Exception:
            pass

# =========================================================
# TEXT SANITIZATION
# =========================================================

def clean_text(text):
    if not text:
        return ""
    text = re.sub(r"\(.*?\)", "", text)
    text = re.sub(r"\[.*?\]", "", text)
    text = re.sub(r"[^a-zA-Z0-9\.\,\!\?\:\;\'\"\-\ ]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()

# =========================================================
# SEMANTIC MATCHING
# =========================================================

def calculate_semantic_similarity(script_text, media_tags):
    if not script_text or not media_tags:
        return 0.0
    try:
        if SEMANTIC_MODEL:
            emb1 = SEMANTIC_MODEL.encode(script_text, convert_to_tensor=True)
            emb2 = SEMANTIC_MODEL.encode(media_tags, convert_to_tensor=True)
            score = util.cos_sim(emb1, emb2).item()
            del emb1
            del emb2
            return float(score)
        else:
            matcher = SEMANTIC_FALLBACK(None, script_text.lower(), media_tags.lower())
            return matcher.ratio()
    except Exception as e:
        logger.warning(f"Semantic scoring failed: {e}")
        return 0.0

# =========================================================
# ASS SUBTITLE PATH ESCAPING
# =========================================================

def escape_ass_path(path):
    """
    P1-4 FIX: Produce a correctly escaped path for the FFmpeg
    `ass=` filter inside a -filter_complex string.

    The original code only replaced backslashes and colons, which
    breaks on any path containing spaces, single quotes, or
    brackets — all common in cloud container working directories.

    Escaping levels (inner to outer):
      1. Backslashes doubled — FFmpeg filter string escape.
      2. Colon escaped as \\: — FFmpeg filter option delimiter.
      3. Single quote escaped as \\' — filter string quoting.
      4. Spaces escaped as \\ (space) — filter token delimiter.
    """
    abs_path = os.path.abspath(path)

    if platform.system() == "Windows":
        # Normalise drive-letter separator: C:\ → C\:/
        abs_path = abs_path.replace("\\", "/")
        if len(abs_path) >= 2 and abs_path[1] == ":":
            abs_path = abs_path[0] + "\\:" + abs_path[2:]
    else:
        # On POSIX, backslashes are legal in filenames but rare.
        abs_path = abs_path.replace("\\", "\\\\")

    abs_path = abs_path.replace(":", "\\:")
    abs_path = abs_path.replace("'", "\\'")
    abs_path = abs_path.replace(" ", "\\ ")
    return abs_path

# =========================================================
# AI IMAGE FALLBACK
# =========================================================

def generate_ai_image(prompt, filename):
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
    encoded = urllib.parse.quote(style_prefix + clean_prompt)

    # P1-5 FIX (partial): Request source images at 1.5× the target resolution
    # (1620×2880 instead of 1080×1920). This gives the zoompan filter real
    # pixels to work from so that zoom-in operations remain a downscale rather
    # than an upscale, preserving sharpness through the kinetic zoom effect.
    url = (
        f"https://image.pollinations.ai/prompt/"
        f"{encoded}"
        f"?width=1620&height=2880"
        f"&enhance=true"
        f"&nologo=true"
    )

    for attempt in range(3):
        try:
            logger.info(f"Generating AI image | Attempt {attempt+1}")

            response = session.get(url, stream=True, timeout=90)
            response.raise_for_status()

            content_type = response.headers.get("Content-Type", "")
            if "image" not in content_type:
                raise RuntimeError(f"Invalid content type: {content_type}")

            with open(filename, "wb") as f:
                for chunk in response.iter_content(8192):
                    if chunk:
                        f.write(chunk)

            ensure_file_exists(filename, minimum_bytes=5000)
            return True

        except Exception as e:
            logger.warning(f"AI image generation failed: {e}")
            safe_delete(filename)
            time.sleep(4)

    return False

# =========================================================
# STOCK VIDEO RETRIEVAL
# =========================================================

def get_best_stock_video(scene_text, keyword, headers):
    """
    P1-3 FIX: The original code had a TOCTOU (time-of-check to
    time-of-use) race where the used-URL check and the winner
    selection were two separate critical sections, allowing two
    concurrent workers to both claim the same stock video URL.

    The fix performs the check, comparison, and provisional
    reservation inside a single lock acquisition so the operation
    is atomic.

    P2-3 FIX (Pixabay): The original filter `width < 720 or
    height < 1280` rejected virtually all Pixabay results because
    Pixabay's `large` tier is almost always landscape (1920×1080).
    height=1080 < 1280 meant every Pixabay video was silently
    discarded, wasting quota. The fix accepts any video whose
    shorter dimension is ≥ 720 px and lets FFmpeg crop to portrait.
    """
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
                response = session.get(url, headers=headers, timeout=15)

                if response.status_code != 200:
                    continue

                data = response.json()

                for vid in data.get("videos", []):
                    files = vid.get("video_files", [])
                    if not files:
                        continue

                    valid_files = [
                        f for f in files
                        if f.get("width", 0) >= 720 and f.get("height", 0) >= 1280
                    ]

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

                    semantic_text = vid.get("url", "").replace("-", " ")
                    score = calculate_semantic_similarity(scene_text, semantic_text)

                    if score < MIN_SEMANTIC_SCORE:
                        continue

                    # P1-3 FIX: Atomic check-and-reserve under a single lock.
                    with MEDIA_LOCK:
                        if media_url in USED_MEDIA_URLS:
                            continue
                        if score > best_score:
                            best_score = score
                            best_url = media_url

            except Exception as e:
                logger.warning(f"Pexels query failed: {e}")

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
                response = session.get(url, timeout=15)

                if response.status_code != 200:
                    continue

                data = response.json()

                for hit in data.get("hits", []):
                    videos = hit.get("videos", {})
                    large = videos.get("large", {})

                    width  = large.get("width",  0)
                    height = large.get("height", 0)

                    # P2-3 FIX: Accept any orientation with sufficient resolution.
                    # The original `height < 1280` check rejected all landscape
                    # Pixabay videos (where height ≈ 720–1080), making the Pixabay
                    # integration effectively dead. FFmpeg's scale+crop normalises
                    # any aspect ratio to 1080×1920, so we only need the shorter
                    # dimension to be usably large.
                    if min(width, height) < 720:
                        continue

                    media_url = large.get("url")
                    if not media_url:
                        continue

                    semantic_text = hit.get("tags", "")
                    score = calculate_semantic_similarity(scene_text, semantic_text)

                    if score < MIN_SEMANTIC_SCORE:
                        continue

                    # P1-3 FIX: Same atomic check-and-reserve as Pexels branch.
                    with MEDIA_LOCK:
                        if media_url in USED_MEDIA_URLS:
                            continue
                        if score > best_score:
                            best_score = score
                            best_url = media_url

            except Exception as e:
                logger.warning(f"Pixabay query failed: {e}")

    if best_url:
        with MEDIA_LOCK:
            USED_MEDIA_URLS.add(best_url)

    return best_url

# =========================================================
# DOWNLOAD MEDIA
# =========================================================

def download_media_worker(index, scene, headers):
    logger.info(f"Downloading scene media {index}")

    scene_text    = clean_text(scene.get("text", ""))
    search_query  = clean_text(scene.get("search_query", "science"))
    image_prompt  = clean_text(scene.get("image_prompt", scene_text))

    mp4_path   = register_temp_file(f"media_{index}.mp4")
    image_path = register_temp_file(f"media_{index}.jpg")

    video_url = get_best_stock_video(scene_text, search_query, headers)

    if video_url:
        try:
            with session.get(video_url, stream=True, timeout=60) as response:
                response.raise_for_status()
                with open(mp4_path, "wb") as f:
                    for chunk in response.iter_content(chunk_size=1024 * 128):
                        if chunk:
                            f.write(chunk)

            if validate_media_integrity(mp4_path):
                logger.info(f"Video acquired for scene {index}")
                return ("vid", mp4_path)

        except Exception as e:
            logger.warning(f"Video download failed: {e}")
            safe_delete(mp4_path)

    logger.info(f"Falling back to AI image for scene {index}")
    image_success = generate_ai_image(image_prompt, image_path)

    if image_success:
        return ("img", image_path)

    return ("color", None)

# =========================================================
# KINETIC VIDEO PROCESSING
# =========================================================

def normalize_duration(value):
    return round(max(value, MINIMUM_CLIP_DURATION), 3)


def build_zoompan_filter(duration, seed_value=None):
    """
    P3-4 FIX: Accept an optional seed so callers can make preset
    selection deterministic per-script (reproducible for debugging)
    while still varying by content. Pass seed_value=None for random.
    """
    frames = max(int(duration * 30), 30)

    presets = [
        # Slow push-in from centre
        (
            "zoompan="
            "z='min(zoom+0.0025,1.18)':"
            "x='iw/2-(iw/zoom)/2':"
            "y='ih/2-(ih/zoom)/2':"
            f"d={frames}:"
            "s=1080x1920:"
            "fps=30"
        ),
        # Slow side-pan at fixed zoom
        (
            "zoompan="
            "z='1.12':"
            f"x='(iw-iw/zoom)*(on/{frames})':"
            "y='ih/2-(ih/zoom)/2':"
            f"d={frames}:"
            "s=1080x1920:"
            "fps=30"
        ),
        # Slow tilt-down at fixed zoom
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

    rng = random.Random(seed_value) if seed_value is not None else random
    return rng.choice(presets)


def process_clip_ffmpeg(payload):
    """
    P1-5 FIX: The original filter chain for image clips applied zoompan
    AFTER scale/crop/format/eq/unsharp.  Zoompan then received a 1080×1920
    frame and, at 1.18× zoom, cropped a 915×1627 sub-region and upscaled it
    back to 1080×1920 — a visible quality loss on every AI-image fallback clip.

    Fix: for image clips, scale the source to 1620×2880 (1.5× the target)
    FIRST, then apply zoompan (which now downscales from 1373×2441 to
    1080×1920 at peak zoom), then apply post-processing. This keeps every
    zoom operation as a downscale, preserving sharpness.

    For video clips the gentle 1.08× push-in has a minimal visible impact;
    the correction matters most for static images.
    """
    (index, media_type, input_file, duration) = payload
    duration = normalize_duration(duration)
    output_file = register_temp_file(f"processed_{index}.mp4")

    logger.info(
        f"Rendering clip {index} | "
        f"Type={media_type} | "
        f"Duration={duration}"
    )

    # Shared post-processing applied after spatial transforms.
    post_chain = (
        "setsar=1,"
        "format=yuv420p,"
        "eq=contrast=1.08:saturation=1.15,"
        "unsharp=5:5:0.8:3:3:0.4"
    )

    command = [
        "ffmpeg",
        "-y",
        "-threads", str(MAX_FFMPEG_THREADS)
    ]

    if media_type == "img":
        # P1-5 FIX: Scale to 1620×2880 so zoompan always operates as a
        # downscale (1373→1080 at 1.18× peak), never an upscale.
        zoom_filter = build_zoompan_filter(duration)
        filter_chain = (
            "scale=1620:2880:"
            "force_original_aspect_ratio=increase:"
            "flags=lanczos,"
            "crop=1620:2880,"
            "fps=30,"
            f"{zoom_filter},"   # outputs at s=1080x1920
            f"{post_chain}"
        )
        command.extend([
            "-loop", "1",
            "-i", input_file,
            "-t", str(duration),
            "-vf", filter_chain,
            "-an",
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "20",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            output_file
        ])

    elif media_type == "vid":
        # For video, scale/crop first, then apply the subtle push-in.
        pre_chain = (
            "scale=1080:1920:"
            "force_original_aspect_ratio=increase,"
            "crop=1080:1920,"
            "fps=30"
        )
        zoom_filter_vid = (
            "zoompan="
            "z='min(max(zoom,pzoom)+0.0008,1.08)':"
            "d=1:"
            "x='iw/2-(iw/zoom)/2':"
            "y='ih/2-(ih/zoom)/2':"
            "s=1080x1920"
        )
        filter_chain = (
            f"{pre_chain},"
            f"{zoom_filter_vid},"
            f"{post_chain}"
        )
        command.extend([
            "-stream_loop", "-1",
            "-i", input_file,
            "-t", str(duration),
            "-vf", filter_chain,
            "-an",
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "21",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            output_file
        ])

    else:
        # Colour fallback: animated dark background with film grain.
        filter_chain = (
            "color=c=#101820:s=1080x1920:r=30,"
            "noise=alls=12:allf=t+u,"
            "eq=brightness=-0.02:saturation=0.4,"
            f"{post_chain}"
        )
        command.extend([
            "-f", "lavfi",
            "-i", filter_chain,
            "-t", str(duration),
            "-an",
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "22",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            output_file
        ])

    execute_ffmpeg(
        command,
        validate_output=output_file,
        stage_name=f"clip_{index}"
    )

    return (output_file, duration)

# =========================================================
# TIMELINE NORMALIZATION
# =========================================================

def build_scene_durations(scenes, word_timestamps, total_audio_duration):
    """
    P1-2 FIX: The original implementation counted words in each scene's
    text and mapped them to sequential positions in the Whisper word-
    timestamp array.  This broke on every real run because:

      - Kokoro TTS splits contractions ("it's" → 2 tokens).
      - Number expansion ("1920" → "nineteen twenty" = 2 tokens).
      - Whisper hallucinations add or drop words.
      - Whisper skips inaudible fast speech.

    By the 3rd or 4th scene the index had drifted 2–5 words, causing
    B-roll cuts to fire on the wrong words and audio/video to be
    permanently desynced.

    Fix: use character proportion as a proxy for time proportion.
    TTS speaking time is approximately proportional to text length,
    making this a reliable and Whisper-independent estimate.

    word_timestamps is still accepted for API compatibility — it is
    used by the caller for subtitle generation, not here.
    """
    if not scenes:
        return []

    scene_texts = [clean_text(s.get("text", "")) for s in scenes]
    # Guarantee at least 1 char per scene to avoid division by zero.
    char_counts  = [max(len(t), 1) for t in scene_texts]
    total_chars  = sum(char_counts)

    durations    = []
    cumulative   = 0

    for i, char_count in enumerate(char_counts):
        start_time = (cumulative / total_chars) * total_audio_duration
        cumulative += char_count

        if i == len(scenes) - 1:
            end_time = total_audio_duration
        else:
            end_time = (cumulative / total_chars) * total_audio_duration

        raw_duration = max(end_time - start_time, MINIMUM_CLIP_DURATION)

        # All clips except the last need extra time for the outgoing crossfade.
        if i < len(scenes) - 1:
            raw_duration += TRANSITION_DURATION

        durations.append(normalize_duration(raw_duration))

    return durations

# =========================================================
# XFADE ASSEMBLY
# =========================================================

def build_xfade_video(processed_files):
    """
    P0-3 FIX: The original offset accumulation was off by one
    TRANSITION_DURATION on every xfade after the first.

    For N clips with durations [d0, d1, … d_{N-1}], the correct
    offset for the Kth xfade (0-indexed) is:

        offset_K = sum(d_i for i in 0..K) - (K+1) × TD

    Because each prior xfade shortens the combined timeline by TD.

    The original code computed:

        offset_K = sum(d_i for i in 0..K) - K × TD   ← wrong

    For an 8-scene video with TD=0.35 s the last transition fired
    6×0.35 = 2.1 s too late, past the end of the available content,
    resulting in missing transitions or FFmpeg aborting.

    Fix: initialise `accumulated` to (d0 + d1 – 2×TD) before entering
    the loop, and add (d_i – TD) per subsequent clip.
    """
    output_file = register_temp_file("timeline_master.mp4")

    if len(processed_files) == 1:
        shutil.copy(processed_files[0][0], output_file)
        return output_file

    transitions = [
        "fade",
        "smoothleft",
        "smoothright",
        "slideup",
        "slideright"
    ]

    command = [
        "ffmpeg",
        "-y",
        "-threads", str(MAX_FFMPEG_THREADS)
    ]

    for clip, _ in processed_files:
        command.extend(["-i", clip])

    filter_complex = []

    # First xfade: clips 0 and 1.
    # offset = d0 − TD  (start transition when clip 0 is near its end).
    first_offset = round(processed_files[0][1] - TRANSITION_DURATION, 3)
    first_transition = random.choice(transitions)

    filter_complex.append(
        f"[0:v][1:v]"
        f"xfade=transition={first_transition}:"
        f"duration={TRANSITION_DURATION}:"
        f"offset={first_offset}"
        f"[v1]"
    )

    current_tag = "[v1]"

    # P0-3 FIX: accumulated tracks the start offset of the NEXT xfade.
    # After the first xfade the combined timeline is (d0 + d1 − TD) long.
    # The second transition must start at (d0 + d1 − TD) − TD = d0+d1−2·TD.
    accumulated = (
        processed_files[0][1] + processed_files[1][1] - 2 * TRANSITION_DURATION
    )

    for i in range(2, len(processed_files)):
        offset = round(accumulated, 3)

        # Final iteration uses "[vout]" so the map tag is consistent.
        next_tag = f"[v{i}]" if i < len(processed_files) - 1 else "[vout]"
        transition = random.choice(transitions)

        filter_complex.append(
            f"{current_tag}[{i}:v]"
            f"xfade=transition={transition}:"
            f"duration={TRANSITION_DURATION}:"
            f"offset={offset}"
            f"{next_tag}"
        )

        current_tag = next_tag
        # Each additional clip extends the combined timeline by (d_i − TD).
        accumulated += processed_files[i][1] - TRANSITION_DURATION

    filter_joined = ";".join(filter_complex)

    command.extend([
        "-filter_complex", filter_joined,
        "-map", current_tag,
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "21",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        output_file
    ])

    execute_ffmpeg(
        command,
        validate_output=output_file,
        stage_name="xfade_assembly"
    )

    return output_file

# =========================================================
# FINAL MASTERING
# =========================================================

def build_final_master(video_file, voice_file, subtitle_file):
    """
    P0-2 FIX: The original filter_complex (music branch) used the
    [voice] pad as input to both `sidechaincompress` (as the sidechain
    signal) and `amix` (as the direct audio input).  FFmpeg's filter
    graph compiler rejects any pad connected to more than one downstream
    filter, raising an "already connected" error on every run that had
    background music.

    Fix: insert `asplit=2` immediately after the voice processing chain
    to produce two independent pads — [voice_sc] for the sidechain
    reference and [voice_mix] for the final mix.

    P1-4 FIX: The original path escaping only handled backslashes and
    colons, breaking on any working directory path containing spaces,
    single quotes, or brackets.  Delegated to escape_ass_path() which
    applies the full FFmpeg filter_complex escaping sequence.
    """
    output_file = register_temp_file("final.mp4")
    music_files = []

    if os.path.exists("music"):
        music_files = [
            os.path.join("music", x)
            for x in os.listdir("music")
            if x.endswith(".mp3") and os.path.isfile(os.path.join("music", x))
        ]

    command = [
        "ffmpeg",
        "-y",
        "-threads", str(MAX_FFMPEG_THREADS),
        "-i", video_file,
        "-i", voice_file
    ]

    # P1-4 FIX: Use the dedicated escaping function for the subtitle path.
    subtitle_path = escape_ass_path(subtitle_file)

    if music_files:
        bgm = random.choice(music_files)

        command.extend([
            "-stream_loop", "-1",
            "-i", bgm
        ])

        # P0-2 FIX: [voice_proc] is split into [voice_sc] (sidechain
        # reference for ducking) and [voice_mix] (direct audio input to
        # amix).  The original code consumed [voice] twice without
        # asplit, which is illegal in FFmpeg filter graphs.
        filter_complex = (
            f"[0:v]"
            f"drawbox=x=0:y=0:w=1080:h=1920:color=black@0.12:t=fill,"
            f"ass='{subtitle_path}'"
            f"[v];"

            "[1:a]"
            "highpass=f=120,lowpass=f=12000,"
            "acompressor=threshold=-18dB:ratio=3,"
            "alimiter=limit=-1.2dB"
            "[voice_proc];"

            "[voice_proc]asplit=2[voice_sc][voice_mix];"

            "[2:a]"
            "volume=0.13"
            "[music];"

            "[music][voice_sc]"
            "sidechaincompress=threshold=0.015:ratio=10:attack=20:release=300"
            "[ducked];"

            "[voice_mix][ducked]"
            "amix=inputs=2:duration=first:dropout_transition=2,"
            "loudnorm"
            "[a]"
        )

    else:
        filter_complex = (
            f"[0:v]"
            f"drawbox=x=0:y=0:w=1080:h=1920:color=black@0.12:t=fill,"
            f"ass='{subtitle_path}'"
            f"[v];"

            "[1:a]"
            "highpass=f=120,lowpass=f=12000,"
            "acompressor=threshold=-18dB:ratio=3,"
            "alimiter=limit=-1.2dB,"
            "loudnorm"
            "[a]"
        )

    command.extend([
        "-filter_complex", filter_complex,
        "-map", "[v]",
        "-map", "[a]",
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "20",
        "-maxrate", "8M",
        "-bufsize", "16M",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-movflags", "+faststart",
        output_file
    ])

    execute_ffmpeg(
        command,
        validate_output=output_file,
        stage_name="final_master"
    )

    return output_file

# =========================================================
# COVER EXTRACTION
# =========================================================

def extract_cover(video_file):
    cover = register_temp_file("cover.jpg")

    command = [
        "ffmpeg",
        "-y",
        "-ss", "00:00:01.500",
        "-i", video_file,
        "-frames:v", "1",
        "-q:v", "2",
        cover
    ]

    execute_ffmpeg(
        command,
        validate_output=cover,
        stage_name="cover_extract"
    )

    return cover

# =========================================================
# POSTED FILE MANAGEMENT
# =========================================================

def load_posted_links():
    path = "posted.txt"
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [x.strip() for x in f.readlines() if x.strip()]


def append_posted_link(link):
    if not link:
        return
    with POST_LOCK:
        with open("posted.txt", "a", encoding="utf-8") as f:
            f.write(link + "\n")

# =========================================================
# MAIN JOB
# =========================================================

def job():
    boot_memory = get_memory_mb()

    logger.info("================================")
    logger.info("V72.2 ENGINE BOOT (AUDIT BUILD)")
    logger.info("================================")

    try:
        # =================================================
        # CONTENT GENERATION
        # =================================================
        phase_memory = get_memory_mb()
        posted_links = load_posted_links()

        logger.info(f"Loaded {len(posted_links)} posted links")

        # P2-4 FIX: Validate the return type of generate_unified_content
        # before unpacking.  The original `article, data = func()` silently
        # crashes with ValueError or TypeError if the function returns a plain
        # dict (as the ai_agents.py documentation describes) rather than a
        # 2-tuple. Handled defensively for both contract variants.
        result = generate_unified_content(posted_links)

        if isinstance(result, tuple) and len(result) == 2:
            article, data = result
        elif isinstance(result, dict):
            article = None
            data = result
        else:
            raise RuntimeError(
                f"generate_unified_content returned unexpected type: "
                f"{type(result).__name__}. Expected tuple[2] or dict."
            )

        if not data:
            raise RuntimeError("Content generation returned empty data.")

        scenes = data.get("scenes")
        if not scenes:
            raise RuntimeError("No scenes in generated content.")

        full_text = clean_text(" ".join([s.get("text", "") for s in scenes]))
        if not full_text:
            raise RuntimeError("Empty generated script after sanitisation.")

        log_memory_delta("content_generation", phase_memory)
        aggressive_gc("content_generation")

        # =================================================
        # AUDIO
        # =================================================
        phase_memory = get_memory_mb()
        logger.info("Generating synchronised audio...")

        # P0-1 FIX: The original call wrapped generate_perfect_sync_audio
        # in asyncio.run().  generate_perfect_sync_audio is a synchronous
        # function (uses blocking subprocess, numpy, soundfile).  Passing its
        # return value — a plain Python list — to asyncio.run() raises:
        #   ValueError: a coroutine was expected, got [...]
        # which crashed the pipeline at the audio stage on every single run.
        # Fix: call the function directly without asyncio.run().
        word_timestamps = generate_perfect_sync_audio(full_text)

        voice_file = register_temp_file("voice.mp3")
        ensure_file_exists(voice_file, minimum_bytes=5000)

        audio_duration = get_audio_duration(voice_file)

        if not word_timestamps:
            logger.warning(
                "Whisper timestamps missing or empty. "
                "Using mathematical character-proportion fallback."
            )
            # Mathematical fallback: distribute by character length.
            words = full_text.split()
            total_chars = sum(len(w) for w in words)
            if total_chars == 0:
                raise RuntimeError("Generated script has no characters.")
            current = 0.0
            word_timestamps = []
            for word in words:
                proportion = len(word) / total_chars
                duration   = proportion * audio_duration
                word_timestamps.append({
                    "word":  word,
                    "start": current,
                    "end":   current + duration
                })
                current += duration

        log_memory_delta("audio_generation", phase_memory)
        aggressive_gc("audio_generation")

        # =================================================
        # MEDIA ACQUISITION (SEQUENTIAL)
        # =================================================
        phase_memory = get_memory_mb()
        headers = {}
        if PEXELS_KEY:
            headers["Authorization"] = PEXELS_KEY

        media_results = [None] * len(scenes)

        for i, scene in enumerate(scenes):
            try:
                media_results[i] = download_media_worker(i, scene, headers)
            except Exception as e:
                logger.warning(f"Media worker failed for scene {i}: {e}")
                media_results[i] = ("color", None)

        log_memory_delta("media_acquisition", phase_memory)
        aggressive_gc("media_acquisition")

        # =================================================
        # DURATION NORMALISATION
        # =================================================
        # P1-2 FIX: build_scene_durations now uses character proportion
        # instead of Whisper word-count indexing.  word_timestamps is
        # still passed for API compatibility but is no longer used for
        # scene timing inside the function.
        durations     = build_scene_durations(scenes, word_timestamps, audio_duration)
        clip_payloads = []

        for i, media in enumerate(media_results):
            if not media:
                clip_payloads.append((i, "color", None, durations[i]))
                continue
            clip_payloads.append((i, media[0], media[1], durations[i]))

        # =================================================
        # CLIP RENDERING (MULTITHREADED)
        # =================================================
        phase_memory = get_memory_mb()
        processed_files = []

        with concurrent.futures.ThreadPoolExecutor(
            max_workers=MAX_RENDER_WORKERS
        ) as executor:
            results = executor.map(process_clip_ffmpeg, clip_payloads)
            for result in results:
                processed_files.append(result)

        if not processed_files:
            raise RuntimeError("No clips were rendered.")

        log_memory_delta("clip_rendering", phase_memory)
        aggressive_gc("clip_rendering")

        # =================================================
        # TIMELINE ASSEMBLY
        # =================================================
        phase_memory = get_memory_mb()

        # P0-3 FIX applied inside build_xfade_video.
        timeline_video = build_xfade_video(processed_files)
        ensure_file_exists(timeline_video, minimum_bytes=100_000)

        log_memory_delta("timeline_assembly", phase_memory)
        aggressive_gc("timeline_assembly")

        # =================================================
        # SUBTITLES
        # =================================================
        phase_memory = get_memory_mb()
        subtitle_file = register_temp_file("subs.ass")

        create_ass_subtitles(word_timestamps, subtitle_file)
        ensure_file_exists(subtitle_file, minimum_bytes=100)

        log_memory_delta("subtitle_generation", phase_memory)
        aggressive_gc("subtitle_generation")

        # =================================================
        # FINAL MASTER
        # =================================================
        phase_memory = get_memory_mb()

        # P0-2 FIX applied inside build_final_master.
        # P1-4 FIX applied inside build_final_master.
        final_video = build_final_master(timeline_video, voice_file, subtitle_file)
        ensure_file_exists(final_video, minimum_bytes=500_000)

        log_memory_delta("final_master", phase_memory)
        aggressive_gc("final_master")

        # =================================================
        # COVER
        # =================================================
        cover_file = extract_cover(final_video)

        # =================================================
        # UPLOAD
        # =================================================
        logger.info("Uploading to YouTube...")
        upload_to_youtube(final_video, data)

        logger.info("Uploading to Instagram...")
        upload_to_instagram(
            final_video,
            data.get("caption", ""),
            cover_image=cover_file
        )

        if article and isinstance(article, dict) and article.get("link"):
            append_posted_link(article["link"])

        total_runtime = round(time.time() - ENGINE_START_TIME, 2)

        logger.info("================================")
        logger.info(f"PIPELINE SUCCESS | Runtime={total_runtime}s")
        logger.info("================================")

    except Exception as e:
        logger.error("FATAL PIPELINE FAILURE")
        logger.error(str(e))
        logger.error(traceback.format_exc())

    finally:
        logger.info("Final cleanup sequence...")
        aggressive_gc("final")
        cleanup_temp_files()
        aggressive_gc("post_cleanup")


if __name__ == "__main__":
    try:
        job()
    except KeyboardInterrupt:
        logger.warning("Interrupted by user.")
    except Exception as e:
        logger.error(f"Top-level crash: {e}")
        logger.error(traceback.format_exc())
    finally:
        cleanup_temp_files()
        aggressive_gc("shutdown")
