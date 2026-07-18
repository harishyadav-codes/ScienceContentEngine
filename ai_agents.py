# ==============================================================================
# PRO CONTENT CREATOR ENGINE - AI AGENTS MICROSERVICE
# ELITE ENTERPRISE V87.1 - REFACTORED THREAD-SAFE ARCHITECTURE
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
import feedparser
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from google import genai
from google.genai import types

# System-Level AI & Network Dependencies
import spacy
from sentence_transformers import SentenceTransformer

try:
    nlp = spacy.load("en_core_web_sm")
except OSError:
    import spacy.cli
    spacy.cli.download("en_core_web_sm")
    nlp = spacy.load("en_core_web_sm")

try:
    import cv2
    import numpy as np
    from scenedetect import open_video, SceneManager
    from scenedetect.detectors import ContentDetector
    CV_AVAILABLE = True
except ImportError:
    CV_AVAILABLE = False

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
        "earth_climate": ["https://www.eurekalert.org/rss/earth_science.xml"],
        "technology_robotics": ["https://phys.org/rss-feed/technology-news/engineering/"],
        "human_body_health": ["https://medicalxpress.com/rss-feed/"]
    }

client = genai.Client(api_key=GEMINI_KEY) if GEMINI_KEY else None

logger = logging.getLogger("ai_agents")
if not logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    formatter = logging.Formatter('%(asctime)s | %(levelname)s | [AI_AGENTS] %(message)s')
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

# ==============================================================================
# DOMAIN MODELS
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
# INFRASTRUCTURE: STATE & NETWORK (Thread-Safe)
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
                os.replace(temp_path, USAGE_FILE)
            except Exception:
                if os.path.exists(temp_path):
                    try: os.remove(temp_path)
                    except OSError: pass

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
                logger.error("Daily API limit reached.")
                sys.exit(0)
                
            usage["calls"] += 1
            fd, temp_path = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(USAGE_FILE)) or '.')
            try:
                with os.fdopen(fd, 'w', encoding="utf-8") as f:
                    json.dump(usage, f)
                os.replace(temp_path, USAGE_FILE)
            except Exception:
                if os.path.exists(temp_path):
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

class NetworkClient:
    _local = threading.local()
    _USER_AGENTS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"
    ]

    @classmethod
    def get_session(cls) -> requests.Session:
        if not hasattr(cls._local, "session"):
            cls._local.session = requests.Session()
            retries = Retry(total=5, backoff_factor=1.5, status_forcelist=[429, 502, 503, 504], allowed_methods=["HEAD", "GET", "OPTIONS", "POST"])
            adapter = HTTPAdapter(max_retries=retries, pool_connections=25, pool_maxsize=25)
            cls._local.session.mount('http://', adapter)
            cls._local.session.mount('https://', adapter)
        return cls._local.session

    @classmethod
    def _rotate_session_identity(cls) -> None:
        session = cls.get_session()
        session.headers.update({
            "User-Agent": random.choice(cls._USER_AGENTS),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
        })

    @staticmethod
    def fetch_feed_task(url: str) -> List[Dict[str, str]]:
        NetworkClient._rotate_session_identity()
        try: 
            xml_data = NetworkClient.get_session().get(url, timeout=15).content
            entries = feedparser.parse(xml_data).entries[:5]
            valid_entries = []
            
            for e in entries:
                raw_summary = e.get('summary', '')
                clean_summary = re.sub(r'<[^>]+>', ' ', raw_summary)
                clean_summary = re.sub(r'\s+', ' ', clean_summary).strip()
                if len(clean_summary) > 100:
                    valid_entries.append({"title": e.title, "link": e.link, "summary": clean_summary})
            return valid_entries
        except Exception:
            return []

    @staticmethod
    def download_video_proxy(url: str) -> str:
        NetworkClient._rotate_session_identity()
        temp_path = os.path.join(tempfile.gettempdir(), f"proxy_{uuid.uuid4().hex}.mp4")
        try:
            with NetworkClient.get_session().get(url, stream=True, timeout=30) as r:
                r.raise_for_status()
                with open(temp_path, 'wb') as f:
                    for chunk in r.iter_content(chunk_size=131072):
                        if chunk: f.write(chunk)
            return temp_path
        except Exception:
            if os.path.exists(temp_path):
                try: os.remove(temp_path)
                except OSError: pass
            return ""

    @staticmethod
    def ask_llm_with_retry(prompt_text: str, agent_name: str, expect_json: bool = True) -> Optional[str]:
        UsageTracker.check_daily_limit()
        UsageTracker.wait_for_rate_limit()
        
        prompt_size = len(prompt_text)
        if prompt_size > 25000: prompt_text = prompt_text[:25000] + "\n[CONTENT TRUNCATED]"
        retries = 0

        if GITHUB_TOKEN:
            github_url = "https://models.inference.ai.azure.com/chat/completions"
            headers = {"Content-Type": "application/json", "Authorization": f"Bearer {GITHUB_TOKEN}"}
            payload = {"model": "gpt-4o", "messages": [{"role": "user", "content": prompt_text}], "temperature": 0.7}
            if expect_json: payload["response_format"] = {"type": "json_object"}
            
            for _ in range(2):
                try:
                    res = NetworkClient.get_session().post(github_url, headers=headers, json=payload, timeout=45)
                    if res.status_code == 200:
                        data = res.json()
                        return data['choices'][0]['message']['content'].strip()
                    time.sleep(3)
                except Exception:
                    retries += 1
                    time.sleep(3)

        if client:
            model_name = "gemini-3.5-flash"
            config_params = {"temperature": 0.7}
            if expect_json: config_params["response_mime_type"] = "application/json"
            config = types.GenerateContentConfig(**config_params)
            
            for _ in range(2):
                try:
                    response = client.models.generate_content(model=model_name, contents=prompt_text, config=config)
                    if response and response.text: return response.text.strip()
                except Exception as e:
                    if "429" in str(e): 
                        time.sleep(5)
                        model_name = "gemini-2.5-flash" 
        return None

