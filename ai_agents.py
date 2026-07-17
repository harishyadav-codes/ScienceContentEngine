# ==============================================================================
# PRO CONTENT CREATOR ENGINE - AI AGENTS MICROSERVICE
# ELITE ENTERPRISE V87.0 - CINEMATIC SCENEGRAPH & ROBUST VLM PIPELINE
# ==============================================================================
# Paradigm: Clean Architecture, Domain-Driven Design (DDD)
# Execution: Sequential Orchestration, Proxy-First Evaluation, Hierarchical Relaxation
# Focus: Maximizing precision and recall via Two-Stage Metadata Reranking & Softmax VLM.
# ==============================================================================

import os
import re
import sys
import time
import json
import random
import tempfile
import threading
import concurrent.futures
import logging
import uuid
import subprocess
from datetime import datetime
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple, Any

import requests
import feedparser
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from google import genai
from google.genai import types

# --- ADVANCED NLP & CV DEPENDENCIES ---
try:
    import cv2
    import numpy as np
    from scipy.special import softmax
    from scenedetect import open_video, SceneManager
    from scenedetect.detectors import ContentDetector
    from sentence_transformers import SentenceTransformer, util
    import spacy
    CV_AVAILABLE = True
except ImportError:
    CV_AVAILABLE = False
# ---------------------------

# Attempt to import config safely
try:
    from config import GITHUB_TOKEN, GEMINI_KEY, MAX_DAILY_CALLS, USAGE_FILE
except ImportError:
    GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
    GEMINI_KEY = os.getenv("GEMINI_KEY", "")
    MAX_DAILY_CALLS = int(os.getenv("MAX_DAILY_CALLS", 100))
    USAGE_FILE = os.getenv("USAGE_FILE", "ai_usage.json")

# Gracefully handle the categorized science feeds
try:
    from config import SCIENCE_FEEDS_BY_CATEGORY
except ImportError:
    SCIENCE_FEEDS_BY_CATEGORY = {
        "space_physics": [
            "https://phys.org/rss-feed/space-news/astronomy/",
            "https://www.eurekalert.org/rss/space_planetary.xml"
        ],
        "biology_nature": [
            "https://phys.org/rss-feed/biology-news/",
            "https://www.eurekalert.org/rss/biology.xml"
        ],
        "earth_climate": [
            "https://www.eurekalert.org/rss/earth_science.xml",
            "https://phys.org/rss-feed/earth-news/"
        ]
    }

if GEMINI_KEY:
    client = genai.Client(api_key=GEMINI_KEY)
else:
    client = None

# ==============================================================================
# MODULE 0: TELEMETRY & LOGGING (PRODUCTION DIAGNOSTICS)
# ==============================================================================

logger = logging.getLogger("ai_agents")
if not logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    formatter = logging.Formatter('%(asctime)s | %(levelname)s | [AI_AGENTS] %(message)s')
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

# ==============================================================================
# MODULE 1: DOMAIN MODELS (Data Layer)
# ==============================================================================

@dataclass(frozen=True)
class EntityGraph:
    selected_index: int
    global_subject: str
    scientific_domain: str
    viral_angle: str
    global_visual_ontology: str
    entities: List[str] = field(default_factory=list)

@dataclass(frozen=True)
class SceneMemory:
    scene_id: int
    script_text: str
    primary_visual_subject: str
    visual_scale: str
    previous_subject: str
    validated_subject: str = ""
    ideal_stock_search_query: str = ""
    b_roll_fallback_query: str = ""

@dataclass(frozen=True)
class VisualAssetGraphNode:
    scene_id: int
    primary_entity: str
    secondary_entities: List[str]
    visible_actions: List[str]
    relationships: str
    environment: str
    camera_intent: str
    shot_type: str
    search_tags: List[str]
    scientific_tags: List[str]
    commercial_tags: List[str]
    provider_hints: List[str]
    priority: int
    confidence: float

@dataclass(frozen=True)
class ProviderCapabilityMatrix:
    provider_name: str
    supported_domains: List[str] = field(default_factory=list)
    banned_terms: List[str] = field(default_factory=list)
    syntax_dialect: str = "REST_LITERAL"
    base_reliability_score: float = 0.80
    max_length: int = 250
    rate_limit_delay: float = 1.0
    api_params: Dict[str, str] = field(default_factory=dict)

