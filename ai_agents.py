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
    SCIENCE_FEEDS = [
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
# MODULE 0: TELEMETRY & LOGGING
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
# Strict, immutable data structures enforcing Domain boundaries via __post_init__.
# ==============================================================================

@dataclass(frozen=True)
class EntityGraph:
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
class LexicalFacet:
    """
    Overloaded class: Originally 4 lexical axes, now the data carrier for the 
    rich Visual Asset Graph (VAG) to maintain signature compatibility.
    """
    scene_id: int
    scientific_taxonomy: str
    layman_term: str # Used to transport the VAG JSON string
    kinetic_action: str
    environment: str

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
                except Exception as e:
                    logger.warning(f"Corrupted usage tracker ({e}). Resetting.")
                    
            if usage["calls"] >= MAX_DAILY_CALLS:
                logger.critical(f"Daily API limit reached ({MAX_DAILY_CALLS}). Exiting safely.")
                sys.exit(0)
                
            usage["calls"] += 1
            
            try:
                fd, temp_path = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(USAGE_FILE)))
                with os.fdopen(fd, 'w', encoding="utf-8") as f:
                    json.dump(usage, f)
                os.replace(temp_path, USAGE_FILE)
            except Exception as e:
                logger.error(f"Atomic file write failed for USAGE_FILE: {e}")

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
# MODULE 3: NETWORK CLIENT (Infrastructure Layer)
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
            logger.debug(f"Feed fetch failed for {url}: {ex}")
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
    def ask_llm_with_retry(prompt_text: str, expect_json: bool = True) -> Optional[str]:
        UsageTracker.check_daily_limit()
        UsageTracker.wait_for_rate_limit()
        
        if len(prompt_text) > 25000:
            prompt_text = prompt_text[:25000] + "\n[CONTENT TRUNCATED]"
            logger.warning("Prompt truncated to protect context window limit.")

        # Attempt Gemini using modern SDK
        if client:
            try:
                # Use gemini-2.5-flash as default, fallback to 1.5-pro
                model_name = "gemini-2.5-flash"
                config = types.GenerateContentConfig(
                    temperature=0.7,
                    response_mime_type="application/json" if expect_json else "text/plain"
                )
                
                # Retry loop
                for _ in range(2):
                    try:
                        response = client.models.generate_content(
                            model=model_name,
                            contents=prompt_text,
                            config=config
                        )
                        if response and response.text:
                            return response.text.strip()
                    except Exception as e:
                        # Fallback if 2.5 is unavailable or hits rate limits
                        if "429" in str(e):
                            time.sleep(5)
                            model_name = "gemini-1.5-pro"
                
            except Exception as e:
                logger.warning(f"Modern Gemini SDK failed: {e}. Cascading...")

        # Fallback to Azure GitHub Models if Gemini fails or is unconfigured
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
                            return data['choices'][0]['message']['content'].strip()
                except Exception:
                    pass
                time.sleep(3)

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
        except json.JSONDecodeError as e:
            if cleaned.count("[") > cleaned.count("]"): cleaned += "]"
            if cleaned.count("{") > cleaned.count("}"): cleaned += "}"
            try:
                return json.loads(cleaned)
            except json.JSONDecodeError:
                logger.error(f"FATAL JSON Parse Error: {e}")
                return None

    @staticmethod
    def sanitize_abstract_words(text: str) -> str:
        banned = [
            "beautiful", "scary", "terrifying", "discovery", "amazing", "truth",
            "mysterious", "secret", "incredible", "fascinating", "shocking"
        ]
        words = text.lower().split()
        return " ".join([w for w in words if w not in banned])

# ==============================================================================
# MODULE 5: DETERMINISTIC ENGINES (Application Layer)
# ==============================================================================