# ==============================================================================
# VALIDATION ENGINE
# ==============================================================================

class ValidationEngine:
    @staticmethod
    def parse_native_json(raw_text: Optional[str]) -> Optional[Dict[str, Any]]:
        if not raw_text: return None
        cleaned = raw_text.strip()
        
        match = re.search(r'```(?:json)?\s*(.*?)\s*```', cleaned, re.DOTALL | re.IGNORECASE)
        if match: cleaned = match.group(1).strip()
                
        s_idx = min([i for i in [cleaned.find('{'), cleaned.find('[')] if i >= 0], default=-1)
        e_idx = max(cleaned.rfind('}'), cleaned.rfind(']'))
        
        if s_idx != -1 and e_idx != -1:
            cleaned = cleaned[s_idx:e_idx+1]
            
        try: return json.loads(cleaned)
        except json.JSONDecodeError: return None

    @staticmethod
    def sanitize_abstract_words(text: str) -> str:
        if not text: return ""
        text = re.sub(r'[^\w\s-]', '', str(text))
        banned = {"beautiful", "scary", "terrifying", "discovery", "amazing", "truth", "mysterious", "secret", "incredible", "fascinating", "shocking", "concept", "theory", "illustration", "abstract", "3d", "animation", "concept art", "cgi", "render"}
        return " ".join([w for w in text.lower().split() if w not in banned])

    @staticmethod
    def validate_vag_node(node: Dict[str, Any], global_subject: str) -> Dict[str, Any]:
        if not isinstance(node, dict): return {"primary_entity": global_subject, "visible_actions": ["moving"]}
        if not node.get("primary_entity"): node["primary_entity"] = global_subject
        for key in ["secondary_entities", "visible_actions", "search_tags", "scientific_tags"]:
            if not isinstance(node.get(key), list): node[key] = []
        if not node.get("visible_actions"): node["visible_actions"] = ["moving"]
        return node

# ==============================================================================
# DETERMINISTIC ENGINES & API FETCHERS
# ==============================================================================