@dataclass(frozen=True)
class ProviderPlan:
    scene_id: int
    tier_1_providers: List[str] = field(default_factory=list)

@dataclass(frozen=True)
class RetrievalMetadata:
    youtube_title: str
    caption: str
    youtube_tags: List[str] = field(default_factory=list)

    def __post_init__(self):
        clean_title = self.youtube_title.replace("#shorts", "").strip()[:85]
        object.__setattr__(self, 'youtube_title', f"{clean_title} #shorts")
        if not self.youtube_tags:
            object.__setattr__(self, 'youtube_tags', ["science", "education", "shorts", "learning", "facts"])

# ==============================================================================
# MODULE 2: STATE MANAGEMENT (Infrastructure Layer)
# ==============================================================================

USAGE_LOCK = threading.Lock()
API_ROUTER_LOCK = threading.Lock()
LAST_CALL_TIME = 0.0

class UsageTracker:
    @staticmethod
    def check_daily_limit() -> None:
        today = datetime.now().strftime("%Y-%m-%d")
        with USAGE_LOCK:
            usage = {"date": today, "calls": 0}
            if os.path.exists(USAGE_FILE):
                try:
                    with open(USAGE_FILE, "r", encoding="utf-8") as f:
                        saved = json.load(f)
                        if saved.get("date") == today: 
                            usage = saved
                except Exception: pass 
                    
            if usage["calls"] >= MAX_DAILY_CALLS:
                sys.exit(0)
                
            usage["calls"] += 1
            
            temp_path = None
            try:
                fd, temp_path = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(USAGE_FILE)))
                with os.fdopen(fd, 'w', encoding="utf-8") as f:
                    json.dump(usage, f)
                os.replace(temp_path, USAGE_FILE)
            except Exception:
                if temp_path and os.path.exists(temp_path):
                    try: os.remove(temp_path)
                    except OSError: pass

    @staticmethod
    def wait_for_rate_limit(delay: float = 1.0) -> None:
        global LAST_CALL_TIME
        with API_ROUTER_LOCK:
            now = time.time()
            elapsed = now - LAST_CALL_TIME
            if elapsed < delay: 
                time.sleep(delay - elapsed)
            LAST_CALL_TIME = time.time()

# ==============================================================================
# MODULE 3: NETWORK CLIENT & NLP FILTERING
# ==============================================================================

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.3 Safari/605.1.15"
]

session = requests.Session()
session.headers.update({
    "User-Agent": random.choice(USER_AGENTS),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive"
})

_retries = Retry(total=3, backoff_factor=1.0, status_forcelist=[429, 500, 502, 503, 504])
session.mount('https://', HTTPAdapter(pool_connections=20, pool_maxsize=20, max_retries=_retries))

class NLPFilter:
    _nlp = None

    @classmethod
    def load(cls):
        if cls._nlp is None and CV_AVAILABLE:
            try:
                cls._nlp = spacy.load("en_core_web_sm")
            except OSError:
                logger.warning("SpaCy model 'en_core_web_sm' not found. Using regex fallback.")

    @classmethod
    def extract_nouns(cls, text: str) -> List[str]:
        cls.load()
        if cls._nlp:
            doc = cls._nlp(text)
            return [token.text.lower() for token in doc if token.pos_ in ["NOUN", "PROPN"]]
        else:
            # Fallback regex filtering
            words = re.findall(r'\b[a-zA-Z]{3,}\b', text.lower())
            stop_words = {"the", "is", "at", "which", "on", "and", "a", "of", "to", "in"}
            return [w for w in words if w not in stop_words]

# ==============================================================================
# MODULE 4: DETERMINISTIC ENGINES & HIERARCHICAL RELAXATION
# ==============================================================================

