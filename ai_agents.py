# ==============================================================================
# PRO CONTENT CREATOR ENGINE - AI AGENTS MICROSERVICE
# ELITE ENTERPRISE V87.5 - CINEMATIC SCENEGRAPH & ROBUST VLM PIPELINE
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
import math
from collections import Counter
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

try:
    from config import SCIENCE_FEEDS_BY_CATEGORY
except ImportError:
    SCIENCE_FEEDS_BY_CATEGORY = {
        "space_physics": ["https://phys.org/rss-feed/space-news/astronomy/"],
        "biology_nature": ["https://phys.org/rss-feed/biology-news/"],
        "earth_climate": ["https://phys.org/rss-feed/earth-news/"],
        "technology_robotics": ["https://phys.org/rss-feed/technology-news/engineering/"],
        "human_body_health": ["https://medicalxpress.com/rss-feed/"]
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
                        if saved.get("date") == today: usage = saved
                except: pass 
            if usage["calls"] >= MAX_DAILY_CALLS: sys.exit(0)
            usage["calls"] += 1
            try:
                fd, temp_path = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(USAGE_FILE)))
                with os.fdopen(fd, 'w', encoding="utf-8") as f:
                    json.dump(usage, f)
                os.replace(temp_path, USAGE_FILE)
            except: pass

    @staticmethod
    def wait_for_rate_limit() -> None:
        global LAST_CALL_TIME
        with API_ROUTER_LOCK:
            now = time.time()
            elapsed = now - LAST_CALL_TIME
            if elapsed < 6.5: time.sleep(6.5 - elapsed)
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
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:123.0) Gecko/20100101 Firefox/123.0"
]

