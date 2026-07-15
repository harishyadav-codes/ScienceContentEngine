# ===========================
# PRO CONTENT CREATOR ENGINE
# ELITE ENTERPRISE V86.9 (INTEGRATED VLM & XFADE BUILD)
# AUDIT-HARDENED BUILD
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
import tempfile
from dataclasses import dataclass
from typing import List, Optional

from pathlib import Path
from datetime import datetime
from contextlib import contextmanager

import requests
import feedparser

from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# TLS Verification Fallback
try:
    import certifi
    _SSL_VERIFY = certifi.where()
except ImportError:
    _SSL_VERIFY = True

# =========================================================
# STRUCTURED TELEMETRY & CLEAN LOGGING
# =========================================================

# Suppress 3rd party loggers completely
for noisy_logger in ['urllib3', 'requests', 'httpx', 'moviepy', 'imageio', 'PIL', 'matplotlib', 'asyncio', 'instagrapi', 'googleapiclient', 'sentence_transformers', 'filelock', 'fsspec']:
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
    if scene is not None: logger.error(f"Scene       : {scene}")
    if article is not None: logger.error(f"Article     : {article}")
    if provider is not None: logger.error(f"Provider    : {provider}")
    if query is not None: logger.error(f"Search Query: {query}")
    logger.error(f"Type        : {type(e).__name__}")
    logger.error(f"Message     : {str(e)}")
    logger.error("Stack Trace :")
    for line in traceback.format_exc().splitlines():
        logger.error(f"  {line}")
    logger.error("--------------------------------------------------")

# =========================================================
# OPTIONAL ML IMPORTS
# =========================================================

SEMANTIC_MODEL = None
SEMANTIC_FALLBACK = None

try:
    from sentence_transformers import SentenceTransformer, util
    logger.info("[INFO] Loading semantic transformer model...")
    start_load = time.time()
    SEMANTIC_MODEL = SentenceTransformer("all-MiniLM-L6-v2")
    logger.info(f"[SUCCESS] Semantic model loaded in {time.time() - start_load:.2f}s")
except Exception as e:
    logger.warning(f"[WARNING] Semantic model unavailable: {e}")
    import difflib
    SEMANTIC_FALLBACK = difflib.SequenceMatcher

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

MEDIA_LOCK = threading.Lock()
POST_LOCK = threading.Lock()
TEMP_LOCK = threading.Lock()
CACHE_LOCK = threading.Lock()

USED_MEDIA_URLS = set()
TEMP_FILES = set()
LOCAL_MEDIA_CACHE = {} 

ENGINE_START_TIME = time.time()

MAX_FFMPEG_THREADS = 2
MAX_RENDER_WORKERS = 2
PROVIDER_WORKERS = 10 

TRANSITION_DURATION = 0.35
MINIMUM_CLIP_DURATION = 1.15
FFMPEG_TIMEOUT = 420

# =========================================================
# HTTP ADAPTER
# =========================================================

class TimeoutHTTPAdapter(HTTPAdapter):
    _CONNECT_TIMEOUT = 10   
    _READ_TIMEOUT    = 45   

    def send(self, *args, **kwargs):
        kwargs.setdefault("timeout", (self._CONNECT_TIMEOUT, self._READ_TIMEOUT))
        return super().send(*args, **kwargs)

session = requests.Session()
session.verify = _SSL_VERIFY

retry_strategy = Retry(
    total=4,
    backoff_factor=1.5,
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=["GET", "POST"]
)
adapter = TimeoutHTTPAdapter(pool_connections=20, pool_maxsize=20, max_retries=retry_strategy)
session.mount("https://", adapter)
session.mount("http://", adapter)

# =========================================================
# MEMORY, PROCESS & DISK SPACE UTILS
# =========================================================

def purge_temp_videos():
    """Wipes all orphaned VLM and CV files from temp directory to prevent ENOSPC crashes."""
    temp_dir = tempfile.gettempdir()
    patterns = [
        os.path.join(temp_dir, "vlm_raw_*.mp4"), 
        os.path.join(temp_dir, "vlm_clip_*.mp4"),
        os.path.join(temp_dir, "cv_raw_*.mp4"),
        os.path.join(temp_dir, "media_*.mp4"),
        os.path.join(temp_dir, "processed_*.mp4"),
        os.path.join(temp_dir, "timeline_master.mp4"),
        os.path.join(temp_dir, "final.mp4")
    ]
    
    deleted_count = 0
    freed_bytes = 0
    for pattern in patterns:
        for file_path in glob.glob(pattern):
            try:
                size = os.path.getsize(file_path)
                os.remove(file_path)
                deleted_count += 1
                freed_bytes += size
            except OSError:
                pass
    if deleted_count > 0:
        logger.info(f"[CLEANUP] 🧹 Purged {deleted_count} orphaned temp videos, freed {freed_bytes / (1024*1024):.2f}MB.")