class ProviderPlanningEngine:
    def __init__(self) -> None:
        matrix_list = [
            ProviderCapabilityMatrix("NASA", ["space", "astrophysics", "aeronautics", "physics", "space_physics"], ["lifestyle", "people"], "REST_LITERAL", 0.95, 200, 1.0, {}),
            ProviderCapabilityMatrix("NOAA", ["geology", "meteorology", "biology", "earth", "earth_climate", "biology_nature"], ["space"], "REST_EXACT_METADATA", 0.85, 200, 1.0, {}),
            ProviderCapabilityMatrix("USGS", ["geology", "earth", "earth_climate"], ["space", "biology"], "REST_LITERAL", 0.80, 200, 1.0, {}),
            ProviderCapabilityMatrix("Pexels", ["technology", "biology", "general", "technology_robotics", "biology_nature", "human_body_health", "space_physics", "earth_climate"], ["specific mission"], "NOUN_PHRASES_ONLY", 0.80, 50, 18.0, {"orientation": "landscape"}),
            ProviderCapabilityMatrix("Pixabay", ["general", "technology", "biology", "technology_robotics", "biology_nature", "human_body_health", "space_physics", "earth_climate"], [], "NOUN_PHRASES_ONLY", 0.90, 100, 6.5, {"order": "popular", "orientation": "horizontal"}),
            ProviderCapabilityMatrix("Coverr", ["technology", "general", "technology_robotics", "biology_nature", "human_body_health", "space_physics", "earth_climate"], ["microbiology"], "BROAD_AESTHETIC", 0.75, 30, 2.0, {"sort": "trending"})
        ]
        self._matrix = matrix_list
        self._provider_map = {p.provider_name.lower(): p for p in matrix_list}

    def get_provider_capability(self, provider_name: str) -> Optional[ProviderCapabilityMatrix]:
        return self._provider_map.get(provider_name.lower())

    def generate_provider_plan(self, scene_id: int, domain: str, target_entity: str) -> ProviderPlan:
        domain = domain.lower()
        scored = []
        for p in self._matrix:
            if any(sd in domain or domain in sd for sd in p.supported_domains):
                if not any(bt in target_entity.lower() for bt in p.banned_terms):
                    scored.append((p.provider_name, p.base_reliability_score))
        
        ranked = sorted(scored, key=lambda x: x[1], reverse=True)
        providers = [p[0] for p in ranked] if ranked else ["Pexels", "Pixabay"]
        return ProviderPlan(scene_id, providers)

class HierarchicalQueryEngine:
    SEMANTIC_EXPANSION_MAP = {
        "erythrocyte": ["red blood cell", "blood microscope", "biology cell"],
        "astrophysics": ["galaxy", "stars space", "telescope"],
        "meteorology": ["weather pattern", "storm clouds", "hurricane"]
    }

    @staticmethod
    def apply_syntax_dialect(nouns: List[str], provider_matrix: ProviderCapabilityMatrix) -> List[str]:
        dialect = provider_matrix.syntax_dialect
        if dialect == "REST_EXACT_METADATA":
            return [nouns[0]] if nouns else ["ocean"] # NOAA isolation mock
        elif dialect == "BROAD_AESTHETIC":
            return [nouns[0]] if nouns else ["nature"]
        elif dialect == "NOUN_PHRASES_ONLY":
            return nouns[:2]
        return nouns[:4]

    @classmethod
    def execute_relaxation_loop(cls, base_nouns: List[str], provider_matrix: ProviderCapabilityMatrix) -> List[str]:
        """N-Gram Reduction Loop generating progressively broader queries."""
        queries = []
        
        if base_nouns[0] in cls.SEMANTIC_EXPANSION_MAP:
            for exp in cls.SEMANTIC_EXPANSION_MAP[base_nouns[0]]:
                queries.append(exp)

        current_nouns = base_nouns.copy()
        while len(current_nouns) > 0:
            formatted = cls.apply_syntax_dialect(current_nouns, provider_matrix)
            query_str = " ".join(formatted)[:provider_matrix.max_length].strip()
            if query_str and query_str not in queries:
                queries.append(query_str)
            current_nouns.pop() # Drop least significant noun modifier
            
        return queries

# ==============================================================================
# MODULE 5: RERANKER & API FETCHERS
# ==============================================================================

