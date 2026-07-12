# =========================================================
# PRO CONTENT CREATOR ENGINE - AI AGENTS MICROSERVICE
# ELITE ENTERPRISE V77.0 - RETRIEVAL-AUGMENTED GRAPH BUILD
# =========================================================

import os
import re
import sys
import time
import json
import random
import threading
import concurrent.futures
from datetime import datetime

import requests
import feedparser
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

from config import *

# =========================================================
# ROBUST HTML PARSER (Fallbacks for Production)
# =========================================================
try:
    from bs4 import BeautifulSoup
    def clean_html_summary(raw_html):
        if not raw_html: return ""
        text = BeautifulSoup(raw_html, "html.parser").get_text(separator=" ", strip=True)
        return re.sub(r'\s+', ' ', text).strip()
except ImportError:
    def clean_html_summary(raw_html):
        if not raw_html: return ""
        text = re.sub(r'<[^>]+>', ' ', raw_html)
        return re.sub(r'\s+', ' ', text).strip()

# =========================================================
# GLOBALS, LOCKS & SESSION
# =========================================================

LAST_CALL_TIME = 0
USAGE_LOCK = threading.Lock()
API_ROUTER_LOCK = threading.Lock()

session = requests.Session()
retries = Retry(total=4, backoff_factor=1.0, status_forcelist=[429, 500, 502, 503, 504])
session.mount('https://', HTTPAdapter(pool_connections=20, pool_maxsize=20, max_retries=retries))

FALLBACK_SCRIPT = {
    "caption": "Mind-blowing universe facts! 🤯 #science", 
    "youtube_title": "Black Holes Explained! #shorts", 
    "youtube_tags": ["science", "astrophysics"], 
    "scenes": [
        {"text": "What happens in a black hole?", "search_query": "supermassive black hole event horizon space", "image_prompt": "Extreme macro photography: supermassive black hole consuming a star. Deep space environment. Cinematic high contrast lighting."}, 
        {"text": "Time slows down.", "search_query": "galaxy stars rotating space timelapse", "image_prompt": "Wide documentary shot: surreal visualization of time bending. Deep space glowing. High resolution realistic."}
    ],
    "script_text_full": "What happens in a black hole? Time slows down."
}

# =========================================================
# SCALABLE RATE LIMITING & TELEMETRY
# =========================================================

def check_daily_limit():
    """Thread-safe atomic rate limiting to prevent API bans."""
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
            print(f"🚨 [AI AGENTS] Daily API limit reached ({MAX_DAILY_CALLS}). Exiting safely.")
            sys.exit(0)
            
        usage["calls"] += 1
        with open(USAGE_FILE, "w", encoding="utf-8") as f: 
            json.dump(usage, f)

def wait_for_rate_limit():
    global LAST_CALL_TIME
    with API_ROUTER_LOCK:
        now = time.time()
        elapsed = now - LAST_CALL_TIME
        if elapsed < 6.5: 
            time.sleep(6.5 - elapsed)
        LAST_CALL_TIME = time.time()

# =========================================================
# YOUTUBE GROWTH ANALYTICS (Context Injector)
# =========================================================

def get_youtube_growth_analytics():
    if not os.path.exists("youtube_token.json"): return ""
    try:
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            with open('youtube_token.json', 'w') as token_file: 
                token_file.write(creds.to_json())
                
        youtube = build('youtube', 'v3', credentials=creds)
        channel_res = youtube.channels().list(mine=True, part='contentDetails').execute()
        playlist_id = channel_res['items'][0]['contentDetails']['relatedPlaylists']['uploads']
        pl_res = youtube.playlistItems().list(playlistId=playlist_id, part='snippet', maxResults=30).execute()
        
        video_ids = [item['snippet']['resourceId']['videoId'] for item in pl_res['items']]
        if not video_ids: return ""
        
        vid_res = youtube.videos().list(id=','.join(video_ids), part='snippet,statistics').execute()
        viral_topics = [v['snippet']['title'] for v in vid_res.get('items', []) if int(v['statistics'].get('viewCount', 0)) >= 1000]
        
        if viral_topics:
            return f"CRITICAL GROWTH DATA - Past viral topics include: [{', '.join(viral_topics[:5])}]. Prioritize concepts with similar algorithmic resonance."
    except Exception as e: 
        print(f"⚠️ YouTube Analytics Sync Failed: {e}")
    return ""

# =========================================================
# ROBUST AI ROUTER & JSON PARSER
# =========================================================

