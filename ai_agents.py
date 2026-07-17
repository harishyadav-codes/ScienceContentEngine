# ==============================================================================
# PRO CONTENT CREATOR ENGINE - AI AGENTS MICROSERVICE
# ELITE ENTERPRISE V87.0 - CINEMATIC SCENEGRAPH & ROBUST VLM PIPELINE
# ==============================================================================
# Paradigm: Clean Architecture, Domain-Driven Design (DDD)
# Execution: Thread-Isolated, Deterministic Orchestration of LLM Cognitive Nodes
# Focus: Maximizing precision and recall against stock databases using Fragmented Retrieval.
# CV Update: Global Pooling, 6-Stage Relaxation, SceneDetect Center-Sampling, 16:9 Uncropped.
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
import pickle
import atexit
import glob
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
# MODULE 0: TELEMETRY, CLEANUP & LOGGING
# ==============================================================================

logger = logging.getLogger("ai_agents")
if not logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    formatter = logging.Formatter('%(asctime)s | %(levelname)s | [AI_AGENTS] %(message)s')
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

ACTIVE_PROCESSES = []
def cleanup_processes():
    for p in ACTIVE_PROCESSES:
        try: p.kill()
        except: pass
atexit.register(cleanup_processes)

def startup_cleanup():
    tmp = tempfile.gettempdir()
    now = time.time()
    for pattern in ["vlm_raw_*.mp4", "vlm_clip_*.mp4", "vlm_img_*.jpg"]:
        for f in glob.glob(os.path.join(tmp, pattern)):
            try:
                if now - os.path.getmtime(f) > 7200:
                    os.remove(f)
            except: pass

startup_cleanup()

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
# MODULE 2: STATE MANAGEMENT & SEMANTIC MEMORY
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

class SemanticMemory:
    _file = "semantic_memory.pkl"

    @classmethod
    def load(cls):
        if os.path.exists(cls._file):
            try:
                with open(cls._file, "rb") as f: return pickle.load(f)
            except: pass
        return []

    @classmethod
    def save(cls, memory):
        try:
            with open(cls._file, "wb") as f: pickle.dump(memory, f)
        except: pass

    @classmethod
    def add_topic(cls, text):
        VLMEngine.load()
        if not VLMEngine._loaded: return
        import torch
        import torch.nn.functional as F
        try:
            with torch.no_grad():
                inputs = VLMEngine._processor(text=[text], return_tensors="pt", padding=True, truncation=True).to(VLMEngine._device)
                raw_out = VLMEngine._model.get_text_features(**inputs)
                embeds = F.normalize(VLMEngine._extract_valid_embeddings(raw_out), p=2, dim=-1).cpu().numpy()
                memory = cls.load()
                memory.append(embeds)
                cls.save(memory[-50:]) 
        except Exception as e:
            logger.warning(f"Semantic memory add error: {e}")

    @classmethod
    def is_duplicate(cls, text, threshold=0.85):
        memory = cls.load()
        if not memory: return False
        VLMEngine.load()
        if not VLMEngine._loaded: return False
        import torch
        import torch.nn.functional as F
        try:
            with torch.no_grad():
                inputs = VLMEngine._processor(text=[text], return_tensors="pt", padding=True, truncation=True).to(VLMEngine._device)
                raw_out = VLMEngine._model.get_text_features(**inputs)
                embeds = F.normalize(VLMEngine._extract_valid_embeddings(raw_out), p=2, dim=-1).cpu().numpy()
                for past_emb in memory:
                    sim = float(np.dot(embeds, past_emb.T).item())
                    if sim > threshold: return True
                return False
        except Exception:
            return False

# ==============================================================================
# MODULE 3: NETWORK CLIENT & TELEMETRY
# ==============================================================================

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.3 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:123.0) Gecko/20100101 Firefox/123.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36 Edg/122.0.0.0"
]

session = requests.Session()
session.headers.update({
    "User-Agent": random.choice(USER_AGENTS),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Accept-Encoding": "gzip, deflate, br",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "cross-site",
    "Connection": "keep-alive",
    "DNT": "1"
})

_retries = Retry(total=4, backoff_factor=1.0, status_forcelist=[429, 500, 502, 503, 504])
session.mount('https://', HTTPAdapter(pool_connections=20, pool_maxsize=20, max_retries=_retries))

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