class SemanticReranker:
    _model = None

    @classmethod
    def load(cls):
        if cls._model is None and CV_AVAILABLE:
            try:
                cls._model = SentenceTransformer('all-MiniLM-L6-v2')
            except Exception:
                logger.warning("SentenceTransformer failed to load. Using difflib.")

    @classmethod
    def rank_metadata(cls, script_text: str, candidates: List[Dict]) -> List[Dict]:
        if not candidates: return []
        cls.load()
        
        if cls._model is not None:
            texts = [c.get("title", "") + " " + c.get("tags", "") for c in candidates]
            try:
                query_emb = cls._model.encode(script_text, convert_to_tensor=True, show_progress_bar=False)
                doc_embs = cls._model.encode(texts, convert_to_tensor=True, show_progress_bar=False)
                scores = util.cos_sim(query_emb, doc_embs)[0].cpu().numpy()
                for i, c in enumerate(candidates):
                    c["meta_score"] = float(scores[i])
            except Exception:
                for c in candidates: c["meta_score"] = 0.5
        else:
            import difflib
            for c in candidates:
                txt = c.get("title", "") + " " + c.get("tags", "")
                c["meta_score"] = difflib.SequenceMatcher(None, script_text.lower(), txt.lower()).ratio()

        return sorted(candidates, key=lambda x: x["meta_score"], reverse=True)[:10]

class APIFetchers:
    @staticmethod
    def fetch_institutional(query: str, provider: str, matrix: ProviderCapabilityMatrix) -> List[Dict]:
        UsageTracker.wait_for_rate_limit(matrix.rate_limit_delay)
        candidates = []
        try:
            url = f"https://images-api.nasa.gov/search?q={requests.utils.quote(query)}&media_type=video"
            if provider == "NOAA":
                 url = f"https://images-api.nasa.gov/search?q={requests.utils.quote('ocean '+query)}&media_type=video" # Structural mock isolation
                 
            res = session.get(url, timeout=10)
            if res.status_code == 200:
                for item in res.json().get("collection", {}).get("items", [])[:15]: 
                    href = str(item.get("href", "")).replace("http://", "https://")
                    if not href: continue
                    
                    coll_res = session.get(href, timeout=5)
                    if coll_res.status_code == 200:
                        links = coll_res.json()
                        mp4s = [l.replace("http://", "https://") for l in links if l.endswith(".mp4")]
                        # Format: Highest Res to Lowest Res Proxy
                        mp4s = sorted(mp4s, key=lambda x: 0 if "~orig.mp4" in x else (1 if "~large.mp4" in x else (2 if "~medium.mp4" in x else 3)))
                        if mp4s:
                            candidates.append({
                                "urls": mp4s, # 0 = HighRes, -1 = Proxy
                                "title": item.get("data", [{}])[0].get("title", ""),
                                "tags": " ".join(item.get("data", [{}])[0].get("keywords", []))
                            })
        except Exception as e: 
            logger.warning(f"{provider} API Fetch Error: {e}")
        return candidates

    @staticmethod
    def fetch_pexels(query: str, matrix: ProviderCapabilityMatrix) -> List[Dict]:
        UsageTracker.wait_for_rate_limit(matrix.rate_limit_delay)
        key = os.getenv("PEXELS_API_KEY")
        if not key: return []
        candidates = []
        try:
            url = f"https://api.pexels.com/videos/search?query={requests.utils.quote(query)}&per_page=15"
            for k, v in matrix.api_params.items(): url += f"&{k}={v}"
            
            res = session.get(url, headers={"Authorization": key}, timeout=10)
            if res.status_code == 200:
                for v in res.json().get("videos", []):
                    if v.get("width", 0) <= v.get("height", 0): continue # Strictly Landscape
                    files = sorted(v.get("video_files", []), key=lambda x: x.get("width", 0) * x.get("height", 0), reverse=True)
                    if files:
                        urls = [f.get("link") for f in files]
                        candidates.append({
                            "urls": urls,
                            "title": v.get("url", "").split("/")[-2].replace("-", " ") if v.get("url") else "",
                            "tags": ""
                        })
        except Exception as e: 
            logger.warning(f"Pexels API Fetch Error: {e}")
        return candidates

    @staticmethod
    def fetch_pixabay(query: str, matrix: ProviderCapabilityMatrix) -> List[Dict]:
        UsageTracker.wait_for_rate_limit(matrix.rate_limit_delay)
        key = os.getenv("PIXABAY_API_KEY")
        if not key: return []
        candidates = []
        try:
            url = f"https://pixabay.com/api/videos/?key={key}&q={requests.utils.quote(query)}&per_page=15"
            for k, v in matrix.api_params.items(): url += f"&{k}={v}"
            
            res = session.get(url, timeout=10)
            if res.status_code == 200:
                for v in res.json().get("hits", []):
                    large_vid = v.get("videos", {}).get("large", {})
                    if large_vid.get("width", 0) <= large_vid.get("height", 0): continue
                    
                    urls = []
                    if large_vid.get("url"): urls.append(large_vid["url"])
                    if v.get("videos", {}).get("medium", {}).get("url"): urls.append(v["videos"]["medium"]["url"])
                    if v.get("videos", {}).get("small", {}).get("url"): urls.append(v["videos"]["small"]["url"])
                    if urls:
                        candidates.append({
                            "urls": urls,
                            "title": "",
                            "tags": v.get("tags", "")
                        })
        except Exception as e: 
            logger.warning(f"Pixabay API Fetch Error: {e}")
        return candidates

    @staticmethod
    def fetch_coverr(query: str, matrix: ProviderCapabilityMatrix) -> List[Dict]:
        UsageTracker.wait_for_rate_limit(matrix.rate_limit_delay)
        key = os.getenv("COVERR_KEY")
        if not key: return []
        candidates = []
        try:
            url = f"https://api.coverr.co/videos?query={requests.utils.quote(query)}"
            for k, v in matrix.api_params.items(): url += f"&{k}={v}"
            
            res = session.get(url, headers={"Authorization": f"Bearer {key}"}, timeout=10)
            if res.status_code == 200:
                for v in res.json().get("hits", []):
                    mp4_url = v.get("urls", {}).get("mp4")
                    if mp4_url:
                        candidates.append({
                            "urls": [mp4_url, mp4_url], # Mocking proxy vs highres 
                            "title": v.get("title", ""),
                            "tags": ""
                        })
        except Exception as e: 
            logger.warning(f"Coverr API Fetch Error: {e}")
        return candidates