def get_memory_mb():
    process = psutil.Process(os.getpid())
    return round(process.memory_info().rss / 1024 / 1024, 2)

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
    ensure_file_exists(path)
    try:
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

def calculate_semantic_similarity(script_text, media_tags):
    if not script_text or not media_tags: return 0.0
    try:
        if SEMANTIC_MODEL:
            emb1 = SEMANTIC_MODEL.encode(script_text, convert_to_tensor=True, show_progress_bar=False)
            emb2 = SEMANTIC_MODEL.encode(media_tags, convert_to_tensor=True, show_progress_bar=False)
            score = util.cos_sim(emb1, emb2).item()
            del emb1, emb2
            return float(score)
        else:
            return SEMANTIC_FALLBACK(None, script_text.lower(), media_tags.lower()).ratio()
    except Exception: return 0.0

def escape_ass_path(path):
    abs_path = os.path.abspath(path)
    if platform.system() == "Windows":
        abs_path = abs_path.replace("\\", "/")
        if len(abs_path) >= 2 and abs_path[1] == ":":
            abs_path = abs_path[0] + "\\:" + abs_path[2:]
    else: abs_path = abs_path.replace("\\", "\\\\")
    return abs_path.replace(":", "\\:").replace("'", "\\'").replace(" ", "\\ ")

# =========================================================
# ASSET MANAGER ARCHITECTURE (MULTI-PROVIDER)
# =========================================================

@dataclass
class AssetItem:
    url: str
    tags: str
    width: int
    height: int
    provider: str
    score: float = 0.0

class BaseProvider:
    def search(self, query: str) -> List[AssetItem]:
        raise NotImplementedError

class PexelsProvider(BaseProvider):
    def search(self, query: str) -> List[AssetItem]:
        if not globals().get("PEXELS_KEY"): return []
        results = []
        try:
            url = f"https://api.pexels.com/videos/search?query={urllib.parse.quote(query)}&per_page=10&orientation=portrait"
            resp = session.get(url, headers={"Authorization": PEXELS_KEY}, timeout=10)
            if resp.status_code == 200:
                for vid in resp.json().get("videos", []):
                    valid_files = [f for f in vid.get("video_files", []) if f.get("width", 0) >= 720]
                    if valid_files:
                        best = sorted(valid_files, key=lambda x: x.get("width", 0), reverse=True)[0]
                        results.append(AssetItem(
                            url=best.get("link"),
                            tags=vid.get("url", "").replace("-", " "),
                            width=best.get("width", 0),
                            height=best.get("height", 0),
                            provider="Pexels"
                        ))
        except Exception as e: 
            logger.error(f"[ERROR] Pexels API Error: {type(e).__name__} - {str(e)}")
        return results

class PixabayProvider(BaseProvider):
    def search(self, query: str) -> List[AssetItem]:
        if not globals().get("PIXABAY_KEY"): return []
        results = []
        try:
            url = f"https://pixabay.com/api/videos/?key={PIXABAY_KEY}&q={urllib.parse.quote(query)}&per_page=10"
            resp = session.get(url, timeout=10)
            if resp.status_code == 200:
                for hit in resp.json().get("hits", []):
                    large = hit.get("videos", {}).get("large", {})
                    if min(large.get("width", 0), large.get("height", 0)) >= 720:
                        results.append(AssetItem(
                            url=large.get("url"),
                            tags=hit.get("tags", ""),
                            width=large.get("width", 0),
                            height=large.get("height", 0),
                            provider="Pixabay"
                        ))
        except Exception as e: 
            logger.error(f"[ERROR] Pixabay API Error: {type(e).__name__} - {str(e)}")
        return results

class CoverrProvider(BaseProvider):
    def search(self, query: str) -> List[AssetItem]:
        if not globals().get("COVERR_KEY"): return []
        results = []
        try:
            url = f"https://api.coverr.co/videos?query={urllib.parse.quote(query)}"
            resp = session.get(url, headers={"Authorization": f"Bearer {COVERR_KEY}"}, timeout=10)
            if resp.status_code == 200:
                for hit in resp.json().get("hits", []):
                    urls = hit.get("urls", {})
                    if urls.get("mp4"):
                        results.append(AssetItem(
                            url=urls.get("mp4"),
                            tags=hit.get("title", "") + " " + hit.get("description", ""),
                            width=1920, height=1080,
                            provider="Coverr"
                        ))
        except Exception as e: 
            logger.error(f"[ERROR] Coverr API Error: {type(e).__name__} - {str(e)}")
        return results