class NetworkClient:
    @staticmethod
    def fetch_feed_task(url: str) -> List[Dict[str, str]]:
        try: 
            xml_data = session.get(url, timeout=10).content
            entries = feedparser.parse(xml_data).entries[:5]
            valid_entries = []
            for e in entries:
                clean_summary = clean_html_summary(e.get('summary', ''))
                if len(clean_summary) > 100:
                    valid_entries.append({
                        "title": e.title,
                        "link": e.link,
                        "summary": clean_summary[:800] 
                    })
            return valid_entries
        except Exception:
            return []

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
            
            pl_res = youtube.playlistItems().list(playlistId=pl_id, part='snippet', maxResults=50).execute()
            video_ids = [item['snippet']['resourceId']['videoId'] for item in pl_res['items']]
            if not video_ids: return {}
            
            vid_res = youtube.videos().list(id=','.join(video_ids), part='snippet,statistics').execute()
            
            videos = sorted(
                vid_res.get('items', []), 
                key=lambda x: int(x['statistics'].get('viewCount', 0)), 
                reverse=True
            )
            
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
        
        prompt_size = len(prompt_text)
        if prompt_size > 25000:
            prompt_text = prompt_text[:25000] + "\n[CONTENT TRUNCATED]"
            
        start_time = time.time()

        def log_telemetry(provider: str, model: str, completion_size: int, status: str, retries: int) -> None:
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
                
            for attempt in range(3):
                try:
                    res = session.post(github_url, headers=headers, json=payload, timeout=45)
                    if res.status_code == 200:
                        data = res.json()
                        if 'choices' in data and data['choices']:
                            content = data['choices'][0]['message']['content'].strip()
                            
                            if expect_json:
                                if ValidationEngine.parse_native_json(content):
                                    log_telemetry("Azure GitHub", "gpt-4o", len(content), "200 OK", attempt)
                                    return content
                                else:
                                    logger.warning(f"Malformed JSON from {agent_name}. Engaging repair prompt.")
                                    payload["messages"] = [
                                        {"role": "user", "content": prompt_text},
                                        {"role": "assistant", "content": content},
                                        {"role": "user", "content": "Your previous response was invalid JSON. Repair it and return ONLY the valid JSON structure without any markdown backticks or conversational text."}
                                    ]
                                    time.sleep(2)
                                    continue
                            else:
                                log_telemetry("Azure GitHub", "gpt-4o", len(content), "200 OK", attempt)
                                return content
                    elif res.status_code == 429:
                        time.sleep(5)
                    else:
                        time.sleep(3)
                except Exception:
                    time.sleep(3)

        if client:
            model_name = "gemini-3.5-flash"
            config = types.GenerateContentConfig(
                temperature=0.7,
                response_mime_type="application/json" if expect_json else "text/plain"
            )
            for attempt in range(2):
                try:
                    response = client.models.generate_content(model=model_name, contents=prompt_text, config=config)
                    if response and response.text:
                        content = response.text.strip()
                        if expect_json and not ValidationEngine.parse_native_json(content):
                            logger.warning(f"Malformed JSON from {agent_name} (Gemini). Retrying.")
                            continue
                        log_telemetry("Google", model_name, len(content), "200 OK", attempt)
                        return content
                except Exception as e:
                    if "429" in str(e):
                        time.sleep(5)
                        model_name = "gemini-3.1-flash-lite"
        
        log_telemetry("All", "Cascade", 0, "Failed", 3)
        return None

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
            return {"primary_entity": global_subject, "visible_actions": ["moving"]}
            
        if not node.get("primary_entity") or str(node["primary_entity"]).strip() == "":
            node["primary_entity"] = global_subject
            
        for list_key in ["secondary_entities", "visible_actions", "search_tags", "scientific_tags", "commercial_tags", "provider_hints"]:
            if not isinstance(node.get(list_key), list):
                node[list_key] = []
                
        if not node.get("visible_actions"):
            node["visible_actions"] = ["moving"]
            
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
# MODULE 5: DETERMINISTIC ENGINES (Search & Retrieval)
# ==============================================================================