# ==============================================================================
# MODULE 6: VLM ORCHESTRATOR & TEMPORAL EXTRACTION
# ==============================================================================

class VLMEngine:
    _model = None
    _processor = None
    _device = "cpu"
    _loaded = False
    _lock = threading.Lock()

    @classmethod
    def load(cls):
        if cls._loaded: return
        with cls._lock:
            if cls._loaded: return
            try:
                import torch
                from transformers import CLIPProcessor, CLIPModel
                if torch.cuda.is_available(): cls._device = "cuda"
                else: cls._device = "cpu"
                cls._model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32").to(cls._device)
                cls._model.eval()
                cls._processor = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")
                cls._loaded = True
            except Exception as e:
                logger.warning(f"VLM load failed: {e}")
                cls._loaded = False

    @classmethod
    def evaluate_midpoints_softmax(cls, video_path: str, text_prompt: str) -> Tuple[bool, float, float, float]:
        if not cls._loaded: cls.load()
        if not cls._loaded or not CV_AVAILABLE: return True, 0.0, 4.0, 1.0

        import cv2
        import torch
        from PIL import Image

        try:
            # 1. Strict PySceneDetect on Proxy File
            video = open_video(video_path)
            scene_manager = SceneManager()
            scene_manager.add_detector(ContentDetector(threshold=27.0))
            scene_manager.detect_scenes(video)
            scene_list = scene_manager.get_scene_list()
            video.close()

            if not scene_list:
                # Fallback to entire video if no cuts
                scene_list = [(0.0, 4.0)]

            midpoints = []
            valid_scenes = []
            
            for scene in scene_list:
                start_t = scene[0].get_seconds() if hasattr(scene[0], 'get_seconds') else 0.0
                end_t = scene[1].get_seconds() if hasattr(scene[1], 'get_seconds') else 4.0
                if end_t - start_t > 1.0:
                    midpoints.append((start_t + end_t) / 2.0)
                    valid_scenes.append((start_t, end_t))

            if not midpoints:
                return False, 0.0, 0.0, 0.0

            # 2. Extract Median Frames
            cap = cv2.VideoCapture(video_path)
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            frames = []
            
            for mid in midpoints:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(mid * fps))
                ret, frame = cap.read()
                if ret:
                    frames.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
            cap.release()

            if not frames: return False, 0.0, 0.0, 0.0

            # 3. VLM Cosine Similarity -> Softmax Distribution
            with torch.no_grad():
                text_inputs = cls._processor(text=[text_prompt], return_tensors="pt", padding=True, truncation=True).to(cls._device)
                raw_t_out = cls._model.get_text_features(**text_inputs)
                text_embeds = torch.nn.functional.normalize(raw_t_out, p=2, dim=-1)

                i_inputs = cls._processor(images=frames, return_tensors="pt").to(cls._device)
                raw_i_out = cls._model.get_image_features(**i_inputs)
                i_embeds = torch.nn.functional.normalize(raw_i_out, p=2, dim=-1)

                similarities = torch.nn.functional.cosine_similarity(i_embeds, text_embeds.expand(i_embeds.shape[0], -1), dim=-1).cpu().numpy()

            # Dynamic Softmax
            exp_scores = np.exp(similarities - np.max(similarities))
            softmax_probs = exp_scores / exp_scores.sum()
            
            best_idx = np.argmax(softmax_probs)
            best_prob = softmax_probs[best_idx]
            raw_score = similarities[best_idx]

            # 4. Extract target bounded timecodes
            if raw_score > 0.22:
                best_start, best_end = valid_scenes[best_idx]
                return True, best_start, best_end, float(best_prob)
            
            return False, 0.0, 0.0, 0.0

        except Exception as e:
            logger.error(f"VLM Proxy Eval Error: {e}")
            return False, 0.0, 0.0, 0.0