def parse_native_json(raw_text):
    """
    Enterprise-grade JSON extraction.
    Bypasses markdown wrappers, handles trailing commas, and isolates JSON bodies.
    """
    if not raw_text: return None
    cleaned = raw_text.strip()
    
    # 1. Regex isolate ```json ... ```
    match = re.search(r'```json\s*(.*?)\s*```', cleaned, re.DOTALL | re.IGNORECASE)
    if match:
        cleaned = match.group(1).strip()
    else:
        # 2. Regex isolate generic ``` ... ```
        match = re.search(r'```\s*(.*?)\s*```', cleaned, re.DOTALL)
        if match: 
            cleaned = match.group(1).strip()
            
    # 3. Last resort physical boundary extraction
    if not cleaned.startswith("{") and "{" in cleaned:
        cleaned = cleaned[cleaned.find("{") : cleaned.rfind("}") + 1]
        
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as e:
        print(f"⚠️ [JSON PARSE ERROR]: {e}")
        return None

def ask_llm_with_retry(prompt_text, expect_json=True):
    """Unified routing system with Fallback Router pattern."""
    check_daily_limit()
    wait_for_rate_limit()
    
    # Primary Router: GitHub Models (GPT-4o)
    if globals().get("GITHUB_TOKEN"):
        github_url = "https://models.inference.ai.azure.com/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {GITHUB_TOKEN}"
        }
        github_payload = {
            "model": "gpt-4o",
            "messages": [{"role": "user", "content": prompt_text}],
            "temperature": 0.7
        }
        if expect_json:
            github_payload["response_format"] = {"type": "json_object"}
            
        for attempt in range(2):
            try:
                res = session.post(github_url, headers=headers, json=github_payload, timeout=45)
                if res.status_code == 200:
                    data = res.json()
                    if 'choices' in data and len(data['choices']) > 0:
                        return data['choices'][0]['message']['content'].strip()
            except Exception:
                pass
            time.sleep(3)
        print("⚠️ GitHub Models API failed. Falling back to Gemini Tier...")

    # Secondary Router: Gemini Fallback Cascade
    models_to_try = ["gemini-1.5-pro", "gemini-1.5-flash", "gemini-2.5-flash"]
    payload = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "safetySettings": [
            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"}
        ]
    }
    
    if expect_json:
        payload["generationConfig"] = {"responseMimeType": "application/json"}
    
    for attempt in range(2):
        for m_name in models_to_try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_name}:generateContent?key={GEMINI_KEY}"
            try:
                res = session.post(url, json=payload, timeout=45).json()
                if 'error' in res:
                    if res['error'].get('code') == 429: 
                        time.sleep(10)
                        continue 
                    continue
                if 'candidates' in res and 'content' in res['candidates'][0]:
                    return res['candidates'][0]['content']['parts'][0]['text'].strip()
            except Exception: 
                pass
        time.sleep(5)
    return None

# =========================================================
# KNOWLEDGE INGESTION (RAG PIPELINE)
# =========================================================

def fetch_feed_task(url):
    """Fetches and mathematically sanitizes RSS data for the Retrieval Graph."""
    try: 
        xml_data = session.get(url, timeout=10).content
        entries = feedparser.parse(xml_data).entries[:4]
        valid_entries = []
        for e in entries:
            raw_summary = e.get('summary', '')
            clean_summary = clean_html_summary(raw_html=raw_summary)
            # Filter out empty or broken links to protect context window
            if len(clean_summary) > 100:
                e['clean_summary'] = clean_summary[:800] # Safe token limit
                valid_entries.append(e)
        return valid_entries
    except Exception: 
        return []

# =========================================================
# MAIN ARCHITECTURE ORCHESTRATOR
# =========================================================