class HierarchicalQueryEngine:
    @staticmethod
    def generate_queries(vag: VisualAssetGraphNode, global_subject: str, provider: str = "") -> Dict[int, List[str]]:
        subj = ValidationEngine.sanitize_abstract_words(vag.primary_entity) or ValidationEngine.sanitize_abstract_words(global_subject)
        env = ValidationEngine.sanitize_abstract_words(vag.environment)
        actions = [ValidationEngine.sanitize_abstract_words(a) for a in vag.visible_actions if a]
        search_tags = [ValidationEngine.sanitize_abstract_words(t) for t in vag.search_tags if t]
        
        stage_1, stage_2, stage_3 = [], [], []
        if search_tags:
            stage_1.append(search_tags[0])
            if len(search_tags) > 1: stage_1.append(search_tags[1])
        if actions:
            for a in actions:
                if env: stage_1.append(f"{subj} {a} {env}")
                stage_2.append(f"{subj} {a}")
        if env: stage_2.append(f"{subj} {env}")
        stage_3.extend([subj, ValidationEngine.sanitize_abstract_words(global_subject)])

        def clean_list(q_list: List[str]) -> List[str]:
            cleaned, seen = [], set()
            for q in q_list:
                words = ValidationEngine.sanitize_abstract_words(q).split()
                if not words: continue
                final_q = " ".join(list(dict.fromkeys(words))[:3])
                if final_q and final_q not in seen:
                    seen.add(final_q)
                    cleaned.append(final_q)
            return cleaned

        return {1: clean_list(stage_1), 2: clean_list(stage_2), 3: clean_list(stage_3)}

class APIFetchers:
    @staticmethod
    def fetch_pexels(query: str) -> List[Dict]:
        key = os.getenv("PEXELS_API_KEY")
        if not key: return []
        try:
            url = f"https://api.pexels.com/videos/search?query={requests.utils.quote(query)}&per_page=15&orientation=landscape"
            res = NetworkClient.get_session().get(url, headers={"Authorization": key}, timeout=10)
            candidates = []
            if res.status_code == 200:
                for v in res.json().get("videos", []):
                    files = sorted(v.get("video_files", []), key=lambda x: x.get("width", 0) * x.get("height", 0), reverse=True)
                    if files:
                        candidates.append({
                            "url": [f.get("link") for f in files[:3]],
                            "title": v.get("url", ""), "tags": "", "width": v.get("width", 0),
                            "height": v.get("height", 0), "duration": v.get("duration", 0), "views": 0 
                        })
            return candidates
        except Exception: return []

    @staticmethod
    def fetch_pixabay(query: str) -> List[Dict]:
        key = os.getenv("PIXABAY_API_KEY")
        if not key: return []
        try:
            url = f"https://pixabay.com/api/videos/?key={key}&q={requests.utils.quote(query)}&per_page=15&orientation=horizontal"
            res = NetworkClient.get_session().get(url, timeout=10)
            candidates = []
            if res.status_code == 200:
                for v in res.json().get("hits", []):
                    urls = [v.get("videos", {}).get(sz, {}).get("url") for sz in ["large", "medium", "small"]]
                    urls = [u for u in urls if u]
                    if urls:
                        candidates.append({
                            "url": urls, "title": "", "tags": v.get("tags", ""),
                            "width": v.get("videos", {}).get("large", {}).get("width", 0),
                            "height": v.get("videos", {}).get("large", {}).get("height", 0),
                            "duration": v.get("duration", 0), "views": v.get("views", 0)
                        })
            return candidates
        except Exception: return []

# ==============================================================================
# AGENTIC WORKFLOWS
# ==============================================================================

