# ==============================================================================
# PRO CONTENT CREATOR ENGINE - AI AGENTS MICROSERVICE
# ELITE ENTERPRISE V87.0 - CINEMATIC SCENEGRAPH & ROBUST VLM PIPELINE
# ==============================================================================
# Paradigm: Clean Architecture, Domain-Driven Design (DDD)
# Execution: Thread-Isolated, Deterministic Orchestration of LLM Cognitive Nodes
# Focus: Maximizing precision and recall against stock databases using Fragmented Retrieval.
# CV Update: Accelerated Parallel Downloading, Landscape-Only Global VLM Ranking, Uncropped 16:9 Vertical Composition.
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
from typing import List, Dict, Optional, Tuple, Any, Callable

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import feedparser
from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from google import genai
from google.genai import types

# System-Level AI & Network Dependencies
import spacy
from sentence_transformers import SentenceTransformer
import torch
import torch.nn.functional as F
from PIL import Image

try:
    nlp = spacy.load("en_core_web_sm")
except OSError:
    import spacy.cli
    spacy.cli.download("en_core_web_sm")
    nlp = spacy.load("en_core_web_sm")

# --- NEW CV DEPENDENCIES ---
try:
    import cv2
    import numpy as np
    from scenedetect import open_video, SceneManager
    from scenedetect.detectors import ContentDetector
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
        ],
        "technology_robotics": [
            "https://phys.org/rss-feed/technology-news/engineering/",
            "https://www.eurekalert.org/rss/technology_engineering.xml"
        ],
        "human_body_health": [
            "https://www.eurekalert.org/rss/medicine_health.xml",
            "https://medicalxpress.com/rss-feed/"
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
    parent_entity: str = ""
    sibling_entities: List[str] = field(default_factory=list)

@dataclass(frozen=True)
class SceneMemory:
    scene_id: int
    script_text: str
    primary_visual_subject: str
    visual_scale: str
    previous_subject: str
    validated_subject: str = ""
    ideal_stock_search_query: str = ""
    extracted_nouns: List[str] = field(default_factory=list)

    def __post_init__(self):
        if not self.extracted_nouns and self.script_text:
            doc = nlp(self.script_text)
            extracted = [token.text for token in doc if token.pos_ in ("NOUN", "PROPN")]
            object.__setattr__(self, 'extracted_nouns', extracted)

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
    expanded_taxonomies: List[str] = field(default_factory=list)

@dataclass(frozen=True)
class ProviderCapabilityMatrix:
    provider_name: str
    syntax_dialect: str
    max_query_length: int
    rate_limit_delay: float
    supported_domains: List[str] = field(default_factory=list)
    banned_terms: List[str] = field(default_factory=list)
    enforced_url_params: Dict[str, str] = field(default_factory=dict)
    base_reliability_score: float = 0.80

@dataclass(frozen=True)
class ProviderPlan:
    scene_id: int
    tier_1_parallel: List[str] = field(default_factory=list)
    tier_2_fallback: List[str] = field(default_factory=list)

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
        if len(self.youtube_tags) < 3:
             object.__setattr__(self, 'youtube_tags', self.youtube_tags + ["science", "shorts", "education"][:(3-len(self.youtube_tags))])

# ==============================================================================
# MODULE 2: STATE MANAGEMENT (Infrastructure Layer)
# ==============================================================================

USAGE_LOCK = threading.Lock()
API_ROUTER_LOCK = threading.Lock()
LAST_CALL_TIME = 0.0

class UsageTracker:
    @staticmethod
    def log_execution_atomically(execution_data: Dict[str, Any]) -> None:
        with USAGE_LOCK:
            dir_name = os.path.dirname(os.path.abspath(USAGE_FILE))
            if dir_name:
                os.makedirs(dir_name, exist_ok=True)
                
            fd, temp_path = tempfile.mkstemp(dir=dir_name)
            try:
                with os.fdopen(fd, 'w', encoding="utf-8") as f:
                    json.dump(execution_data, f)
                # Atomic overwrite to prevent container failure corruption
                os.replace(temp_path, USAGE_FILE)
            except Exception as e:
                logging.getLogger("ai_agents").error(f"Atomic write failed: {e}")
                if os.path.exists(temp_path):
                    try:
                        os.remove(temp_path)
                    except OSError:
                        pass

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
                except Exception:
                    pass 
                    
            if usage["calls"] >= MAX_DAILY_CALLS:
                sys.exit(0)
                
            usage["calls"] += 1
            
            temp_path = None
            try:
                fd, temp_path = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(USAGE_FILE)))
                with os.fdopen(fd, 'w', encoding="utf-8") as f:
                    json.dump(usage, f)
                # Atomic overwrite to prevent container failure corruption
                os.replace(temp_path, USAGE_FILE)
            except Exception:
                if temp_path and os.path.exists(temp_path):
                    try: os.remove(temp_path)
                    except OSError: pass

    @staticmethod
    def wait_for_rate_limit() -> None:
        global LAST_CALL_TIME
        with API_ROUTER_LOCK:
            now = time.time()
            elapsed = now - LAST_CALL_TIME
            if elapsed < 6.5: 
                time.sleep(6.5 - elapsed)
            LAST_CALL_TIME = time.time()

# ==============================================================================
# MODULE 3: NETWORK CLIENT & TELEMETRY (Infrastructure Layer)
# ==============================================================================

class DomainRateLimitedSession(requests.Session):
    """
    Subclass that automatically intercepts requests based on the domain URL
    and throttles them using bounded semaphores to completely resolve 
    connection pool starvation and API blockages via staggered polling.
    """
    _domain_semaphores = {
        'pexels': threading.BoundedSemaphore(2),
        'pixabay': threading.BoundedSemaphore(2),
        'coverr': threading.BoundedSemaphore(3),
        'usgs': threading.BoundedSemaphore(5),
        'noaa': threading.BoundedSemaphore(5)
    }

    def request(self, method, url, *args, **kwargs):
        lower_url = str(url).lower()
        matched_domain = next((domain for domain in self._domain_semaphores if domain in lower_url), None)
        
        if matched_domain:
            with self._domain_semaphores[matched_domain]:
                if matched_domain in ('pexels', 'pixabay'):
                    time.sleep(0.6)  # Mandatory 0.6-second micro-stagger
                return super().request(method, url, *args, **kwargs)
                
        return super().request(method, url, *args, **kwargs)

class NetworkClient:
    _USER_AGENTS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2.1 Safari/605.1.15",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:122.0) Gecko/20100101 Firefox/122.0"
    ]

    _thread_local = threading.local()
    _retries = Retry(
        total=5,
        backoff_factor=1.5,
        status_forcelist=[429, 502, 503, 504],
        allowed_methods=["HEAD", "GET", "OPTIONS", "POST"]
    )
    
    @classmethod
    def _get_session(cls) -> DomainRateLimitedSession:
        """
        Thread-isolated session architecture. Eliminates dictionary mutation 
        race conditions when dynamically rotating user-agent/identity headers.
        """
        if not hasattr(cls._thread_local, 'session'):
            sess = DomainRateLimitedSession()
            # Scaling up pool connections for parallel streaming downloads
            adapter = HTTPAdapter(max_retries=cls._retries, pool_connections=50, pool_maxsize=50)
            sess.mount('http://', adapter)
            sess.mount('https://', adapter)
            cls._thread_local.session = sess
        return cls._thread_local.session

    @classmethod
    def _rotate_session_identity(cls) -> None:
        sess = cls._get_session()
        sess.headers.update({
            "User-Agent": random.choice(cls._USER_AGENTS),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8"
        })

    @staticmethod
    def fetch_feed_task(url: str) -> List[Dict[str, str]]:
        NetworkClient._rotate_session_identity()
        sess = NetworkClient._get_session()
        try: 
            xml_data = sess.get(url, timeout=15).content
            entries = feedparser.parse(xml_data).entries[:5]
            valid_entries = []
            
            for e in entries:
                raw_summary = e.get('summary', '')
                clean_summary = re.sub(r'<[^>]+>', ' ', raw_summary)
                clean_summary = re.sub(r'\s+', ' ', clean_summary).strip()
                
                # Full payload preservation: 800-character bottleneck removed
                if len(clean_summary) > 100:
                    valid_entries.append({
                        "title": e.title,
                        "link": e.link,
                        "summary": clean_summary 
                    })
            return valid_entries
        except Exception as err:
            logging.getLogger("ai_agents").warning(f"Feed ingestion transient error: {err}")
            return []

    @staticmethod
    def download_video_proxy(url: str) -> str:
        NetworkClient._rotate_session_identity()
        sess = NetworkClient._get_session()
        temp_path = os.path.join(tempfile.gettempdir(), f"proxy_360p_{uuid.uuid4().hex[:8]}.mp4")
        try:
            with sess.get(url, stream=True, timeout=30) as r:
                r.raise_for_status()
                with open(temp_path, 'wb') as f:
                    for chunk in r.iter_content(chunk_size=131072):
                        if chunk:
                            f.write(chunk)
            return temp_path
        except Exception as err:
            logging.getLogger("ai_agents").error(f"Proxy layer fetch failed: {err}")
            if os.path.exists(temp_path):
                try: 
                    os.remove(temp_path)
                except OSError: 
                    pass
            return ""

    @staticmethod
    def get_youtube_growth_analytics() -> Dict[str, str]:
        if not os.path.exists("youtube_token.json"): return {}
        try:
            creds = Credentials.from_authorized_user_file('youtube_token.json')
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
                with open('youtube_token.json', 'w') as tf: 
                    tf.write(creds.to_json())
                    
            youtube = build('youtube', 'v3', credentials=creds)
            res = youtube.channels().list(mine=True, part='contentDetails').execute()
            pl_id = res['items'][0]['contentDetails']['relatedPlaylists']['uploads']
            
            # Fetch up to 50 recent videos to find true top performers
            pl_res = youtube.playlistItems().list(playlistId=pl_id, part='snippet', maxResults=50).execute()
            video_ids = [item['snippet']['resourceId']['videoId'] for item in pl_res['items']]
            if not video_ids: return {}
            
            vid_res = youtube.videos().list(id=','.join(video_ids), part='snippet,statistics').execute()
            
            # Sort globally by view count (Highest to Lowest)
            videos = sorted(
                vid_res.get('items', []), 
                key=lambda x: int(x['statistics'].get('viewCount', 0)), 
                reverse=True
            )
            
            # Keyword heuristics to bucket past videos into categories
            cat_keywords = {
                "space_physics": ["space", "universe", "star", "planet", "black hole", "nasa", "physics", "quantum", "moon"],
                "biology_nature": ["animal", "nature", "biology", "dna", "plant", "ocean", "evolution", "species"],
                "earth_climate": ["earth", "climate", "volcano", "weather", "geology", "ice", "core"],
                "technology_robotics": ["tech", "robot", "ai", "engineering", "machine", "computer", "engine"],
                "human_body_health": ["human", "brain", "body", "health", "medicine", "disease", "cell"]
            }
            
            top_by_category = {}
            for v in videos:
                title = v['snippet']['title'].lower()
                views = int(v['statistics'].get('viewCount', 0))
                
                # Ignore total flops to ensure quality data
                if views < 200: continue 
                
                for cat, keywords in cat_keywords.items():
                    if cat not in top_by_category and any(k in title for k in keywords):
                        top_by_category[cat] = v['snippet']['title']
                        break
                        
            return top_by_category
        except Exception as e: 
            logger.warning(f"Analytics fetch error: {e}")
            return {}

    @staticmethod
    def ask_llm_with_retry(prompt_text: str, agent_name: str, expect_json: bool = True) -> Optional[str]:
        UsageTracker.check_daily_limit()
        UsageTracker.wait_for_rate_limit()
        sess = NetworkClient._get_session()
        
        prompt_size = len(prompt_text)
        if prompt_size > 25000:
            prompt_text = prompt_text[:25000] + "\n[CONTENT TRUNCATED]"
            
        start_time = time.time()
        retries = 0

        def log_telemetry(provider: str, model: str, completion_size: int, status: str) -> None:
            latency_ms = int((time.time() - start_time) * 1000)
            token_estimate = (prompt_size + completion_size) // 4
            telemetry = {
                "event": "AI_Inference_Telemetry",
                "agent": agent_name,
                "provider": provider,
                "model": model,
                "latency_ms": latency_ms,
                "retries": retries,
                "token_estimate": token_estimate,
                "prompt_size": prompt_size,
                "completion_size": completion_size,
                "status": status
            }
            logger.info(json.dumps(telemetry))

        if GITHUB_TOKEN:
            github_url = "https://models.inference.ai.azure.com/chat/completions"
            headers = {"Content-Type": "application/json", "Authorization": f"Bearer {GITHUB_TOKEN}"}
            payload = {
                "model": "gpt-4o",
                "messages": [{"role": "user", "content": prompt_text}],
                "temperature": 0.7
            }
            if expect_json:
                payload["response_format"] = {"type": "json_object"}
                
            for _ in range(2):
                try:
                    res = sess.post(github_url, headers=headers, json=payload, timeout=45)
                    if res.status_code == 200:
                        data = res.json()
                        if 'choices' in data and data['choices']:
                            content = data['choices'][0]['message']['content'].strip()
                            log_telemetry("Azure GitHub", "gpt-4o", len(content), "200 OK")
                            return content
                    elif res.status_code == 429:
                        retries += 1
                        time.sleep(5)
                    else:
                        retries += 1
                        time.sleep(3)
                except Exception:
                    retries += 1
                    time.sleep(3)

        if client:
            model_name = "gemini-3.5-flash"
            config = types.GenerateContentConfig(
                temperature=0.7,
                response_mime_type="application/json" if expect_json else "text/plain"
            )
            
            for _ in range(2):
                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt_text,
                        config=config
                    )
                    if response and response.text:
                        content = response.text.strip()
                        log_telemetry("Google", model_name, len(content), "200 OK")
                        return content
                except Exception as e:
                    retries += 1
                    if "429" in str(e):
                        time.sleep(5)
                        model_name = "gemini-3.1-flash-lite"
        
        log_telemetry("All", "Cascade", 0, "Failed")
        return None