class ContinuityEngine:
    @staticmethod
    def evaluate_spatial_delta(scene: Dict[str, Any], global_subject: str) -> str:
        prev = str(scene.get("previous_subject", "")).lower()
        curr = str(scene.get("primary_visual_subject", "science object")).lower()
        if prev and prev != "none" and curr and curr != "none":
            if not any(word in curr for word in prev.split()):
                logger.info(f"SMMG Bridging Protocol Activated: [{prev}] -> [{curr}]")
                return f"{global_subject} {curr}"
        return curr

class ProviderPlanningEngine:
    _UNIVERSAL_FALLBACK_PROVIDERS = ("Pexels", "Pixabay")
    
    def __init__(self) -> None:
        self._matrix = (
            ProviderCapabilityMatrix("NASA", ["space", "astrophysics", "aeronautics", "physics"], ["human", "lifestyle"], "REST_LITERAL", 0.95),
            ProviderCapabilityMatrix("ESA", ["space", "astrophysics", "earth"], ["lifestyle"], "REST_LITERAL", 0.85),
            ProviderCapabilityMatrix("NOAA", ["geology", "meteorology", "biology", "earth"], ["lifestyle", "space"], "REST_LITERAL", 0.85),
            ProviderCapabilityMatrix("USGS", ["geology", "earth"], ["space", "biology"], "REST_LITERAL", 0.80),
            ProviderCapabilityMatrix("Pexels", ["technology", "biology", "general"], ["specific mission", "telescope data"], "REST_LITERAL", 0.80),
            ProviderCapabilityMatrix("Pixabay", ["general", "technology", "biology"], [], "REST_LITERAL", 0.90),
            ProviderCapabilityMatrix("Coverr", ["technology", "general"], ["microbiology"], "REST_LITERAL", 0.75),
            ProviderCapabilityMatrix("Archive", ["history", "general", "physics"], ["modern", "4k"], "BOOLEAN_LUCENE", 0.70)
        )

    def calculate_confidence(self, domain: str, target_entity: str) -> Tuple[float, bool]:
        domain = domain.lower()
        word_count = len(target_entity.split())
        length_penalty = max(0.0, (word_count - 2) * 0.15)
        
        domain_baselines = {"space": 0.85, "geology": 0.75, "biology": 0.60, "technology": 0.90, "general": 0.95}
        raw_score = domain_baselines.get(domain, 0.50) - length_penalty
        aggregate_score = max(0.0, min(1.0, float(raw_score)))
        
        requires_parallel = aggregate_score < 0.75
        return aggregate_score, requires_parallel

    def generate_provider_plan(self, scene_id: int, domain: str, target_entity: str) -> ProviderPlan:
        score, requires_parallel = self.calculate_confidence(domain, target_entity)
        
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
            
        if not t2:
            t2 = list(self._UNIVERSAL_FALLBACK_PROVIDERS)
        if not t1:
            t1 = t2[:1]
            t2 = t2[1:] if len(t2) > 1 else list(self._UNIVERSAL_FALLBACK_PROVIDERS)
            
        return ProviderPlan(scene_id, t1, t2)