class AgentWorkflows:
    @staticmethod
    def run_knowledge_agent(candidates: List[Dict], analytics: Dict[str, str], recent_categories: List[str]) -> Optional[EntityGraph]:
        formatted_cands = "".join([f"[{i}] [{c.get('category', 'general')}] {c['title']}\n" for i, c in enumerate(candidates)])
        exclusion_str = ", ".join(recent_categories) if recent_categories else "None"
        prompt = f"""You are a Senior Archival Producer. Select the best article for stock video generation.
Candidates: {formatted_cands}
Excluded categories: {exclusion_str}
Respond in strictly valid JSON: {{"selected_index": 0, "scientific_domain": "general", "global_subject": "noun", "viral_angle": "hook", "global_visual_ontology": "realism"}}"""
        raw = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Knowledge Agent"))
        if not raw or 'selected_index' not in raw: return None
        return EntityGraph(
            selected_index=int(raw.get('selected_index', 0)), global_subject=str(raw.get('global_subject', 'Science')),
            scientific_domain=str(raw.get('scientific_domain', 'general')), viral_angle=str(raw.get('viral_angle', 'Facts')),
            global_visual_ontology=str(raw.get('global_visual_ontology', 'Realism'))
        )

    @staticmethod
    def run_scriptwriter_agent(article: Dict, graph: EntityGraph) -> List[str]:
        prompt = f"""Write 7-9 short spoken sentences explaining this article. 
Title: {article['title']}. Summary: {article['summary']}
Respond in strictly valid JSON: {{"script_lines": ["Sentence 1.", "Sentence 2."]}}"""
        raw = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Scriptwriter Agent"))
        return [str(l) for l in raw['script_lines']] if raw and 'script_lines' in raw else []

    @staticmethod
    def run_scenegraph_agent(script_lines: List[str], graph: EntityGraph) -> List[SceneMemory]:
        prompt = f"""Convert these narration sentences into visual events. Global Subject: {graph.global_subject}. Narration: {json.dumps(script_lines)}.
Respond in valid JSON: {{"scenes": [{{"primary_visual_subject": "noun", "visual_scale": "medium"}}]}} (one per sentence)"""
        raw = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Scene Graph Agent"))
        scenes = []
        if raw and 'scenes' in raw:
            for i, line in enumerate(script_lines):
                s_data = raw['scenes'][i] if i < len(raw['scenes']) else {}
                scenes.append(SceneMemory(scene_id=i+1, script_text=line, primary_visual_subject=str(s_data.get("primary_visual_subject", graph.global_subject)), visual_scale="medium", previous_subject="none"))
        return scenes

    @staticmethod
    def run_retrieval_agent(scenes: List[SceneMemory], global_subj: str) -> List[VisualAssetGraphNode]:
        prompt = f"""Translate narrative to Visual Asset Graphs. Scenes: {json.dumps([s.script_text for s in scenes])}.
Respond in valid JSON: {{"visual_asset_graph": [{{"scene_id": 1, "primary_entity": "noun", "visible_actions": ["moving"], "environment": "space", "search_tags": ["tag1"]}}]}}"""
        raw = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Retrieval Agent"))
        facets = []
        if raw and 'visual_asset_graph' in raw:
            for node in raw['visual_asset_graph']:
                val = ValidationEngine.validate_vag_node(node, global_subj)
                facets.append(VisualAssetGraphNode(scene_id=val.get("scene_id", 0), primary_entity=val.get("primary_entity", ""), secondary_entities=[], visible_actions=val.get("visible_actions", []), relationships="", environment=val.get("environment", ""), camera_intent="", shot_type="", search_tags=val.get("search_tags", []), scientific_tags=[], commercial_tags=[], provider_hints=[], priority=50, confidence=0.9))
        return facets

    @staticmethod
    def run_metadata_agent(title: str, script_full: str) -> RetrievalMetadata:
        prompt = f"""Generate metadata. Title: {title}. Script: {script_full}.
Respond in valid JSON: {{"youtube_title": "Title #shorts", "caption": "Desc", "youtube_tags": ["science"]}}"""
        raw = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Metadata Agent"))
        if not raw: return RetrievalMetadata("Fascinating Science", "Facts!", ["science"])
        return RetrievalMetadata(youtube_title=str(raw.get("youtube_title", "Science #shorts")), caption=str(raw.get("caption", "#science #shorts")), youtube_tags=raw.get("youtube_tags", ["science"]))