class NasaProvider(BaseProvider):
    def search(self, query: str) -> List[AssetItem]:
        results = []
        try:
            url = f"https://images-api.nasa.gov/search?q={urllib.parse.quote(query)}&media_type=video"
            resp = session.get(url, timeout=10)
            if resp.status_code == 200:
                items = resp.json().get("collection", {}).get("items", [])
                for item in items[:5]:
                    links = item.get("links", [])
                    data = item.get("data", [{}])[0]
                    if links:
                        vid_url = links[0].get("href", "").replace("~thumb.jpg", "~orig.mp4")
                        if vid_url.endswith(".mp4"):
                            results.append(AssetItem(
                                url=vid_url,
                                tags=data.get("title", "") + " " + data.get("description", ""),
                                width=1920, height=1080,
                                provider="NASA"
                            ))
        except Exception as e: 
            logger.error(f"[ERROR] NASA API Error: {type(e).__name__} - {str(e)}")
        return results

class NoaaProvider(BaseProvider):
    def search(self, query: str) -> List[AssetItem]: return []

class UsgsProvider(BaseProvider):
    def search(self, query: str) -> List[AssetItem]: return []

class EsaProvider(BaseProvider):
    def search(self, query: str) -> List[AssetItem]: return []

class InternetArchiveProvider(BaseProvider):
    def search(self, query: str) -> List[AssetItem]:
        results = []
        try:
            safe_query = urllib.parse.quote(query)
            url = f"https://archive.org/advancedsearch.php?q={safe_query}+AND+mediatype:movies&output=json&rows=5"
            resp = session.get(url, timeout=10)
            if resp.status_code == 200:
                for doc in resp.json().get("response", {}).get("docs", []):
                    identifier = doc.get("identifier")
                    if identifier:
                        vid_url = f"https://archive.org/download/{identifier}/format=h.264"
                        results.append(AssetItem(
                            url=vid_url,
                            tags=doc.get("title", "") + " " + doc.get("description", ""),
                            width=1280, height=720, 
                            provider="Archive"
                        ))
        except Exception as e: 
            logger.error(f"[ERROR] Archive API Error: {type(e).__name__} - {str(e)}")
        return results

class MediaAssetManager:
    def __init__(self):
        self.providers = [
            PexelsProvider(), 
            PixabayProvider(),
            CoverrProvider(),
            NasaProvider(),
            NoaaProvider(),
            UsgsProvider(),
            EsaProvider(),
            InternetArchiveProvider()
        ]
        
    def expand_queries(self, base_query: str) -> List[str]:
        return [
            base_query,
            f"{base_query} documentary",
            f"{base_query} macro",
            f"{base_query} space science",
            "nature landscape" 
        ]

    def fetch_all(self, query: str) -> List[AssetItem]:
        all_results = []
        queries = self.expand_queries(query)
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=PROVIDER_WORKERS) as executor:
            future_to_provider = {}
            for provider in self.providers:
                for q in queries:
                    future = executor.submit(provider.search, q)
                    future_to_provider[future] = (provider.__class__.__name__, q)
            
            for future in concurrent.futures.as_completed(future_to_provider):
                provider_name, q = future_to_provider[future]
                try: 
                    res = future.result()
                    if res:
                        all_results.extend(res)
                except Exception as e: 
                    logger.error(f"[ERROR] {provider_name} search failed | Exception: {type(e).__name__} | {e}")
                
        return all_results

    def score_and_sort(self, assets: List[AssetItem], scene_text: str) -> List[AssetItem]:
        for asset in assets:
            semantic = calculate_semantic_similarity(scene_text, asset.tags)
            res_score = min(asset.height, 2160) / 2160.0
            
            provider_bonus = 0.0
            if asset.provider in ["NASA", "NOAA", "USGS", "ESA"]:
                provider_bonus = 0.2 
            elif asset.provider == "Archive":
                provider_bonus = 0.1
                
            asset.score = (semantic * 0.6) + (res_score * 0.2) + provider_bonus
            
        unique = {}
        for a in assets:
            if a.url not in unique or a.score > unique[a.url].score:
                unique[a.url] = a
                
        ranked = list(unique.values())
        ranked.sort(key=lambda x: x.score, reverse=True)
        return ranked

    def get_best_video(self, scene_text: str, search_query: str) -> Optional[str]:
        start_time = time.time()
        raw_assets = self.fetch_all(search_query)
        ranked = self.score_and_sort(raw_assets, scene_text)
        
        with MEDIA_LOCK:
            for asset in ranked:
                if asset.score >= globals().get("MIN_SEMANTIC_SCORE", 0.15):
                    if asset.url not in USED_MEDIA_URLS:
                        USED_MEDIA_URLS.add(asset.url)
                        dur = time.time() - start_time
                        logger.info(f"[SUCCESS] Match found | Provider: {asset.provider} | Score: {asset.score:.2f} | Time: {dur:.2f}s")
                        return asset.url
        dur = time.time() - start_time
        logger.warning(f"[WARNING] No match found | Query: '{search_query}' | Time: {dur:.2f}s")
        return None

