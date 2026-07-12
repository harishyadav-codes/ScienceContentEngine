# ==============================================================================
# PRO CONTENT CREATOR ENGINE - AI AGENTS MICROSERVICE
# ELITE ENTERPRISE V83.0 - PURE RETRIEVAL OPTIMIZATION (VAG ARCHITECTURE)
# ==============================================================================
# Paradigm: Clean Architecture, Domain-Driven Design (DDD)
# Execution: Thread-Isolated, Deterministic Orchestration of LLM Cognitive Nodes
# Focus: Maximizing precision and recall against stock databases using Fragmented Retrieval.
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

# Attempt to import config safely
try:
    from config import (
        GITHUB_TOKEN, GEMINI_KEY, MAX_DAILY_CALLS, USAGE_FILE, SCIENCE_FEEDS
    )
except ImportError:
    GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
    GEMINI_KEY = os.getenv("GEMINI_KEY", "")
    MAX_DAILY_CALLS = int(os.getenv("MAX_DAILY_CALLS", 100))
    USAGE_FILE = os.getenv("USAGE_FILE", "ai_usage.json")
    # UPDATED: Extracted perfectly from main.py
    SCIENCE_FEEDS =[
        "https://www.quantamagazine.org/feed/",
        "https://www.nasa.gov/rss/dyn/breaking_news.rss",
        "https://phys.org/rss-feed/",
        "https://bigthink.com/feed/",
        "https://www.sciencealert.com/feed"
    ]

# Initialize modern GenAI client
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
# MODULE 2: STATE MANAGEMENT (Infrastructure Layer)
# ==============================================================================

USAGE_LOCK = threading.Lock()
API_ROUTER_LOCK = threading.Lock()
LAST_CALL_TIME = 0.0

class UsageTracker:
    """Handles atomic, thread-safe rate limiting to prevent API bans."""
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
                logger.critical(f"Daily API limit reached ({MAX_DAILY_CALLS}). Hard exiting.")
                sys.exit(0)
                
            usage["calls"] += 1
            
            # Safe atomic file write bridging across threads with FD leak prevention
            temp_path = None
            try:
                fd, temp_path = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(USAGE_FILE)))
                with os.fdopen(fd, 'w', encoding="utf-8") as f:
                    json.dump(usage, f)
                os.replace(temp_path, USAGE_FILE)
            except Exception as e:
                logger.error(f"Usage tracker atomic write failed: {e}")
                if temp_path and os.path.exists(temp_path):
                    try:
                        os.remove(temp_path)
                    except OSError:
                        pass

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

session = requests.Session()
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
    """Manages external I/O, LLM routing, and AI Inference Telemetry."""
    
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
        except Exception as ex:
            logger.error(f"RSS Fetch Error for {url}: {ex}")
            return []

    @staticmethod
    def get_youtube_growth_analytics() -> str:
        if not os.path.exists("youtube_token.json"): return ""
        try:
            creds = Credentials.from_authorized_user_file('youtube_token.json')
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
                with open('youtube_token.json', 'w') as tf: 
                    tf.write(creds.to_json())
                    
            youtube = build('youtube', 'v3', credentials=creds)
            res = youtube.channels().list(mine=True, part='contentDetails').execute()
            pl_id = res['items'][0]['contentDetails']['relatedPlaylists']['uploads']
            pl_res = youtube.playlistItems().list(playlistId=pl_id, part='snippet', maxResults=30).execute()
            
            video_ids = [item['snippet']['resourceId']['videoId'] for item in pl_res['items']]
            if not video_ids: return ""
            
            vid_res = youtube.videos().list(id=','.join(video_ids), part='snippet,statistics').execute()
            topics = [v['snippet']['title'] for v in vid_res.get('items', []) if int(v['statistics'].get('viewCount', 0)) >= 1000]
            
            if topics:
                return f"CRITICAL GROWTH DATA - Past viral topics: [{', '.join(topics[:5])}]. Prioritize concepts with similar algorithmic resonance."
        except Exception: 
            pass
        return ""

    @staticmethod
    def ask_llm_with_retry(prompt_text: str, agent_name: str, expect_json: bool = True) -> Optional[str]:
        UsageTracker.check_daily_limit()
        UsageTracker.wait_for_rate_limit()
        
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

        # Primary: Azure GitHub Models (GPT-4o)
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
                    res = session.post(github_url, headers=headers, json=payload, timeout=45)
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

        # Secondary: Gemini Cascade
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