# ==============================================================================
# VLM VIDEO RETRIEVAL ORCHESTRATOR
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
                cls._model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32").to(cls._device)
                cls._model.eval()
                cls._processor = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")
                cls._loaded = True
            except Exception:
                cls._loaded = False

    @classmethod
    def evaluate_and_locate(cls, video_path: str, text_prompt: str, threshold: float = 0.22) -> Tuple[bool, float, float, float]:
        if not cls._loaded: cls.load()
        if not cls._loaded: return True, 0.0, 4.0, 0.0

        import torch
        import torch.nn.functional as F
        import gc
        from PIL import Image

        cap = None
        try:
            cap = cv2.VideoCapture(video_path)
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            if width < height: return False, 0.0, 0.0, 0.0 # Strict Landscape Only
            
            dur = min(cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps, 120.0)
            if dur <= 0: return False, 0.0, 0.0, 0.0

            with torch.no_grad():
                text_inputs = cls._processor(text=[text_prompt], return_tensors="pt", padding=True, truncation=True).to(cls._device)
                t_embeds = F.normalize(cls._model.get_text_features(**text_inputs), p=2, dim=-1)
                
            frames, times = [], []
            t = 0.0
            while t < dur:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
                ret, frame = cap.read()
                if ret:
                    frames.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
                    times.append(t)
                t += 1.0
                
            if not frames: return False, 0.0, 0.0, 0.0

            cos_sims = []
            with torch.no_grad():
                for i in range(0, len(frames), 16):
                    batch = frames[i:i+16]
                    i_inputs = cls._processor(images=batch, return_tensors="pt").to(cls._device)
                    i_embeds = F.normalize(cls._model.get_image_features(**i_inputs), p=2, dim=-1)
                    if i_embeds.shape[1] == t_embeds.shape[1]:
                        sims = F.cosine_similarity(i_embeds, t_embeds.expand(i_embeds.shape[0], -1), dim=-1)
                        cos_sims.extend(sims.cpu().numpy().tolist())
                    else:
                        cos_sims.extend([0.0] * len(batch))

            best_idx = max(range(len(cos_sims)), key=cos_sims.__getitem__)
            peak_t, peak_score = times[best_idx], cos_sims[best_idx]
            
            start_t = max(0.0, peak_t - 2.0)
            end_t = min(dur, start_t + 4.0)
            
            del frames
            gc.collect()
            
            return (peak_score >= threshold), start_t, end_t, peak_score
        except Exception:
            return False, 0.0, 0.0, 0.0
        finally:
            if cap: cap.release()

class VLMVideoRetrievalOrchestrator:
    @staticmethod
    def _download_lazy(urls: Any) -> Optional[str]:
        if isinstance(urls, str): urls = [urls]
        temp_path = os.path.join(tempfile.gettempdir(), f"vlm_raw_{uuid.uuid4().hex}.mp4")
        for url in urls:
            try:
                with NetworkClient.get_session().get(url, stream=True, timeout=30) as r:
                    r.raise_for_status()
                    with open(temp_path, "wb") as f:
                        for chunk in r.iter_content(chunk_size=131072):
                            if chunk: f.write(chunk)
                if os.path.exists(temp_path) and os.path.getsize(temp_path) > 0:
                    return temp_path
            except Exception:
                if os.path.exists(temp_path):
                    try: os.remove(temp_path)
                    except: pass
                continue 
        return None
    
    @staticmethod
    def _extract_segment(video_path: str, start_t: float, end_t: float) -> Optional[str]:
        if not os.path.exists(video_path) or os.path.getsize(video_path) == 0 or end_t <= start_t: return None
        output_path = os.path.join(tempfile.gettempdir(), f"vlm_clip_{uuid.uuid4().hex}.mp4")
        
        # Optimized Input Seeking for massive speedup
        filter_complex = "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:20[bg];[0:v]scale=1080:1920:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2"
        cmd = [
            "ffmpeg", "-y", "-ss", f"{start_t:.3f}", "-i", video_path, "-t", f"{end_t - start_t:.3f}",
            "-filter_complex", filter_complex, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", output_path
        ]
        try:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            if os.path.exists(output_path) and os.path.getsize(output_path) > 0: return output_path
            return None
        except subprocess.CalledProcessError:
            return None

    @staticmethod
    def retrieve_clip(vag: VisualAssetGraphNode, s2_node: SceneMemory, global_subject: str) -> Tuple[str, str]:
        eval_text = f"Script: {s2_node.script_text}. Visual: {vag.primary_entity}."
        queries = HierarchicalQueryEngine.generate_queries(vag, global_subject)
        
        global_pool = []
        for q in queries.get(1, []) + queries.get(2, [])[:2]:
            global_pool.extend(APIFetchers.fetch_pexels(q) + APIFetchers.fetch_pixabay(q))
            
        best_fallback, best_vlm_score = None, -1.0
        for cand in global_pool[:6]:
            temp_vid = VLMVideoRetrievalOrchestrator._download_lazy(cand["url"])
            if not temp_vid: continue
            
            passed, start_t, end_t, score = VLMEngine.evaluate_and_locate(temp_vid, eval_text)
            if passed:
                final_path = VLMVideoRetrievalOrchestrator._extract_segment(temp_vid, start_t, end_t)
                try: os.remove(temp_vid)
                except: pass
                if final_path: return cand.get('__query', ''), final_path
            elif score > best_vlm_score:
                if best_fallback and os.path.exists(best_fallback['temp_vid']):
                    try: os.remove(best_fallback['temp_vid'])
                    except: pass
                best_vlm_score = score
                best_fallback = {'temp_vid': temp_vid, 'start_t': start_t, 'end_t': end_t}
            else:
                try: os.remove(temp_vid)
                except: pass

        if best_fallback and best_vlm_score > 0.12:
            final_path = VLMVideoRetrievalOrchestrator._extract_segment(best_fallback['temp_vid'], best_fallback['start_t'], best_fallback['end_t'])
            try: os.remove(best_fallback['temp_vid'])
            except: pass
            if final_path: return "fallback", final_path
        return "", ""