class ProviderPlanningEngine:
    _UNIVERSAL_FALLBACK_PROVIDERS = ("Pexels", "Pixabay")
    
    def __init__(self) -> None:
        matrix_list = [
            ProviderCapabilityMatrix("NASA", ["space", "astrophysics", "aeronautics", "physics", "space_physics"], ["human", "lifestyle", "people"], "REST_LITERAL", 0.95),
            ProviderCapabilityMatrix("ESA", ["space", "astrophysics", "earth", "space_physics", "earth_climate"], ["lifestyle", "people"], "REST_LITERAL", 0.85),
            ProviderCapabilityMatrix("NOAA", ["geology", "meteorology", "biology", "earth", "earth_climate", "biology_nature"], ["lifestyle", "space", "people"], "REST_LITERAL", 0.85),
            ProviderCapabilityMatrix("USGS", ["geology", "earth", "earth_climate"], ["space", "biology"], "REST_LITERAL", 0.80),
            ProviderCapabilityMatrix("Pexels", ["technology", "biology", "general", "technology_robotics", "biology_nature", "human_body_health", "space_physics", "earth_climate"], ["specific mission", "telescope data", "ursus maritimus"], "REST_LITERAL", 0.80),
            ProviderCapabilityMatrix("Pixabay", ["general", "technology", "biology", "technology_robotics", "biology_nature", "human_body_health", "space_physics", "earth_climate"], [], "REST_LITERAL", 0.90),
            ProviderCapabilityMatrix("Coverr", ["technology", "general", "technology_robotics", "biology_nature", "human_body_health", "space_physics", "earth_climate"], ["microbiology"], "REST_LITERAL", 0.75)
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

class HierarchicalQueryEngine:
    @staticmethod
    def generate_queries(vag: VisualAssetGraphNode, global_subject: str, provider: str = "") -> Dict[int, List[str]]:
        subj = ValidationEngine.sanitize_abstract_words(vag.primary_entity) or ValidationEngine.sanitize_abstract_words(global_subject)
        actions = [ValidationEngine.sanitize_abstract_words(a) for a in vag.visible_actions if a]
        env = ValidationEngine.sanitize_abstract_words(vag.environment)
        secs = [ValidationEngine.sanitize_abstract_words(e) for e in vag.secondary_entities if e]
        sci_tags = [ValidationEngine.sanitize_abstract_words(t) for t in vag.scientific_tags if t]
        search_tags = [ValidationEngine.sanitize_abstract_words(t) for t in vag.search_tags if t]
        
        max_words = 2
        stages = {1: [], 2: [], 3: [], 4: [], 5: [], 6: []}
        
        action_str = actions[0] if actions else ""
        
        if action_str and env:
            stages[1].append(f"{subj} {action_str} {env}".strip())
        elif action_str:
            stages[1].append(f"{subj} {action_str}".strip())
        elif search_tags:
            stages[1].append(search_tags[0])
            
        if env:
            stages[2].append(f"{subj} {env}".strip())
        elif secs:
            stages[2].append(f"{subj} {secs[0]}".strip())
            
        stages[3].append(subj)
        stages[4].append(ValidationEngine.sanitize_abstract_words(global_subject))
        
        if env:
            stages[5].append(env)
            
        stages[6].append("science")
        stages[6].append("space" if "space" in provider.lower() else "nature")

        def clean_list(q_list: List[str]) -> List[str]:
            cleaned, seen = [], set()
            for q in q_list:
                words = q.split()
                if not words: continue
                final_q = " ".join(list(dict.fromkeys(words))[:max_words])
                if final_q and final_q not in seen:
                    seen.add(final_q)
                    cleaned.append(final_q)
            return cleaned

        return {k: clean_list(v) for k, v in stages.items()}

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
                        "width": 1920,
                        "height": 1080,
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
                    if v.get("width", 0) <= v.get("height", 0): continue
                    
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
                    large_vid = v.get("videos", {}).get("large", {})
                    if large_vid.get("width", 0) <= large_vid.get("height", 0): continue
                    
                    urls = []
                    if large_vid.get("url"): urls.append(large_vid["url"])
                    if v.get("videos", {}).get("medium", {}).get("url"): urls.append(v["videos"]["medium"]["url"])
                    if v.get("videos", {}).get("small", {}).get("url"): urls.append(v["videos"]["small"]["url"])
                    
                    if urls:
                        candidates.append({
                            "url": urls,
                            "title": "",
                            "tags": v.get("tags", ""),
                            "description": "",
                            "width": large_vid.get("width", 0),
                            "height": large_vid.get("height", 0),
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
                    # Enforce landscape assumption roughly for coverr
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

    @staticmethod
    def fetch_institutional_images(query: str, agency: str) -> List[Dict]:
        candidates = []
        try:
            clean_query = re.sub(r'[^a-zA-Z0-9\s]', '', query).strip()
            if agency in ["NOAA", "USGS", "ESA"]: clean_query = f"{agency} {clean_query}"
            url = f"https://images-api.nasa.gov/search?q={requests.utils.quote(clean_query)}&media_type=image"
            res = session.get(url, timeout=10)
            if res.status_code == 200:
                for item in res.json().get("collection", {}).get("items", [])[:10]:
                    href = str(item.get("href", "")).replace("http://", "https://")
                    coll_res = session.get(href, timeout=5)
                    if coll_res.status_code == 200:
                        links = coll_res.json()
                        jpgs = [l.replace("http://", "https://") for l in links if l.endswith(".jpg") or l.endswith(".png")]
                        jpgs = sorted(jpgs, key=lambda x: 0 if "~orig" in x else (1 if "~large" in x else 2))
                        if jpgs:
                            candidates.append({"url": jpgs[0], "title": item.get("data", [{}])[0].get("title", "")})
        except Exception as e:
            logger.warning(f"Inst Image API Error: {e}")
        return candidates

    @staticmethod
    def fetch_pexels_images(query: str) -> List[Dict]:
        key = os.getenv("PEXELS_API_KEY")
        if not key: return []
        candidates = []
        try:
            url = f"https://api.pexels.com/v1/search?query={requests.utils.quote(query)}&per_page=15&orientation=landscape"
            res = session.get(url, headers={"Authorization": key}, timeout=10)
            if res.status_code == 200:
                for v in res.json().get("photos", []):
                    if v.get("width", 0) > v.get("height", 0):
                        img_url = v.get("src", {}).get("large2x") or v.get("src", {}).get("large") or v.get("src", {}).get("original")
                        if img_url:
                            candidates.append({"url": img_url, "title": ""})
        except Exception as e:
            logger.warning(f"Pexels Image API Error: {e}")
        return candidates

    @staticmethod
    def fetch_pixabay_images(query: str) -> List[Dict]:
        key = os.getenv("PIXABAY_API_KEY")
        if not key: return []
        candidates = []
        try:
            url = f"https://pixabay.com/api/?key={key}&q={requests.utils.quote(query)}&image_type=photo&orientation=horizontal&per_page=15"
            res = session.get(url, timeout=10)
            if res.status_code == 200:
                for v in res.json().get("hits", []):
                    img_url = v.get("largeImageURL") or v.get("webformatURL")
                    if img_url:
                        candidates.append({"url": img_url, "title": ""})
        except Exception as e:
            logger.warning(f"Pixabay Image API Error: {e}")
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
                ideal_stock_search_query=str(s_data.get("ideal_stock_search_query", "")),
                b_roll_fallback_query=str(s_data.get("b_roll_fallback_query", ""))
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
# MODULE 7.5: VLM VIDEO RETRIEVAL ORCHESTRATOR (Vision-Language Pipeline)
# ==============================================================================

class VLMEngine:
    _model = None
    _processor = None
    _device = "cpu"
    _loaded = False
    _lock = threading.Lock()
    _hf_version = "unknown"

    @classmethod
    def load(cls):
        if cls._loaded: return
        with cls._lock:
            if cls._loaded: return
            try:
                import torch
                import transformers
                from transformers import CLIPProcessor, CLIPModel
                
                cls._hf_version = transformers.__version__
                logger.info(f"Transformers Version Detected: {cls._hf_version}")
                
                if torch.cuda.is_available(): cls._device = "cuda"
                elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available(): cls._device = "mps"
                else: cls._device = "cpu"
                
                logger.info(f"Loading VLM (CLIPModel) on {cls._device}...")
                cls._model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32").to(cls._device)
                cls._model.eval()
                cls._processor = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")
                cls._loaded = True
            except Exception as e:
                logger.warning(f"VLM load failed ({e}). Reverting to fallback behaviors.")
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
    def evaluate_image(cls, image_path: str, text_prompt: str) -> float:
        if not cls._loaded: cls.load()
        if not cls._loaded: return 1.0

        import torch
        import torch.nn.functional as F
        from PIL import Image

        try:
            img = Image.open(image_path).convert("RGB")
            with torch.no_grad():
                text_inputs = cls._processor(text=[text_prompt], return_tensors="pt", padding=True, truncation=True).to(cls._device)
                text_embeds = F.normalize(cls._extract_valid_embeddings(cls._model.get_text_features(**text_inputs)), p=2, dim=-1)

                i_inputs = cls._processor(images=[img], return_tensors="pt").to(cls._device)
                i_embeds = F.normalize(cls._extract_valid_embeddings(cls._model.get_image_features(**i_inputs)), p=2, dim=-1)

                sim = F.cosine_similarity(i_embeds, text_embeds, dim=-1)
                return float(sim.item())
        except Exception as e:
            logger.error(f"VLM Image evaluate error: {e}")
            return 0.0

    @classmethod
    def evaluate_and_locate(cls, video_path: str, text_prompt: str, threshold: float = 0.22, window_sec: int = 4) -> Tuple[bool, float, float, float]:
        if not cls._loaded: cls.load()
        if not cls._loaded: return True, 0.0, float(window_sec), 1.0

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
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            duration_sec = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps if fps > 0 else 0
            if duration_sec <= 0: return False, 0.0, 0.0, 0.0
            if duration_sec > 120.0: duration_sec = 120.0

            text_embeds = None
            with torch.no_grad():
                text_inputs = cls._processor(text=[text_prompt], return_tensors="pt", padding=True, truncation=True).to(cls._device)
                text_embeds = F.normalize(cls._extract_valid_embeddings(cls._model.get_text_features(**text_inputs)), p=2, dim=-1)
                if text_embeds.shape[0] > 1: text_embeds = text_embeds[0].unsqueeze(0)
                
            fine_frames = []
            fine_times = []
            scene_detected = False

            if CV_AVAILABLE:
                try:
                    video = open_video(video_path)
                    sm = SceneManager()
                    sm.add_detector(ContentDetector(threshold=27.0))
                    sm.detect_scenes(video)
                    scene_list = sm.get_scene_list()
                    video.close()
                    
                    if scene_list:
                        for scene in scene_list:
                            st = scene[0].get_seconds()
                            et = scene[1].get_seconds()
                            if et - st < 1.0: continue
                            mt = st + (et - st) / 2.0
                            cap.set(cv2.CAP_PROP_POS_FRAMES, int(mt * fps))
                            ret, frame = cap.read()
                            if ret:
                                fine_frames.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
                                fine_times.append((st, et, mt))
                        if fine_frames: scene_detected = True
                except Exception as e:
                    logger.debug(f"SceneDetect error: {e}")

            if not scene_detected:
                t = 0.0
                while t < duration_sec:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
                    ret, frame = cap.read()
                    if ret:
                        fine_frames.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
                        et = min(duration_sec, t + window_sec)
                        fine_times.append((t, et, t + (et-t)/2.0))
                    t += 1.0
                    
            if not fine_frames: return False, 0.0, 0.0, 0.0

            bsz = 16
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
                        i_embeds = F.normalize(cls._extract_valid_embeddings(cls._model.get_image_features(**i_inputs)), p=2, dim=-1)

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
            
            if not cos_sim_fine: return False, 0.0, 0.0, 0.0

            best_fine_idx = max(range(len(cos_sim_fine)), key=cos_sim_fine.__getitem__)
            peak_score = cos_sim_fine[best_fine_idx]
            
            start_t, end_t, _ = fine_times[best_fine_idx]

            start_t = max(0.0, start_t)
            end_t = min(duration_sec, end_t)
            
            if end_t <= start_t:
                return False, 0.0, 0.0, 0.0
                
            if end_t - start_t < 1.0:
                end_t = min(duration_sec, start_t + 2.0)
                if end_t - start_t < 1.0:
                    start_t = max(0.0, end_t - 2.0)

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
    def compute_text_overlap(cls, query: str, text: str) -> float:
        q_words = set(re.findall(r'\w+', query.lower()))
        t_words = set(re.findall(r'\w+', text.lower()))
        if not q_words: return 0.0
        return len(q_words & t_words) / len(q_words)

    @staticmethod
    def rank_candidates(query: str, videos: List[Dict]) -> List[Dict]:
        for v in videos:
            combined_text = f"{v.get('title', '')} {v.get('description', '')} {v.get('tags', '')}".strip().lower()
            
            vlm_sim = 0.0
            if VLMEngine._loaded:
                vlm_sim = VLMEngine.compute_text_similarity(query, combined_text)
                
            text_overlap = SemanticRanker.compute_text_overlap(query, combined_text)
            sem_score = max(vlm_sim, text_overlap)
            
            res = max(v.get("width", 0), v.get("height", 0))
            if res >= 2160: res_score = 1.0
            elif res >= 1080: res_score = 0.8
            elif res >= 720: res_score = 0.5
            else: res_score = 0.2
            
            duration = v.get("duration", 0)
            if 10 <= duration <= 60: dur_score = 1.0
            elif 5 <= duration < 10 or 60 < duration <= 120: dur_score = 0.7
            else: dur_score = 0.3
            
            w = max(v.get("width", 1), 1)
            h = max(v.get("height", 1), 1)
            aspect_ratio = w / h
            ar_penalty = max(0.0, 1.0 - abs(aspect_ratio - 1.777))
            
            pop_score = min(1.0, v.get("views", 0) / 100000.0)
            
            v["final_score"] = (0.50 * sem_score) + (0.15 * res_score) + (0.15 * dur_score) + (0.10 * ar_penalty) + (0.10 * pop_score)
                
        return sorted(videos, key=lambda x: x.get("final_score", 0.0), reverse=True)

class VLMImageRetrievalOrchestrator:
    @staticmethod
    def _download_image(url: str) -> Optional[str]:
        try:
            temp_path = os.path.join(tempfile.gettempdir(), f"vlm_img_{uuid.uuid4().hex[:8]}.jpg")
            start_t = time.time()
            with session.get(url, stream=True, timeout=10) as r:
                r.raise_for_status()
                with open(temp_path, 'wb') as f:
                    for chunk in r.iter_content(chunk_size=8192):
                        if time.time() - start_t > 30:
                            raise TimeoutError("Image download timed out")
                        if chunk: f.write(chunk)
            return temp_path if os.path.getsize(temp_path) > 0 else None
        except Exception:
            return None

    @staticmethod
    def retrieve_image(vag: VisualAssetGraphNode, s2_node: SceneMemory, global_subject: str, providers_to_try: List[str]) -> Tuple[str, str]:
        best_score = -1.0
        best_img_path = ""
        best_query = ""
        eval_text = f"Script: {s2_node.script_text}. Visual: {vag.primary_entity}. Action: {', '.join(vag.visible_actions)}."

        for stage in range(1, 7):
            global_pool = []
            for primary_provider in providers_to_try:
                queries = HierarchicalQueryEngine.generate_queries(vag, global_subject, primary_provider).get(stage, [])
                for query in queries:
                    logger.info(f"[{primary_provider}] VLM Image Search Stage {stage} | Query: '{query}'")
                    candidates = []
                    
                    if primary_provider in ["NASA", "NOAA", "USGS", "ESA"]:
                        candidates = APIFetchers.fetch_institutional_images(query, primary_provider)
                    elif primary_provider == "Pexels":
                        candidates = APIFetchers.fetch_pexels_images(query)
                    elif primary_provider == "Pixabay":
                        candidates = APIFetchers.fetch_pixabay_images(query)
                    
                    if not candidates: continue

                    for c in candidates:
                        c['query_src'] = query
                        c['provider_src'] = primary_provider
                        global_pool.append(c)

            if not global_pool: continue

            unique_cands = {c['url']: c for c in global_pool}.values()
            
            for cand in list(unique_cands)[:5]:
                temp_img = VLMImageRetrievalOrchestrator._download_image(cand["url"])
                if not temp_img: continue

                score = VLMEngine.evaluate_image(temp_img, eval_text)
                if score > best_score:
                    best_score = score
                    best_query = cand['query_src']
                    if best_img_path and best_img_path != temp_img and os.path.exists(best_img_path):
                        try: os.remove(best_img_path)
                        except OSError: pass
                    best_img_path = temp_img
                else:
                    try: os.remove(temp_img)
                    except OSError: pass
                    
            if best_score >= 0.22:
                logger.info(f"Image Match! Score: {best_score:.2f}")
                return best_query, best_img_path
                            
        if best_img_path and best_score > 0.0:
            logger.info(f"[FALLBACK] Using best image overall (Score: {best_score:.2f})")
            return best_query, best_img_path

        return "", ""

class VLMVideoRetrievalOrchestrator:
    @staticmethod
    def _download_lazy(url: str) -> Optional[str]:
        temp_path = os.path.join(tempfile.gettempdir(), f"vlm_raw_{uuid.uuid4().hex[:8]}.mp4")
        try:
            with session.get(url, stream=True, timeout=20) as r:
                r.raise_for_status()
                start_t = time.time()
                with open(temp_path, 'wb') as f:
                    for chunk in r.iter_content(chunk_size=1048576): 
                        if time.time() - start_t > 180:
                            raise TimeoutError("Stream download timed out")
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
    def _extract_segment(video_path: str, start_t: float, end_t: float) -> Optional[str]:
        if not os.path.exists(video_path) or os.path.getsize(video_path) == 0:
            logger.error("FFmpeg Input Corrupted or Empty.")
            return None
            
        if end_t <= start_t:
            logger.error(f"FFmpeg Invalid Range: {start_t}s to {end_t}s")
            return None
            
        output_path = os.path.join(tempfile.gettempdir(), f"vlm_clip_{uuid.uuid4().hex[:8]}.mp4")
        
        cmd = [
            "ffmpeg", "-y", "-ss", f"{start_t:.3f}", "-i", video_path,
            "-t", f"{end_t - start_t:.3f}",
            "-vf", "split[original][copy];[copy]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=15:1[blurred];[original]scale=1080:1920:force_original_aspect_ratio=decrease[scaled];[blurred][scaled]overlay=(W-w)/2:(H-h)/2",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
            "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart", output_path
        ]
        
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ACTIVE_PROCESSES.append(proc)
        try:
            proc.communicate(timeout=120)
            if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
                return output_path
            return None
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            logger.error("FFmpeg extraction timed out.")
            return None
        except Exception as e:
            logger.error(f"FFmpeg extraction failed: {e}")
            return None
        finally:
            if proc in ACTIVE_PROCESSES: ACTIVE_PROCESSES.remove(proc)

    @staticmethod
    def retrieve_clip(vag: VisualAssetGraphNode, s2_node: SceneMemory, global_subject: str, providers_to_try: List[str]) -> Tuple[str, str, str, float]:
        best_overall_score = -1.0
        best_overall_path = ""
        best_overall_start = 0.0
        best_overall_end = 0.0
        best_overall_query = ""

        eval_text = f"Script: {s2_node.script_text}. Visual: {vag.primary_entity}. Action: {', '.join(vag.visible_actions)}."
        
        for stage in range(1, 7):
            global_pool = []
            for primary_provider in providers_to_try:
                queries = HierarchicalQueryEngine.generate_queries(vag, global_subject, primary_provider).get(stage, [])
                for query in queries:
                    logger.info(f"[{primary_provider}] Search Stage {stage} | Query: '{query}'")
                    if primary_provider in ["NASA", "NOAA", "USGS", "ESA"]: cands = APIFetchers.fetch_institutional(query, primary_provider)
                    elif primary_provider == "Pexels": cands = APIFetchers.fetch_pexels(query) 
                    elif primary_provider == "Coverr": cands = APIFetchers.fetch_coverr(query) 
                    elif primary_provider == "Pixabay": cands = APIFetchers.fetch_pixabay(query)
                    else: cands = []
                    
                    for c in cands:
                        c['provider_src'] = primary_provider
                        c['query_src'] = query
                        global_pool.append(c)
            
            if not global_pool: continue
            
            unique_cands = {}
            for c in global_pool:
                url_key = str(c['url'])
                if url_key not in unique_cands: unique_cands[url_key] = c
                
            pool = list(unique_cands.values())
            ranked = SemanticRanker.rank_candidates(eval_text, pool)
            
            for cand in ranked[:8]:
                provider = cand['provider_src']
                q = cand['query_src']
                logger.info(f"[{provider}] Evaluating | Score: {cand.get('final_score', 0.0):.2f}")
                
                temp_vid = VLMVideoRetrievalOrchestrator._download_lazy(cand["url"][0] if isinstance(cand["url"], list) else cand["url"])
                if not temp_vid: continue
                
                passed, start_t, end_t, score = VLMEngine.evaluate_and_locate(temp_vid, eval_text)
                
                if score > best_overall_score and (end_t > start_t):
                    best_overall_score = score
                    best_overall_start = start_t
                    best_overall_end = end_t
                    best_overall_query = q
                    
                    if best_overall_path and best_overall_path != temp_vid and os.path.exists(best_overall_path):
                        try: os.remove(best_overall_path) 
                        except OSError: pass
                    best_overall_path = temp_vid
                else:
                    if temp_vid != best_overall_path:
                        try: os.remove(temp_vid) 
                        except OSError: pass
            
            if best_overall_score >= 0.22:
                logger.info(f"Match found in Stage {stage} with score {best_overall_score:.2f}")
                break

        if best_overall_path and best_overall_score > 0.0:
            logger.info(f"[FALLBACK/SUCCESS] Using best candidate overall (Score: {best_overall_score:.2f})")
            final_path = VLMVideoRetrievalOrchestrator._extract_segment(best_overall_path, best_overall_start, best_overall_end)
            if final_path:
                return best_overall_query, final_path, best_overall_path, best_overall_end

        return "", "", "", 0.0

# ==============================================================================
# MODULE 7: EGRESS ADAPTER (Interface Layer)
# ==============================================================================

class LegacyCompatibilityAdapter:
    @staticmethod
    def _apply_failsafe_query(global_subject: str, domain: str, provider: str = "Pexels") -> str:
        query = f"{global_subject} background"
        return f"{query}".strip()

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
        
        raw_videos_to_cleanup = set()
        previous_raw_video = ""
        previous_end_t = 0.0
        
        for i, s2_node in enumerate(scenes):
            vag = retrieval_data[i] if i < len(retrieval_data) else None
            final_query = ""
            local_filepath = ""
            
            if vag:
                plan = ppe.generate_provider_plan(s2_node.scene_id, domain, vag.primary_entity)
                
                providers_to_try = []
                for p_list in [plan.tier_1_parallel, plan.tier_2_fallback]:
                    for p in p_list:
                        if p not in providers_to_try:
                            providers_to_try.append(p)
                if not providers_to_try:
                    providers_to_try = ["Pexels", "Pixabay"]
                    
                valid_providers = [p for p in providers_to_try if ppe.get_provider_capability(p) and p in ["NASA", "NOAA", "USGS", "ESA", "Coverr", "Pexels", "Pixabay"]]
                
                if valid_providers:
                    q, path, raw_vid, end_t = VLMVideoRetrievalOrchestrator.retrieve_clip(vag, s2_node, global_subject, valid_providers)
                    if path:
                        final_query = q
                        local_filepath = path
                        previous_raw_video = raw_vid
                        previous_end_t = end_t
                        if raw_vid: raw_videos_to_cleanup.add(raw_vid)
                            
                if not local_filepath and previous_raw_video and os.path.exists(previous_raw_video):
                    logger.info(f"[FALLBACK] VLM failed for Scene {i+1}. Attempting to extract continuation from previous scene.")
                    try:
                        cap = cv2.VideoCapture(previous_raw_video)
                        fps = cap.get(cv2.CAP_PROP_FPS)
                        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
                        cap.release()
                        dur_sec = frame_count / fps if fps > 0 else 0
                        
                        needed_duration = 3.5
                        if dur_sec - previous_end_t >= needed_duration:
                            c_start = previous_end_t
                            c_end = min(dur_sec, previous_end_t + 5.0)
                            c_path = VLMVideoRetrievalOrchestrator._extract_segment(previous_raw_video, c_start, c_end)
                            if c_path:
                                final_query = f"{global_subject} (continuation clip)"
                                local_filepath = c_path
                                previous_end_t = c_end
                                logger.info(f"[SUCCESS] Scene {i+1} fulfilled using continuation ({c_start:.1f}s - {c_end:.1f}s).")
                    except Exception as e:
                        logger.warning(f"Continuation fallback failed: {e}")

                if not local_filepath:
                    logger.warning(f"[FALLBACK] No suitable videos found for Scene {i+1}. Attempting Image Fallback.")
                    q_img, path_img = VLMImageRetrievalOrchestrator.retrieve_image(vag, s2_node, global_subject, valid_providers)
                    if path_img:
                        final_query = q_img
                        local_filepath = path_img
                        previous_raw_video = ""
                        previous_end_t = 0.0

                if not final_query:
                    fallback_provider = valid_providers[0] if valid_providers else "Pexels"
                    pcm = ppe.get_provider_capability(fallback_provider)
                    if pcm:
                        final_query = f"{global_subject}"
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

        for rv in raw_videos_to_cleanup:
            try: os.remove(rv) 
            except OSError: pass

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

def generate_unified_content(posted_links: List[str]) -> Tuple[Dict[str, str], Dict[str, Any]]:
    posted_set = set(posted_links)
    candidates = []
    
    tasks = []
    for category, urls in SCIENCE_FEEDS_BY_CATEGORY.items():
        for url in urls:
            tasks.append((url, category))
            
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(fetch_feed_with_category, url, cat) for url, cat in tasks]
        for future in concurrent.futures.as_completed(futures, timeout=60):
            try:
                entries = future.result()
                for e in entries:
                    if e['link'] not in posted_set:
                        candidates.append(e)
            except Exception as exc:
                logger.debug(f"Feed fetch generated an exception: {exc}")
                    
    if not candidates: 
        return FALLBACK_ARTICLE, FALLBACK_SCRIPT
        
    unique_candidates = []
    for cand in candidates:
        if not SemanticMemory.is_duplicate(cand['summary'], threshold=0.85):
            unique_candidates.append(cand)
            
    if not unique_candidates:
        unique_candidates = candidates
        
    random.shuffle(unique_candidates)
    unique_candidates = unique_candidates[:15] 
    
    analytics_dict = NetworkClient.get_youtube_growth_analytics()
    recent_categories = get_recent_categories()
    
    try:
        entity_graph = AgentWorkflows.run_knowledge_agent(unique_candidates, analytics_dict, recent_categories)
        if not entity_graph:
            return unique_candidates[0], FALLBACK_SCRIPT
            
        sel_idx = entity_graph.selected_index
        if 0 <= sel_idx < len(unique_candidates):
            selected_article = unique_candidates[sel_idx]
        else:
            selected_article = unique_candidates[0]
            
        save_used_category(entity_graph.scientific_domain)
        SemanticMemory.add_topic(selected_article['summary'])
        
        script_lines = AgentWorkflows.run_scriptwriter_agent(selected_article, entity_graph)
        if not script_lines:
            return selected_article, FALLBACK_SCRIPT
        
        scenes = AgentWorkflows.run_scenegraph_agent(script_lines, entity_graph)
        if not scenes:
            return selected_article, FALLBACK_SCRIPT
            
        script_full = " ".join([s.script_text for s in scenes])
        
        retrieval_vags = AgentWorkflows.run_retrieval_agent(scenes, entity_graph.global_visual_ontology, entity_graph.global_subject)
        
        metadata = AgentWorkflows.run_metadata_agent(selected_article['title'], script_full)
        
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