# ==============================================================================
# MODULE 4: VALIDATION ENGINE (Application Layer)
# ==============================================================================

class ValidationEngine:
    """Defensive deterministic firewall enforcing data integrity."""
    
    @staticmethod
    def parse_native_json(raw_text: Optional[str]) -> Optional[Dict[str, Any]]:
        """Heuristic string-healing algorithms for malformed JSON."""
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
        """Strips punctuation and abstract adjectives that break exact-match indexers."""
        if not text: return ""
        # Aggressively strip non-alphanumeric punctuation (except hyphens and spaces)
        text = re.sub(r'[^\w\s-]', '', str(text))
        
        banned = {
            "beautiful", "scary", "terrifying", "discovery", "amazing", "truth",
            "mysterious", "secret", "incredible", "fascinating", "shocking", 
            "concept", "theory"
        }
        words = text.lower().split()
        return " ".join([w for w in words if w not in banned])

    @staticmethod
    def validate_vag_node(node: Dict[str, Any], global_subject: str) -> Dict[str, Any]:
        """Validates cognitive output, prevents NoneType crashes, and injects fallbacks."""
        if not isinstance(node, dict):
            return {"primary_entity": global_subject, "visible_actions": ["moving"]}
            
        if not node.get("primary_entity") or str(node["primary_entity"]).strip() == "":
            node["primary_entity"] = global_subject
            
        # Prevent TypeError Iteration Crashes by enforcing valid list types
        for list_key in ["secondary_entities", "visible_actions", "search_tags", "scientific_tags", "commercial_tags", "provider_hints"]:
            if not isinstance(node.get(list_key), list):
                node[list_key] = []
                
        if not node.get("visible_actions"):
            node["visible_actions"] = ["moving"]
            
        return node

class ContinuityEngine:
    """Stateful Multimodal Memory Graph (SMMG) validation."""
    @staticmethod
    def evaluate_spatial_delta(scene: Dict[str, Any], global_subject: str) -> str:
        prev = str(scene.get("previous_subject", "")).lower()
        curr = str(scene.get("primary_visual_subject", "")).lower()
        
        if prev and prev != "none" and curr and curr != "none":
            if not any(word in curr for word in prev.split()):
                return f"{global_subject} {curr}"
        return curr if curr else global_subject

# ==============================================================================
# MODULE 5: DETERMINISTIC ENGINES (Application Layer)
# ==============================================================================