# ==============================================================================
# MAIN ORCHESTRATOR 
# ==============================================================================

FALLBACK_SCRIPT = {
    "caption": "Mind-blowing universe facts! #science #shorts", 
    "youtube_title": "Black Holes Explained! #shorts", 
    "youtube_tags": ["science", "astrophysics", "space", "shorts"], 
    "scenes": [{"text": "What happens in a black hole?", "search_query": "supermassive black hole", "image_prompt": ""}],
    "script_text_full": "What happens in a black hole?"
}

def generate_unified_content(posted_links: List[str]) -> Tuple[Dict[str, str], Dict[str, Any]]:
    posted_set = set(posted_links)
    candidates = []
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(NetworkClient.fetch_feed_task, url) for urls in SCIENCE_FEEDS_BY_CATEGORY.values() for url in urls]
        for future in concurrent.futures.as_completed(futures):
            try:
                for e in future.result():
                    if e['link'] not in posted_set: candidates.append(e)
            except Exception: pass
                    
    if not candidates: return {"title": "Fallback", "link": ""}, FALLBACK_SCRIPT
    random.shuffle(candidates)
    
    try:
        entity_graph = AgentWorkflows.run_knowledge_agent(candidates[:15], {}, [])
        if not entity_graph: return candidates[0], FALLBACK_SCRIPT
        
        selected_article = candidates[entity_graph.selected_index] if 0 <= entity_graph.selected_index < len(candidates) else candidates[0]
        script_lines = AgentWorkflows.run_scriptwriter_agent(selected_article, entity_graph)
        scenes = AgentWorkflows.run_scenegraph_agent(script_lines, entity_graph)
        retrieval_vags = AgentWorkflows.run_retrieval_agent(scenes, entity_graph.global_subject)
        
        script_full = " ".join([s.script_text for s in scenes])
        metadata = AgentWorkflows.run_metadata_agent(selected_article['title'], script_full)
        
        legacy_scenes = []
        for i, s2_node in enumerate(scenes):
            vag = retrieval_vags[i] if i < len(retrieval_vags) else None
            final_query, local_filepath = "", ""
            if vag: final_query, local_filepath = VLMVideoRetrievalOrchestrator.retrieve_clip(vag, s2_node, entity_graph.global_subject)
            legacy_scenes.append({"text": s2_node.script_text, "search_query": final_query or entity_graph.global_subject, "local_filepath": local_filepath})

        import gc
        gc.collect()

        return selected_article, {
            "caption": metadata.caption, "youtube_title": metadata.youtube_title,
            "youtube_tags": metadata.youtube_tags, "scenes": legacy_scenes, "script_text_full": script_full
        }
    except Exception as e:
        logger.error(f"Fatal Orchestration Error: {e}")
        return candidates[0], FALLBACK_SCRIPT