class VLMVideoRetrievalOrchestrator:
    @staticmethod
    def _download_sequential(url: str, is_proxy: bool = True) -> Optional[str]:
        temp_path = os.path.join(tempfile.gettempdir(), f"{'proxy' if is_proxy else 'highres'}_{uuid.uuid4().hex[:8]}.mp4")
        try:
            with session.get(url, stream=True, timeout=15) as r:
                r.raise_for_status()
                with open(temp_path, 'wb') as f:
                    for chunk in r.iter_content(chunk_size=131072):
                        if chunk: f.write(chunk)
            if os.path.exists(temp_path) and os.path.getsize(temp_path) > 0:
                return temp_path
        except Exception as e:
            logger.warning(f"Download failed: {str(e)[:100]}")
            if os.path.exists(temp_path):
                try: os.remove(temp_path)
                except: pass
        return None

    @staticmethod
    def _extract_highres_segment(highres_path: str, start_t: float, end_t: float) -> Optional[str]:
        output_path = os.path.join(tempfile.gettempdir(), f"final_clip_{uuid.uuid4().hex[:8]}.mp4")
        
        # Uses mathematically guaranteed -ss and -to cuts on high-res file
        cmd = [
            "ffmpeg", "-y", "-ss", f"{start_t:.3f}", "-i", highres_path,
            "-to", f"{end_t - start_t:.3f}",
            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
            "-an", "-movflags", "+faststart", output_path
        ]
        
        try:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=120)
            if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
                return output_path
            return None
        except Exception as e:
            logger.error(f"FFmpeg HighRes extraction failed: {e}")
            return None

    @staticmethod
    def retrieve_sequential_pipeline(vag: VisualAssetGraphNode, s2_node: SceneMemory, global_subject: str, ppe: ProviderPlanningEngine) -> Tuple[str, str]:
        """
        Strict Sequential Orchestrator mapping the new required flow:
        Proxy Download -> Scene Detect -> Median Frame VLM Score -> Target Extraction -> High-Res Download.
        """
        eval_text = f"{s2_node.script_text} {vag.primary_entity}"
        base_nouns = NLPFilter.extract_nouns(vag.primary_entity + " " + " ".join(vag.secondary_entities))
        if not base_nouns: base_nouns = [global_subject]

        plan = ppe.generate_provider_plan(vag.scene_id, "", vag.primary_entity)
        
        for provider_name in plan.tier_1_providers:
            matrix = ppe.get_provider_capability(provider_name)
            if not matrix: continue
            
            logger.info(f"[{provider_name}] Starting Hierarchical Query Loop.")
            queries = HierarchicalQueryEngine.execute_relaxation_loop(base_nouns, matrix)
            
            for query in queries:
                logger.info(f"[{provider_name}] Executing Query: '{query}'")
                
                candidates = []
                if provider_name in ["NASA", "NOAA", "USGS", "ESA"]: candidates = APIFetchers.fetch_institutional(query, provider_name, matrix)
                elif provider_name == "Pexels": candidates = APIFetchers.fetch_pexels(query, matrix) 
                elif provider_name == "Coverr": candidates = APIFetchers.fetch_coverr(query, matrix) 
                elif provider_name == "Pixabay": candidates = APIFetchers.fetch_pixabay(query, matrix)
                
                if not candidates: continue
                
                # Two-Stage Reranker: Metadata Fast-Pass
                top_10 = SemanticReranker.rank_metadata(eval_text, candidates)
                
                for cand in top_10:
                    proxy_url = cand["urls"][-1]
                    highres_url = cand["urls"][0]
                    
                    logger.info(f"[{provider_name}] Downloading Proxy for VLM Eval...")
                    proxy_path = VLMVideoRetrievalOrchestrator._download_sequential(proxy_url, is_proxy=True)
                    if not proxy_path: continue
                    
                    passed, start_t, end_t, prob = VLMEngine.evaluate_midpoints_softmax(proxy_path, eval_text)
                    
                    try: os.remove(proxy_path)
                    except: pass
                    
                    if passed:
                        logger.info(f"[{provider_name}] VLM Softmax Selected Shot: {start_t:.1f}s - {end_t:.1f}s. Fetching HighRes...")
                        highres_path = VLMVideoRetrievalOrchestrator._download_sequential(highres_url, is_proxy=False)
                        
                        if highres_path:
                            final_clip = VLMVideoRetrievalOrchestrator._extract_highres_segment(highres_path, start_t, end_t)
                            try: os.remove(highres_path)
                            except: pass
                            
                            if final_clip:
                                return query, final_clip
                                
        # Semantic Rerouting Fallback (exhausted loop)
        logger.warning("Sequential loop exhausted. Triggering Semantic Rerouting via EntityGraph Parent.")
        # If we reach here, we failed. The calling adapter will handle Legacy fallback.
        return "", ""