session = requests.Session()
session.headers.update({
    "User-Agent": random.choice(USER_AGENTS),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive"
})
_retries = Retry(total=4, backoff_factor=1.0, status_forcelist=[429, 500, 502, 503, 504])
session.mount('https://', HTTPAdapter(pool_connections=20, pool_maxsize=20, max_retries=_retries))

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
                    valid_entries.append({"title": e.title, "link": e.link, "summary": clean_summary[:800]})
            return valid_entries
        except: return []

    @staticmethod
    def ask_llm_with_retry(prompt_text: str, agent_name: str, expect_json: bool = True) -> Optional[str]:
        UsageTracker.check_daily_limit()
        UsageTracker.wait_for_rate_limit()
        
        prompt_size = len(prompt_text)
        if prompt_size > 25000: prompt_text = prompt_text[:25000] + "\n[CONTENT TRUNCATED]"
        start_time = time.time()

        def log_telemetry(provider: str, model: str, completion_size: int, status: str, retries: int):
            latency_ms = int((time.time() - start_time) * 1000)
            telemetry = {"event": "AI_Inference_Telemetry", "agent": agent_name, "provider": provider, "model": model, "latency_ms": latency_ms, "retries": retries, "token_estimate": (prompt_size + completion_size) // 4, "status": status}
            logger.info(json.dumps(telemetry))

        if GITHUB_TOKEN:
            github_url = "https://models.inference.ai.azure.com/chat/completions"
            headers = {"Content-Type": "application/json", "Authorization": f"Bearer {GITHUB_TOKEN}"}
            payload = {"model": "gpt-4o", "messages": [{"role": "user", "content": prompt_text}], "temperature": 0.7}
            if expect_json: payload["response_format"] = {"type": "json_object"}
                
            for attempt in range(2):
                try:
                    res = session.post(github_url, headers=headers, json=payload, timeout=45)
                    if res.status_code == 200:
                        content = res.json()['choices'][0]['message']['content'].strip()
                        if expect_json:
                            if ValidationEngine.parse_native_json(content):
                                log_telemetry("Azure GitHub", "gpt-4o", len(content), "200 OK", attempt)
                                return content
                            else:
                                logger.warning(f"Malformed JSON from {agent_name}. Engaging repair prompt.")
                                payload["messages"] = [
                                    {"role": "user", "content": prompt_text},
                                    {"role": "assistant", "content": content},
                                    {"role": "user", "content": "Your previous response was invalid JSON. Repair it and return ONLY valid JSON structure."}
                                ]
                                continue
                        else:
                            log_telemetry("Azure GitHub", "gpt-4o", len(content), "200 OK", attempt)
                            return content
                    elif res.status_code == 429: time.sleep(5)
                except: time.sleep(3)

        if client:
            model_name = "gemini-3.5-flash"
            config = types.GenerateContentConfig(temperature=0.7, response_mime_type="application/json" if expect_json else "text/plain")
            for attempt in range(2):
                try:
                    response = client.models.generate_content(model=model_name, contents=prompt_text, config=config)
                    if response and response.text:
                        content = response.text.strip()
                        if expect_json and not ValidationEngine.parse_native_json(content): continue
                        log_telemetry("Google", model_name, len(content), "200 OK", attempt)
                        return content
                except Exception as e:
                    if "429" in str(e):
                        time.sleep(5)
                        model_name = "gemini-3.1-flash-lite"
        return None

# ==============================================================================
# MODULE 4: VALIDATION ENGINE
# ==============================================================================

class ValidationEngine:
    @staticmethod
    def parse_native_json(raw_text: Optional[str]) -> Optional[Dict[str, Any]]:
        if not raw_text: return None
        cleaned = raw_text.strip()
        match = re.search(r'```json\s*(.*?)\s*```', cleaned, re.DOTALL | re.IGNORECASE)
        if match: cleaned = match.group(1).strip()
        else:
            match = re.search(r'```\s*(.*?)\s*```', cleaned, re.DOTALL)
            if match: cleaned = match.group(1).strip()
        if not cleaned.startswith("{") and "{" in cleaned: cleaned = cleaned[cleaned.find("{") : cleaned.rfind("}") + 1]
        try: return json.loads(cleaned)
        except json.JSONDecodeError:
            if cleaned.count("[") > cleaned.count("]"): cleaned += "]"
            if cleaned.count("{") > cleaned.count("}"): cleaned += "}"
            try: return json.loads(cleaned)
            except: return None

    @staticmethod
    def sanitize_abstract_words(text: str) -> str:
        if not text: return ""
        text = re.sub(r'[^\w\s-]', '', str(text))
        banned = {"beautiful", "scary", "terrifying", "discovery", "amazing", "truth", "mysterious", "secret", "incredible", "fascinating", "shocking", "concept", "theory", "illustration", "abstract", "3d", "animation", "render"}
        return " ".join([w for w in text.lower().split() if w not in banned])

# ==============================================================================
# MODULE 5: DETERMINISTIC ENGINES (Search & Retrieval)
# ==============================================================================

class ProviderPlanningEngine:
    def __init__(self) -> None:
        pass

class HierarchicalQueryEngine:
    @staticmethod
    def generate_queries(vag: VisualAssetGraphNode, global_subject: str, provider: str = "") -> Dict[int, List[str]]:
        subj = ValidationEngine.sanitize_abstract_words(vag.primary_entity) or ValidationEngine.sanitize_abstract_words(global_subject)
        actions = [ValidationEngine.sanitize_abstract_words(a) for a in vag.visible_actions if a]
        env = ValidationEngine.sanitize_abstract_words(vag.environment)
        secs = [ValidationEngine.sanitize_abstract_words(e) for e in vag.secondary_entities if e]
        search_tags = [ValidationEngine.sanitize_abstract_words(t) for t in vag.search_tags if t]
        
        # NOAA, Coverr, Pexels, Pixabay ALL utilize exact same short queries (max 2 words)
        is_inst = provider.upper() in ["NASA", "USGS", "ESA"]
        max_words = 4 if is_inst else 2
        
        stages = {1: [], 2: [], 3: [], 4: [], 5: [], 6: []}
        act_str = actions[0] if actions else ""
        
        # Stage 1: Full Context
        if act_str and env: stages[1].append(f"{subj} {act_str} {env}")
        elif act_str: stages[1].append(f"{subj} {act_str}")
        if search_tags: stages[1].append(search_tags[0])
            
        # Stage 2: Remove Action
        if env: stages[2].append(f"{subj} {env}")
        if secs: stages[2].append(f"{subj} {secs[0]}")
            
        # Stage 3: Subject Only
        stages[3].append(subj)
        
        # Stage 4: Global Subject
        stages[4].append(ValidationEngine.sanitize_abstract_words(global_subject))
        
        # Stage 5: Environment Only
        if env: stages[5].append(env)
            
        # Stage 6: Scientific Category Fallback
        stages[6].append("science")
        stages[6].append("nature")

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
                        "width": 1920, "height": 1080, "duration": 30.0
                    })
        except: pass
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
                            "tags": "", "description": v.get("user", {}).get("name", ""),
                            "width": v.get("width", 0), "height": v.get("height", 0),
                            "duration": v.get("duration", 0), "views": 0 
                        })
        except: pass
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
                    urls = []
                    if large_vid.get("url"): urls.append(large_vid["url"])
                    if v.get("videos", {}).get("medium", {}).get("url"): urls.append(v["videos"]["medium"]["url"])
                    if urls:
                        candidates.append({
                            "url": urls, "title": "", "tags": v.get("tags", ""), "description": "",
                            "width": large_vid.get("width", 0), "height": large_vid.get("height", 0),
                            "duration": v.get("duration", 0), "views": v.get("views", 0)
                        })
        except: pass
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
                            "url": [mp4_url], "title": v.get("title", ""), "tags": "", 
                            "description": v.get("description", ""),
                            "width": 1920, "height": 1080, "duration": v.get("duration", 15), "views": v.get("views", 0)
                        })
        except: pass
        return candidates

