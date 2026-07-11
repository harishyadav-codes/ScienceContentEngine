# ==============================================================================
# PRO CONTENT CREATOR ENGINE - AI AGENTS MICROSERVICE
# ELITE ENTERPRISE V83.0 - PURE RETRIEVAL OPTIMIZATION (VAG ARCHITECTURE)
# ==============================================================================
# Paradigm: Clean Architecture, Domain-Driven Design (DDD)
# Execution: Thread-Isolated, Deterministic Orchestration of LLM Cognitive Nodes
# Focus: Maximizing precision and recall against stock databases.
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
    # Strictly adhering to SDD logging format
    formatter = logging.Formatter('%(asctime)s | %(levelname)s | [AI_AGENTS] %(message)s')
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

# ==============================================================================
# MODULE 1: DOMAIN MODELS (Data Layer)
# Strict, immutable data structures enforcing Domain boundaries.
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
class VisualAssetGraphNode:
    """The rich semantic node replacing naive lexical facets."""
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
                    pass # Reset silently on corruption
                    
            if usage["calls"] >= MAX_DAILY_CALLS:
                # Hard exit if quotas breached
                sys.exit(0)
                
            usage["calls"] += 1
            
            try:
                fd, temp_path = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(USAGE_FILE)))
                with os.fdopen(fd, 'w', encoding="utf-8") as f:
                    json.dump(usage, f)
                os.replace(temp_path, USAGE_FILE)
            except Exception:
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
    """Manages I/O, LLM routing, and structured AI Inference Telemetry."""
    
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
    def ask_llm_with_retry(prompt_text: str, expect_json: bool = True) -> Optional[str]:
        UsageTracker.check_daily_limit()
        UsageTracker.wait_for_rate_limit()
        
        prompt_size = len(prompt_text)
        if prompt_size > 25000:
            prompt_text = prompt_text[:25000] + "\n[CONTENT TRUNCATED]"
            
        start_time = time.time()
        retries = 0

        # Event 1: AI Inference Telemetry helper
        def log_telemetry(provider: str, model: str, completion_size: int, status: str):
            latency_ms = int((time.time() - start_time) * 1000)
            telemetry = {
                "event": "AI_Inference_Telemetry",
                "provider": provider,
                "model": model,
                "latency_ms": latency_ms,
                "retries": retries,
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
                    else:
                        retries += 1
                except Exception as e:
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
            # Bracket healing
            if cleaned.count("[") > cleaned.count("]"): cleaned += "]"
            if cleaned.count("{") > cleaned.count("}"): cleaned += "}"
            try:
                return json.loads(cleaned)
            except json.JSONDecodeError:
                return None

    @staticmethod
    def sanitize_abstract_words(text: str) -> str:
        """Strips abstract adjectives that break bag-of-words indexers."""
        banned = {
            "beautiful", "scary", "terrifying", "discovery", "amazing", "truth",
            "mysterious", "secret", "incredible", "fascinating", "shocking", 
            "concept", "theory"
        }
        words = text.lower().split()
        return " ".join([w for w in words if w not in banned])

    @staticmethod
    def validate_vag_node(node: Dict[str, Any], global_subject: str) -> Dict[str, Any]:
        """Validates cognitive output and injects missing crucial entities."""
        if not node.get("primary_entity") or str(node["primary_entity"]).strip() == "":
            node["primary_entity"] = global_subject
        
        if not node.get("visible_actions") or len(node["visible_actions"]) == 0:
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
                # Forces spatial bridge
                return f"{global_subject} {curr}"
        return curr if curr else global_subject

# ==============================================================================
# MODULE 5: DETERMINISTIC ENGINES (Application Layer)
# ==============================================================================

class ProviderPlanningEngine:
    """Determines API routing logic based on domain affinity."""
    _UNIVERSAL_FALLBACK_PROVIDERS = ("Pexels", "Pixabay")
    
    def __init__(self) -> None:
        self._matrix = (
            ProviderCapabilityMatrix("NASA", ["space", "astrophysics", "aeronautics", "physics"], ["human", "lifestyle", "people"], "REST_LITERAL", 0.95),
            ProviderCapabilityMatrix("ESA", ["space", "astrophysics", "earth"], ["lifestyle", "people"], "REST_LITERAL", 0.85),
            ProviderCapabilityMatrix("NOAA", ["geology", "meteorology", "biology", "earth"], ["lifestyle", "space", "people"], "REST_LITERAL", 0.85),
            ProviderCapabilityMatrix("USGS", ["geology", "earth"], ["space", "biology"], "REST_LITERAL", 0.80),
            ProviderCapabilityMatrix("Pexels", ["technology", "biology", "general"], ["specific mission", "telescope data", "ursus maritimus"], "REST_LITERAL", 0.80),
            ProviderCapabilityMatrix("Pixabay", ["general", "technology", "biology"], [], "REST_LITERAL", 0.90),
            ProviderCapabilityMatrix("Coverr", ["technology", "general"], ["microbiology"], "REST_LITERAL", 0.75),
            ProviderCapabilityMatrix("Archive", ["history", "general", "physics"], ["modern", "4k"], "BOOLEAN_LUCENE", 0.70)
        )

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
        """Strictly truncates to a maximum of 5 unique tokens."""
        words = [w for w in query.split() if w.strip()]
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
    def compile_best_query(
        vag: VisualAssetGraphNode, 
        s2_node: SceneMemory, 
        global_domain: str, 
        global_subject: str, 
        target_provider: str = "Pexels"
    ) -> str:
        """
        Executes the Retrieval Plan by mapping VAG fields into dialect-aware strings,
        scoring them, and returning the single best query for main.py.
        """
        primary_entity = ValidationEngine.sanitize_abstract_words(vag.primary_entity)
        secondary_entities = [ValidationEngine.sanitize_abstract_words(e) for e in vag.secondary_entities]
        actions = [ValidationEngine.sanitize_abstract_words(a) for a in vag.visible_actions]
        interactions = ValidationEngine.sanitize_abstract_words(vag.relationships)
        camera = ValidationEngine.sanitize_abstract_words(vag.camera_intent)
        env = ValidationEngine.sanitize_abstract_words(vag.environment)
        sci_tags = [ValidationEngine.sanitize_abstract_words(t) for t in vag.scientific_tags]
        com_tags = [ValidationEngine.sanitize_abstract_words(t) for t in vag.commercial_tags]
        
        confidence = vag.confidence
        sci = sci_tags[0] if sci_tags else ""
        action = actions[0] if actions else ""

        candidates: List[Dict[str, Any]] = []
        is_inst = SearchQueryGenerationEngine._is_institutional(global_domain)

        # PCM mock initialization for banned term logic
        pcm_banned_terms = []
        if target_provider.upper() in ["NASA", "ESA", "NOAA"]:
            pcm_banned_terms = ["lifestyle", "people", "human"]

        def add_candidate(template_str: str, base_score: float, required_fields: List[str], intent: str):
            missing_count = sum(1 for field in required_fields if not field or not str(field).strip())
            score = base_score - (0.25 * missing_count)
            
            sanitized = ValidationEngine.sanitize_abstract_words(template_str)
            norm_q = SearchQueryGenerationEngine._clamp_length(sanitized)
            if not norm_q: return

            # Length Penalty
            word_count = len(norm_q.split())
            if word_count > 3: 
                score -= 0.15 * (word_count - 3)

            # Provider Alignment & Banned Term Penalties
            if any(bt in norm_q.lower() for bt in pcm_banned_terms):
                score -= 1.0 # Banned term
            elif is_inst and any(tag in norm_q for tag in com_tags):
                score -= 0.40 # Commercial aesthetic on institutional
            elif is_inst and any(tag in norm_q for tag in sci_tags):
                score += 0.20 # Scientific boost on institutional

            if target_provider.lower() == "archive" and sci and sci in norm_q:
                 score -= 0.15

            candidates.append({"query": norm_q, "score": score, "intent": intent})

        # Preemptive Invalidation: If abstract/rare, skip high-precision plans
        if confidence >= 0.40:
            # Interaction Queries (Cohesive)
            if primary_entity and secondary_entities:
                first_sec = secondary_entities[0]
                if is_inst:
                    add_candidate(f"{sci} {first_sec}", 0.95, [sci, first_sec], "Interaction")
                else:
                    if interactions:
                        int_word = interactions.split()[0]
                        add_candidate(f"{primary_entity} {int_word} {first_sec}", 0.95, [primary_entity, int_word, first_sec], "Interaction")
            
            # Action Queries
            if is_inst:
                add_candidate(f"{sci}", 0.85, [sci], "Action (Sci)")
            else:
                if action:
                    add_candidate(f"{primary_entity} {action} {env}", 0.85, [primary_entity, action, env], "Action")
                add_candidate(f"{primary_entity} {action}", 0.80, [primary_entity, action], "Action")
        
        # Environment Queries (Thematic Rescue)
        add_candidate(f"{primary_entity} {env}", 0.75, [primary_entity, env], "Environment")
        add_candidate(f"{env} {action}", 0.65, [env, action], "Environment")
        add_candidate(f"{env} {camera}", 0.60, [env], "Environment")
        
        # Absolute Safety Nets
        add_candidate(f"{global_subject} background", 0.50, [global_subject], "Safety Net")
        add_candidate("science background", 0.10, [], "Safety Net")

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
        
        best_query = SearchQueryGenerationEngine._format_dialect(raw_best_query, target_provider)

        # Negative Injection
        negatives = ""
        if target_provider.lower() not in ["nasa", "esa", "noaa", "usgs", "archive"]:
            if global_domain in ["space", "biology", "geology"]:
                 negatives = " -3d -animation -illustration -abstract -render"
            else:
                 negatives = " -3d -animation"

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
            "candidate_queries": [{"q": c["query"], "score": round(c["score"], 2)} for c in unique_candidates[:3]],
            "winning_query": final_string,
            "expected_provider": target_provider,
            "expected_confidence": confidence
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
        
        prompt = f"""You are a Senior Archival Producer for a premium documentary studio. 
Your job is to read a list of news articles and select the ONE topic that is easiest to visualize using standard stock video databases (like Pexels, NASA, or Getty).

<CONTEXT>
Viral Analytics: {analytics}
Candidates:
{formatted_cands}
</CONTEXT>

<RULES>
1. You do not care about clever headlines, abstract theories, software updates, or invisible concepts (e.g., "quantum entanglement", "economic inflation").
2. You only care about literal, physical B-roll. 
3. Always think: "What exact footage would a human search for?" If the article cannot be visualized with physical objects, animals, people, or natural events, discard it.
4. Select the article with the most abundant, tangible visual anchors.
5. Define the 'global_subject' as the most prominent physical noun (e.g., "Volcano", "Great White Shark", "Mars Rover").
</RULES>

<OUTPUT_SCHEMA>
Respond ONLY in valid JSON matching this structure:
{{
  "visual_justification": "Why this has physical b-roll",
  "selected_index": 0,
  "scientific_domain": "space",
  "global_subject": "core physical noun",
  "viral_angle": "The core hook",
  "global_visual_ontology": "Strict rules for lighting, scale, composition."
}}
</OUTPUT_SCHEMA>"""

        raw_json = ValidationEngine.parse_native_json(NetworkClient.ask_llm_with_retry(prompt))
        if not raw_json or 'selected_index' not in raw_json: return None
        
        return EntityGraph(
            global_subject=str(raw_json.get('global_subject', 'Science object')),
            scientific_domain=str(raw_json.get('scientific_domain', 'general')).lower(),
            viral_angle=str(raw_json.get('viral_angle', 'Fascinating science.')),
            global_visual_ontology=str(raw_json.get('global_visual_ontology', 'Cinematic realism.'))
        )

    @staticmethod
    def run_scenegraph_agent(article: Dict, graph: EntityGraph) -> List[SceneMemory]:
        prompt = f"""You are a Science Documentary Storyboard Artist. Construct a directed Scene Graph for a 60-second video.

<CONTEXT>
Title: {article['title']}
Summary: {article['summary']}
Global Subject: {graph.global_subject}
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
    def run_retrieval_agent(scenes: List[SceneMemory], ontology: str, global_subj: str) -> List[VisualAssetGraphNode]:
        minified = json.dumps([{"id": s.scene_id, "text": s.script_text} for s in scenes])
        
        prompt = f"""You are a Master Stock-Video Editor constructing a Visual Asset Graph (VAG) for a video timeline.
Your job is to translate a narrative script into strict, searchable visual data.

<CONTEXT>
Global Ontology: {ontology}
Scenes: {minified}
</CONTEXT>

<RULES>
1. Think frame-by-frame. You are looking at a monitor, not reading a book.
2. NEVER describe concepts, theories, or invisible phenomena. 
3. If the text says "The economy crashed," you cannot search for "economy." You must extract physical proxies like "stock market ticker," "stressed trader," or "empty wallet."
4. Always think: "What exact footage would a human search for?"
5. Extract EVERY visible entity separately. NEVER merge them into a single phrase (e.g., separate "Lion" and "Zebra").
6. Categorize every entity (Animal, Human, Vehicle, Building, Nature, Scientific Object, Microscopic Object).
7. Extract literal, visible actions (e.g., "running", "erupting", "typing"). Do not use abstract verbs (e.g., "discovering", "evolving").
8. Define the physical environment and camera intent for every scene.
9. Assign a Priority Score (0-100) based on how visually critical the entity is to the frame.
10. Do NOT generate final search queries. Extract isolated, factual visual data only.
</RULES>

<OUTPUT_SCHEMA>
Respond ONLY in valid JSON matching this structure:
{{
  "visual_asset_graph": [
    {{
      "scene_id": 1,
      "primary_entity": "black hole",
      "secondary_entities": ["stars", "accretion disk"],
      "visible_actions": ["swirling", "consuming"],
      "relationships": "gravity pulling matter",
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
Your job is to produce the final retrieval metadata, SEO tags, and viewer captions based ONLY on the established Visual Asset Graph.

<CONTEXT>
Title Context: {title}
Full Script: {script_full}
</CONTEXT>

<RULES>
1. Never describe theories or complex scientific equations in the metadata.
2. Ensure the tags reflect the literal visual footage (e.g., if the video is about a black hole, use tags like "space," "galaxy," "astrophysics").
3. Always think: "What exact footage would a human search for?" Your tags must match human search behavior for visual content.
4. Generate a visceral, curiosity-inducing YouTube title (under 80 characters).
5. Generate exactly 5 high-volume, visually relevant tags.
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
    """Collapses the complex fragmented VAG architecture back into legacy schemas."""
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
                
                final_query = SearchQueryGenerationEngine.compile_best_query(
                    vag, s2_node, domain, global_subject, target_provider=primary_provider
                )
            else:
                # Failsafe
                final_query = f"{global_subject} background"
            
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
        
    except Exception:
        # Un-crashable global fallback
        return FALLBACK_ARTICLE, FALLBACK_SCRIPT