# Map the global session variable back to NetworkClient's isolated thread session for legacy compatibility
class _SessionProxy:
    def get(self, *args, **kwargs): return NetworkClient._get_session().get(*args, **kwargs)
    def post(self, *args, **kwargs): return NetworkClient._get_session().post(*args, **kwargs)
    def head(self, *args, **kwargs): return NetworkClient._get_session().head(*args, **kwargs)

session = _SessionProxy()

try:
    from bs4 import BeautifulSoup
    def clean_html_summary(raw_html: str) -> str:
        if not raw_html: return ""
        text = BeautifulSoup(raw_html, "html.parser").get_text(separator=" ", strip=True)
        return re.sub(r'\s+', ' ', text).strip()
except ImportError:
    def clean_html_summary(raw_html: str) -> str:
        if not raw_html: return ""
        text = re.sub(r'<[^>]+>', ' ', raw_html)
        return re.sub(r'\s+', ' ', text).strip()


# ==============================================================================
# MODULE 4: VALIDATION ENGINE (Application Layer)
# ==============================================================================

class ValidationEngine:
    @staticmethod
    def parse_native_json(raw_text: Optional[str]) -> Optional[Dict[str, Any]]:
        if not raw_text: return None
        cleaned = raw_text.strip()
        
        match = re.search(r'```json\s*(.*?)\s*```', cleaned, re.DOTALL | re.IGNORECASE)
        if match:
            cleaned = match.group(1).strip()
        else:
            match = re.search(r'```\s*(.*?)\s*```', cleaned, re.DOTALL)
            if match: 
                cleaned = match.group(1).strip()
                
        if not cleaned.startswith("{") and "{" in cleaned:
            cleaned = cleaned[cleaned.find("{") : cleaned.rfind("}") + 1]
            
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            if cleaned.count("[") > cleaned.count("]"): cleaned += "]"
            if cleaned.count("{") > cleaned.count("}"): cleaned += "}"
            try:
                return json.loads(cleaned)
            except json.JSONDecodeError:
                return None

    @staticmethod
    def sanitize_abstract_words(text: str) -> str:
        if not text: return ""
        text = re.sub(r'[^\w\s-]', '', str(text))
        banned = {
            "beautiful", "scary", "terrifying", "discovery", "amazing", "truth",
            "mysterious", "secret", "incredible", "fascinating", "shocking", 
            "concept", "theory", "illustration", "abstract", "3d", "animation",
            "concept art", "cgi", "render"
        }
        words = text.lower().split()
        return " ".join([w for w in words if w not in banned])

    @staticmethod
    def validate_vag_node(node: Dict[str, Any], global_subject: str) -> Dict[str, Any]:
        if not isinstance(node, dict):
            return {"primary_entity": global_subject, "visible_actions": []}
            
        if not node.get("primary_entity") or str(node["primary_entity"]).strip() == "":
            node["primary_entity"] = global_subject
            
        for list_key in ["secondary_entities", "visible_actions", "search_tags", "scientific_tags", "commercial_tags", "provider_hints"]:
            if not isinstance(node.get(list_key), list):
                node[list_key] = []
                
        # Excising verbs in validation - narrative query parsing is terminated
        if not node.get("visible_actions"):
            node["visible_actions"] = []
            
        return node


class ContinuityEngine:
    @staticmethod
    def evaluate_spatial_delta(scene: Dict[str, Any], global_subject: str) -> str:
        prev = str(scene.get("previous_subject", "")).lower()
        curr = str(scene.get("primary_visual_subject", "")).lower()
        
        if prev and prev != "none" and curr and curr != "none":
            if not any(word in curr for word in prev.split()):
                return f"{global_subject} {curr}"
        return curr if curr else global_subject


# ==============================================================================
# MODULE 5: DETERMINISTIC ENGINES & SEMANTIC GRAPH ORCHESTRATION
# ==============================================================================

class ProviderPlanOrchestrationLayer:
    def __init__(self) -> None:
        try:
            self.nlp = spacy.load("en_core_web_sm")
        except OSError:
            self.nlp = spacy.blank("en")
            
        self.matrix: Dict[str, ProviderCapabilityMatrix] = {
            "pexels": ProviderCapabilityMatrix(
                provider_name="Pexels",
                syntax_dialect="NOUN_PHRASES_ONLY",
                max_query_length=50,
                rate_limit_delay=18.0,
                supported_domains=["technology", "biology", "general", "technology_robotics", "biology_nature", "human_body_health", "space_physics", "earth_climate"],
                banned_terms=["specific mission", "telescope data", "ursus maritimus"]
            ),
            "pixabay": ProviderCapabilityMatrix(
                provider_name="Pixabay",
                syntax_dialect="NOUN_PHRASES_ONLY",
                max_query_length=90,
                rate_limit_delay=6.5,
                supported_domains=["general", "technology", "biology", "technology_robotics", "biology_nature", "human_body_health", "space_physics", "earth_climate"],
                enforced_url_params={"order": "popular"}
            ),
            "coverr": ProviderCapabilityMatrix(
                provider_name="Coverr",
                syntax_dialect="BROAD_AESTHETIC",
                max_query_length=30,
                rate_limit_delay=2.0,
                supported_domains=["establishing shots", "transitional scenes", "abstract thematic backgrounds"],
                enforced_url_params={"sort": "trending"}
            ),
            "noaa": ProviderCapabilityMatrix(
                provider_name="NOAA",
                syntax_dialect="REST_EXACT_METADATA",
                max_query_length=150,
                rate_limit_delay=2.0,
                supported_domains=["oceanography", "marine biology"]
            )
        }
        self.last_call_times: Dict[str, float] = {name: 0.0 for name in self.matrix}
        self.orch_lock = threading.Lock()

    def enforce_sequential_pause(self, provider_name: str) -> None:
        provider_key = provider_name.lower()
        if provider_key not in self.matrix:
            return
            
        with self.orch_lock:
            delay = self.matrix[provider_key].rate_limit_delay
            elapsed = time.time() - self.last_call_times[provider_key]
            if elapsed < delay:
                time.sleep(delay - elapsed)
            
            self.last_call_times[provider_key] = time.time()
            
            # Persist lock trace atomically via tracker
            UsageTracker.log_execution_atomically({
                "last_provider": provider_name,
                "timestamp": self.last_call_times[provider_key]
            })

    def build_pexels_query(self, commercial_tags: List[str], scientific_tags: List[str]) -> str:
        target_tags = commercial_tags if commercial_tags else scientific_tags
        raw_query = " ".join(target_tags)
        
        doc = self.nlp(raw_query)
        filtered_tokens = [token.text for token in doc if token.pos_ not in ["VERB", "ADJ"]]
        final_query = " ".join(filtered_tokens)
        
        return final_query[:self.matrix["pexels"].max_query_length].strip()

    def build_pixabay_query(self, raw_query: str) -> Tuple[str, Dict[str, str]]:
        final_query = raw_query[:self.matrix["pixabay"].max_query_length].strip()
        params = self.matrix["pixabay"].enforced_url_params
        return final_query, params

    def check_coverr_routing(self, shot_type: str, environment: str) -> bool:
        valid_types = ["establishing shot", "transitional scene", "abstract thematic background", "abstract"]
        target = f"{shot_type} {environment}".lower()
        return any(vt in target for vt in valid_types)

    def build_coverr_query(self, input_query: str) -> Tuple[str, Dict[str, str]]:
        final_query = input_query[:self.matrix["coverr"].max_query_length].strip()
        params = self.matrix["coverr"].enforced_url_params
        return final_query, params

    def build_noaa_metadata_payload(self, entity_graph_domain: str, scientific_tags: List[str]) -> Optional[Dict[str, str]]:
        if entity_graph_domain.lower() not in ["oceanography", "marine biology"]:
            return None
            
        metadata_payload = {
            "expedition_id": "",
            "dive_number": "",
            "depth_range": ""
        }
        
        for tag in scientific_tags:
            tag_lower = tag.lower()
            if "expedition" in tag_lower or "ex" in tag_lower:
                metadata_payload["expedition_id"] = tag
            elif "dive" in tag_lower:
                metadata_payload["dive_number"] = tag
            elif "m" in tag_lower or "ft" in tag_lower or "depth" in tag_lower:
                metadata_payload["depth_range"] = tag
                
        return metadata_payload