class BM25Scorer:
    def __init__(self, corpus: List[str]):
        self.corpus_size = len(corpus)
        self.avgdl = sum(len(doc.split()) for doc in corpus) / max(self.corpus_size, 1)
        self.doc_freqs = []
        self.idf = {}
        self.doc_len = []
        self.k1 = 1.5
        self.b = 0.75
        for doc in corpus:
            words = doc.split()
            self.doc_len.append(len(words))
            freqs = Counter(words)
            self.doc_freqs.append(freqs)
            for word in freqs.keys():
                self.idf[word] = self.idf.get(word, 0) + 1
        for word, freq in self.idf.items():
            self.idf[word] = math.log(1 + (self.corpus_size - freq + 0.5) / (freq + 0.5))

    def get_score(self, query: str, index: int) -> float:
        score = 0.0
        doc_len = self.doc_len[index]
        freqs = self.doc_freqs[index]
        for word in query.split():
            if word not in freqs: continue
            tf = freqs[word]
            numerator = self.idf.get(word, 0) * tf * (self.k1 + 1)
            denominator = tf + self.k1 * (1 - self.b + self.b * doc_len / max(self.avgdl, 1))
            score += numerator / denominator
        return score

class SemanticRanker:
    @staticmethod
    def rank_candidates(query: str, eval_text: str, videos: List[Dict]) -> List[Dict]:
        if not videos: return []
        
        corpus = [f"{v.get('title', '')} {v.get('description', '')} {v.get('tags', '')}".lower() for v in videos]
        bm25 = BM25Scorer(corpus)
        
        for idx, v in enumerate(videos):
            combined_text = corpus[idx]
            
            # Semantic BM25 text fallback
            sem_score = bm25.get_score(eval_text.lower(), idx)
            # Normalize BM25 loosely
            sem_score = min(1.0, sem_score / 10.0) 
            
            # Quality Filtering: Width > Height (Landscape Only)
            w = max(v.get("width", 1), 1)
            h = max(v.get("height", 1), 1)
            if w <= h:
                v["final_score"] = -1.0 # Reject portrait
                continue
                
            res_score = 1.0 if w >= 2160 else (0.8 if w >= 1080 else (0.5 if w >= 720 else 0.2))
            
            duration = v.get("duration", 0)
            dur_score = 1.0 if 5 <= duration <= 60 else (0.7 if 60 < duration <= 120 else 0.3)
            
            v["final_score"] = (0.50 * sem_score) + (0.30 * res_score) + (0.20 * dur_score)
                
        # Filter rejected and sort
        valid_videos = [v for v in videos if v["final_score"] > 0]
        return sorted(valid_videos, key=lambda x: x.get("final_score", 0.0), reverse=True)

