# ==============================================================================
# PRO CONTENT CREATOR ENGINE - AI AGENTS MICROSERVICE
# ELITE ENTERPRISE V86.0 - VLM SEMANTIC RETRIEVAL, FFMPEG CLIPPING & CV PIPELINE
# ==============================================================================
# Paradigm: Clean Architecture, Domain-Driven Design (DDD)
# Execution: Thread-Isolated, Deterministic Orchestration of LLM Cognitive Nodes
# Focus: Maximizing precision and recall against stock databases using Fragmented Retrieval.
# CV Update: VLM Semantic Bounding, FFmpeg Precision Extraction, Multi-Candidate Loops.
# ==============================================================================

import os
import re
import sys
import time
import json
import random
import tempfile
import threading
import subprocess
import concurrent.futures
import logging
import uuid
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
    from scenedetect import open_video, SceneManager, split_video_ffmpeg
    from scenedetect.detectors import ContentDetector
    CV_AVAILABLE = True
except ImportError:
    CV_AVAILABLE = False
# ---------------------------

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
    SCIENCE_FEEDS =[
        "http://export.arxiv.org/rss/astro-ph", 
        "https://www.sciencedaily.com/rss/space_time.xml",
        "https://www.sciencedaily.com/rss/matter_energy.xml",
        "https://www.sciencedaily.com/rss/plants_animals.xml",
        "https://www.sciencedaily.com/rss/earth_climate.xml"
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
            except Exception as e:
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
            "concept", "theory"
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
# MODULE 5: DETERMINISTIC ENGINES (Application Layer)
# ==============================================================================

class ProviderPlanningEngine:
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
        primary_entity = ValidationEngine.sanitize_abstract_words(vag.primary_entity)
        env = ValidationEngine.sanitize_abstract_words(vag.environment)
        actions = [ValidationEngine.sanitize_abstract_words(a) for a in vag.visible_actions if a]
        
        candidates = []
        if actions:
            candidates.append(f"{primary_entity} {actions[0]} {env}")
        candidates.append(f"{primary_entity} {env}")
        candidates.append(f"{global_subject} background")
        
        best = SearchQueryGenerationEngine._clamp_length(candidates[0])
        best_query = SearchQueryGenerationEngine._format_dialect(best, provider_matrix.syntax_dialect)
        negatives = SearchQueryGenerationEngine.get_negative_constraints(provider_matrix.provider_name, global_domain)
        
        return f"{best_query}{negatives}".strip()

# ==============================================================================
# MODULE 6: AGENTIC WORKFLOWS (Interface Layer)
# ==============================================================================

class AgentWorkflows:
    @staticmethod
    def run_knowledge_agent(candidates: List[Dict], analytics: str) -> Optional[EntityGraph]:
        formatted_cands = "".join([f"[{i}] {c['title']} - {c['summary'][:150]}...\n" for i, c in enumerate(candidates)])
        
        prompt = f"""You are a Senior Archival Producer for a premium documentary studio.
Select the article with the highest probability of existing in standard stock video databases (Pexels, NASA, Getty).

<CONTEXT>
Viral Analytics: {analytics}
Candidates:
{formatted_cands}
</CONTEXT>

<RULES>
1. Zero Abstraction: You do not care about clever headlines, abstract theories, software updates, or invisible concepts (e.g., "quantum entanglement", "economic inflation").
2. Visual Exclusivity: You only care about literal, physical B-roll.
3. The Guiding Question: Always think: "What exact footage would a human search for?" If the article cannot be visualized with physical objects, animals, people, or natural events, discard it entirely.
4. Selection: Select the ONE article with the most abundant, tangible visual anchors.
5. Global Anchor: Define the 'global_subject' as the absolute most prominent, literal physical noun (e.g., "Volcano", "Great White Shark", "Mars Rover").
</RULES>

<OUTPUT_SCHEMA>
Respond ONLY in valid JSON matching this structure:
{{
  "visual_justification": "Why this article has abundant physical b-roll.",
  "selected_index": 0,
  "scientific_domain": "space | biology | geology | technology | general",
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
            if not vis_subj: 
                vis_subj = graph.global_subject
                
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
# MODULE 7.5: VIDEO PROCESSING ENGINE (VLM, OpenCV Tech, Hierarchical APIs)
# ==============================================================================

class SemanticRanker:
    _model = None
    _model_loaded = False

    @classmethod
    def compute_similarity(cls, query: str, text: str) -> float:
        if not text: return 0.0
        
        if not cls._model_loaded:
            try:
                from sentence_transformers import SentenceTransformer
                cls._model = SentenceTransformer('all-MiniLM-L6-v2')
            except Exception:
                cls._model = None
            cls._model_loaded = True

        if cls._model:
            try:
                from sentence_transformers import util
                emb1 = cls._model.encode(query, convert_to_tensor=True)
                emb2 = cls._model.encode(text, convert_to_tensor=True)
                return float(util.cos_sim(emb1, emb2)[0][0])
            except Exception:
                pass

        import difflib
        return difflib.SequenceMatcher(None, query.lower(), text.lower()).ratio()

class HierarchicalQueryEngine:
    @staticmethod
    def generate_queries(vag: VisualAssetGraphNode, global_subject: str) -> Dict[int, List[str]]:
        subj = ValidationEngine.sanitize_abstract_words(vag.primary_entity) or ValidationEngine.sanitize_abstract_words(global_subject)
        actions = [ValidationEngine.sanitize_abstract_words(a) for a in vag.visible_actions if a]
        env = ValidationEngine.sanitize_abstract_words(vag.environment)
        secs = [ValidationEngine.sanitize_abstract_words(e) for e in vag.secondary_entities if e]
        
        stage_1, stage_2, stage_3 = [], [], []

        # Stage 1: High Precision (Subject + Action + Object/Env)
        if actions:
            for a in actions:
                if secs: stage_1.append(f"{subj} {a} {secs[0]}")
                if env: stage_1.append(f"{subj} {a} {env}")
                if not secs and not env: stage_1.append(f"{subj} {a}")
        elif secs and env:
            stage_1.append(f"{subj} {secs[0]} {env}")
            
        # Stage 2: Medium Precision (Subject + Action OR Subject + Env/Obj)
        if actions:
            for a in actions: stage_2.append(f"{subj} {a}")
        if env:
            stage_2.append(f"{subj} {env}")
        if secs:
            for s in secs: stage_2.append(f"{subj} {s}")

        # Stage 3: Broad Fallback (Max Recall)
        stage_3.append(subj)
        if env: stage_3.append(env)
        for t in vag.search_tags:
            stage_3.append(ValidationEngine.sanitize_abstract_words(t))

        def clean_list(q_list: List[str]) -> List[str]:
            cleaned = []
            seen = set()
            for q in q_list:
                words = q.split()
                if not words: continue
                unique_words = list(dict.fromkeys(words))[:5]
                final_q = " ".join(unique_words)
                if final_q not in seen:
                    seen.add(final_q)
                    cleaned.append(final_q)
            return cleaned

        return {
            1: clean_list(stage_1),
            2: clean_list(stage_2),
            3: clean_list(stage_3)
        }

class PexelsPixabayAcquisitionEngine:
    @staticmethod
    def get_candidate_urls(query: str, provider: str) -> List[str]:
        videos = PexelsPixabayAcquisitionEngine._fetch_from_api(query, provider)
        if not videos: return []
        
        for v in videos:
            title = v.get("title", "")
            desc = v.get("description", "")
            tags = v.get("tags", "")
            if isinstance(tags, list): tags = " ".join(tags)
            
            combined_text = f"{title} {desc} {tags}".strip().lower()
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
            
            views = v.get("views", 0)
            pop_score = min(1.0, views / 100000.0)
            
            width, height = v.get("width", 0), v.get("height", 0)
            if width < height: ori_score = 1.0
            elif width == height: ori_score = 0.7
            else: ori_score = 0.4
            
            v["final_score"] = (0.50 * sem_score + 0.20 * kw_score + 0.10 * res_score + 
                                0.10 * dur_score + 0.05 * pop_score + 0.05 * ori_score)

        sorted_videos = sorted(videos, key=lambda x: x["final_score"], reverse=True)
        return [v["url"] for v in sorted_videos[:3]] # Return top 3 candidates

    @staticmethod
    def _fetch_from_api(query: str, provider: str) -> List[Dict]:
        results = []
        if provider.lower() == "pexels":
            key = os.getenv("PEXELS_API_KEY")
            if not key: return []
            url = f"https://api.pexels.com/videos/search?query={requests.utils.quote(query)}&per_page=15"
            try:
                res = session.get(url, headers={"Authorization": key}, timeout=10)
                if res.status_code == 200:
                    data = res.json()
                    for v in data.get("videos", []):
                        files = sorted(v.get("video_files", []), key=lambda x: x.get("width", 0) * x.get("height", 0), reverse=True)
                        if files:
                            results.append({
                                "url": files[0].get("link"),
                                "title": v.get("url", "").split("/")[-2].replace("-", " ") if v.get("url") else "",
                                "tags": "", 
                                "description": v.get("user", {}).get("name", ""),
                                "width": v.get("width", 0), "height": v.get("height", 0),
                                "duration": v.get("duration", 0), "views": 0 
                            })
            except Exception: pass

        elif provider.lower() == "pixabay":
            key = os.getenv("PIXABAY_API_KEY")
            if not key: return []
            url = f"https://pixabay.com/api/videos/?key={key}&q={requests.utils.quote(query)}&per_page=15"
            try:
                res = session.get(url, timeout=10)
                if res.status_code == 200:
                    data = res.json()
                    for v in data.get("hits", []):
                        v_data = v.get("videos", {}).get("large") or v.get("videos", {}).get("medium")
                        if v_data and v_data.get("url"):
                            results.append({
                                "url": v_data.get("url"), "title": "", "tags": v.get("tags", ""),
                                "description": "", "width": v_data.get("width", 0),
                                "height": v_data.get("height", 0), "duration": v.get("duration", 0),
                                "views": v.get("views", 0)
                            })
            except Exception: pass
        return results

class InstitutionalAcquisitionEngine:
    @staticmethod
    def get_candidate_urls(search_query: str, agency: str) -> List[str]:
        urls = []
        if not search_query: return urls
        try:
            clean_query = re.sub(r'[^a-zA-Z0-9\s]', '', search_query).strip()
            if agency in ["NOAA", "USGS", "ESA"]:
                clean_query = f"{agency} {clean_query}"

            url = f"https://images-api.nasa.gov/search?q={requests.utils.quote(clean_query)}&media_type=video"
            res = session.get(url, timeout=10)
            if res.status_code != 200: return urls
            
            items = res.json().get("collection", {}).get("items", [])
            for item in items[:10]: 
                href_collection = item.get("href")
                if not href_collection: continue
                
                href_collection = href_collection.replace("http://", "https://")
                coll_res = session.get(href_collection, timeout=5)
                if coll_res.status_code != 200: continue
                
                links = coll_res.json()
                mp4_links = [l.replace("http://", "https://") for l in links if l.endswith("~mobile.mp4") or l.endswith("~orig.mp4")]
                if not mp4_links: continue
                
                video_url = mp4_links[0]
                metadata_links = [l.replace("http://", "https://") for l in links if l.endswith("metadata.json")]
                duration = None
                
                if metadata_links:
                    try:
                        meta_res = session.get(metadata_links[0], timeout=5)
                        if meta_res.status_code == 200:
                            duration_str = meta_res.json().get("AVAIL:Duration")
                            if duration_str:
                                parts = duration_str.split(':')
                                duration = sum(float(x) * 60 ** i for i, x in enumerate(reversed(parts)))
                    except Exception: pass
                
                if duration is not None:
                    if duration <= 120.0:
                        urls.append(video_url)
                        if len(urls) >= 3: break
                    continue 
                
                if CV_AVAILABLE:
                    try:
                        cap = cv2.VideoCapture(video_url)
                        if cap.isOpened():
                            fps, frame_count = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
                            cap.release()
                            if fps > 0 and frame_count > 0 and (frame_count / fps) <= 120.0:
                                urls.append(video_url)
                                if len(urls) >= 3: break
                    except Exception: pass
                else: 
                    urls.append(video_url)
                    if len(urls) >= 3: break
        except Exception: pass
        return urls

class CoverrAcquisitionEngine:
    @staticmethod
    def get_candidate_urls(search_query: str) -> List[str]:
        if not search_query: return []
        try:
            clean_query = re.sub(r'[^a-zA-Z0-9\s]', '', search_query).strip()
            urls = []
            
            pexels_key = os.getenv("PEXELS_API_KEY")
            if pexels_key:
                url = f"https://api.pexels.com/videos/search?query={requests.utils.quote(clean_query)}&per_page=3"
                res = session.get(url, headers={"Authorization": pexels_key}, timeout=10)
                if res.status_code == 200:
                    for v in res.json().get("videos", []):
                        if v.get("video_files"):
                            files = sorted(v["video_files"], key=lambda x: x.get("width", 0), reverse=True)
                            urls.append(files[0].get("link"))
                if urls: return urls
            
            pixabay_key = os.getenv("PIXABAY_API_KEY")
            if pixabay_key:
                url = f"https://pixabay.com/api/videos/?key={pixabay_key}&q={requests.utils.quote(clean_query)}&per_page=3"
                res = session.get(url, timeout=10)
                if res.status_code == 200:
                    for v in res.json().get("hits", []):
                        v_data = v.get("videos", {}).get("large") or v.get("videos", {}).get("medium")
                        if v_data and v_data.get("url"):
                            urls.append(v_data.get("url"))
            return urls
        except Exception: pass
        return []

class OpenCVTechnicalAnalyzer:
    @staticmethod
    def analyze(video_path: str) -> Tuple[bool, List[Dict]]:
        """Strictly for technical analysis: shot detection and blur/sharpness calculation."""
        if not CV_AVAILABLE: return False, []
        try:
            video = open_video(video_path)
            scene_manager = SceneManager()
            scene_manager.add_detector(ContentDetector(threshold=27.0))
            scene_manager.detect_scenes(video)
            cuts = scene_manager.get_scene_list()
            
            tech_data = []
            cap = cv2.VideoCapture(video_path)
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            
            if not cuts:
                total_frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
                duration = total_frames / fps if fps else 10.0
                cuts = [(0.0, duration)] 
            
            max_sharpness = 0.0
            for idx, scene in enumerate(cuts):
                start_sec = scene[0].get_seconds() if hasattr(scene[0], 'get_seconds') else 0.0
                end_sec = scene[1].get_seconds() if hasattr(scene[1], 'get_seconds') else scene[1]
                
                mid_sec = start_sec + (end_sec - start_sec) / 2.0
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(mid_sec * fps))
                ret, frame = cap.read()
                sharpness = 0.0
                if ret:
                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    sharpness = cv2.Laplacian(gray, cv2.CV_64F).var()
                    
                if sharpness > max_sharpness: max_sharpness = sharpness
                
                tech_data.append({
                    "scene_index": idx,
                    "start": round(start_sec, 2),
                    "end": round(end_sec, 2),
                    "sharpness": round(sharpness, 2)
                })
                
            cap.release()
            is_usable = max_sharpness > 5.0 # Reject solidly blurry clips entirely
            return is_usable, tech_data
        except Exception as e:
            logger.warning(f"OpenCV Technical Analysis Failed: {e}")
            return False, []

class VLMSemanticRanker:
    @staticmethod
    def evaluate_video(video_path: str, script: str, vag: VisualAssetGraphNode, query: str, tech_data: List[Dict]) -> Optional[Dict]:
        """Uses VLM to assess semantic similarity and extract exact timestamp boundaries."""
        if not client: return None
        
        prompt = f"""You are a Principal AI Video Editor. Evaluate this candidate video against the following scene requirements.

        SCENE SCRIPT: "{script}"
        PRIMARY SUBJECT: "{vag.primary_entity}"
        VISIBLE ACTIONS: {vag.visible_actions}
        ENVIRONMENT: "{vag.environment}"
        SEARCH QUERY USED: "{query}"
        
        TECHNICAL ANALYSIS (OpenCV Scene Boundaries & Sharpness):
        {json.dumps(tech_data, indent=2)}
        
        TASK:
        1. Determine if this video semantically matches the scene requirements.
        2. If it does, specify the exact start and end timestamps (in seconds) of the best continuous segment. Use the technical boundaries to help you find clean cuts without blurry frames.
        3. Assign a match_score from 0.0 to 1.0. A score > 0.70 means it is usable.
        
        Return ONLY valid JSON:
        {{
            "match_score": 0.85,
            "is_valid": true,
            "start_time": 1.2,
            "end_time": 5.4,
            "reasoning": "Brief explanation of why this segment matches semantically."
        }}
        """
        video_file = None
        try:
            video_file = client.files.upload(file=video_path)
            while True:
                video_file = client.files.get(name=video_file.name)
                state_str = str(video_file.state).upper()
                if "PROCESSING" in state_str:
                    time.sleep(2)
                elif "FAILED" in state_str:
                    raise ValueError("Gemini Video Processing Failed")
                else:
                    break
                    
            response = client.models.generate_content(
                model='gemini-1.5-flash',
                contents=[video_file, prompt],
                config=types.GenerateContentConfig(response_mime_type="application/json")
            )
            
            try: client.files.delete(name=video_file.name)
            except: pass
            
            res_dict = ValidationEngine.parse_native_json(response.text)
            return res_dict
        except Exception as e:
            logger.warning(f"VLM Analysis Error: {e}")
            if video_file:
                try: client.files.delete(name=video_file.name)
                except: pass
            return None

class VideoClippingEngine:
    @staticmethod
    def extract(video_path: str, start: float, end: float) -> Optional[str]:
        """Uses raw FFmpeg to precisely extract the semantic segment."""
        temp_dir = tempfile.gettempdir()
        out_path = os.path.join(temp_dir, f"clip_{uuid.uuid4().hex[:8]}.mp4")
        try:
            cmd = [
                "ffmpeg", "-y", 
                "-ss", str(start), 
                "-i", video_path, 
                "-t", str(end - start), 
                "-c:v", "libx264", "-preset", "fast", "-crf", "23",
                "-c:a", "aac",
                out_path
            ]
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            if os.path.exists(out_path):
                return out_path
        except Exception as e:
            logger.warning(f"FFmpeg Clipping Failed: {e}")
        return None

class VideoRetrievalOrchestrator:
    @staticmethod
    def fallback_sharpest_extraction(video_path: str, tech_data: List[Dict]) -> Optional[str]:
        if not tech_data: return video_path
        best_scene = max(tech_data, key=lambda x: x["sharpness"])
        if best_scene["end"] - best_scene["start"] < 1.0: return video_path
        return VideoClippingEngine.extract(video_path, best_scene["start"], best_scene["end"]) or video_path

    @staticmethod
    def find_best_video(vag: VisualAssetGraphNode, s2_node: SceneMemory, global_subject: str, provider: str) -> Tuple[str, str]:
        queries_by_stage = HierarchicalQueryEngine.generate_queries(vag, global_subject)
        temp_dir = tempfile.gettempdir()
        
        for stage in [1, 2, 3]:
            queries = queries_by_stage.get(stage, [])
            for query in queries:
                candidates = []
                if provider in ["NASA", "NOAA", "USGS", "ESA"]:
                    candidates = InstitutionalAcquisitionEngine.get_candidate_urls(query, provider)
                elif provider == "Coverr":
                    candidates = CoverrAcquisitionEngine.get_candidate_urls(query)
                elif provider in ["Pexels", "Pixabay"]:
                    candidates = PexelsPixabayAcquisitionEngine.get_candidate_urls(query, provider)

                for cand_url in candidates:
                    temp_path = os.path.join(temp_dir, f"raw_{uuid.uuid4().hex[:8]}.mp4")
                    try:
                        with session.get(cand_url, stream=True, timeout=20) as r:
                            r.raise_for_status()
                            with open(temp_path, 'wb') as f:
                                for chunk in r.iter_content(chunk_size=8192):
                                    f.write(chunk)
                                    
                        is_usable, tech_data = OpenCVTechnicalAnalyzer.analyze(temp_path)
                        if not is_usable:
                            os.remove(temp_path)
                            continue
                            
                        vlm_res = VLMSemanticRanker.evaluate_video(temp_path, s2_node.script_text, vag, query, tech_data)
                        
                        if vlm_res and vlm_res.get("is_valid") and vlm_res.get("match_score", 0.0) >= 0.70:
                            out_path = VideoClippingEngine.extract(temp_path, vlm_res["start_time"], vlm_res["end_time"])
                            os.remove(temp_path)
                            if out_path:
                                return query, out_path
                        
                        elif not vlm_res:
                            # Graceful degradation if VLM API fails (e.g. rate limit, connection)
                            out_path = VideoRetrievalOrchestrator.fallback_sharpest_extraction(temp_path, tech_data)
                            os.remove(temp_path)
                            if out_path:
                                return query, out_path
                                
                        if os.path.exists(temp_path): os.remove(temp_path)
                    except Exception as e:
                        if os.path.exists(temp_path): os.remove(temp_path)
                        continue
        return "", ""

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
        
        legacy_scenes = []
        ppe = ProviderPlanningEngine()
        
        for i, s2_node in enumerate(scenes):
            vag = retrieval_data[i] if i < len(retrieval_data) else None
            final_query = ""
            local_filepath = ""
            
            if vag:
                plan = ppe.generate_provider_plan(s2_node.scene_id, domain, vag.primary_entity)
                primary_provider = plan.tier_1_parallel[0] if plan.tier_1_parallel else "Pexels"
                pcm = ppe.get_provider_capability(primary_provider)
                
                if pcm:
                    if primary_provider in ["NASA", "NOAA", "USGS", "ESA", "Coverr", "Pexels", "Pixabay"]:
                        logger.info(f"Triggering Orchestrated Search for Scene {s2_node.scene_id} [Provider: {primary_provider}]")
                        final_query, local_filepath = VideoRetrievalOrchestrator.find_best_video(vag, s2_node, global_subject, primary_provider)
                        
                        # Fallback if the full 3-stage loop found absolutely nothing
                        if not final_query:
                            final_query = LegacyCompatibilityAdapter._apply_failsafe_query(global_subject, domain, primary_provider)
                    else:
                        final_query = SearchQueryGenerationEngine.compile_best_query(vag, s2_node, domain, global_subject, pcm, plan)
                else:
                    final_query = LegacyCompatibilityAdapter._apply_failsafe_query(global_subject, domain, primary_provider)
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

def generate_unified_content(posted_links: List[str]) -> Tuple[Dict[str, str], Dict[str, Any]]:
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
        # [STAGE 1] Knowledge Architect
        entity_graph = AgentWorkflows.run_knowledge_agent(candidates, analytics)
        if not entity_graph:
            return candidates[0], FALLBACK_SCRIPT
            
        sel_idx = entity_graph.selected_index
        if 0 <= sel_idx < len(candidates):
            selected_article = candidates[sel_idx]
        else:
            selected_article = candidates[0]
        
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
        
        # [STAGE 5] Egress Compilation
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