class SemanticTaxonomyEngine:
    SEMANTIC_EXPANSION_MAP: Dict[str, List[str]] = {
        "erythrocyte": ["erythrocyte", "red blood cell", "blood microscope", "biology cell"],
        "leukocyte": ["leukocyte", "white blood cell", "immune system", "biology cell"],
        "myocardium": ["myocardium", "heart muscle", "heart beating", "anatomy"],
        "nebula": ["nebula", "space dust", "cosmos", "galaxy formation"],
        "supernova": ["supernova", "star explosion", "stellar death", "astrophysics space"],
        "mitochondria": ["mitochondria", "cell organelle", "microscopic biology", "cellular energy"],
        "quasar": ["quasar", "active galactic nucleus", "black hole emission", "deep space"],
        "bacteriophage": ["bacteriophage", "virus attacking bacteria", "microscopic virus", "microbiology"],
        "crustacean": ["crustacean", "crab lobster shrimp", "marine biology crustacean", "ocean floor creature"]
    }

    @staticmethod
    def extract_core_tokens(text: str) -> List[str]:
        """
        Passes text through a spaCy NLP pipeline (en_core_web_sm). 
        Extracts ONLY primary proper nouns (PROPN) and standard nouns (NOUN), 
        strictly discarding conversational fluff, adjectives, and verbs.
        """
        if not text:
            return []
        doc = nlp(str(text))
        return [token.text for token in doc if token.pos_ in ("NOUN", "PROPN")]

    @classmethod
    def expand_entity(cls, entity: str) -> List[str]:
        entity_lower = entity.lower().strip()
        if entity_lower in cls.SEMANTIC_EXPANSION_MAP:
            return cls.SEMANTIC_EXPANSION_MAP[entity_lower]
        return [entity_lower]

    @classmethod
    def process_visual_asset_node(cls, node: VisualAssetGraphNode) -> VisualAssetGraphNode:
        """
        Generates a clean, flat list of alternative noun tags derived explicitly 
        from the advanced scientific terminology synonym dictionary.
        """
        expanded = cls.expand_entity(node.primary_entity)
        for tag in node.scientific_tags:
            expanded.extend(cls.expand_entity(tag))
        
        unique_expanded = list(dict.fromkeys(expanded))
        
        return VisualAssetGraphNode(
            scene_id=node.scene_id,
            primary_entity=node.primary_entity,
            secondary_entities=node.secondary_entities,
            visible_actions=node.visible_actions,
            relationships=node.relationships,
            environment=node.environment,
            camera_intent=node.camera_intent,
            shot_type=node.shot_type,
            search_tags=node.search_tags,
            scientific_tags=node.scientific_tags,
            commercial_tags=node.commercial_tags,
            provider_hints=node.provider_hints,
            priority=node.priority,
            confidence=node.confidence,
            expanded_taxonomies=unique_expanded
        )


class DynamicQueryOrchestrator:
    """
    Replaces static fallback binaries with a recursive search architecture leveraging 
    N-Gram Reduction and EntityGraph Traversal (Sibling/Parent routing).
    """
    def __init__(self, provider_search_callback: Callable[[str], List[Dict[str, Any]]]):
        self.execute_provider_search = provider_search_callback
        self.logger = logging.getLogger("ai_agents.query_orchestrator")

    def _ngram_reduction_loop(self, base_tokens: List[str]) -> List[Dict[str, Any]]:
        current_tokens = list(base_tokens)
        
        while current_tokens:
            query_string = " ".join(current_tokens).strip()
            if not query_string:
                break
                
            self.logger.info(f"Executing Search Request: '{query_string}'")
            results = self.execute_provider_search(query_string)
            
            if results:
                self.logger.info(f"Successful retrieval for query: '{query_string}'")
                return results
                
            self.logger.warning(f"Zero results for '{query_string}'. Executing N-Gram Reduction (dropping tail modifier).")
            current_tokens.pop()
            
        return []

    def execute_scene_retrieval(self, scene: SceneMemory, graph: EntityGraph, vag_node: VisualAssetGraphNode) -> List[Dict[str, Any]]:
        processed_vag = SemanticTaxonomyEngine.process_visual_asset_node(vag_node)
        
        primary_tokens = []
        if processed_vag.expanded_taxonomies:
            primary_tokens.extend(processed_vag.expanded_taxonomies[0].split())
        else:
            primary_tokens.extend(SemanticTaxonomyEngine.extract_core_tokens(scene.script_text))
            
        if not primary_tokens:
            primary_tokens = SemanticTaxonomyEngine.extract_core_tokens(graph.global_subject)
            if not primary_tokens:
                primary_tokens = [graph.global_subject]

        self.logger.info(f"Stage 1: Primary N-Gram Reduction Loop for Scene {scene.scene_id}")
        results = self._ngram_reduction_loop(primary_tokens)
        if results:
            return results

        self.logger.warning("Stage 1 Exhausted. Initiating EntityGraph Semantic Rerouting: Sibling Traversal.")
        for sibling in graph.sibling_entities:
            sibling_tokens = SemanticTaxonomyEngine.extract_core_tokens(sibling)
            if not sibling_tokens:
                sibling_tokens = SemanticTaxonomyEngine.expand_entity(sibling)[0].split()
            results = self._ngram_reduction_loop(sibling_tokens)
            if results:
                self.logger.info(f"Sibling traversal succeeded using entity: '{sibling}'")
                return results

        self.logger.warning("Sibling Traversal Exhausted. Initiating EntityGraph Semantic Rerouting: Parent Traversal.")
        if graph.parent_entity:
            parent_tokens = SemanticTaxonomyEngine.extract_core_tokens(graph.parent_entity)
            if not parent_tokens:
                parent_tokens = SemanticTaxonomyEngine.expand_entity(graph.parent_entity)[0].split()
            results = self._ngram_reduction_loop(parent_tokens)
            if results:
                self.logger.info(f"Parent traversal succeeded using entity: '{graph.parent_entity}'")
                return results

        self.logger.critical("All Graph Traversals Exhausted. Triggering Ultimate Baseline Safe Fallback.")
        ambient_query = f"{graph.global_subject} ambient background"
        fallback_results = self.execute_provider_search(ambient_query)
        
        if fallback_results:
            self.logger.info(f"Ultimate Baseline Safe Fallback succeeded for query: '{ambient_query}'")
            return fallback_results
            
        self.logger.error("Ultimate Baseline Safe Fallback failed. Zero asset retrieval for scene.")
        return []


class ProviderPlanningEngine:
    _UNIVERSAL_FALLBACK_PROVIDERS = ("Pexels", "Pixabay")
    
    def __init__(self) -> None:
        matrix_list = [
            ProviderCapabilityMatrix("NASA", "REST_LITERAL", 50, 2.0, ["space", "astrophysics", "aeronautics", "physics", "space_physics"], ["human", "lifestyle", "people"], {}, 0.95),
            ProviderCapabilityMatrix("ESA", "REST_LITERAL", 50, 2.0, ["space", "astrophysics", "earth", "space_physics", "earth_climate"], ["lifestyle", "people"], {}, 0.85),
            ProviderCapabilityMatrix("NOAA", "REST_EXACT_METADATA", 150, 2.0, ["geology", "meteorology", "biology", "earth", "earth_climate", "biology_nature"], ["lifestyle", "space", "people"], {}, 0.85),
            ProviderCapabilityMatrix("USGS", "REST_LITERAL", 50, 2.0, ["geology", "earth", "earth_climate"], ["space", "biology"], {}, 0.80),
            ProviderCapabilityMatrix("Pexels", "NOUN_PHRASES_ONLY", 50, 18.0, ["technology", "biology", "general", "technology_robotics", "biology_nature", "human_body_health", "space_physics", "earth_climate"], ["specific mission", "telescope data", "ursus maritimus"], {}, 0.80),
            ProviderCapabilityMatrix("Pixabay", "NOUN_PHRASES_ONLY", 90, 6.5, ["general", "technology", "biology", "technology_robotics", "biology_nature", "human_body_health", "space_physics", "earth_climate"], [], {"order": "popular"}, 0.90),
            ProviderCapabilityMatrix("Coverr", "BROAD_AESTHETIC", 30, 2.0, ["technology", "general", "technology_robotics", "biology_nature", "human_body_health", "space_physics", "earth_climate"], ["microbiology"], {"sort": "trending"}, 0.75)
        ]
        self._matrix = matrix_list
        self._provider_map = {p.provider_name.lower(): p for p in matrix_list}

    def get_provider_capability(self, provider_name: str) -> Optional[ProviderCapabilityMatrix]:
        return self._provider_map.get(provider_name.lower())

    def generate_provider_plan(self, scene_id: int, domain: str, target_entity: str) -> ProviderPlan:
        domain = domain.lower()
        word_count = len(target_entity.split())
        length_penalty = max(0.0, (word_count - 2) * 0.15)
        
        domain_baselines = {
            "space_physics": 0.85, 
            "earth_climate": 0.75, 
            "biology_nature": 0.60, 
            "technology_robotics": 0.90, 
            "human_body_health": 0.70,
            "general": 0.95
        }
        
        aggregate_score = max(0.0, min(1.0, float(domain_baselines.get(domain, 0.50) - length_penalty)))
        requires_parallel = aggregate_score < 0.75
        
        scored = []
        for p in self._matrix:
            if any(sd in domain or domain in sd for sd in p.supported_domains):
                if not any(bt in target_entity.lower() for bt in p.banned_terms):
                    bonus = 0.20 if p.provider_name in ["NASA", "NOAA", "USGS", "ESA"] else 0.0
                    scored.append((p.provider_name, p.base_reliability_score + bonus))
                
        ranked = sorted(scored, key=lambda x: x[1], reverse=True)
        
        if requires_parallel and len(ranked) >= 2:
            t1 = [ranked[0][0], ranked[1][0]]
            t2 = [p[0] for p in ranked[2:]]
        elif ranked:
            t1 = [ranked[0][0]]
            t2 = [p[0] for p in ranked[1:]]
        else:
            t1 = []
            t2 = list(self._UNIVERSAL_FALLBACK_PROVIDERS)
            
        if not t1:
            t1 = list(self._UNIVERSAL_FALLBACK_PROVIDERS)[:1]
            t2 = list(self._UNIVERSAL_FALLBACK_PROVIDERS)[1:]
            
        return ProviderPlan(scene_id, t1, t2)


class SearchQueryGenerationEngine:
    @staticmethod
    def _is_institutional(provider_name: str) -> bool:
        return provider_name.upper() in ["NASA", "USGS", "ESA"]

    @staticmethod
    def _format_dialect(query: str, dialect: str) -> str:
        if not query: return ""
        if dialect == "BOOLEAN_LUCENE":
            words = query.split()
            if not words: return ""
            subject = " ".join(words[:2])
            modifiers = " ".join(words[2:])
            lucene_query = f'subject:"{subject}"'
            if modifiers: lucene_query += f' AND ({modifiers})'
            return f"{lucene_query} AND mediatype:movies"
        return query

    @staticmethod
    def get_negative_constraints(provider_name: str, domain: str) -> str:
        if provider_name.lower() in ["nasa", "esa", "usgs", "archive"]:
            return ""
        if domain.lower() in ["space", "biology", "geology"]:
             return " -3d -animation -illustration -abstract -render"
        return " -3d -animation"

    @staticmethod
    def compile_best_query(
        vag: VisualAssetGraphNode, 
        s2_node: SceneMemory, 
        global_domain: str, 
        global_subject: str, 
        provider_matrix: ProviderCapabilityMatrix,
        ppe_plan: ProviderPlan
    ) -> str:
        primary_entity_tokens = SemanticTaxonomyEngine.extract_core_tokens(vag.primary_entity)
        if not primary_entity_tokens:
            primary_entity_tokens = SemanticTaxonomyEngine.extract_core_tokens(global_subject)
            
        env_tokens = SemanticTaxonomyEngine.extract_core_tokens(vag.environment)
        search_tags_tokens = []
        for t in vag.search_tags:
            search_tags_tokens.extend(SemanticTaxonomyEngine.extract_core_tokens(t))
        
        is_inst = SearchQueryGenerationEngine._is_institutional(provider_matrix.provider_name)
        
        candidates = []
        # Eliminating narrative logic, purely combining verified nominal taxonomy
        if is_inst:
            if primary_entity_tokens and env_tokens:
                candidates.append(" ".join(primary_entity_tokens + env_tokens))
            candidates.append(" ".join(primary_entity_tokens))
            candidates.append(f"{global_subject} background")
        else:
            if search_tags_tokens:
                candidates.append(" ".join(search_tags_tokens))
            if primary_entity_tokens and env_tokens:
                candidates.append(" ".join(primary_entity_tokens + env_tokens))
            candidates.append(" ".join(primary_entity_tokens))
            candidates.append(f"{global_subject} background")
        
        candidates = [c for c in candidates if c.strip()]
        words = candidates[0].split() if candidates else [global_subject]
        
        max_words = 4 if is_inst else 2
        best = " ".join(list(dict.fromkeys(words))[:max_words])
        
        best_query = SearchQueryGenerationEngine._format_dialect(best, provider_matrix.syntax_dialect)
        negatives = SearchQueryGenerationEngine.get_negative_constraints(provider_matrix.provider_name, global_domain)
        
        return f"{best_query}{negatives}".strip()