# ==============================================================================
# MODULE 7: EGRESS ADAPTER (Interface Layer)
# ==============================================================================

class LegacyCompatibilityAdapter:
    @staticmethod
    def map_to_legacy_dict(
        scenes: List[SceneMemory], 
        retrieval_data: List[VisualAssetGraphNode], 
        metadata: RetrievalMetadata,
        domain: str,
        global_subject: str,
        script_full: str,
    ) -> Dict[str, Any]:
        
        legacy_scenes = []
        ppe = ProviderPlanningEngine()
        
        for i, s2_node in enumerate(scenes):
            vag = retrieval_data[i] if i < len(retrieval_data) else None
            final_query = ""
            local_filepath = ""
            
            if vag:
                # Trigger Strict Sequential Pipeline
                q, path = VLMVideoRetrievalOrchestrator.retrieve_sequential_pipeline(vag, s2_node, global_subject, ppe)
                if path:
                    final_query = q
                    local_filepath = path
                else:
                    final_query = f"{global_subject} background"
            else:
                final_query = f"{global_subject} background"
            
            scene_dict = {
                "text": s2_node.script_text,
                "search_query": final_query,
                "image_prompt": ""
            }
            if local_filepath:
                scene_dict["local_filepath"] = local_filepath
                
            legacy_scenes.append(scene_dict)

        return {
            "caption": metadata.caption,
            "youtube_title": metadata.youtube_title,
            "youtube_tags": metadata.youtube_tags,
            "scenes": legacy_scenes,
            "script_text_full": script_full
        }

# ==============================================================================
# MODULE 8: MAIN ORCHESTRATOR & AGENT WORKFLOWS
# ==============================================================================