ASSET_MANAGER = MediaAssetManager()


# =========================================================
# DIAGNOSTICS
# =========================================================

def run_provider_diagnostics():
    """Pings the Asset Manager to verify all 3rd party endpoints are responsive."""
    logger.info("[INFO] 🏥 Running Provider API Diagnostics...")
    query = "space"
    for provider in ASSET_MANAGER.providers:
        try:
            res = provider.search(query)
            if res:
                logger.info(f"[SUCCESS] {provider.__class__.__name__}: OK ({len(res)} results)")
            else:
                logger.info(f"[WARNING] {provider.__class__.__name__}: 0 results (API Key missing/stubbed)")
        except Exception as e:
            logger.error(f"[ERROR] {provider.__class__.__name__}: FAILED ({str(e)})")


# =========================================================
# DOWNLOAD MEDIA CACHE PIPELINE
# =========================================================

def download_media_worker(index, scene):
    # INTEGRATION FIX: Use the VLM validated clip from ai_agents.py if it exists
    local_path = scene.get("local_filepath")
    if local_path and os.path.exists(local_path):
        logger.info(f"[DOWNLOAD] Scene {index+1} | Inheriting VLM-Extracted Clip: {os.path.basename(local_path)}")
        register_temp_file(local_path)
        if validate_media_integrity(local_path):
            return ("vid", local_path)
        else:
            logger.warning(f"[WARNING] Scene {index+1} | Inherited VLM clip failed integrity check. Falling back.")

    # LEGACY FALLBACK
    scene_text = clean_text(scene.get("text", ""))
    search_query = clean_text(scene.get("search_query", "science"))
    mp4_path = register_temp_file(f"media_{index}.mp4")

    logger.info(f"[SEARCH] Scene {index+1} | Started fallback search for '{search_query}'")
    
    try:
        video_url = ASSET_MANAGER.get_best_video(scene_text, search_query)

        if video_url:
            cached_path = None
            with CACHE_LOCK:
                if video_url in LOCAL_MEDIA_CACHE:
                    cached_path = LOCAL_MEDIA_CACHE[video_url]
            
            if cached_path and os.path.exists(cached_path):
                logger.info(f"[DOWNLOAD] Scene {index+1} | Cache HIT")
                shutil.copy(cached_path, mp4_path)
            else:
                logger.info(f"[DOWNLOAD] Scene {index+1} | Downloading source...")
                start_dl = time.time()
                with session.get(video_url, stream=True, timeout=60) as response:
                    response.raise_for_status()
                    with open(mp4_path, "wb") as f:
                        for chunk in response.iter_content(chunk_size=1024 * 128):
                            if chunk: f.write(chunk)
                logger.info(f"[SUCCESS] Scene {index+1} | Download complete in {time.time() - start_dl:.2f}s")
                
                with CACHE_LOCK:
                    LOCAL_MEDIA_CACHE[video_url] = mp4_path  

            if validate_media_integrity(mp4_path):
                return ("vid", mp4_path)
    except Exception as e:
        format_error_log(e, "main", "download_media_worker", scene=index+1, query=search_query)
        safe_delete(mp4_path)

    logger.warning(f"[WARNING] Scene {index+1} | Using stylistic fallback.")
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
    # 0. PRE-FLIGHT DISK CLEANUP
    purge_temp_videos()
    
    boot_memory = get_memory_mb()
    logger.info("==================================================")
    logger.info("🚀 CONTENT ENGINE STARTED")
    logger.info("==================================================")

    run_provider_diagnostics()

    try:
        # 1. Content Generation
        logger.info("[INFO] 📰 Fetching RSS feeds & Starting Content Generation...")
        start_content = time.time()
        posted_links = load_posted_links()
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

        # 3. Media Acquisition
        logger.info(f"[SEARCH] 🔍 Searching and downloading media for {len(scenes)} scenes...")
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