class HierarchicalQueryEngine:
    @staticmethod
    def generate_queries(vag: VisualAssetGraphNode, global_subject: str, provider: str = "") -> Dict[int, List[str]]:
        subj_tokens = SemanticTaxonomyEngine.extract_core_tokens(vag.primary_entity)
        if not subj_tokens:
            subj_tokens = SemanticTaxonomyEngine.extract_core_tokens(global_subject)
            
        env_tokens = SemanticTaxonomyEngine.extract_core_tokens(vag.environment)
        
        secs_tokens = []
        for e in vag.secondary_entities: 
            secs_tokens.extend(SemanticTaxonomyEngine.extract_core_tokens(e))
            
        sci_tags_tokens = []
        for t in vag.scientific_tags: 
            sci_tags_tokens.extend(SemanticTaxonomyEngine.extract_core_tokens(t))
            
        search_tags_tokens = []
        for t in vag.search_tags: 
            search_tags_tokens.extend(SemanticTaxonomyEngine.extract_core_tokens(t))
        
        stage_1, stage_2, stage_3 = [], [], []
        is_inst = provider.upper() in ["NASA", "USGS", "ESA"]

        subj_str = " ".join(subj_tokens)
        env_str = " ".join(env_tokens)

        if is_inst:
            if sci_tags_tokens:
                stage_1.append(f"{subj_str} {sci_tags_tokens[0]}")
                stage_1.append(f"{sci_tags_tokens[0]}")
            if env_str:
                stage_1.append(f"{subj_str} {env_str}")
            stage_3.append(subj_str)
        else:
            if search_tags_tokens:
                stage_1.append(search_tags_tokens[0])
                if len(search_tags_tokens) > 1:
                    stage_1.append(search_tags_tokens[1])

            if secs_tokens and env_str: 
                stage_1.append(f"{subj_str} {secs_tokens[0]} {env_str}")
            
            if env_str: 
                stage_2.append(f"{subj_str} {env_str}")
                
            if secs_tokens:
                for s in secs_tokens: 
                    stage_2.append(f"{subj_str} {s}")

            if search_tags_tokens:
                for t in search_tags_tokens: 
                    stage_2.append(t)

            stage_3.append(subj_str)
            if env_str: 
                stage_3.append(env_str)
                
            global_subj_clean = " ".join(SemanticTaxonomyEngine.extract_core_tokens(global_subject))
            if global_subj_clean: 
                stage_3.append(global_subj_clean)

        def clean_list(q_list: List[str]) -> List[str]:
            cleaned, seen = [], set()
            max_words = 4 if is_inst else 2
            for q in q_list:
                if not q.strip(): 
                    continue
                words = q.split()
                final_q = " ".join(list(dict.fromkeys(words))[:max_words])
                if final_q and final_q not in seen:
                    seen.add(final_q)
                    cleaned.append(final_q)
            return cleaned

        return {1: clean_list(stage_1), 2: clean_list(stage_2), 3: clean_list(stage_3)}


class APIFetchers:
    @staticmethod
    def fetch_institutional(query: str, agency: str) -> List[Dict]:
        candidates = []
        try:
            clean_query = re.sub(r'[^a-zA-Z0-9\s]', '', query).strip()
            if agency in ["NOAA", "USGS", "ESA"]: clean_query = f"{agency} {clean_query}"
            url = f"https://images-api.nasa.gov/search?q={requests.utils.quote(clean_query)}&media_type=video"
            res = session.get(url, timeout=10)
            if res.status_code != 200: return []
            
            for item in res.json().get("collection", {}).get("items", [])[:15]: 
                href = str(item.get("href", "")).replace("http://", "https://")
                if not href: continue
                
                coll_res = session.get(href, timeout=5)
                if coll_res.status_code != 200: continue
                links = coll_res.json()
                
                mp4s = [l.replace("http://", "https://") for l in links if l.endswith(".mp4")]
                mp4s = sorted(mp4s, key=lambda x: 0 if "~orig.mp4" in x else (1 if "~large.mp4" in x else (2 if "~medium.mp4" in x else 3)))
                
                if mp4s:
                    candidates.append({
                        "url": mp4s, 
                        "title": item.get("data", [{}])[0].get("title", ""),
                        "tags": " ".join(item.get("data", [{}])[0].get("keywords", [])),
                        "description": item.get("data", [{}])[0].get("description", ""),
                        "duration": 30.0
                    })
        except Exception as e: 
            logger.warning(f"Institutional API Fetch Error: {e}")
        return candidates

    @staticmethod
    def fetch_pexels(query: str) -> List[Dict]:
        key = os.getenv("PEXELS_API_KEY")
        if not key: return []
        candidates = []
        try:
            url = f"https://api.pexels.com/videos/search?query={requests.utils.quote(query)}&per_page=15&orientation=landscape"
            res = session.get(url, headers={"Authorization": key}, timeout=10)
            if res.status_code == 200:
                for v in res.json().get("videos", []):
                    files = sorted(v.get("video_files", []), key=lambda x: x.get("width", 0) * x.get("height", 0), reverse=True)
                    if files:
                        candidates.append({
                            "url": [f.get("link") for f in files[:3]],
                            "title": v.get("url", "").split("/")[-2].replace("-", " ") if v.get("url") else "",
                            "tags": "", 
                            "description": v.get("user", {}).get("name", ""),
                            "width": v.get("width", 0),
                            "height": v.get("height", 0),
                            "duration": v.get("duration", 0),
                            "views": 0 
                        })
        except Exception as e: 
            logger.warning(f"Pexels API Fetch Error: {e}")
        return candidates

    @staticmethod
    def fetch_pixabay(query: str) -> List[Dict]:
        key = os.getenv("PIXABAY_API_KEY")
        if not key: return []
        candidates = []
        try:
            url = f"https://pixabay.com/api/videos/?key={key}&q={requests.utils.quote(query)}&per_page=15&orientation=horizontal"
            res = session.get(url, timeout=10)
            if res.status_code == 200:
                for v in res.json().get("hits", []):
                    urls = []
                    if v.get("videos", {}).get("large", {}).get("url"): urls.append(v["videos"]["large"]["url"])
                    if v.get("videos", {}).get("medium", {}).get("url"): urls.append(v["videos"]["medium"]["url"])
                    if v.get("videos", {}).get("small", {}).get("url"): urls.append(v["videos"]["small"]["url"])
                    if urls:
                        candidates.append({
                            "url": urls,
                            "title": "",
                            "tags": v.get("tags", ""),
                            "description": "",
                            "width": v.get("videos", {}).get("large", {}).get("width", 0),
                            "height": v.get("videos", {}).get("large", {}).get("height", 0),
                            "duration": v.get("duration", 0),
                            "views": v.get("views", 0)
                        })
        except Exception as e: 
            logger.warning(f"Pixabay API Fetch Error: {e}")
        return candidates

    @staticmethod
    def fetch_coverr(query: str) -> List[Dict]:
        key = os.getenv("COVERR_KEY")
        if not key: return []
        candidates = []
        try:
            url = f"https://api.coverr.co/videos?query={requests.utils.quote(query)}"
            res = session.get(url, headers={"Authorization": f"Bearer {key}"}, timeout=10)
            if res.status_code == 200:
                for v in res.json().get("hits", []):
                    mp4_url = v.get("urls", {}).get("mp4")
                    if mp4_url:
                        candidates.append({
                            "url": [mp4_url], 
                            "title": v.get("title", ""),
                            "tags": "", 
                            "description": v.get("description", ""),
                            "width": 1920, 
                            "height": 1080,
                            "duration": v.get("duration", 15),
                            "views": v.get("views", 0)
                        })
        except Exception as e: 
            logger.warning(f"Coverr API Fetch Error: {e}")
        return candidates

# ==============================================================================
# MODULE 6: AGENTIC WORKFLOWS (Interface Layer)
# ==============================================================================