def generate_unified_content(posted_links):
    """
    Executes the Graph-Oriented Multimodal Retrieval Architecture.
    Translates advanced internal representations back to legacy main.py format.
    """
    viral_context = get_youtube_growth_analytics()
    candidates = []
    
    print("📡 [STAGE 0] Knowledge Representation & Ingestion...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        results = executor.map(fetch_feed_task, SCIENCE_FEEDS)
        for entries in results:
            for e in entries:
                if e.link not in posted_links:
                    candidates.append({"title": e.title, "link": e.link, "summary": e['clean_summary']})
    
    if not candidates: 
        print("⚠️ No valid RSS candidates found. Using fallback.")
        return {"title": "Black Holes", "link": "fallback"}, FALLBACK_SCRIPT
    
    random.shuffle(candidates)
    candidates = candidates[:15]

    # -----------------------------------------------------------------
    # PHASE 1: THE KNOWLEDGE & STRATEGY ARCHITECT (Agent 1)
    # -----------------------------------------------------------------
    print("🧠 [STAGE 1] Agent 1: Establishing Ontology & Entity Graph...")
    
    formatted_candidates = ""
    for i, c in enumerate(candidates): 
        formatted_candidates += f"[{i}] {c['title']} - {c['summary'][:200]}...\n"

    agent_1_prompt = f"""You are an elite AI Architect and Lead Producer for a high-retention, multimodal science channel. 
Your objective is to analyze a feed of recent scientific articles, select the one with the highest viral potential, and establish a foundational Knowledge Graph and Visual Ontology for a 60-second video.

<CONTEXT_DATA>
Viral Growth Analytics: {viral_context}
Article Candidates:
{formatted_candidates}
</CONTEXT_DATA>

<RULES>
1. Viral Selection: Ignore dry, textbook definitions. Select the topic with the most counter-intuitive, terrifying, or awe-inspiring visceral angle.
2. Global Visual Ontology: Define the strict visual boundaries. (e.g., If the topic is cellular biology, the ontology must dictate "macro lens, shallow depth of field, electron microscope textures, dark backgrounds").
3. Core Entities: Extract the exact, literal physical subjects from the article (e.g., "Tardigrade", "Red Giant Star"). Do not extract abstract concepts.
</RULES>

<OUTPUT_SCHEMA>
Respond ONLY in valid JSON matching this exact structure:
{{
  "reasoning_scratchpad": "Briefly explain why this topic is viral.",
  "selected_index": 0,
  "viral_angle": "The core hook and narrative direction.",
  "global_visual_ontology": "Strict rules for lighting, scale, and composition to be used across all scenes.",
  "core_scientific_entities": ["Literal Noun 1", "Literal Noun 2"]
}}
</OUTPUT_SCHEMA>"""

    agent_1_out = parse_native_json(ask_llm_with_retry(agent_1_prompt, expect_json=True))
    if not agent_1_out or 'selected_index' not in agent_1_out: 
        return candidates[0], FALLBACK_SCRIPT
    
    idx = min(max(int(agent_1_out['selected_index']), 0), len(candidates) - 1)
    selected_article = candidates[idx]
    
    global_ontology = agent_1_out.get('global_visual_ontology', 'Cinematic high-contrast documentary realism.')
    core_entities = agent_1_out.get('core_scientific_entities', ['Science Subject'])
    viral_angle = agent_1_out.get('viral_angle', 'Bizarre scientific phenomenon.')
    print(f"🎯 Selected Topic: {selected_article['title']}")

    # -----------------------------------------------------------------
    # PHASE 2: THE SCENE GRAPH & CONTINUITY ENGINE (Agent 2)
    # -----------------------------------------------------------------
    print("🎬 [STAGE 2] Agent 2: Building Stateful Multimodal Memory Graph (SMMG)...")
    
    agent_2_prompt = f"""You are an elite Science Documentary Storyboard Artist. You are constructing a directed Scene Graph for a 60-second video using a Stateful Multimodal Memory Graph (SMMG) architecture to prevent visual jump-cuts.

<CONTEXT_DATA>
Title: {selected_article['title']}
Summary: {selected_article['summary']}
Viral Angle: {viral_angle}
Global Visual Ontology: {global_ontology}
Core Entities: {json.dumps(core_entities)}
</CONTEXT_DATA>

<RULES>
1. Script Pacing: Sentence 1 MUST be a massive pattern-interrupt hook. Keep sentences punchy (4-8 words). Prioritize narrative flow (typically 8 to 14 scenes).
2. Audio Optimization: Spell out all symbols (e.g., use "percent"). Use commas for micro-pauses.
3. Visual Continuity Tracking: You MUST explicitly declare the "previous_subject" to ground the cut. If Scene 2 is a "Microscopic Cell", Scene 3 cannot abruptly jump to a "Wide City Shot".
4. Physical Subjects ONLY: 'primary_visual_subject' must be a concrete, real noun.
</RULES>

<OUTPUT_SCHEMA>
Respond ONLY in valid JSON matching this exact structure:
{{
  "narrative_arc_plan": "Define the Hook, Build-up, Climax, and Loop.",
  "visual_continuity_strategy": "Explain the visual scale shifts.",
  "scenes": [
    {{
      "scene_id": 1,
      "script_text": "The spoken sentence.",
      "previous_subject": "None (or the subject from the previous scene)",
      "primary_visual_subject": "Literal physical noun (e.g., 'Neutron Star')",
      "visual_scale": "macro | close_up | medium | wide"
    }}
  ]
}}
</OUTPUT_SCHEMA>"""

    agent_2_out = parse_native_json(ask_llm_with_retry(agent_2_prompt, expect_json=True))
    if not agent_2_out or 'scenes' not in agent_2_out or not isinstance(agent_2_out['scenes'], list): 
        print("⚠️ Agent 2 Continuity Engine failed. Falling back.")
        return selected_article, FALLBACK_SCRIPT

    scenes_data = agent_2_out['scenes']
    script_text_full = " ".join([scene.get('script_text', '') for scene in scenes_data])

    # -----------------------------------------------------------------
    # PHASE 3: THE RETRIEVAL PLANNER & ORCHESTRATOR (Agent 3)
    # -----------------------------------------------------------------
    print("📦 [STAGE 3] Agent 3: Generating SQGE Expansions & PPE Routing...")
    
    # Serialize Agent 2's output to feed exactly into Agent 3 for 1-to-1 mapping
    minified_scenes = json.dumps([
        {"scene_id": s.get("scene_id", i), "subject": s.get("primary_visual_subject", ""), "scale": s.get("visual_scale", "")} 
        for i, s in enumerate(scenes_data)
    ])

    agent_3_prompt = f"""You are a highly technical Retrieval-Augmented Generation (RAG) Engineer and SEO Specialist. Your task is to process a video Scene Graph through a Provider Planning Engine (PPE) and Search Query Generation Engine (SQGE).

<CONTEXT_DATA>
Global Ontology: {global_ontology}
Script: {script_text_full}
Scene Subjects: {minified_scenes}
</CONTEXT_DATA>

<RULES>
1. Scientific Name Expansion: Expand complex terms (e.g., "Tardigrade" -> "Water Bear Microorganism").
2. Provider Routing Logic (PPE): 
   - 'NASA'/'Archive' = Space, history, satellite imagery.
   - 'Pexels'/'Pixabay'/'Coverr' = Lifestyle, nature, macro, tech, aesthetic B-roll.
3. Legacy Interface Requirement: Generate a `legacy_merged_search_query` (Max 4 words). This MUST contain literal physical nouns and the environment (e.g., "red star deep space"). NO abstract words.
4. Fallback Execution: Generate a hyper-detailed image prompt using the Global Ontology in case stock video APIs fail.

<OUTPUT_SCHEMA>
Respond ONLY in valid JSON matching this exact structure:
{{
  "query_routing_strategy": "Briefly explain provider selection.",
  "youtube_title": "Visceral Title Here! #shorts",
  "caption": "Viral hook here 🤯 #shorts",
  "youtube_tags": ["tag1", "tag2"],
  "scene_retrieval_graph": [
    {{
      "scene_id": 1,
      "primary_provider_target": "NASA | Pexels | Pixabay | Archive",
      "legacy_merged_search_query": "literal noun environment",
      "fallback_image_prompt": "Composition archetype. Foreground subject. Background environment. Lighting style."
    }}
  ]
}}
</OUTPUT_SCHEMA>"""

    agent_3_out = parse_native_json(ask_llm_with_retry(agent_3_prompt, expect_json=True))
    
    # -----------------------------------------------------------------
    # PHASE 4: LEGACY ADAPTER MAPPING
    # -----------------------------------------------------------------
    print("⚙️ [STAGE 4] Assembling Provider DAG into Legacy Interface...")
    
    # Safe defaults if Agent 3 crashes
    if not agent_3_out or 'scene_retrieval_graph' not in agent_3_out:
        agent_3_out = {
            "caption": "Discover the truth! 🤯 #science",
            "youtube_title": f"{selected_article['title'][:50]} #shorts",
            "youtube_tags": ["science", "education"],
            "scene_retrieval_graph": [
                {
                    "legacy_merged_search_query": s.get("primary_visual_subject", "science") + " environment",
                    "fallback_image_prompt": f"Documentary shot of {s.get('primary_visual_subject', 'science')}. {global_ontology}"
                } for s in scenes_data
            ]
        }

    legacy_scenes = []
    retrieval_graph = agent_3_out.get('scene_retrieval_graph', [])
    
    for i, s2_scene in enumerate(scenes_data):
        # Align arrays safely, guarding against LLM truncation hallucination
        s3_scene = retrieval_graph[i] if i < len(retrieval_graph) else retrieval_graph[-1] if retrieval_graph else {}
        
        fallback_query = s2_scene.get("primary_visual_subject", "science") + " background"
        
        legacy_scenes.append({
            "text": s2_scene.get("script_text", "Science is amazing."),
            "search_query": s3_scene.get("legacy_merged_search_query", fallback_query),
            "image_prompt": s3_scene.get("fallback_image_prompt", f"Cinematic shot of {fallback_query}")
        })

    # Construct final payload adhering strictly to main.py expected types
    final_data = {
        "caption": agent_3_out.get("caption", "#science #shorts"),
        "youtube_title": agent_3_out.get("youtube_title", "Viral Science #shorts"),
        "youtube_tags": agent_3_out.get("youtube_tags", ["science"]),
        "scenes": legacy_scenes,
        "script_text_full": script_text_full
    }
    
    print("✅ [PIPELINE COMPLETE] Content successfully routed to rendering engine.")
    return selected_article, final_data