# ==============================================================================
# MODULE 6: AGENTIC WORKFLOWS (Interface Layer)
# ==============================================================================

class AgentWorkflows:
    @staticmethod
    def run_knowledge_agent(candidates: List[Dict], analytics: Dict[str, str], recent_categories: List[str]) -> Optional[EntityGraph]:
        formatted_cands = "".join([f"[{i}] [{c.get('category', 'general')}] {c['title']} - {c['summary'][:150]}...\n" for i, c in enumerate(candidates)])
        exclusion_str = ", ".join(recent_categories) if recent_categories else "None"
        prompt = f"""You are a Senior Archival Producer.
Select the article with the highest probability of existing in standard stock databases.
Candidates:
{formatted_cands}

<STRICT_ROTATION_RULES>
You are FORBIDDEN from selecting an article belonging to these recently used categories: [{exclusion_str}].
You MUST choose an article from a category not in that list.
</STRICT_ROTATION_RULES>

<OUTPUT_SCHEMA>
{{
  "visual_justification": "Why this article has abundant physical b-roll.",
  "selected_index": 0,
  "scientific_domain": "The category of the chosen article",
  "global_subject": "core physical noun",
  "viral_angle": "The core hook, phrased visually",
  "global_visual_ontology": "Strict rules for lighting, scale, and composition."
}}
</OUTPUT_SCHEMA>"""
        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Knowledge Agent"))
        if not raw_json or 'selected_index' not in raw_json: return None
        return EntityGraph(
            selected_index=int(raw_json.get('selected_index', 0)),
            global_subject=str(raw_json.get('global_subject', 'Science')),
            scientific_domain=str(raw_json.get('scientific_domain', 'general')).lower(),
            viral_angle=str(raw_json.get('viral_angle', 'Science.')),
            global_visual_ontology=str(raw_json.get('global_visual_ontology', 'Cinematic.'))
        )

    @staticmethod
    def run_scriptwriter_agent(article: Dict, graph: EntityGraph) -> List[str]:
        prompt = f"""Write a YouTube Shorts narration (7-9 short sentences) for:
Title: {article['title']}
Summary: {article['summary']}
Global Subject: {graph.global_subject}
<OUTPUT_SCHEMA>
{{"script_lines":["Sentence 1.", "Sentence 2."]}}
</OUTPUT_SCHEMA>"""
        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Scriptwriter Agent"))
        if raw_json and 'script_lines' in raw_json: return [str(line) for line in raw_json['script_lines']]
        return []

    @staticmethod
    def run_scenegraph_agent(script_lines: List[str], graph: EntityGraph) -> List[SceneMemory]:
        prompt = f"""For EVERY narration sentence determine the ONE real stock footage event.
Global Subject: {graph.global_subject}
Narration: {json.dumps(script_lines)}
<OUTPUT_SCHEMA>
{{"scenes":[{{"primary_visual_subject":"noun", "visual_scale":"medium"}}]}}
</OUTPUT_SCHEMA>"""
        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Scene Graph Agent"))
        scenes = []
        if raw_json and 'scenes' in raw_json:
            for i, line in enumerate(script_lines):
                s_data = raw_json['scenes'][i] if i < len(raw_json['scenes']) else {}
                scenes.append(SceneMemory(
                    scene_id=i + 1, script_text=str(line), 
                    primary_visual_subject=str(s_data.get("primary_visual_subject", graph.global_subject)),
                    visual_scale=str(s_data.get("visual_scale", "medium")),
                    previous_subject="none"
                ))
        return scenes

    @staticmethod
    def run_retrieval_agent(scenes: List[SceneMemory], ontology: str, global_subj: str) -> List[VisualAssetGraphNode]:
        minified = json.dumps([{"id": s.scene_id, "text": s.script_text} for s in scenes])
        prompt = f"""Translate scenes into a Visual Asset Graph.
Scenes: {minified}
<OUTPUT_SCHEMA>
{{"visual_asset_graph":[{{"scene_id":1, "primary_entity":"noun", "visible_actions":["action"], "environment":"env", "search_tags":["tag"]}}]}}
</OUTPUT_SCHEMA>"""
        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Retrieval Agent"))
        facets = []
        if raw_json and 'visual_asset_graph' in raw_json:
            for node in raw_json['visual_asset_graph']:
                val = ValidationEngine.validate_vag_node(node, global_subj)
                facets.append(VisualAssetGraphNode(
                    scene_id=int(val.get("scene_id", 0)),
                    primary_entity=str(val.get("primary_entity", "")),
                    secondary_entities=val.get("secondary_entities", []),
                    visible_actions=val.get("visible_actions", []),
                    relationships="", environment=str(val.get("environment", "")),
                    camera_intent="", shot_type="", search_tags=val.get("search_tags", []),
                    scientific_tags=[], commercial_tags=[], provider_hints=[], priority=100, confidence=0.9
                ))
        return facets

    @staticmethod
    def run_metadata_agent(title: str, script_full: str) -> RetrievalMetadata:
        prompt = f"""Produce metadata for this short: {title}\n<OUTPUT_SCHEMA>{{"youtube_title":"Title #shorts", "caption":"Caption #shorts", "youtube_tags":["tag1"]}}</OUTPUT_SCHEMA>"""
        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Metadata Agent"))
        if not raw_json: return RetrievalMetadata("Science #shorts", "#science #shorts", ["science"])
        return RetrievalMetadata(str(raw_json.get("youtube_title", "Science #shorts")), str(raw_json.get("caption", "#science")), raw_json.get("youtube_tags", ["science"]))