class AgentWorkflows:
    @staticmethod
    def run_knowledge_agent(candidates: List[Dict], analytics: Dict[str, str], recent_categories: List[str]) -> Optional[EntityGraph]:
        formatted_cands = "".join([f"[{i}] [{c.get('category', 'general')}] {c['title']} - {c['summary'][:150]}...\n" for i, c in enumerate(candidates)])
        
        analytics_str = "\n".join([f"- {k.upper()}: Best past topic was '{v}'" for k, v in analytics.items()]) if analytics else "No historical data available."
        exclusion_str = ", ".join(recent_categories) if recent_categories else "None"
        
        prompt = f"""You are a Senior Archival Producer for a premium documentary studio.
Select the article with the highest probability of existing in standard stock video databases and historical archives.

<CONTEXT>
Historical Top Performance by Category:
{analytics_str}

Candidates:
{formatted_cands}
</CONTEXT>

<STRICT_ROTATION_RULES>
To prevent content fatigue, you are FORBIDDEN from selecting an article belonging to these recently used categories: [{exclusion_str}].
You MUST choose an article from a category not in that list. If all candidates happen to be in the exclusion list, pick the most visually unique one available.
</STRICT_ROTATION_RULES>

<VISUAL_RULES>
1. Zero Abstraction: You do not care about clever headlines, abstract theories, software updates, or invisible concepts (e.g., "quantum entanglement", "economic inflation").
2. Visual Exclusivity: You only care about literal, physical B-roll (e.g., "Volcano erupting", "Great White Shark", "Robot walking", "Blood cells").
3. Global Anchor: Define the 'global_subject' as the absolute most prominent, literal physical noun.
</VISUAL_RULES>

<OUTPUT_SCHEMA>
Respond ONLY in valid JSON matching this structure:
{{
  "visual_justification": "Why this article has abundant physical b-roll.",
  "selected_index": 0,
  "scientific_domain": "The category of the chosen article (e.g., space_physics, biology_nature)",
  "global_subject": "core physical noun",
  "viral_angle": "The core hook, phrased visually",
  "global_visual_ontology": "Strict rules for lighting, scale, and composition."
}}
</OUTPUT_SCHEMA>"""

        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Knowledge Agent"))
        if not raw_json or 'selected_index' not in raw_json: return None
        
        return EntityGraph(
            selected_index=int(raw_json.get('selected_index', 0)),
            global_subject=str(raw_json.get('global_subject', 'Science object')),
            scientific_domain=str(raw_json.get('scientific_domain', 'general')).lower(),
            viral_angle=str(raw_json.get('viral_angle', 'Fascinating science.')),
            global_visual_ontology=str(raw_json.get('global_visual_ontology', 'Cinematic realism.'))
        )

    @staticmethod
    def run_scriptwriter_agent(article: Dict, graph: EntityGraph) -> List[str]:
        prompt = f"""You are the Head Writer for YouTube Shorts at a world-class science documentary studio.
        
        Your only responsibility is to transform a verified science article into an irresistible spoken narration that maximizes audience retention while remaining scientifically accurate.
        
        The narration will later be converted into cinematic documentary scenes by another AI agent, so your job is ONLY to write compelling spoken dialogue.
        
        <CONTEXT>
        Title: {article['title']}
        Summary: {article['summary']}
        Primary Viral Angle: {graph.viral_angle}
        Global Subject: {graph.global_subject}
        Scientific Domain: {graph.scientific_domain}
        </CONTEXT>
        
        <PRIMARY_OBJECTIVE>
        Write a narration that causes viewers to watch until the final sentence.
        The narration must naturally create highly visual moments that another SceneGraph agent can later transform into cinematic documentary shots.
        Do NOT describe visuals. Do NOT mention cameras. Do NOT describe editing.
        Simply write spoken narration that naturally evokes strong visual events.
        </PRIMARY_OBJECTIVE>
        
        <WRITING_RULES>
        • Use short spoken sentences (10–18 words).
        • Produce exactly 7–9 spoken lines.
        • Every line must contain exactly one complete spoken sentence.
        • Prefer active voice.
        </WRITING_RULES>
        
        <OUTPUT_SCHEMA>
        Return ONLY valid JSON.
        {{
          "hook_analysis":"One concise sentence explaining why the opening hook maximizes viewer retention.",
          "script_lines":[
            "Sentence 1.",
            "Sentence 2.",
            "Sentence 3.",
            "Sentence 4.",
            "Sentence 5.",
            "Sentence 6.",
            "Sentence 7."
          ]
        }}
        </OUTPUT_SCHEMA>"""

        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Scriptwriter Agent"))
        if raw_json and 'script_lines' in raw_json and isinstance(raw_json['script_lines'], list):
            return [str(line) for line in raw_json['script_lines']]
        return []

    @staticmethod
    def run_scenegraph_agent(script_lines: List[str], graph: EntityGraph) -> List[SceneMemory]:
        prompt = f"""You are the SceneGraph Agent inside an autonomous AI documentary pipeline.

Your ONLY responsibility is to convert each narration sentence into the highest-confidence REAL-WORLD STOCK FOOTAGE EVENT.

<CONTEXT>
Global Subject: {graph.global_subject}
Narration: {json.dumps(script_lines)}
</CONTEXT>

<PRIMARY OBJECTIVE>
For EVERY narration sentence determine the ONE visual event that has the highest probability of existing as real stock footage.
Always maximize retrieval precision and visual clarity.

<OUTPUT>
Return ONLY valid JSON. Return exactly ONE scene for EVERY narration sentence.
{{
  "scenes":[
    {{
      "script_text":"Exact narration",
      "cinematic_event_title":"Short literal documentary shot title",
      "primary_visual_subject":"Main visible subject",
      "hero_action":"Single visible action",
      "environment":"Literal environment",
      "camera_motion":"static | pan | tilt | tracking | drone | handheld",
      "ideal_stock_search_query":"subject action environment",
      "b_roll_fallback_query":"environment only",
      "previous_subject":"none or previous subject",
      "continuity_reasoning":"One short sentence.",
      "visual_scale":"macro | close_up | medium | wide | aerial | orbital"
    }}
  ]
}}"""

        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Scene Graph Agent"))
        scenes_data = []
        if raw_json and 'scenes' in raw_json and isinstance(raw_json['scenes'], list):
            scenes_data = raw_json['scenes']

        scenes = []
        prev_subj = "none"

        for i, line in enumerate(script_lines):
            s_data = scenes_data[i] if i < len(scenes_data) else {}
            vis_subj = str(s_data.get("primary_visual_subject", graph.global_subject)).strip()
            if not vis_subj: vis_subj = graph.global_subject
            validated = ContinuityEngine.evaluate_spatial_delta({"previous_subject": prev_subj, "primary_visual_subject": vis_subj}, graph.global_subject)
            
            scenes.append(SceneMemory(
                scene_id=i + 1,
                script_text=str(line), 
                primary_visual_subject=vis_subj,
                visual_scale=str(s_data.get("visual_scale", "medium")),
                previous_subject=prev_subj,
                validated_subject=validated,
                ideal_stock_search_query=str(s_data.get("ideal_stock_search_query", ""))
            ))
            prev_subj = vis_subj
        return scenes

    @staticmethod
    def run_retrieval_agent(scenes: List[SceneMemory], ontology: str, global_subj: str) -> List[VisualAssetGraphNode]:
        minified = json.dumps([{"id": s.scene_id, "text": s.script_text} for s in scenes])
        prompt = f"""You are a Professional Stock-Video Editor & Semantic Video Retrieval Parser.
Translate a narrative scene into a highly granular, multi-dimensional Visual Asset Graph (VAG). Do NOT generate search queries. Extract isolated variables.

<CONTEXT>
Global Ontology: {ontology}
Scenes: {minified}
</CONTEXT>

<OUTPUT_SCHEMA>
Respond ONLY in valid JSON matching this structure:
{{
  "visual_asset_graph": [
    {{
      "scene_id": 1,
      "primary_entity": "literal noun",
      "secondary_entities": ["noun 1", "noun 2"],
      "visible_actions": ["verb 1", "verb 2"],
      "relationships": "physical interaction",
      "environment": "geographic setting",
      "camera_intent": "camera movement",
      "shot_type": "framing scale",
      "search_tags": ["broad tag 1", "broad tag 2"],
      "scientific_tags": ["taxonomy 1"],
      "commercial_tags": ["aesthetic 1"],
      "provider_hints": ["commercial_folksonomy", "institutional_taxonomy", "archival_index"],
      "priority": 100,
      "confidence": 0.95
    }}
  ]
}}
</OUTPUT_SCHEMA>"""

        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Retrieval Agent"))
        if not raw_json or 'visual_asset_graph' not in raw_json: return []
        
        facets = []
        for node in raw_json.get('visual_asset_graph', []):
            validated_node = ValidationEngine.validate_vag_node(node, global_subj)
            facets.append(VisualAssetGraphNode(
                scene_id=int(validated_node.get("scene_id", 0)),
                primary_entity=str(validated_node.get("primary_entity", "")),
                secondary_entities=validated_node.get("secondary_entities", []),
                visible_actions=validated_node.get("visible_actions", []),
                relationships=str(validated_node.get("relationships", "")),
                environment=str(validated_node.get("environment", "")),
                camera_intent=str(validated_node.get("camera_intent", "")),
                shot_type=str(validated_node.get("shot_type", "")),
                search_tags=validated_node.get("search_tags", []),
                scientific_tags=validated_node.get("scientific_tags", []),
                commercial_tags=validated_node.get("commercial_tags", []),
                provider_hints=validated_node.get("provider_hints", []),
                priority=int(validated_node.get("priority", 50)),
                confidence=float(validated_node.get("confidence", 0.5))
            ))
        return facets

    @staticmethod
    def run_metadata_agent(title: str, script_full: str) -> RetrievalMetadata:
        prompt = f"""You are a Post-Production Coordinator publishing a short-form documentary.
Produce final retrieval metadata, SEO tags, and viewer captions based ONLY on the literal visual reality of the generated timeline.

<CONTEXT>
Title Context: {title}
Full Script: {script_full}
</CONTEXT>

<OUTPUT_SCHEMA>
Respond ONLY in valid JSON matching this structure:
{{
  "youtube_title": "Visceral Title Here! #shorts",
  "caption": "Engaging hook and brief summary mapping to the visuals. #science #shorts",
  "youtube_tags": ["visual_tag1", "visual_tag2", "visual_tag3", "visual_tag4", "visual_tag5"]
}}
</OUTPUT_SCHEMA>"""
        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Metadata Agent"))
        if not raw_json: return RetrievalMetadata("Fascinating Science", "Mind blowing facts!", ["science"])
        return RetrievalMetadata(
            youtube_title=str(raw_json.get("youtube_title", "Science #shorts")),
            caption=str(raw_json.get("caption", "#science #shorts")),
            youtube_tags=raw_json.get("youtube_tags", ["science", "facts"])
        )