class SearchQueryGenerationEngine:
    """
    Deterministically compiles, expands, scores, and validates a combinatorial matrix
    of search queries based on the rich Visual Asset Graph (VAG).
    """

    @staticmethod
    def _is_institutional(domain: str) -> bool:
        return domain.lower() in ["space", "astrophysics", "physics", "geology", "earth"]

    @staticmethod
    def _normalize_and_validate(query: str) -> str:
        sanitized = ValidationEngine.sanitize_abstract_words(query)
        words = [w for w in sanitized.split() if w.strip()]
        unique_words = list(dict.fromkeys(words))
        return " ".join(unique_words[:5])

    @staticmethod
    def _format_dialect(query: str, target_provider: str) -> str:
        if not query: return ""
        if target_provider.lower() == "archive":
            words = query.split()
            if not words: return ""
            subject = " ".join(words[:2])
            modifiers = " ".join(words[2:])
            lucene_query = f'subject:"{subject}"'
            if modifiers: lucene_query += f' AND ({modifiers})'
            return f"{lucene_query} AND mediatype:movies"
        return query

    @staticmethod
    def compile_best_query(s3_node: Optional['LexicalFacet'], s2_node: 'SceneMemory', global_domain: str, global_subject: str, target_provider: str = "Pexels", confidence: float = 1.0) -> str:
        """
        Synthesizes the single most powerful query possible from the VAG.
        """
        vag_data = {}
        if s3_node and s3_node.layman_term:
            try:
                vag_data = json.loads(s3_node.layman_term)
            except Exception as e:
                logger.error(f"Failed to parse VAG from LexicalFacet: {e}")

        primary_entity = vag_data.get("primary_entity", "")
        secondary_entities = vag_data.get("secondary_entities", [])
        actions = vag_data.get("actions", [])
        interactions = vag_data.get("interactions", "")
        camera = vag_data.get("camera_intent", s2_node.visual_scale)
        commercial_tags = vag_data.get("commercial_tags", [])
        vag_confidence = vag_data.get("confidence", 0.5)
        
        sci = s3_node.scientific_taxonomy if s3_node else ""
        env = s3_node.environment if s3_node else ""
        action = " ".join(actions) if actions else (s3_node.kinetic_action if s3_node else "")
        val_subj = s2_node.validated_subject

        candidates: List[Dict[str, Any]] = []
        is_inst = SearchQueryGenerationEngine._is_institutional(global_domain)
        effective_confidence = vag_confidence if vag_data else confidence

        def add_candidate(template_str: str, base_score: float, required_fields: List[str], intent: str = "general"):
            missing_count = sum(1 for field in required_fields if not field or not str(field).strip())
            score = base_score - (0.25 * missing_count)
            norm_q = SearchQueryGenerationEngine._normalize_and_validate(template_str)
            if not norm_q: return

            word_count = len(norm_q.split())
            if word_count > 4: score -= 0.10 * (word_count - 4)

            if is_inst and any(tag in norm_q for tag in commercial_tags):
                score -= 0.20
            
            if target_provider.lower() == "archive" and sci and sci in norm_q:
                 score -= 0.15

            candidates.append({"query": norm_q, "score": score, "intent": intent})

        # Plan A: Cohesive Retrieval
        if primary_entity and secondary_entities:
            first_sec = secondary_entities[0]
            if is_inst:
                add_candidate(f"{sci} {first_sec}", 0.80, [sci, first_sec], "cohesive_science")
            else:
                if interactions:
                    interaction_word = interactions.split()[0]
                    add_candidate(f"{primary_entity} {interaction_word} {first_sec}", 0.85, [primary_entity, interaction_word, first_sec], "cohesive_action")
                add_candidate(f"{primary_entity} {first_sec} {env}", 0.80, [primary_entity, first_sec, env], "cohesive_env")

        # Plan B: Fragmented Primary Priority
        if is_inst:
            add_candidate(f"{sci}", 0.95, [sci], "primary_science")
            add_candidate(f"{sci} {env}", 0.85, [sci, env], "primary_science_env")
        else:
            if actions:
                first_action = actions[0]
                add_candidate(f"{primary_entity} {env} {first_action}", 0.90, [primary_entity, env, first_action], "primary_action_env")
                add_candidate(f"{primary_entity} {first_action}", 0.85, [primary_entity, first_action], "primary_action")
            add_candidate(f"{primary_entity} {env}", 0.80, [primary_entity, env], "primary_env")
            add_candidate(f"{primary_entity}", 0.70, [primary_entity], "primary_only")

        # Plan C: Environmental Isolation
        add_candidate(f"{env} {action}", 0.65, [env, action], "env_action")
        if camera in ["macro", "close_up"]:
            target_noun = sci if is_inst and sci else primary_entity
            if target_noun: add_candidate(f"{target_noun} macro", 0.75, [target_noun], "camera_macro")
        elif camera in ["wide", "orbital"]:
            add_candidate(f"{env} landscape", 0.75, [env], "camera_wide")

        # Plan D: Fallbacks
        add_candidate(f"{env} {camera}", 0.40, [env], "fallback_env_camera")
        add_candidate(f"{global_subject} {val_subj}", 0.35, [global_subject], "fallback_global_val")
        add_candidate(f"{global_subject} background", 0.30, [global_subject], "fallback_global_bg")
        add_candidate("science background", 0.10, [], "ultimate_failsafe")

        # Sorting & Deduplication
        seen_queries = set()
        unique_candidates = []
        for c in sorted(candidates, key=lambda x: x["score"], reverse=True):
            q = c["query"]
            if q not in seen_queries:
                seen_queries.add(q)
                unique_candidates.append(c)

        # Final Selection Logic
        best_query = "science background"
        if unique_candidates:
            if effective_confidence < 0.40:
                fallback_found = False
                for c in unique_candidates:
                    if 0.30 <= c["score"] <= 0.75:
                        best_query = c["query"]
                        fallback_found = True
                        break
                if not fallback_found:
                    best_query = unique_candidates[-1]["query"]
            else:
                best_query = unique_candidates[0]["query"]

        best_query = SearchQueryGenerationEngine._format_dialect(best_query, target_provider)

        negatives = ""
        if target_provider.lower() not in ["nasa", "esa", "noaa", "usgs", "archive"]:
            if global_domain in ["space", "biology", "geology"]:
                 negatives = " -3d -animation -illustration -abstract -render"
            else:
                 negatives = " -3d -animation"

        return f"{best_query}{negatives}".strip()