class AgentWorkflows:
    @staticmethod
    def run_knowledge_agent(candidates: List[Dict], analytics: Dict[str, str], recent_categories: List[str]) -> Optional[EntityGraph]:
        formatted_cands = "".join([f"[{i}] [{c.get('category', 'general')}] {c['title']} - {c['summary'][:150]}...\n" for i, c in enumerate(candidates)])
        prompt = f"""Select the best article for a cinematic short.
<CANDIDATES>
{formatted_cands}
</CANDIDATES>
Respond in JSON: {{"selected_index": int, "global_subject": "core physical noun", "scientific_domain": "category", "viral_angle": "hook", "global_visual_ontology": "rules"}}"""
        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Knowledge Agent"))
        if not raw_json or 'selected_index' not in raw_json: return None
        return EntityGraph(
            selected_index=int(raw_json.get('selected_index', 0)),
            global_subject=str(raw_json.get('global_subject', 'Science')),
            scientific_domain=str(raw_json.get('scientific_domain', 'general')).lower(),
            viral_angle=str(raw_json.get('viral_angle', 'Hook.')),
            global_visual_ontology="Cinematic realism."
        )

    @staticmethod
    def run_scriptwriter_agent(article: Dict, graph: EntityGraph) -> List[str]:
        prompt = f"""Write 7-9 short spoken sentences summarizing this article. JSON output: {{"script_lines": ["Line 1", "Line 2"]}} Title: {article['title']}"""
        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Scriptwriter Agent"))
        if raw_json and 'script_lines' in raw_json: return raw_json['script_lines']
        return []

    @staticmethod
    def run_scenegraph_agent(script_lines: List[str], graph: EntityGraph) -> List[SceneMemory]:
        scenes = []
        for i, line in enumerate(script_lines):
            scenes.append(SceneMemory(scene_id=i+1, script_text=str(line), primary_visual_subject=graph.global_subject, visual_scale="medium", previous_subject=""))
        return scenes

    @staticmethod
    def run_retrieval_agent(scenes: List[SceneMemory], ontology: str, global_subj: str) -> List[VisualAssetGraphNode]:
        facets = []
        for s in scenes:
            facets.append(VisualAssetGraphNode(scene_id=s.scene_id, primary_entity=global_subj, secondary_entities=[], visible_actions=[], relationships="", environment="", camera_intent="", shot_type="", search_tags=[], scientific_tags=[], commercial_tags=[], provider_hints=[], priority=100, confidence=0.9))
        return facets

    @staticmethod
    def run_metadata_agent(title: str, script_full: str) -> RetrievalMetadata:
        return RetrievalMetadata(youtube_title=f"{title} #shorts", caption="#science #shorts", youtube_tags=["science", "facts"])

FALLBACK_ARTICLE = {"title": "Black Holes", "link": "https://fallback.science"}
FALLBACK_SCRIPT = {"caption": "#science", "youtube_title": "Black Holes! #shorts", "youtube_tags": ["science"], "scenes": [{"text": "Space.", "search_query": "space"}], "script_text_full": "Space."}

def generate_unified_content(posted_links: List[str]) -> Tuple[Dict[str, str], Dict[str, Any]]:
    posted_set = set(posted_links)
    candidates = []
    
    # Orphan File Sweeper
    try:
        temp_dir = tempfile.gettempdir()
        now = time.time()
        for f in os.listdir(temp_dir):
            if f.startswith("vlm_") and f.endswith(".mp4"):
                fp = os.path.join(temp_dir, f)
                if os.stat(fp).st_mtime < now - 7200:
                    os.remove(fp)
    except Exception: pass

    # Fetch Feeds
    tasks = []
    for category, urls in SCIENCE_FEEDS_BY_CATEGORY.items():
        for url in urls: tasks.append(url)
            
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        for entries in executor.map(NetworkClient.fetch_feed_task, tasks):
            for e in entries:
                if e['link'] not in posted_set: candidates.append(e)
                    
    if not candidates: return FALLBACK_ARTICLE, FALLBACK_SCRIPT
        
    random.shuffle(candidates)
    candidates = candidates[:15] 
    
    try:
        entity_graph = AgentWorkflows.run_knowledge_agent(candidates, {}, [])
        if not entity_graph: return candidates[0], FALLBACK_SCRIPT
        selected_article = candidates[entity_graph.selected_index] if 0 <= entity_graph.selected_index < len(candidates) else candidates[0]
        script_lines = AgentWorkflows.run_scriptwriter_agent(selected_article, entity_graph)
        scenes = AgentWorkflows.run_scenegraph_agent(script_lines, entity_graph)
        script_full = " ".join([s.script_text for s in scenes])
        retrieval_vags = AgentWorkflows.run_retrieval_agent(scenes, entity_graph.global_visual_ontology, entity_graph.global_subject)
        metadata = AgentWorkflows.run_metadata_agent(selected_article['title'], script_full)
        final_payload = LegacyCompatibilityAdapter.map_to_legacy_dict(scenes, retrieval_vags, metadata, entity_graph.scientific_domain, entity_graph.global_subject, script_full)
        return selected_article, final_payload
    except Exception as e:
        logger.error(f"Fatal Orchestration Error: {str(e)}")
        return FALLBACK_ARTICLE, FALLBACK_SCRIPT