# ==============================================================================
# MODULE 7.5: VLM VIDEO RETRIEVAL ORCHESTRATOR (Phase 3 Segmentation & Scoring)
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
                elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available(): cls._device = "mps"
                else: cls._device = "cpu"
                
                logger.info(f"Loading Phase 3 VLM (CLIPModel) on {cls._device}...")
                cls._model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32").to(cls._device)
                cls._model.eval()
                cls._processor = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")
                cls._loaded = True
            except Exception as e:
                logger.warning(f"VLM load failed: {e}")
                cls._loaded = False

    @classmethod
    def _extract_valid_embeddings(cls, raw_output: Any) -> 'torch.Tensor':
        import torch
        embeds = None
        if isinstance(raw_output, torch.Tensor):
            embeds = raw_output
        elif hasattr(raw_output, "text_embeds") and raw_output.text_embeds is not None:
            embeds = raw_output.text_embeds
        elif hasattr(raw_output, "image_embeds") and raw_output.image_embeds is not None:
            embeds = raw_output.image_embeds
        elif hasattr(raw_output, "pooler_output") and raw_output.pooler_output is not None:
            embeds = raw_output.pooler_output
        elif hasattr(raw_output, "last_hidden_state") and raw_output.last_hidden_state is not None:
            embeds = raw_output.last_hidden_state.mean(dim=1)
        elif isinstance(raw_output, dict):
            if "text_embeds" in raw_output: embeds = raw_output["text_embeds"]
            elif "image_embeds" in raw_output: embeds = raw_output["image_embeds"]
        elif isinstance(raw_output, (tuple, list)) and len(raw_output) > 0:
            for item in raw_output:
                if isinstance(item, torch.Tensor):
                    if item.dim() == 2:
                        embeds = item
                        break
                    elif item.dim() == 3:
                        embeds = item.mean(dim=1)
                        break
                        
        if embeds is None or not isinstance(embeds, torch.Tensor):
            raise ValueError(f"Failed to extract tensor from CLIP output of type {type(raw_output)}")

        if embeds.dim() == 1:
            embeds = embeds.unsqueeze(0)
        elif embeds.dim() == 3:
            embeds = embeds.mean(dim=1)
        elif embeds.dim() > 3:
            embeds = embeds.view(embeds.size(0), -1)

        if embeds.dim() != 2:
            raise ValueError(f"Extracted tensor has invalid shape after processing: {embeds.shape}")
            
        return embeds

    @classmethod
    def compute_text_similarity(cls, query: str, text: str) -> float:
        if not cls._loaded: cls.load()
        if not cls._loaded: return 0.0
        
        try:
            import torch
            import torch.nn.functional as F
            with torch.no_grad():
                inputs = cls._processor(text=[query, text], return_tensors="pt", padding=True, truncation=True).to(cls._device)
                raw_out = cls._model.get_text_features(**inputs)
                
                t_embeds = cls._extract_valid_embeddings(raw_out)
                t_embeds = F.normalize(t_embeds, p=2, dim=-1, eps=1e-8)
                
                if t_embeds.shape[0] < 2: 
                    return 0.0
                
                q_emb = t_embeds[0].unsqueeze(0)
                d_emb = t_embeds[1].unsqueeze(0)
                
                sim = F.cosine_similarity(q_emb, d_emb, dim=-1)
                return float(sim.item())
        except Exception as e:
            logger.error(f"Localized VLM text inference exception: {e}")
            return 0.0

    @classmethod
    def evaluate_and_locate(cls, video_path: str, text_prompt: str, threshold: float = 0.22, window_sec: int = 4) -> Tuple[bool, float, float, float]:
        if not cls._loaded: cls.load()
        if not cls._loaded: return True, 0.0, float(window_sec), 0.0

        import cv2
        import torch
        import torch.nn.functional as F
        from PIL import Image

        cap = None
        try:
            if not os.path.exists(video_path) or os.path.getsize(video_path) == 0:
                logger.error("VLM Evaluate: Video file is missing or empty.")
                return False, 0.0, 0.0, 0.0

            cap = cv2.VideoCapture(video_path)
            fps = cap.get(cv2.CAP_PROP_FPS)
            if fps <= 0: fps = 30.0
            
            # Landscape-only enforcement before heavy VLM inference
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            if width < height:
                logger.warning("VLM Evaluate: Rejecting portrait video.")
                return False, 0.0, 0.0, 0.0
            
            duration_sec = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps if fps > 0 else 0
            if duration_sec <= 0: return False, 0.0, 0.0, 0.0
            if duration_sec > 120.0: duration_sec = 120.0

            text_embeds = None
            with torch.no_grad():
                text_inputs = cls._processor(text=[text_prompt], return_tensors="pt", padding=True, truncation=True).to(cls._device)
                raw_t_out = cls._model.get_text_features(**text_inputs)
                
                text_embeds = cls._extract_valid_embeddings(raw_t_out)
                text_embeds = F.normalize(text_embeds, p=2, dim=-1, eps=1e-8)
                
                if text_embeds.shape[0] > 1:
                    text_embeds = text_embeds[0].unsqueeze(0)
                
            coarse_interval = 1.0
            coarse_frames, coarse_times = [], []
            t = 0.0
            while t < duration_sec:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
                ret, frame = cap.read()
                if ret:
                    coarse_frames.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
                    coarse_times.append(t)
                t += coarse_interval
            
            if not coarse_frames: return False, 0.0, 0.0, 0.0

            cos_sim_coarse = []
            with torch.no_grad():
                bsz = 16
                for i in range(0, len(coarse_frames), bsz):
                    batch = coarse_frames[i:i+bsz]
                    try:
                        i_inputs = cls._processor(images=batch, return_tensors="pt").to(cls._device)
                        raw_i_out = cls._model.get_image_features(**i_inputs)
                        
                        i_embeds = cls._extract_valid_embeddings(raw_i_out)
                        i_embeds = F.normalize(i_embeds, p=2, dim=-1, eps=1e-8)

                        if i_embeds.shape[1] == text_embeds.shape[1]:
                            target_emb = text_embeds.expand(i_embeds.shape[0], -1)
                            batch_sims = F.cosine_similarity(i_embeds, target_emb, dim=-1)
                            cos_sim_coarse.extend(batch_sims.cpu().numpy().tolist())
                        else:
                            cos_sim_coarse.extend([0.0] * len(batch))
                    except Exception as e:
                        cos_sim_coarse.extend([0.0] * len(batch))

            if not cos_sim_coarse: return False, 0.0, 0.0, 0.0
            
            best_c_idx = max(range(len(cos_sim_coarse)), key=cos_sim_coarse.__getitem__)
            best_c_t = coarse_times[best_c_idx]
            best_c_score = cos_sim_coarse[best_c_idx]

            if best_c_score < threshold * 0.7:
                return False, 0.0, 0.0, best_c_score

            fine_start = max(0.0, best_c_t - 5.0)
            fine_end = min(duration_sec, best_c_t + 5.0)
            fine_interval = 0.5
            fine_frames, fine_times = [], []
            
            t = fine_start
            while t <= fine_end:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
                ret, frame = cap.read()
                if ret:
                    fine_frames.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
                    fine_times.append(t)
                t += fine_interval
            
            if not fine_frames: return False, 0.0, 0.0, best_c_score

            cos_sim_fine = []
            text_penalties_full = []
            
            with torch.no_grad():
                for i in range(0, len(fine_frames), bsz):
                    batch = fine_frames[i:i+bsz]
                    
                    text_penalties = []
                    if CV_AVAILABLE:
                        for frame_img in batch:
                            try:
                                cv_img = cv2.cvtColor(np.array(frame_img), cv2.COLOR_RGB2BGR)
                                gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY)
                                grad_x = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
                                abs_grad_x = cv2.convertScaleAbs(grad_x)
                                _, text_mask = cv2.threshold(abs_grad_x, 50, 255, cv2.THRESH_BINARY)
                                density = cv2.countNonZero(text_mask) / (gray.shape[0] * gray.shape[1])
                                text_penalties.append(density)
                            except:
                                text_penalties.append(0.0)
                    else:
                        text_penalties = [0.0] * len(batch)
                        
                    text_penalties_full.extend(text_penalties)

                    try:
                        i_inputs = cls._processor(images=batch, return_tensors="pt").to(cls._device)
                        raw_i_out = cls._model.get_image_features(**i_inputs)
                        
                        i_embeds = cls._extract_valid_embeddings(raw_i_out)
                        i_embeds = F.normalize(i_embeds, p=2, dim=-1, eps=1e-8)

                        if i_embeds.shape[1] == text_embeds.shape[1]:
                            target_emb = text_embeds.expand(i_embeds.shape[0], -1)
                            batch_sims = F.cosine_similarity(i_embeds, target_emb, dim=-1).cpu().numpy()
                            
                            for j in range(len(batch_sims)):
                                if text_penalties[j] > 0.04:
                                    batch_sims[j] = 0.0 
                                    
                            cos_sim_fine.extend(batch_sims.tolist())
                        else:
                            cos_sim_fine.extend([0.0] * len(batch))
                    except Exception as e:
                        cos_sim_fine.extend([0.0] * len(batch))
            
            if not cos_sim_fine: return False, 0.0, 0.0, best_c_score

            best_fine_idx = max(range(len(cos_sim_fine)), key=cos_sim_fine.__getitem__)
            peak_score = cos_sim_fine[best_fine_idx]
            peak_t = fine_times[best_fine_idx]

            safe_left_idx = best_fine_idx
            while safe_left_idx > 0 and text_penalties_full[safe_left_idx - 1] <= 0.04:
                safe_left_idx -= 1
                
            safe_right_idx = best_fine_idx
            while safe_right_idx < len(text_penalties_full) - 1 and text_penalties_full[safe_right_idx + 1] <= 0.04:
                safe_right_idx += 1
                
            safe_start_t = fine_times[safe_left_idx]
            safe_end_t = fine_times[safe_right_idx]

            start_t = -1.0
            end_t = -1.0

            if CV_AVAILABLE:
                try:
                    from scenedetect import open_video, SceneManager
                    from scenedetect.detectors import ContentDetector
                    video = open_video(video_path)
                    scene_manager = SceneManager()
                    scene_manager.add_detector(ContentDetector(threshold=27.0))
                    scene_manager.detect_scenes(video)
                    scene_list = scene_manager.get_scene_list()
                    
                    for scene in scene_list:
                        s_start = scene[0].get_seconds()
                        s_end = scene[1].get_seconds()
                        if s_start <= peak_t <= s_end:
                            start_t = s_start
                            end_t = s_end
                            break
                except Exception as e:
                    logger.warning(f"VLM Scene Synchronization failed: {e}")
            
            if start_t == -1.0 or end_t == -1.0:
                left_idx = best_fine_idx
                while left_idx > 0 and cos_sim_fine[left_idx - 1] >= threshold * 0.85:
                    left_idx -= 1
                right_idx = best_fine_idx
                while right_idx < len(cos_sim_fine) - 1 and cos_sim_fine[right_idx + 1] >= threshold * 0.85:
                    right_idx += 1
                start_t = fine_times[left_idx]
                end_t = fine_times[right_idx]

            start_t = max(0.0, max(start_t, safe_start_t))
            end_t = min(duration_sec, min(end_t, safe_end_t))
            
            if end_t <= start_t:
                return False, 0.0, 0.0, peak_score
                
            if end_t - start_t < 1.0:
                end_t = min(duration_sec, start_t + 2.0)
                if end_t - start_t < 1.0:
                    start_t = max(0.0, end_t - 2.0)
                    
            if end_t <= start_t:
                return False, 0.0, 0.0, peak_score

            return (peak_score >= threshold), start_t, end_t, peak_score
            
        except Exception as e:
            logger.error(f"Localized VLM extraction exception: {e}")
            return False, 0.0, 0.0, 0.0
        finally:
            if cap: cap.release()
            try:
                import torch
                if torch.cuda.is_available(): torch.cuda.empty_cache()
                elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available(): torch.mps.empty_cache()
            except: pass


class SemanticRanker:
    @classmethod
    def compute_similarity(cls, query: str, text: str) -> float:
        if not text: return 0.0
        
        vlm_sim = VLMEngine.compute_text_similarity(query, text)
        if vlm_sim > 0.0:
            return vlm_sim
            
        import difflib
        return difflib.SequenceMatcher(None, query.lower(), text.lower()).ratio()

    @staticmethod
    def rank_candidates(query: str, videos: List[Dict]) -> List[Dict]:
        for v in videos:
            combined_text = f"{v.get('title', '')} {v.get('description', '')} {v.get('tags', '')}".strip().lower()
            query_lower = query.lower()
            
            sem_score = SemanticRanker.compute_similarity(query_lower, combined_text)
            
            query_words = set(re.findall(r'\w+', query_lower))
            text_words = set(re.findall(r'\w+', combined_text))
            kw_score = len(query_words & text_words) / len(query_words) if query_words else 0.0
            
            res = max(v.get("width", 0), v.get("height", 0))
            if res >= 2160: res_score = 1.0
            elif res >= 1080: res_score = 0.8
            elif res >= 720: res_score = 0.5
            else: res_score = 0.2
            
            duration = v.get("duration", 0)
            if 10 <= duration <= 30: dur_score = 1.0
            elif 5 <= duration < 10 or 30 < duration <= 60: dur_score = 0.7
            else: dur_score = 0.3
            
            pop_score = min(1.0, v.get("views", 0) / 100000.0)
            
            width, height = v.get("width", 0), v.get("height", 0)
            if width < height: ori_score = 1.0
            elif width == height: ori_score = 0.7
            else: ori_score = 0.4
            
            v["final_score"] = (0.50 * sem_score) + (0.20 * kw_score) + (0.10 * res_score) + (0.10 * dur_score) + (0.05 * pop_score) + (0.05 * ori_score)
                
        return sorted(videos, key=lambda x: x.get("final_score", 0.0), reverse=True)