class ProviderPlanningEngine:
    """Determines API routing logic based on domain affinity and VAG attributes."""
    _UNIVERSAL_FALLBACK_PROVIDERS = ("Pexels", "Pixabay")
    
    def __init__(self) -> None:
        matrix_list = [
            ProviderCapabilityMatrix("NASA", ["space", "astrophysics", "aeronautics", "physics"], ["human", "lifestyle", "people"], "REST_LITERAL", 0.95),
            ProviderCapabilityMatrix("ESA", ["space", "astrophysics", "earth"], ["lifestyle", "people"], "REST_LITERAL", 0.85),
            ProviderCapabilityMatrix("NOAA", ["geology", "meteorology", "biology", "earth"], ["lifestyle", "space", "people"], "REST_LITERAL", 0.85),
            ProviderCapabilityMatrix("USGS", ["geology", "earth"], ["space", "biology"], "REST_LITERAL", 0.80),
            ProviderCapabilityMatrix("Pexels", ["technology", "biology", "general"], ["specific mission", "telescope data", "ursus maritimus"], "REST_LITERAL", 0.80),
            ProviderCapabilityMatrix("Pixabay", ["general", "technology", "biology"], [], "REST_LITERAL", 0.90),
            ProviderCapabilityMatrix("Coverr", ["technology", "general"], ["microbiology"], "REST_LITERAL", 0.75),
            ProviderCapabilityMatrix("Archive", ["history", "general", "physics"], ["modern", "4k"], "BOOLEAN_LUCENE", 0.70)
        ]
        self._matrix = matrix_list
        self._provider_map = {p.provider_name.lower(): p for p in matrix_list}

    def get_provider_capability(self, provider_name: str) -> Optional[ProviderCapabilityMatrix]:
        return self._provider_map.get(provider_name.lower())

    def generate_provider_plan(self, scene_id: int, domain: str, target_entity: str) -> ProviderPlan:
        domain = domain.lower()
        word_count = len(target_entity.split())
        length_penalty = max(0.0, (word_count - 2) * 0.15)
        
        domain_baselines = {"space": 0.85, "geology": 0.75, "biology": 0.60, "technology": 0.90, "general": 0.95}
        aggregate_score = max(0.0, min(1.0, float(domain_baselines.get(domain, 0.50) - length_penalty)))
        requires_parallel = aggregate_score < 0.75
        
        scored = []
        for p in self._matrix:
            if domain in p.supported_domains and not any(bt in target_entity.lower() for bt in p.banned_terms):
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
    """
    Combinatorial Candidate Generation & Mathematical Triage.
    Produces optimal execution strings via Fragmented Retrieval Logic.
    """

    @staticmethod
    def _is_institutional(domain: str) -> bool:
        return domain.lower() in ["space", "astrophysics", "physics", "geology", "earth"]

    @staticmethod
    def _clamp_length(query: str) -> str:
        words = [w for w in query.split() if w.strip()]
        unique_words = list(dict.fromkeys(words))
        return " ".join(unique_words[:5])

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
        """Centralized mapping preventing DRY violations for stock limitations."""
        if provider_name.lower() in ["nasa", "esa", "noaa", "usgs", "archive"]:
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
        
        # Defensive typing and aggressive punctuation stripping
        primary_entity = ValidationEngine.sanitize_abstract_words(vag.primary_entity)
        secondary_entities = [ValidationEngine.sanitize_abstract_words(e) for e in vag.secondary_entities if e]
        actions = [ValidationEngine.sanitize_abstract_words(a) for a in vag.visible_actions if a]
        interactions = ValidationEngine.sanitize_abstract_words(vag.relationships)
        camera = ValidationEngine.sanitize_abstract_words(vag.camera_intent)
        env = ValidationEngine.sanitize_abstract_words(vag.environment)
        shot_type = ValidationEngine.sanitize_abstract_words(vag.shot_type)
        
        sci_tags = [ValidationEngine.sanitize_abstract_words(t) for t in vag.scientific_tags if t]
        com_tags = [ValidationEngine.sanitize_abstract_words(t) for t in vag.commercial_tags if t]
        search_tags = [ValidationEngine.sanitize_abstract_words(t) for t in vag.search_tags if t]
        
        provider_hints = [str(h).lower() for h in vag.provider_hints if h]
        
        priority_mult = max(0.1, min(1.0, vag.priority / 100.0))
        confidence = vag.confidence
        sci = sci_tags[0] if sci_tags else ""

        candidates: List[Dict[str, Any]] = []
        is_inst = SearchQueryGenerationEngine._is_institutional(provider_matrix.provider_name)

        def add_candidate(template_str: str, base_score: float, required_fields: List[str], intent: str) -> None:
            missing_count = sum(1 for field in required_fields if not field or not str(field).strip())
            raw_score = base_score - (0.25 * missing_count)
            
            # Apply Priority Weighted Scoring
            score = raw_score * priority_mult
            
            sanitized = ValidationEngine.sanitize_abstract_words(template_str)
            norm_q = SearchQueryGenerationEngine._clamp_length(sanitized)
            if not norm_q: return

            # Length Penalty
            word_count = len(norm_q.split())
            if word_count > 3: 
                score -= 0.15 * (word_count - 3)

            # Provider Alignment & Banned Term Penalties
            if any(bt in norm_q.lower() for bt in provider_matrix.banned_terms):
                score -= 1.0 
            elif is_inst and any(tag in norm_q for tag in com_tags):
                score -= 0.40 
            elif is_inst and any(tag in norm_q for tag in sci_tags):
                score += 0.20 

            # Provider Hint Alignment Bonus
            if provider_matrix.provider_name.lower() in provider_hints:
                score += 0.10

            candidates.append({"query": norm_q, "score": score, "intent": intent})

        # Preemptive Invalidation based on Confidence
        if confidence >= 0.40:
            # Interaction Queries (Cohesive) iterating over all secondary entities
            for sec in secondary_entities:
                if is_inst:
                    add_candidate(f"{sci} {sec}", 0.95, [sci, sec], "Interaction (Sci)")
                elif interactions:
                    int_word = interactions.split()[0]
                    add_candidate(f"{primary_entity} {int_word} {sec}", 0.95, [primary_entity, int_word, sec], "Interaction")
            
            # Action Queries iterating over all actions
            for action in actions:
                if is_inst:
                    add_candidate(f"{sci} {action}", 0.85, [sci, action], "Action (Sci)")
                else:
                    base_action = f"{primary_entity} {action}"
                    # Folksonomy Tag Integration
                    if not is_inst and search_tags:
                        base_action += f" {search_tags[0]}"
                    add_candidate(f"{base_action} {env}", 0.85, [primary_entity, action, env], "Action + Env")
                    add_candidate(base_action, 0.80, [primary_entity, action], "Action")

        # Environment Queries (Thematic Rescue)
        add_candidate(f"{primary_entity} {env}", 0.75, [primary_entity, env], "Environment")
        add_candidate(f"{env} {actions[0] if actions else ''}", 0.65, [env], "Environment + Action")
        
        # Inject shot_type for commercial folksonomies
        cam_string = f"{env} {camera}"
        if not is_inst and shot_type:
            cam_string += f" {shot_type}"
        add_candidate(cam_string, 0.60, [env], "Environment + Camera")
        
        # Absolute Safety Nets
        add_candidate(f"{global_subject} background", 0.50, [global_subject], "Safety Net")
        add_candidate("science background", 0.10, [], "Safety Net")

        # UPDATED: Feature integration for low quality / 4K fallback as requested
        low_quality_candidates = []
        for c in candidates:
            if any(hq in c["query"].lower() for hq in ["4k", "8k", "hd", "uhd"]):
                lq_q = re.sub(r'\b(4k|8k|hd|uhd)\b', '', c["query"], flags=re.IGNORECASE)
                lq_q = " ".join(lq_q.split())
                if lq_q:
                    low_quality_candidates.append({"query": lq_q, "score": c["score"] - 0.05, "intent": c["intent"] + " (LQ Fallback)"})
        candidates.extend(low_quality_candidates)

        # Semantic Deduplication via Set Hashing
        seen_sets = set()
        unique_candidates = []
        for c in sorted(candidates, key=lambda x: x["score"], reverse=True):
            q_set = frozenset(c["query"].split())
            if q_set not in seen_sets:
                seen_sets.add(q_set)
                unique_candidates.append(c)

        # Final Selection
        best_cand = unique_candidates[0] if unique_candidates else {"query": "science background", "score": 0.0}
        raw_best_query = best_cand["query"]
        
        best_query = SearchQueryGenerationEngine._format_dialect(raw_best_query, provider_matrix.syntax_dialect)

        # Negative Constraint Injection
        negatives = SearchQueryGenerationEngine.get_negative_constraints(provider_matrix.provider_name, global_domain)
        final_string = f"{best_query}{negatives}".strip()

        # Event 2: Scene Retrieval Telemetry
        telemetry = {
            "event": "Scene_Retrieval_Telemetry",
            "sentence": s2_node.script_text,
            "visual_asset_graph": {
                "primary": vag.primary_entity,
                "actions": vag.visible_actions,
                "relationships": vag.relationships,
                "environment": vag.environment
            },
            "provider_plan": ppe_plan.tier_1_parallel,
            "candidate_queries": [{"q": c["query"], "score": round(c["score"], 2)} for c in unique_candidates[:3]],
            "winning_query": final_string,
            "provider": provider_matrix.provider_name,
            "expected_confidence": confidence,
            "download_success": None, 
            "download_failure_reason": None 
        }
        logger.info(json.dumps(telemetry))

        return final_string