# ==============================================================================
# MODULE 7.5: VLM VIDEO RETRIEVAL ORCHESTRATOR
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
                import transformers
                from transformers import CLIPProcessor, CLIPModel
                if torch.cuda.is_available(): cls._device = "cuda"
                elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available(): cls._device = "mps"
                else: cls._device = "cpu"
                logger.info(f"Loading VLM on {cls._device}...")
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
        if hasattr(raw_output, "text_embeds"): embeds = raw_output.text_embeds
        elif hasattr(raw_output, "image_embeds"): embeds = raw_output.image_embeds
        if embeds.dim() == 1: embeds = embeds.unsqueeze(0)
        return embeds

    @classmethod
    def evaluate_image_obj(cls, img, text_prompt: str) -> float:
        if not cls._loaded: cls.load()
        if not cls._loaded: return 1.0 # bypass if model fails
        import torch
        import torch.nn.functional as F
        try:
            with torch.no_grad():
                text_inputs = cls._processor(text=[text_prompt], return_tensors="pt", padding=True, truncation=True).to(cls._device)
                text_embeds = F.normalize(cls._extract_valid_embeddings(cls._model.get_text_features(**text_inputs)), p=2, dim=-1)
                i_inputs = cls._processor(images=[img], return_tensors="pt").to(cls._device)
                i_embeds = F.normalize(cls._extract_valid_embeddings(cls._model.get_image_features(**i_inputs)), p=2, dim=-1)
                return float(F.cosine_similarity(i_embeds, text_embeds, dim=-1).item())
        except Exception: return 0.0