class VLMVideoRetrievalOrchestrator:
    @staticmethod
    def _download_lazy(urls: Any) -> Optional[str]:
        if isinstance(urls, str): urls = [urls]
        temp_path = os.path.join(tempfile.gettempdir(), f"vlm_raw_{uuid.uuid4().hex[:8]}.mp4")
        
        for url in urls:
            try:
                head_resp = session.head(url, timeout=10, allow_redirects=True)
                if head_resp.status_code not in [200, 206]:
                    head_resp = session.get(url, stream=True, timeout=10)
                    head_resp.close()
                
                size = int(head_resp.headers.get('content-length', 0))
                accept_ranges = head_resp.headers.get('accept-ranges', '').lower() == 'bytes'
                
                if size > 400 * 1024 * 1024 and url != urls[-1]:
                    logger.debug(f"Skipping oversized file ({size//1048576}MB), falling back to lower quality tier.")
                    continue
                    
                logger.info(f"Downloading stream ({size//1048576}MB) via accelerated parallel pipeline...")
                start_t = time.time()
                
                if size > 0 and accept_ranges:
                    num_threads = min(8, max(4, size // (15 * 1024 * 1024)))
                    chunk_size = size // num_threads
                    
                    def download_chunk(i):
                        start = i * chunk_size
                        end = start + chunk_size - 1 if i < num_threads - 1 else size - 1
                        headers = {'Range': f'bytes={start}-{end}'}
                        with session.get(url, headers=headers, stream=True, timeout=20) as r:
                            r.raise_for_status()
                            return i, r.content

                    with open(temp_path, "wb") as f:
                        f.seek(max(0, size - 1))
                        f.write(b'\0')
                        
                    with concurrent.futures.ThreadPoolExecutor(max_workers=num_threads) as executor:
                        futures = {executor.submit(download_chunk, i): i for i in range(num_threads)}
                        for future in concurrent.futures.as_completed(futures, timeout=100):
                            i, chunk_data = future.result()
                            with open(temp_path, "r+b") as f:
                                f.seek(i * chunk_size)
                                f.write(chunk_data)
                else:
                    with session.get(url, stream=True, timeout=20) as r:
                        r.raise_for_status()
                        with open(temp_path, 'wb') as f:
                            for chunk in r.iter_content(chunk_size=131072):
                                if time.time() - start_t > 100:
                                    raise TimeoutError("Stream download timed out")
                                if chunk: f.write(chunk)
                                
                if os.path.exists(temp_path) and os.path.getsize(temp_path) > 0:
                    return temp_path
                    
            except Exception as e:
                logger.warning(f"Accelerated download failed for tier: {str(e)[:100]}")
                if os.path.exists(temp_path):
                    try: os.remove(temp_path)
                    except: pass
                continue 
                
        return None

    @staticmethod
    def _extract_segment(video_path: str, start_t: float, end_t: float) -> Optional[str]:
        if not os.path.exists(video_path) or os.path.getsize(video_path) == 0:
            logger.error("FFmpeg Input Corrupted or Empty.")
            return None
            
        if end_t <= start_t:
            logger.error(f"FFmpeg Invalid Range: {start_t}s to {end_t}s")
            return None
            
        output_path = os.path.join(tempfile.gettempdir(), f"vlm_clip_{uuid.uuid4().hex[:8]}.mp4")
        
        # Perfectly preserves full 16:9 uncropped clip centered vertically on an aesthetic blurred background canvas.
        filter_complex = "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:20[bg];[0:v]scale=1080:1920:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2"
        
        cmd = [
            "ffmpeg", "-y", "-ss", f"{start_t:.3f}", "-i", video_path,
            "-t", f"{end_t - start_t:.3f}",
            "-filter_complex", filter_complex,
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", output_path
        ]
        
        try:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
                return output_path
            return None
        except subprocess.CalledProcessError as e:
            logger.error(f"FFmpeg extraction failed: {e}")
            return None

    @staticmethod
    def retrieve_clip(vag: VisualAssetGraphNode, s2_node: SceneMemory, global_subject: str, providers: List[str]) -> Tuple[str, str, str, float]:
        eval_text = f"Script: {s2_node.script_text}. Visual: {vag.primary_entity}. Action: {', '.join(vag.visible_actions)}."
        
        global_pool = []
        
        for provider in providers:
            queries_by_stage = HierarchicalQueryEngine.generate_queries(vag, global_subject, provider)
            for stage in [1, 2, 3]:
                for query in queries_by_stage.get(stage, []):
                    logger.info(f"[{provider}] VLM Search Stage {stage} | Query: '{query}'")
                    candidates = []
                    
                    if provider in ["NASA", "NOAA", "USGS", "ESA"]: candidates = APIFetchers.fetch_institutional(query, provider)
                    elif provider == "Pexels": candidates = APIFetchers.fetch_pexels(query) 
                    elif provider == "Coverr": candidates = APIFetchers.fetch_coverr(query) 
                    elif provider == "Pixabay": candidates = APIFetchers.fetch_pixabay(query)
                    
                    if not candidates: continue
                    
                    ranked_candidates = SemanticRanker.rank_candidates(query, candidates)
                    top_k_candidates = ranked_candidates[:5]
                    
                    for cand in top_k_candidates:
                        cand['__provider'] = provider
                        cand['__query'] = query
                        global_pool.append(cand)
        
        if not global_pool:
            return "", "", "", 0.0

        global_pool = sorted(global_pool, key=lambda x: x.get('final_score', 0.0), reverse=True)

        best_fallback = None
        best_vlm_score = -1.0

        for cand in global_pool[:12]:
            provider = cand['__provider']
            query = cand['__query']
            logger.info(f"[{provider}] Evaluating Global Candidate | MetaScore: {cand.get('final_score', 0.0):.2f}")
            
            temp_vid = VLMVideoRetrievalOrchestrator._download_lazy(cand["url"])
            if not temp_vid: 
                continue
            
            passed, start_t, end_t, vlm_score = VLMEngine.evaluate_and_locate(temp_vid, eval_text)
            
            if passed:
                logger.info(f"[{provider}] Exact Semantic Match! Extracting Segment: {start_t:.1f}s - {end_t:.1f}s")
                final_path = VLMVideoRetrievalOrchestrator._extract_segment(temp_vid, start_t, end_t)
                if final_path:
                    # Clean up any stored fallback since we have an exact match
                    if best_fallback and best_fallback['temp_vid'] and os.path.exists(best_fallback['temp_vid']):
                        try: os.remove(best_fallback['temp_vid'])
                        except: pass
                    return query, final_path, temp_vid, end_t
                else: 
                    logger.error(f"[{provider}] FFmpeg extraction produced empty output. Rejecting.")
                    try: os.remove(temp_vid) 
                    except OSError: pass
            else:
                logger.debug(f"[{provider}] VLM rejected candidate as exact match. Scoring fallback relevance.")
                if vlm_score > best_vlm_score and start_t >= 0 and end_t > start_t:
                    if best_fallback and best_fallback['temp_vid'] and os.path.exists(best_fallback['temp_vid']):
                        try: os.remove(best_fallback['temp_vid'])
                        except: pass
                    
                    best_vlm_score = vlm_score
                    best_fallback = {
                        'query': query,
                        'temp_vid': temp_vid,
                        'start_t': start_t,
                        'end_t': end_t,
                        'provider': provider
                    }
                else:
                    try: os.remove(temp_vid) 
                    except OSError: pass

        if best_fallback and best_fallback['temp_vid']:
            # Sanity threshold: Reject completely irrelevant clips so continuation fallback can take over
            if best_vlm_score > 0.12:
                logger.info(f"[{best_fallback['provider']}] No exact match. Selecting globally highest semantic fallback (Score: {best_vlm_score:.2f})")
                final_path = VLMVideoRetrievalOrchestrator._extract_segment(best_fallback['temp_vid'], best_fallback['start_t'], best_fallback['end_t'])
                if final_path:
                    return best_fallback['query'], final_path, best_fallback['temp_vid'], best_fallback['end_t']
            else:
                logger.warning("Highest global fallback score too low. Triggering continuation clip logic.")
                try: os.remove(best_fallback['temp_vid'])
                except: pass

        return "", "", "", 0.0


class MetadataPreRanker:
    _model = None

    @classmethod
    def load(cls) -> None:
        if cls._model is None:
            cls._model = SentenceTransformer('all-MiniLM-L6-v2')

    @classmethod
    def filter_candidates(cls, script_sentence: str, candidates: List[Dict[str, Any]], top_k: int = 10) -> List[Dict[str, Any]]:
        """
        Two-Stage Reranking Configuration: 
        Evaluates the raw JSON data (youtube_title and tags) against the script text 
        to ensure semantic alignment before initiating expensive downloads.
        """
        if not candidates:
            return []
            
        cls.load()
        script_embedding = cls._model.encode([script_sentence], convert_to_tensor=True)
        
        candidate_texts = []
        for cand in candidates:
            title = cand.get("youtube_title", cand.get("title", ""))
            tags = cand.get("tags", [])
            tags_str = " ".join(tags) if isinstance(tags, list) else str(tags)
            candidate_texts.append(f"{title} {tags_str}")
            
        candidate_embeddings = cls._model.encode(candidate_texts, convert_to_tensor=True)
        cos_scores = F.cosine_similarity(script_embedding, candidate_embeddings)
        
        for idx, cand in enumerate(candidates):
            cand["metadata_score"] = cos_scores[idx].item()
            
        sorted_candidates = sorted(candidates, key=lambda x: x["metadata_score"], reverse=True)
        return sorted_candidates[:top_k]


class TemporalSegmenter:
    @staticmethod
    def discretize_temporal_bounds(proxy_video_path: str) -> List[Tuple[float, float]]:
        """
        Temporal Discretization Loop:
        Ingests the proxy video and uses PySceneDetect to output precise start and end times 
        for every continuous shot, strictly eliminating blind sequential processing.
        """
        try:
            video = open_video(proxy_video_path)
            scene_manager = SceneManager()
            scene_manager.add_detector(ContentDetector(threshold=27.0))
            scene_manager.detect_scenes(video)
            scene_list = scene_manager.get_scene_list()
            
            segments = []
            if not scene_list:
                cap = cv2.VideoCapture(proxy_video_path)
                fps = cap.get(cv2.CAP_PROP_FPS)
                frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
                duration = frame_count / fps if fps > 0 else 0.0
                cap.release()
                if duration > 0:
                    segments.append((0.0, duration))
            else:
                for scene in scene_list:
                    start_t = scene[0].get_seconds()
                    end_t = scene[1].get_seconds()
                    segments.append((start_t, end_t))
                    
            return segments
        except Exception as e:
            logger.error(f"Temporal Discretization Error (PySceneDetect): {e}")
            return []


class VLMScoringEngine:
    def __init__(self, vlm_engine_instance: Any):
        self.vlm = vlm_engine_instance

    def extract_chronological_midpoints(self, video_path: str, segments: List[Tuple[float, float]]) -> List[Image.Image]:
        """
        Extracts the precise chronological midpoint frame for each segmented tuple, 
        evading blurry artifacts and transitionary out-of-focus cuts.
        """
        frames = []
        cap = cv2.VideoCapture(video_path)
        fps = cap.get(cv2.CAP_PROP_FPS)
        if fps <= 0: fps = 30.0
        
        for start_t, end_t in segments:
            t_mid = (start_t + end_t) / 2.0
            frame_idx = int(t_mid * fps)
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
            ret, frame = cap.read()
            if ret:
                frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                frames.append(Image.fromarray(frame_rgb))
            else:
                frames.append(Image.new('RGB', (224, 224), (0, 0, 0)))
                
        cap.release()
        return frames

    def compute_dynamic_softmax_distribution(
        self, 
        text_prompt: str, 
        frames: List[Image.Image], 
        tau: float = 1.0, 
        safety_threshold: float = 0.22
    ) -> Tuple[int, float, float]:
        """
        Dynamic Softmax VLM Scoring: 
        Replaces strict binary filtering. Calculates a dynamic Softmax probability distribution 
        across the entire pool of scored midpoint frames. Selects the relative highest score 
        as long as it clears the 0.22 absolute safety baseline.
        """
        if not frames:
            return -1, 0.0, 0.0
            
        self.vlm.load()
        with torch.no_grad():
            text_inputs = self.vlm._processor(
                text=[text_prompt], 
                return_tensors="pt", 
                padding=True, 
                truncation=True
            ).to(self.vlm._device)
            text_embeds = self.vlm._model.get_text_features(**text_inputs)
            text_embeds = F.normalize(text_embeds, p=2, dim=-1)
            
            image_inputs = self.vlm._processor(images=frames, return_tensors="pt").to(self.vlm._device)
            image_embeds = self.vlm._model.get_image_features(**image_inputs)
            image_embeds = F.normalize(image_embeds, p=2, dim=-1)
            
            target_text_emb = text_embeds.expand(image_embeds.shape[0], -1)
            raw_similarities = F.cosine_similarity(image_embeds, target_text_emb, dim=-1)
            
            probabilities = F.softmax(raw_similarities / tau, dim=0)
            
            max_prob, max_idx = torch.max(probabilities, dim=0)
            winning_idx = int(max_idx.item())
            winning_prob = max_prob.item()
            winning_raw_sim = raw_similarities[winning_idx].item()
            
            if winning_raw_sim <= safety_threshold:
                return -1, winning_prob, winning_raw_sim
                
            return winning_idx, winning_prob, winning_raw_sim


class HighResRenderer:
    @staticmethod
    def execute_unified_clip_slicing(high_res_path: str, start_time: float, end_time: float) -> Optional[str]:
        """
        Bounded FFmpeg Clip Slicing: 
        Asynchronously slices the winning high-resolution temporal bounds using explicitly defined flags.
        """
        if not os.path.exists(high_res_path):
            return None
            
        output_path = os.path.join(tempfile.gettempdir(), f"rendered_clip_{uuid.uuid4().hex[:8]}.mp4")
        
        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{start_time:.3f}",
            "-to", f"{end_time:.3f}",
            "-i", high_res_path,
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "18",
            "-c:a", "aac",
            "-b:a", "192k",
            "-movflags", "+faststart",
            output_path
        ]
        
        try:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
                return output_path
            return None
        except subprocess.CalledProcessError as e:
            logger.error(f"FFmpeg Render Engine Fault: {e}")
            if os.path.exists(output_path):
                os.remove(output_path)
            return None


class Phase3Orchestrator:
    def __init__(self, network_client_class: Any, vlm_engine: Any):
        self.network = network_client_class
        self.scorer = VLMScoringEngine(vlm_engine)

    def _download_accelerated(self, url: str) -> Optional[str]:
        temp_path = os.path.join(tempfile.gettempdir(), f"hr_source_{uuid.uuid4().hex[:8]}.mp4")
        try:
            sess = self.network._get_session()
            head_resp = sess.head(url, timeout=10, allow_redirects=True)
            size = int(head_resp.headers.get('content-length', 0))
            accept_ranges = head_resp.headers.get('accept-ranges', '').lower() == 'bytes'
            
            if size > 0 and accept_ranges:
                num_threads = min(8, max(4, size // (15 * 1024 * 1024)))
                chunk_size = size // num_threads
                
                def download_chunk(i):
                    start = i * chunk_size
                    end = start + chunk_size - 1 if i < num_threads - 1 else size - 1
                    headers = {'Range': f'bytes={start}-{end}'}
                    with sess.get(url, headers=headers, stream=True, timeout=20) as r:
                        r.raise_for_status()
                        return i, r.content

                with open(temp_path, "wb") as f:
                    f.seek(max(0, size - 1))
                    f.write(b'\0')
                    
                with concurrent.futures.ThreadPoolExecutor(max_workers=num_threads) as executor:
                    futures = {executor.submit(download_chunk, i): i for i in range(num_threads)}
                    for future in concurrent.futures.as_completed(futures):
                        i, chunk_data = future.result()
                        with open(temp_path, "r+b") as f:
                            f.seek(i * chunk_size)
                            f.write(chunk_data)
                return temp_path
            else:
                return self.network.download_video_proxy(url)
        except Exception as e:
            logger.warning(f"Accelerated HR download failed: {e}")
            return self.network.download_video_proxy(url)

    def process_candidate_pool(self, script_text: str, raw_candidates: List[Dict[str, Any]]) -> Optional[str]:
        top_candidates = MetadataPreRanker.filter_candidates(script_text, raw_candidates, top_k=10)
        
        for cand in top_candidates:
            urls = cand.get("url", [])
            if not urls:
                continue
                
            proxy_url = urls[-1] # Fastest/lowest bandwidth proxy for PySceneDetect
            high_res_url = urls[0] # Highest quality stream for bounded FFmpeg slicing
            
            proxy_path = self.network.download_video_proxy(proxy_url)
            if not proxy_path:
                continue
                
            try:
                segments = TemporalSegmenter.discretize_temporal_bounds(proxy_path)
                if not segments:
                    continue
                    
                median_frames = self.scorer.extract_chronological_midpoints(proxy_path, segments)
                
                win_idx, win_prob, win_sim = self.scorer.compute_dynamic_softmax_distribution(
                    text_prompt=script_text,
                    frames=median_frames,
                    tau=1.0,
                    safety_threshold=0.22
                )
                
                if win_idx >= 0:
                    start_t, end_t = segments[win_idx]
                    logger.info(f"Phase 3 Pipeline Match Found: Softmax Prob={win_prob:.2f} | Raw Sim={win_sim:.2f}")
                    
                    high_res_path = self._download_accelerated(high_res_url)
                    if high_res_path:
                        final_clip_path = HighResRenderer.execute_unified_clip_slicing(
                            high_res_path=high_res_path,
                            start_time=start_t,
                            end_time=end_t
                        )
                        
                        if os.path.exists(high_res_path):
                            os.remove(high_res_path)
                        if os.path.exists(proxy_path):
                            os.remove(proxy_path)
                            
                        if final_clip_path:
                            return final_clip_path
            finally:
                if os.path.exists(proxy_path):
                    try: os.remove(proxy_path)
                    except: pass
                    
        return None


# ==============================================================================
# MODULE 7: EGRESS ADAPTER (Interface Layer)
# ==============================================================================

class LegacyCompatibilityAdapter:
    @staticmethod
    def _apply_failsafe_query(global_subject: str, domain: str, provider: str = "Pexels") -> str:
        query = f"{global_subject} background"
        negatives = SearchQueryGenerationEngine.get_negative_constraints(provider, domain)
        return f"{query}{negatives}".strip()

    @staticmethod
    def map_to_legacy_dict(
        scenes: List[SceneMemory], 
        retrieval_data: List[VisualAssetGraphNode], 
        metadata: RetrievalMetadata,
        domain: str,
        global_subject: str,
        script_full: str,
    ) -> Dict[str, Any]:
        """
        Integration Layer:
        Cleanly routes the generated data streams explicitly through Phase3Orchestrator,
        completely terminating the unsegmented bypass architecture.
        """
        legacy_scenes = []
        ppe = ProviderPlanningEngine()
        vlm_engine = VLMEngine()
        orchestrator = Phase3Orchestrator(NetworkClient, vlm_engine)
        
        for i, s2_node in enumerate(scenes):
            vag = retrieval_data[i] if i < len(retrieval_data) else None
            local_filepath = None
            final_query = ""
            
            if vag:
                plan = ppe.generate_provider_plan(s2_node.scene_id, domain, vag.primary_entity)
                
                providers_to_try = []
                for p_list in [plan.tier_1_parallel, plan.tier_2_fallback]:
                    for p in p_list:
                        if p not in providers_to_try:
                            providers_to_try.append(p)
                if not providers_to_try:
                    providers_to_try = ["Pexels", "Pixabay"]
                    
                global_pool = []
                for provider in providers_to_try:
                    queries_by_stage = HierarchicalQueryEngine.generate_queries(vag, global_subject, provider)
                    for stage in [1, 2, 3]:
                        for query in queries_by_stage.get(stage, []):
                            logger.info(f"[{provider}] Generating pool for Phase 3 Pipeline | Query: '{query}'")
                            candidates = []
                            
                            if provider in ["NASA", "NOAA", "USGS", "ESA"]: candidates = APIFetchers.fetch_institutional(query, provider)
                            elif provider == "Pexels": candidates = APIFetchers.fetch_pexels(query) 
                            elif provider == "Coverr": candidates = APIFetchers.fetch_coverr(query) 
                            elif provider == "Pixabay": candidates = APIFetchers.fetch_pixabay(query)
                            
                            for cand in candidates:
                                cand['__provider'] = provider
                                cand['__query'] = query
                                global_pool.append(cand)

                if global_pool:
                    local_filepath = orchestrator.process_candidate_pool(s2_node.script_text, global_pool)
                    
                if local_filepath:
                    final_query = "[Phase 3 Temporal Pipeline Executed]"
                else:
                    fallback_provider = providers_to_try[0] if providers_to_try else "Pexels"
                    pcm = ppe.get_provider_capability(fallback_provider)
                    if pcm:
                        final_query = SearchQueryGenerationEngine.compile_best_query(vag, s2_node, domain, global_subject, pcm, plan)
                    else:
                        final_query = LegacyCompatibilityAdapter._apply_failsafe_query(global_subject, domain, fallback_provider)
            else:
                final_query = LegacyCompatibilityAdapter._apply_failsafe_query(global_subject, domain)
            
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
# MODULE 8: MAIN ORCHESTRATOR (Entry Point Layer)
# ==============================================================================

FALLBACK_ARTICLE = {"title": "Black Holes Explained", "link": "https://fallback.science/black-holes"}
FALLBACK_SCRIPT = {
    "caption": "Mind-blowing universe facts! 🤯 #science #shorts", 
    "youtube_title": "Black Holes Explained! #shorts", 
    "youtube_tags": ["science", "astrophysics", "space", "education", "shorts"], 
    "scenes": [
        {
            "text": "What happens in a black hole?", 
            "search_query": "supermassive black hole event horizon -3d -animation", 
            "image_prompt": ""
        }, 
        {
            "text": "Time slows down.", 
            "search_query": "space timelapse background -3d -animation", 
            "image_prompt": ""
        }
    ],
    "script_text_full": "What happens in a black hole? Time slows down."
}

# --- CATEGORY ROTATION STATE MANAGERS ---
def get_recent_categories() -> List[str]:
    try:
        if os.path.exists("category_history.txt"):
            with open("category_history.txt", "r", encoding="utf-8") as f:
                return [line.strip() for line in f.readlines() if line.strip()][-3:]
    except: pass
    return []

def save_used_category(category: str):
    try:
        with open("category_history.txt", "a", encoding="utf-8") as f:
            f.write(f"{category}\n")
    except: pass

def fetch_feed_with_category(feed_url: str, category: str) -> List[Dict]:
    entries = NetworkClient.fetch_feed_task(feed_url)
    for e in entries:
        e['category'] = category
    return entries

# --- ORCHESTRATOR UPDATE ---
def generate_unified_content(posted_links: List[str]) -> Tuple[Dict[str, str], Dict[str, Any]]:
    posted_set = set(posted_links)
    candidates = []
    
    tasks = []
    for category, urls in SCIENCE_FEEDS_BY_CATEGORY.items():
        for url in urls:
            tasks.append((url, category))
            
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(fetch_feed_with_category, url, cat) for url, cat in tasks]
        for future in concurrent.futures.as_completed(futures):
            try:
                entries = future.result()
                for e in entries:
                    if e['link'] not in posted_set:
                        candidates.append(e)
            except Exception as exc:
                logger.debug(f"Feed fetch generated an exception: {exc}")
                    
    if not candidates: 
        return FALLBACK_ARTICLE, FALLBACK_SCRIPT
        
    random.shuffle(candidates)
    candidates = candidates[:15] 
    
    analytics_dict = NetworkClient.get_youtube_growth_analytics()
    recent_categories = get_recent_categories()
    
    try:
        # [STAGE 1] Knowledge Architect (Now with strict rotation enforcement)
        entity_graph = AgentWorkflows.run_knowledge_agent(candidates, analytics_dict, recent_categories)
        if not entity_graph:
            return candidates[0], FALLBACK_SCRIPT
            
        sel_idx = entity_graph.selected_index
        if 0 <= sel_idx < len(candidates):
            selected_article = candidates[sel_idx]
        else:
            selected_article = candidates[0]
            
        # Update the rotation state file with the LLM's final choice
        save_used_category(entity_graph.scientific_domain)
        
        # [STAGE 1.5] Scriptwriter (Elite Copywriting)
        script_lines = AgentWorkflows.run_scriptwriter_agent(selected_article, entity_graph)
        if not script_lines:
            return selected_article, FALLBACK_SCRIPT
        
        # [STAGE 2] Scene Graph Builder (Cinematic Visual Mapping)
        scenes = AgentWorkflows.run_scenegraph_agent(script_lines, entity_graph)
        if not scenes:
            return selected_article, FALLBACK_SCRIPT
            
        script_full = " ".join([s.script_text for s in scenes])
        
        # [STAGE 3] Visual Asset Graph Generator
        retrieval_vags = AgentWorkflows.run_retrieval_agent(scenes, entity_graph.global_visual_ontology, entity_graph.global_subject)
        
        # [STAGE 4] Metadata Generator
        metadata = AgentWorkflows.run_metadata_agent(selected_article['title'], script_full)
        
        # [STAGE 5] Egress Compilation via Phase 3 Temporal Pipeline
        final_payload = LegacyCompatibilityAdapter.map_to_legacy_dict(
            scenes=scenes,
            retrieval_data=retrieval_vags,
            metadata=metadata,
            domain=entity_graph.scientific_domain,
            global_subject=entity_graph.global_subject,
            script_full=script_full
        )
        
        return selected_article, final_payload
        
    except Exception as e:
        logger.error(f"Fatal Orchestration Error: {str(e)}")
        return FALLBACK_ARTICLE, FALLBACK_SCRIPT