# ==============================================================================
# MODULE 6: AGENTIC WORKFLOWS (Interface Layer)
# ==============================================================================

class AgentWorkflows:
    @staticmethod
    def run_knowledge_agent(candidates: List[Dict], analytics: str) -> Optional[EntityGraph]:
        formatted_cands = "".join([f"[{i}] {c['title']} - {c['summary'][:150]}...\n" for i, c in enumerate(candidates)])
        
        prompt = f"""
        Article Title:
        {article['title']}
        
        Article Summary:
        {article['summary']}
        
        Global Subject:
        {graph.global_subject}
        
        Viral Angle:
        {graph.viral_angle}
        
        You are an award-winning documentary writer, science storyteller and cinematic sequence planner.
        
        Your task is NOT to write eight independent facts.
        
        Your task is to write ONE continuous visual story.
        
        Rules
        
        - Produce approximately 30 seconds of narration (75–90 spoken words).
        - Produce EXACTLY 8 scenes.
        - Every scene contains exactly ONE sentence.
        - Every scene MUST continue naturally from the previous scene.
        - Every scene MUST make the viewer want to watch the next one.
        - Every scene MUST have a clear visual that can be filmed.
        - The narration must feel like one documentary sequence, never a list of facts.
        - Maintain ONE central storyline from Scene 1 until Scene 8.
        - Do not introduce unrelated locations, subjects or ideas unless required by the story.
        - Every sentence must logically answer or expand the previous sentence.
        - Each scene should increase curiosity, tension or understanding.
        - Build toward one satisfying final reveal.
        - Never reset the topic midway.
        - Never jump to another scientific fact.
        - Never write isolated educational statements.
        - Never summarize.
        - Never repeat information.
        - Never repeat sentence structure.
        - Never use:
          - "Scientists say"
          - "Researchers found"
          - "According to studies"
          - "Interestingly"
          - "In fact"
        - Use conversational English.
        - Keep every sentence between 8 and 12 words.
        
        Visual continuity rules
        
        - Think like a documentary editor.
        - Every scene should visually connect with the previous scene.
        - Prefer camera progression over topic progression.
        - Move from:
          Wide Scene
          →
          Medium Scene
          →
          Close Detail
          →
          Evidence
          →
          Reveal
        
        Keyword rules
        
        - "kw" is ONLY the dominant visible subject of that scene.
        - Keep keywords concrete and searchable.
        - Use nouns only.
        - Do not use concepts.
        - Do not use adjectives.
        - Do not use emotions.
        - Do not use scientific theories.
        - Keep keywords consistent with the story progression.
        
        Bad example
        
        Scene 1
        Radio telescope
        
        Scene 2
        Scientists
        
        Scene 3
        Galaxy
        
        Scene 4
        Moon
        
        Scene 5
        Sand
        
        Good example
        
        Scene 1
        Radio telescope
        
        Scene 2
        Control room
        
        Scene 3
        Signal monitor
        
        Scene 4
        Radio signal
        
        Scene 5
        Galaxy
        
        Scene 6
        Star system
        
        Scene 7
        Exoplanet
        
        Scene 8
        Earth
        
        Before returning the response, verify:
        
        - The story can be read from Scene 1 to Scene 8 without any topic jump.
        - Every scene depends on the previous one.
        - Removing any scene breaks the story.
        - The viewer should never feel the narration restarted.
        - Every keyword represents the primary visible object in its scene.
        
        Return ONLY valid JSON.
        
        {{
          "scenes": [
            {{
              "text": "...",
              "kw": "..."
            }},
            {{
              "text": "...",
              "kw": "..."
            }},
            {{
              "text": "...",
              "kw": "..."
            }},
            {{
              "text": "...",
              "kw": "..."
            }},
            {{
              "text": "...",
              "kw": "..."
            }},
            {{
              "text": "...",
              "kw": "..."
            }},
            {{
              "text": "...",
              "kw": "..."
            }},
            {{
              "text": "...",
              "kw": "..."
            }}
          ]
        }}
        """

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
    def run_scenegraph_agent(article: Dict, graph: EntityGraph) -> List[SceneMemory]:
        # UPDATED: Using exact script prompt extracted from main.py as requested.
        prompt = f"""
        Article Title:
        {article['title']}
        
        Article Summary:
        {article['summary']}
        
        You are an elite short-form science storyteller creating a viral documentary script for YouTube Shorts, Instagram Reels and TikTok.
        
        Your objective is maximum viewer retention, curiosity and visual storytelling.
        
        Rules:
        
        - Produce a narration lasting approximately 30 seconds (about 75–90 spoken words).
        - Create EXACTLY 8 scenes.
        - Every scene must contain exactly one short narration sentence.
        - The first scene must immediately create curiosity without using repetitive openings such as:
          - "Have you ever wondered..."
          - "What if I told you..."
        - Start directly with the most surprising visual fact.
        - Every sentence must naturally lead into the next one to create continuous curiosity.
        - Every sentence must describe something that can be physically shown on screen.
        - Avoid abstract explanations unless they are tied to visible objects or events.
        - Never repeat information.
        - Never repeat the same wording or sentence structure.
        - Avoid introductions, conclusions, greetings or summaries.
        - Avoid phrases such as:
          - Scientists say...
          - Researchers found...
          - According to studies...
          unless absolutely necessary for accuracy.
        - Use simple conversational English suitable for a global audience.
        - Keep each sentence between 8 and 12 words.
        - Every scene must focus on one dominant visible subject.
        - The keyword ("kw") must be the primary visible object, animal, person, machine, place or natural phenomenon shown in that scene.
        - Choose keywords that are highly searchable in stock footage databases.
        - Do not generate keywords describing emotions, concepts or adjectives.
        
        Return ONLY valid JSON.
        
        {{
          "scenes": [
            {{
              "text": "...",
              "kw": "..."
            }}
          ]
        }}
        """
        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Scene Graph Agent"))
        if not raw_json or 'scenes' not in raw_json or not isinstance(raw_json['scenes'], list):
            return []
            
        scenes = []
        for i, s in enumerate(raw_json['scenes']):
            # Adapt the main.py schema ('kw' and 'text') cleanly to domain models
            text_val = str(s.get("text", s.get("script_text", "Furthermore.")))
            kw_val = str(s.get("kw", s.get("primary_visual_subject", "science object")))
            
            # Formulate spatial continuity logic from original main.py payload
            prev_kw = str(raw_json['scenes'][i-1].get("kw", "none")) if i > 0 else "none"
            
            s["previous_subject"] = prev_kw
            s["primary_visual_subject"] = kw_val
            
            validated = ContinuityEngine.evaluate_spatial_delta(s, graph.global_subject)
            scenes.append(SceneMemory(
                scene_id=i + 1,
                script_text=text_val,
                primary_visual_subject=kw_val,
                visual_scale="medium",
                previous_subject=prev_kw,
                validated_subject=validated
            ))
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