class VLMVideoRetrievalOrchestrator:
    @staticmethod
    def _download_sequential(urls: Any) -> Optional[str]:
        """Strictly sequential download. No parallel requests to protect rate limits and prevent file corruption."""
        if isinstance(urls, str): urls = [urls]
        temp_path = os.path.join(tempfile.gettempdir(), f"vlm_raw_{uuid.uuid4().hex[:8]}.mp4")
        
        for url in urls:
            try:
                start_t = time.time()
                with session.get(url, stream=True, timeout=15) as r:
                    r.raise_for_status()
                    with open(temp_path, 'wb') as f:
                        for chunk in r.iter_content(chunk_size=131072):
                            if time.time() - start_t > 120:
                                raise TimeoutError("Sequential download timed out")
                            if chunk: f.write(chunk)
                if os.path.exists(temp_path) and os.path.getsize(temp_path) > 0:
                    return temp_path
            except Exception as e:
                logger.warning(f"Download failed: {str(e)[:100]}")
                if os.path.exists(temp_path):
                    try: os.remove(temp_path)
                    except: pass
                continue 
        return None

    @staticmethod
    def _extract_segment(video_path: str, start_t: float, end_t: float) -> Optional[str]:
        if not os.path.exists(video_path) or os.path.getsize(video_path) == 0:
            return None
            
        output_path = os.path.join(tempfile.gettempdir(), f"vlm_clip_{uuid.uuid4().hex[:8]}.mp4")
        
        # Uncropped 16:9 composition centered inside 9:16 canvas with blurred background fill
        filter_complex = "[0:v]split[original][copy];[copy]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=15:1[blurred];[original]scale=1080:1920:force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2[scaled];[blurred][scaled]overlay=(W-w)/2:(H-h)/2"
        
        cmd = [
            "ffmpeg", "-y", "-ss", f"{start_t:.3f}", "-i", video_path,
            "-t", f"{max(end_t - start_t, 1.0):.3f}",
            "-filter_complex", filter_complex,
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
        except Exception as e:
            logger.error(f"FFmpeg extraction failed: {e}")
            return None
        finally:
            if proc in ACTIVE_PROCESSES: ACTIVE_PROCESSES.remove(proc)

    @staticmethod
    def evaluate_and_locate(video_path: str, eval_text: str) -> Tuple[bool, float, float, float]:
        if not CV_AVAILABLE: return True, 0.0, 4.0, 1.0

        import cv2
        from PIL import Image

        cap = None
        try:
            cap = cv2.VideoCapture(video_path)
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            duration_sec = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps if fps > 0 else 0
            if duration_sec <= 0: return False, 0.0, 0.0, 0.0
            
            # Extract scene boundaries First
            video = open_video(video_path)
            sm = SceneManager()
            sm.add_detector(ContentDetector(threshold=27.0))
            sm.detect_scenes(video)
            detected_scenes = sm.get_scene_list()
            video.close()
            
            scenes = []
            if not detected_scenes:
                scenes = [(0.0, min(duration_sec, 10.0))]
            else:
                scenes = [(s[0].get_seconds(), s[1].get_seconds()) for s in detected_scenes]

            best_score = -1.0
            best_start = 0.0
            best_end = 0.0
            
            for st, et in scenes:
                if et - st < 1.0: continue
                mid_t = st + (et - st) / 2.0
                
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(mid_t * fps))
                ret, frame = cap.read()
                if not ret: continue
                
                # Active Masking: Reject heavy text overlays
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                grad_x = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
                abs_grad_x = cv2.convertScaleAbs(grad_x)
                _, text_mask = cv2.threshold(abs_grad_x, 50, 255, cv2.THRESH_BINARY)
                density = cv2.countNonZero(text_mask) / (gray.shape[0] * gray.shape[1])
                
                if density > 0.04: continue # Skip scene due to heavy text overlay

                img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                score = VLMEngine.evaluate_image_obj(img, eval_text)
                
                if score > best_score:
                    best_score = score
                    best_start = st
                    best_end = et
                    
            if best_score > 0.0:
                return True, best_start, best_end, best_score
            return False, 0.0, 0.0, 0.0
        except Exception:
            return False, 0.0, 0.0, 0.0
        finally:
            if cap: cap.release()

    @staticmethod
    def retrieve_clip(vag: VisualAssetGraphNode, s2_node: SceneMemory, global_subject: str, providers: List[str]) -> Tuple[str, str, str, float]:
        eval_text = f"{global_subject} {vag.primary_entity} {' '.join(vag.visible_actions)}"
        global_pool = []
        
        # 1. Collect all candidates
        for stage in range(1, 7):
            for provider in providers:
                queries = HierarchicalQueryEngine.generate_queries(vag, global_subject, provider).get(stage, [])
                for query in queries:
                    logger.info(f"[{provider}] Stage {stage} | Query: '{query}'")
                    candidates = []
                    if provider in ["NASA", "NOAA", "USGS", "ESA"]: candidates = APIFetchers.fetch_institutional(query, provider)
                    elif provider == "Pexels": candidates = APIFetchers.fetch_pexels(query) 
                    elif provider == "Coverr": candidates = APIFetchers.fetch_coverr(query) 
                    elif provider == "Pixabay": candidates = APIFetchers.fetch_pixabay(query)
                    for c in candidates:
                        c['provider_src'] = provider
                        c['query_src'] = query
                        global_pool.append(c)
            if global_pool: break # Exhausted stage successfully
        
        if not global_pool: return "", "", "", 0.0

        # 2. Normalize and Deduplicate
        unique_cands = {str(c['url']): c for c in global_pool}.values()
        
        # 3. Quality Filtering & Semantic Rank (BM25)
        ranked = SemanticRanker.rank_candidates(eval_text, eval_text, list(unique_cands))
        
        best_overall_score = -1.0
        best_overall_path = ""
        best_overall_start = 0.0
        best_overall_end = 0.0
        best_overall_query = ""

        # 4. Evaluate Sequential Best Matches
        for cand in ranked[:8]:
            provider = cand['provider_src']
            q = cand['query_src']
            
            temp_vid = VLMVideoRetrievalOrchestrator._download_sequential(cand["url"])
            if not temp_vid: continue
            
            passed, start_t, end_t, score = VLMVideoRetrievalOrchestrator.evaluate_and_locate(temp_vid, eval_text)
            
            combined_score = score + cand.get("final_score", 0.0)
            
            if combined_score > best_overall_score and (end_t > start_t):
                best_overall_score = combined_score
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

        if best_overall_path and best_overall_score > 0.0:
            logger.info(f"[SUCCESS] Extracting best global candidate (Score: {best_overall_score:.2f})")
            final_path = VLMVideoRetrievalOrchestrator._extract_segment(best_overall_path, best_overall_start, best_overall_end)
            if final_path:
                return best_overall_query, final_path, best_overall_path, best_overall_end

        return "", "", "", 0.0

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
        raw_videos_to_cleanup = set()
        previous_raw_video = ""
        previous_end_t = 0.0
        
        for i, s2_node in enumerate(scenes):
            vag = retrieval_data[i] if i < len(retrieval_data) else None
            final_query = ""
            local_filepath = ""
            
            if vag:
                providers_to_try = ["NASA", "NOAA", "USGS", "ESA", "Pexels", "Pixabay", "Coverr"]
                
                # TIER 1: Universal Multi-Provider Video Search
                q, path, raw_vid, end_t = VLMVideoRetrievalOrchestrator.retrieve_clip(vag, s2_node, global_subject, providers_to_try)
                
                if path:
                    final_query = q
                    local_filepath = path
                    previous_raw_video = raw_vid
                    previous_end_t = end_t
                    if raw_vid: raw_videos_to_cleanup.add(raw_vid)
                else:
                    # TIER 2: Scene Continuation Fallback
                    if previous_raw_video and os.path.exists(previous_raw_video):
                        logger.info(f"[FALLBACK] Extracting continuation from previous scene for Scene {i+1}.")
                        try:
                            cap = cv2.VideoCapture(previous_raw_video)
                            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
                            frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
                            cap.release()
                            dur_sec = frame_count / fps if fps > 0 else 0
                            
                            needed_duration = 3.5
                            if dur_sec - previous_end_t >= needed_duration:
                                c_start = previous_end_t
                                c_end = min(dur_sec, previous_end_t + 5.0)
                                c_path = VLMVideoRetrievalOrchestrator._extract_segment(previous_raw_video, c_start, c_end)
                                if c_path:
                                    final_query = f"{global_subject} (continuation)"
                                    local_filepath = c_path
                                    previous_end_t = c_end
                        except Exception as e:
                            logger.warning(f"Continuation fallback failed: {e}")

            scene_dict = {
                "text": s2_node.script_text,
                "search_query": final_query or global_subject,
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
            "search_query": "supermassive black hole", 
            "image_prompt": ""
        }, 
        {
            "text": "Time slows down.", 
            "search_query": "space timelapse", 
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
    for e in entries: e['category'] = category
    return entries

def generate_unified_content(posted_links: List[str]) -> Tuple[Dict[str, str], Dict[str, Any]]:
    posted_set = set(posted_links)
    candidates = []
    
    tasks = []
    for category, urls in SCIENCE_FEEDS_BY_CATEGORY.items():
        for url in urls: tasks.append((url, category))
            
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(fetch_feed_with_category, url, cat) for url, cat in tasks]
        for future in concurrent.futures.as_completed(futures, timeout=60):
            try:
                entries = future.result()
                for e in entries:
                    if e['link'] not in posted_set: candidates.append(e)
            except: pass
                    
    if not candidates: return FALLBACK_ARTICLE, FALLBACK_SCRIPT
        
    unique_candidates = []
    for cand in candidates:
        if not SemanticMemory.is_duplicate(cand['summary'], threshold=0.85):
            unique_candidates.append(cand)
            
    if not unique_candidates: unique_candidates = candidates
        
    random.shuffle(unique_candidates)
    unique_candidates = unique_candidates[:15] 
    
    analytics_dict = NetworkClient.get_youtube_growth_analytics()
    recent_categories = get_recent_categories()
    
    try:
        entity_graph = AgentWorkflows.run_knowledge_agent(unique_candidates, analytics_dict, recent_categories)
        if not entity_graph: return unique_candidates[0], FALLBACK_SCRIPT
            
        sel_idx = entity_graph.selected_index
        if 0 <= sel_idx < len(unique_candidates): selected_article = unique_candidates[sel_idx]
        else: selected_article = unique_candidates[0]
            
        save_used_category(entity_graph.scientific_domain)
        SemanticMemory.add_topic(selected_article['summary'])
        
        script_lines = AgentWorkflows.run_scriptwriter_agent(selected_article, entity_graph)
        if not script_lines: return selected_article, FALLBACK_SCRIPT
        
        scenes = AgentWorkflows.run_scenegraph_agent(script_lines, entity_graph)
        if not scenes: return selected_article, FALLBACK_SCRIPT
            
        script_full = " ".join([s.script_text for s in scenes])
        retrieval_vags = AgentWorkflows.run_retrieval_agent(scenes, entity_graph.global_visual_ontology, entity_graph.global_subject)
        metadata = AgentWorkflows.run_metadata_agent(selected_article['title'], script_full)
        
        final_payload = LegacyCompatibilityAdapter.map_to_legacy_dict(
            scenes=scenes, retrieval_data=retrieval_vags, metadata=metadata,
            domain=entity_graph.scientific_domain, global_subject=entity_graph.global_subject, script_full=script_full
        )
        return selected_article, final_payload
        
    except Exception as e:
        logger.error(f"Fatal Orchestration Error: {str(e)}")
        return FALLBACK_ARTICLE, FALLBACK_SCRIPT