# ==============================================================================
# MODULE 6: AGENTIC WORKFLOWS (Interface Layer)
# ==============================================================================

class AgentWorkflows:
    @staticmethod
    def run_knowledge_agent(candidates: List[Dict], analytics: str) -> Optional[EntityGraph]:
        logger.info("[STAGE 1] Agent 1: Establishing Ontology & Entity Graph...")
        
        formatted_cands = "".join([f"[{i}] {c['title']} - {c['summary'][:150]}...\n" for i, c in enumerate(candidates)])
        
        prompt = f"""You are the Principal Content Strategist for a high-retention science documentary channel.

<CONTEXT>
Viral Analytics: {analytics}
Candidates:
{formatted_cands}
</CONTEXT>

<RULES>
1. Select the topic with the most visceral, awe-inspiring angle.
2. Determine the 'scientific_domain' (Choose ONLY from: space, biology, geology, technology, physics, general).
3. Extract the 'global_subject'. This must be the absolute core noun of the article (e.g., "Black Hole", "Tardigrade").
4. Define the 'global_visual_ontology'. Strictly visual instruction for lighting, scale, and composition (e.g., "Macro lens, shallow depth of field, dark background").
5. Extract 'core_scientific_entities' mentioned in the text. These MUST be literal, physical nouns only. No abstract concepts.
</RULES>

<OUTPUT_SCHEMA>
Respond ONLY in valid JSON matching this structure:
{{
  "reasoning_scratchpad": "Brief justification of virality",
  "selected_index": 0,
  "scientific_domain": "space",
  "global_subject": "core noun",
  "viral_angle": "The core hook",
  "global_visual_ontology": "Strict rules for lighting, scale, composition.",
  "core_scientific_entities": ["Literal Noun 1", "Literal Noun 2"]
}}
</OUTPUT_SCHEMA>"""

        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt))
        if not raw_json or 'selected_index' not in raw_json: return None
        
        return EntityGraph(
            global_subject=str(raw_json.get('global_subject', 'Science object')),
            scientific_domain=str(raw_json.get('scientific_domain', 'general')).lower(),
            viral_angle=str(raw_json.get('viral_angle', 'Fascinating science.')),
            global_visual_ontology=str(raw_json.get('global_visual_ontology', 'Cinematic realism.')),
            entities=raw_json.get('core_scientific_entities', ['Science'])
        )

    @staticmethod
    def run_scenegraph_agent(article: Dict, graph: EntityGraph) -> List[SceneMemory]:
        logger.info("[STAGE 2] Agent 2: Building Stateful Multimodal Memory Graph (SMMG)...")
        prompt = f"""You are a Science Documentary Storyboard Artist. Construct a directed Scene Graph for a 60-second video.

<CONTEXT>
Title: {article['title']}
Summary: {article['summary']}
Viral Angle: {graph.viral_angle}
Global Visual Ontology: {graph.global_visual_ontology}
Available Entities: {json.dumps(graph.entities)}
</CONTEXT>

<RULES>
1. Generate exactly 6 to 14 scenes.
2. Keep 'script_text' punchy (4-8 words max). Sentence 1 MUST be a pattern-interrupt hook.
3. Explicitly declare the 'previous_subject'. If Scene 1, write "none".
4. 'primary_visual_subject' MUST be a concrete, physical noun. It cannot be abstract.
5. Chain of Thought: Write the 'continuity_reasoning' to justify why jumping from the 'previous_subject' to the 'primary_visual_subject' makes visual sense.
</RULES>

<OUTPUT_SCHEMA>
Respond ONLY in valid JSON matching this structure:
{{
  "narrative_arc_plan": "Hook, Build-up, Climax",
  "scenes": [
    {{
      "scene_id": 1,
      "script_text": "Spoken sentence here.",
      "previous_subject": "Subject of prior scene, or 'none'",
      "continuity_reasoning": "Why this cut makes visual sense.",
      "primary_visual_subject": "Literal physical noun",
      "visual_scale": "macro | close_up | medium | wide | orbital | abstract"
    }}
  ]
}}
</OUTPUT_SCHEMA>"""

        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt))
        if not raw_json or 'scenes' not in raw_json or not isinstance(raw_json['scenes'], list):
            return []
            
        scenes = []
        for s in raw_json['scenes']:
            validated = ContinuityEngine.evaluate_spatial_delta(s, graph.global_subject)
            scenes.append(SceneMemory(
                scene_id=int(s.get("scene_id", 0)),
                script_text=str(s.get("script_text", "Furthermore.")),
                primary_visual_subject=str(s.get("primary_visual_subject", "science object")),
                visual_scale=str(s.get("visual_scale", "medium")),
                previous_subject=str(s.get("previous_subject", "none")),
                validated_subject=validated
            ))
        return scenes

    @staticmethod
    def run_retrieval_agent(scenes: List['SceneMemory'], ontology: str) -> List['LexicalFacet']:
        logger.info("[STAGE 3] Agent 3: Generating Visual Asset Graph (Semantic Parsing)...")
        minified = json.dumps([{"id": s.scene_id, "text": s.script_text, "subject": s.validated_subject} for s in scenes])
        
        prompt = f"""You are a Semantic Video Retrieval Parser generating a Visual Asset Graph.

<CONTEXT>
Global Visual Ontology: {ontology}
Scenes: {minified}
</CONTEXT>

<RULES>
Your job is to understand every scene exactly as a human video editor would, thinking frame by frame.
For every scene provided, extract the visual and semantic elements into a strict schema.
Do NOT merge multiple objects. Do NOT generate final search queries. Focus ONLY on visible information.

Extract the following:
1. 'primary_entity': The non-negotiable main physical subject (e.g., "lion", "black hole").
2. 'secondary_entities': Array of expendable background objects or supporting subjects.
3. 'actions': Array of literal kinetic verbs (e.g., ["swimming", "erupting"]).
4. 'interactions': How entities relate physically (e.g., "orbiting", "chasing").
5. 'environment': The setting (e.g., "African savanna", "deep space").
6. 'camera_intent': e.g., "tracking", "static panning".
7. 'shot_type': e.g., "macro", "wide shot", "extreme close-up".
8. 'search_tags': Array of broad colloquial nouns (e.g., ["wildlife", "predator"]).
9. 'scientific_tags': Array of strict taxonomic/mission identifiers (e.g., ["ursus maritimus", "apollo 11"]). Leave empty if not applicable.
10. 'commercial_tags': Array of aesthetic modifiers (e.g., ["cinematic", "4k", "dark"]).
11. 'provider_hints': Array of optimal database types (Choose from: "commercial_folksonomy", "institutional_taxonomy", "archival_index").
12. 'priority': Integer (0-100) indicating importance to the narrative.
13. 'confidence': Float (0.0-1.0) indicating heuristic availability in stock footage.

Maintain the exact array sequence provided in the input.
</RULES>

<OUTPUT_SCHEMA>
Respond ONLY in valid JSON matching this structure:
{{
  "visual_asset_graph": [
    {{
      "scene_id": 1,
      "primary_entity": "black hole",
      "secondary_entities": ["stars", "accretion disk"],
      "actions": ["swirling", "consuming"],
      "interactions": "gravity pulling matter",
      "environment": "deep space",
      "camera_intent": "slow push-in",
      "shot_type": "wide shot",
      "search_tags": ["space", "galaxy", "cosmos"],
      "scientific_tags": ["event horizon"],
      "commercial_tags": ["cinematic", "mysterious"],
      "provider_hints": ["institutional_taxonomy", "commercial_folksonomy"],
      "priority": 100,
      "confidence": 0.85
    }}
  ]
}}
</OUTPUT_SCHEMA>"""

        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt))
        if not raw_json or 'visual_asset_graph' not in raw_json:
            logger.warning("[STAGE 3] Visual Asset Graph generation failed. Returning empty list.")
            return []
        
        facets = []
        
        for node in raw_json.get('visual_asset_graph', []):
            try:
                rich_data = {
                    "primary_entity": str(node.get("primary_entity", "")),
                    "secondary_entities": node.get("secondary_entities", []),
                    "actions": node.get("actions", []),
                    "interactions": str(node.get("interactions", "")),
                    "camera_intent": str(node.get("camera_intent", "")),
                    "shot_type": str(node.get("shot_type", "")),
                    "search_tags": node.get("search_tags", []),
                    "commercial_tags": node.get("commercial_tags", []),
                    "provider_hints": node.get("provider_hints", []),
                    "priority": int(node.get("priority", 50)),
                    "confidence": float(node.get("confidence", 0.5))
                }
                
                scientific_str = " ".join(node.get("scientific_tags", []))
                packaged_rich_data = json.dumps(rich_data)
                action_str = " ".join(node.get("actions", []))
                env_str = str(node.get("environment", ""))

                facets.append(LexicalFacet(
                    scene_id=int(node.get("scene_id", 0)),
                    scientific_taxonomy=scientific_str,
                    layman_term=packaged_rich_data,
                    kinetic_action=action_str,
                    environment=env_str
                ))
            except Exception as e:
                logger.error(f"Error mapping VAG node to LexicalFacet: {e}")
                
        return facets

    @staticmethod
    def run_metadata_agent(title: str, script_full: str) -> RetrievalMetadata:
        logger.info("[STAGE 4] Agent 4: Generating Viral SEO Metadata...")
        prompt = f"""You are an SEO Specialist generating highly viral metadata for a YouTube Shorts video script.

<CONTEXT>
Title Context: {title}
Full Script: {script_full}
</CONTEXT>

<RULES>
1. 'youtube_title' MUST be visceral, curiosity-inducing, and under 80 characters.
2. 'youtube_tags' MUST contain EXACTLY 5 high-volume, relevant keywords.
3. 'caption' MUST be an engaging 1-2 sentence summary ending with #shorts.
</RULES>

<OUTPUT_SCHEMA>
Respond ONLY in valid JSON matching this structure:
{{
  "youtube_title": "Visceral Title Here!",
  "caption": "Engaging hook and brief summary 🤯 #shorts",
  "youtube_tags": ["tag1", "tag2", "tag3", "tag4", "tag5"]
}}
</OUTPUT_SCHEMA>"""
        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt))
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
    @staticmethod
    def map_to_legacy_dict(
        scenes: List[SceneMemory], 
        retrieval_data: List[LexicalFacet], 
        metadata: RetrievalMetadata,
        domain: str,
        global_subject: str,
        script_full: str,
    ) -> Dict[str, Any]:
        
        legacy_scenes = []
        for i, s2_node in enumerate(scenes):
            s3_node = retrieval_data[i] if i < len(retrieval_data) else None
            
            # Here we let the SQGE handle the heavy lifting, passing a default commercial
            # provider just to resolve the dialect correctly for the final legacy output string.
            final_query = SearchQueryGenerationEngine.compile_best_query(
                s3_node, s2_node, domain, global_subject, target_provider="Pexels"
            )
            
            legacy_scenes.append({
                "text": s2_node.script_text,
                "search_query": final_query,
                "image_prompt": ""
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
    logger.info("Initializing Elite Enterprise AI Agents Pipeline...")
    
    posted_set = set(posted_links)
    candidates = []
    
    # [STAGE 0] Parallel RSS Ingestion
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        results = executor.map(NetworkClient.fetch_feed_task, SCIENCE_FEEDS)
        for entries in results:
            for e in entries:
                if e['link'] not in posted_set:
                    candidates.append(e)
                    
    if not candidates: 
        logger.warning("No valid RSS candidates found. Triggering Global Fallback.")
        return FALLBACK_ARTICLE, FALLBACK_SCRIPT
        
    random.shuffle(candidates)
    candidates = candidates[:12]
    
    analytics = NetworkClient.get_youtube_growth_analytics()
    
    try:
        # [STAGE 1] Knowledge Architect
        entity_graph = AgentWorkflows.run_knowledge_agent(candidates, analytics)
        if not entity_graph:
            logger.error("Agent 1 Failed. Triggering Global Fallback.")
            return candidates[0], FALLBACK_SCRIPT
            
        selected_article = candidates[0] 
        logger.info(f"🎯 Selected Topic: {selected_article['title']}")
        
        # [STAGE 2] Scene Graph Builder
        scenes = AgentWorkflows.run_scenegraph_agent(selected_article, entity_graph)
        if not scenes:
            logger.error("Agent 2 Failed. Triggering Global Fallback.")
            return selected_article, FALLBACK_SCRIPT
            
        script_full = " ".join([s.script_text for s in scenes])
        
        # [STAGE 3] Visual Asset Graph Generator
        retrieval_facets = AgentWorkflows.run_retrieval_agent(scenes, entity_graph.global_visual_ontology)
        
        # [STAGE 4] Metadata Generator
        metadata = AgentWorkflows.run_metadata_agent(selected_article['title'], script_full)
        
        # [STAGE 5] Egress Compilation
        logger.info("⚙️ [STAGE 5] Assembling Deterministic SQGE/PPE DAG into Legacy Interface...")
        final_payload = LegacyCompatibilityAdapter.map_to_legacy_dict(
            scenes=scenes,
            retrieval_data=retrieval_facets,
            metadata=metadata,
            domain=entity_graph.scientific_domain,
            global_subject=entity_graph.global_subject,
            script_full=script_full
        )
        logger.info("✅ Pipeline Complete. Handing off to Render Engine.")
        return selected_article, final_payload
        
    except Exception as e:
        logger.critical(f"Pipeline crashed unexpectedly: {e}. Triggering Global Fallback.")
        return FALLBACK_ARTICLE, FALLBACK_SCRIPT