<RULES>
1. Zero Abstraction: NEVER describe concepts, theories, or invisible phenomena. Extract ONLY what is physically visible.
2. The Guiding Question: Always think: "What exact footage would a human search for in a stock database?"
3. Exhaustive Entity Extraction: Extract EVERY visible entity separately into 'secondary_entities'. NEVER merge them (e.g., separate "Lion" and "Zebra").
4. Exhaustive Action Extraction: Extract EVERY possible literal, kinetic verb into the 'visible_actions' array. Do not use abstract verbs.
5. Strict Tagging: Separate 'scientific_tags' (Latin names, NASA missions) from 'commercial_tags' (aesthetic modifiers).
6. Priority & Confidence: Assign a 'priority' score (0-100) based on narrative visual dominance. Assign a 'confidence' score (0.0-1.0) estimating the likelihood of this footage existing in public stock databases.
</RULES>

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
        if not raw_json or 'visual_asset_graph' not in raw_json:
            return []
        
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

<RULES>
1. Visual Alignment: Never describe theories, abstract news events, or complex equations in the metadata.
2. Literal Tagging: Ensure the tags reflect the literal visual footage shown.
3. The Guiding Question: Always think: "What exact footage would a human search for?" Your metadata must match human search behavior for visual content.
4. Formatting: Generate a visceral, curiosity-inducing YouTube title (under 80 characters) and exactly 5 high-volume, visually relevant tags.
</RULES>

<OUTPUT_SCHEMA>
Respond ONLY in valid JSON matching this structure:
{{
  "youtube_title": "Visceral Title Here! #shorts",
  "caption": "Engaging hook and brief summary mapping to the visuals. #science #shorts",
  "youtube_tags": ["visual_tag1", "visual_tag2", "visual_tag3", "visual_tag4", "visual_tag5"]
}}
</OUTPUT_SCHEMA>"""
        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt, "Metadata Agent"))
        if not raw_json:
            return RetrievalMetadata("Fascinating Science", "Mind blowing facts!", ["science"])
            
        return RetrievalMetadata(
            youtube_title=str(raw_json.get("youtube_title", "Science #shorts")),
            caption=str(raw_json.get("caption", "#science #shorts")),
            youtube_tags=raw_json.get("youtube_tags", ["science", "facts"])
        )

# ==============================================================================
# MODULE 7: EGRESS ADAPTER (Interface Layer)
# ==============================================================================

class LegacyCompatibilityAdapter:
    """Collapses the complex fragmented VAG architecture back into legacy schemas."""
    
    @staticmethod
    def _apply_failsafe_query(global_subject: str, domain: str, provider: str = "Pexels") -> str:
        """Helper to ensure silent fallbacks correctly apply DRY negative constraints."""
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
        
        legacy_scenes = []
        ppe = ProviderPlanningEngine()
        
        for i, s2_node in enumerate(scenes):
            vag = retrieval_data[i] if i < len(retrieval_data) else None
            
            if vag:
                plan = ppe.generate_provider_plan(s2_node.scene_id, domain, vag.primary_entity)
                primary_provider = plan.tier_1_parallel[0] if plan.tier_1_parallel else "Pexels"
                pcm = ppe.get_provider_capability(primary_provider)
                
                if pcm:
                    final_query = SearchQueryGenerationEngine.compile_best_query(
                        vag, s2_node, domain, global_subject, pcm, plan
                    )
                else:
                    final_query = LegacyCompatibilityAdapter._apply_failsafe_query(global_subject, domain, primary_provider)
            else:
                final_query = LegacyCompatibilityAdapter._apply_failsafe_query(global_subject, domain)
            
            legacy_scenes.append({
                "text": s2_node.script_text,
                "search_query": final_query,
                "image_prompt": "" # Strictly enforcing Zero Generative policy
            })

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

def generate_unified_content(posted_links: List[str]) -> Tuple[Dict[str, str], Dict[str, Any]]:
    """
    Public entry point maintaining strict legacy compatibility with main.py.
    Orchestrates the entire Pure Retrieval Pipeline DAG.
    """
    posted_set = set(posted_links)
    candidates = []
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        results = executor.map(NetworkClient.fetch_feed_task, SCIENCE_FEEDS)
        for entries in results:
            for e in entries:
                if e['link'] not in posted_set:
                    candidates.append(e)
                    
    if not candidates: 
        return FALLBACK_ARTICLE, FALLBACK_SCRIPT
        
    random.shuffle(candidates)
    candidates = candidates[:12]
    
    analytics = NetworkClient.get_youtube_growth_analytics()
    
    try:
        # Cognitive Phase
        entity_graph = AgentWorkflows.run_knowledge_agent(candidates, analytics)
        if not entity_graph:
            return candidates[0], FALLBACK_SCRIPT
            
        # Secure boundary check mapping LLM selection to real candidate
        sel_idx = entity_graph.selected_index
        if 0 <= sel_idx < len(candidates):
            selected_article = candidates[sel_idx]
        else:
            selected_article = candidates[0]
        
        scenes = AgentWorkflows.run_scenegraph_agent(selected_article, entity_graph)
        if not scenes:
            return selected_article, FALLBACK_SCRIPT
            
        script_full = " ".join([s.script_text for s in scenes])
        
        retrieval_vags = AgentWorkflows.run_retrieval_agent(scenes, entity_graph.global_visual_ontology, entity_graph.global_subject)
        metadata = AgentWorkflows.run_metadata_agent(selected_article['title'], script_full)
        
        # Deterministic Execution Phase (Egress Compilation)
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
        logger.critical(f"Global Pipeline Crash: {e}", exc_info=True)
        return FALLBACK_ARTICLE, FALLBACK_SCRIPT
