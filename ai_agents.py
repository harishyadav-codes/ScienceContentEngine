# =========================================================
# AI AGENTS - VISUAL INTELLIGENCE & CONTENT ORCHESTRATION
# ELITE ENTERPRISE V77.0 (PROVIDER-AWARE ROUTING BUILD)
# =========================================================

import os
import sys
import time
import json
import random
import requests
import feedparser
import concurrent.futures
from datetime import datetime
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

from config import *

LAST_CALL_TIME = 0

session = requests.Session()
retries = Retry(total=3, backoff_factor=0.5, status_forcelist=[429, 500, 502, 503, 504])
session.mount('https://', HTTPAdapter(pool_connections=20, pool_maxsize=20, max_retries=retries))

# Updated Fallback to match the new highly-structured Scene Graph Schema
FALLBACK_SCRIPT = {
    "caption": "Mind-blowing universe facts! 🤯 #science", 
    "youtube_title": "Black Holes Explained! #shorts", 
    "youtube_tags": ["science", "space"], 
    "scenes": [
        {
            "text": "What happens in a black hole?", 
            "primary_object": "black hole",
            "secondary_objects": ["accretion disk", "event horizon"],
            "action": "consuming light",
            "environment": "deep space",
            "camera": "wide",
            "motion": "timelapse",
            "provider_queries": {
                "pexels": ["space abstract", "glowing stars loop"],
                "pixabay": ["black hole", "galaxy spiral", "nebula"],
                "nasa": ["supermassive black hole simulation", "event horizon", "accretion disk"],
                "coverr": ["night sky timelapse", "stars moving"]
            },
            "fallback_queries": ["deep space", "astronomy background"],
            "negative_queries": ["people", "text", "earth"],
            "image_prompt": "Cross-section cutaway view: Foreground: Event horizon warping light. Background: Deep space. Cinematic lighting."
        }
    ]
}

def check_daily_limit():
    today = datetime.now().strftime("%Y-%m-%d")
    usage = {"date": today, "calls": 0}
    if os.path.exists(USAGE_FILE):
        try:
            with open(USAGE_FILE, "r") as f:
                saved = json.load(f)
                if saved.get("date") == today: usage = saved
        except: pass
    if usage["calls"] >= MAX_DAILY_CALLS:
        print(f"🚨 Daily API limit reached ({MAX_DAILY_CALLS}). Exiting safely.")
        sys.exit(0)
    usage["calls"] += 1
    with open(USAGE_FILE, "w") as f: json.dump(usage, f)

def wait_for_rate_limit():
    global LAST_CALL_TIME
    now = time.time()
    elapsed = now - LAST_CALL_TIME
    if elapsed < 6.5: time.sleep(6.5 - elapsed)
    LAST_CALL_TIME = time.time()

def get_youtube_growth_analytics():
    if not os.path.exists("youtube_token.json"): return ""
    try:
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            with open('youtube_token.json', 'w') as token_file: token_file.write(creds.to_json())
        youtube = build('youtube', 'v3', credentials=creds)
        channel_res = youtube.channels().list(mine=True, part='contentDetails').execute()
        playlist_id = channel_res['items'][0]['contentDetails']['relatedPlaylists']['uploads']
        pl_res = youtube.playlistItems().list(playlistId=playlist_id, part='snippet', maxResults=30).execute()
        video_ids = [item['snippet']['resourceId']['videoId'] for item in pl_res['items']]
        if not video_ids: return ""
        vid_res = youtube.videos().list(id=','.join(video_ids), part='snippet,statistics').execute()
        viral_topics = [v['snippet']['title'] for v in vid_res.get('items', []) if int(v['statistics'].get('viewCount', 0)) >= 1000]
        if viral_topics:
            return f"CRITICAL GROWTH DATA - Your past viral topics include: [{', '.join(viral_topics[:5])}]. You MUST prioritize RSS feeds that conceptually align with these proven topics."
    except: pass
    return ""

def ask_gemini_with_retry(prompt_text, expect_json=True):
    check_daily_limit()
    wait_for_rate_limit()
    
    if GITHUB_TOKEN:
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
            except Exception as e:
                pass
            time.sleep(5)
        print("⚠️ GitHub Models API failed or timed out. Falling back to Gemini...")

    models_to_try = ["gemini-2.5-flash", "gemini-1.5-flash", "gemini-1.5-pro"]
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
                        time.sleep(15)
                        continue 
                    continue
                if 'candidates' in res and 'content' in res['candidates'][0]:
                    return res['candidates'][0]['content']['parts'][0]['text'].strip()
            except: pass
        time.sleep(10)
    return None

def parse_native_json(raw_text):
    """
    CRITICAL AI FIX: LLMs frequently wrap JSON in Markdown (```json ... ```).
    This defensive parsing strips the markdown so json.loads() doesn't fatally crash.
    """
    if not raw_text: return None
    
    cleaned_text = raw_text.strip()
    if cleaned_text.startswith("```json"):
        cleaned_text = cleaned_text[7:]
    elif cleaned_text.startswith("```"):
        cleaned_text = cleaned_text[3:]
        
    if cleaned_text.endswith("```"):
        cleaned_text = cleaned_text[:-3]
        
    try:
        return json.loads(cleaned_text.strip())
    except json.JSONDecodeError as e:
        print(f"⚠️ JSON Decode Error: {e}")
        return None

def fetch_feed_task(url):
    try: 
        xml_data = session.get(url, timeout=10).content
        return feedparser.parse(xml_data).entries[:4] 
    except: return []

def generate_unified_content(posted_links):
    viral_context = get_youtube_growth_analytics()
    candidates = []
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        results = executor.map(fetch_feed_task, SCIENCE_FEEDS)
        for entries in results:
            for e in entries:
                if e.link not in posted_links:
                    candidates.append({"title": e.title, "link": e.link, "summary": e.get('summary', '')[:400]})
    
    if not candidates: return {"title": "Black Holes", "link": "fallback"}, FALLBACK_SCRIPT
    
    random.shuffle(candidates)
    candidates = candidates[:15]

    # =================================================================
    # AGENT 1: THE ANALYST (Selection & Angle)
    # =================================================================
    print("🧠 API CALL 1/3: The Analyst (Hunting Top 0.1% Angle)...")
    selection_prompt = f"""You are a Lead YouTube Shorts Producer hunting for top 0.1% viral content. 
{viral_context}
Review these recent science articles:\n"""
    for i, c in enumerate(candidates): selection_prompt += f"[{i}] {c['title']} - {c['summary'][:150]}...\n"
    selection_prompt += """
TASK: Select the ONE topic with the absolute highest viral potential. DO NOT pick boring textbook definitions. Look for the most bizarre, counter-intuitive, or highly visceral angles. Focus on high-energy, trending aesthetics, seeking a 'sigma/manly' or deeply awe-inspiring/terrifying undertone. Find a crazy 'Viral Angle'.
Return ONLY VALID JSON mapping strictly to this structure:
{"index": 0, "viral_angle": "Start by describing the terrifying scale of..."}"""

    agent_1_out = parse_native_json(ask_gemini_with_retry(selection_prompt, expect_json=True))
    if not agent_1_out or 'index' not in agent_1_out: return candidates[0], FALLBACK_SCRIPT
    
    idx = min(max(int(agent_1_out['index']), 0), len(candidates) - 1)
    selected_article = candidates[idx]
    angle = agent_1_out.get('viral_angle', 'Highlight the bizarre nature of the phenomenon.')
    print(f"🎯 Selected Topic: {selected_article['title']}")

    # =================================================================
    # AGENT 2: THE VISUAL INTELLIGENCE AGENT (Scene Graph Architecture)
    # =================================================================
    print("🎬 API CALL 2/3: The Visual Intelligence Agent (Building Scene Graph)...")
    
    # CRITICAL UPGRADE: Complete redesign enforcing Continuity, Taxonomy, and Provider Awareness
    creative_prompt = f"""You are an elite Visual Intelligence Agent, AI Video Architect, and GenZ Scriptwriter. You are building a structured Scene Graph for a 60-second viral YouTube Short.
    
GLOBAL CONTEXT: {selected_article['title']} (MAINTAIN THIS CONTINUITY ACROSS ALL SCENES)
ARTICLE SUMMARY: {selected_article['summary']}
VIRAL ANGLE: {angle}

=== SCRIPT & PACING RULES ===
1. Hook: Sentence 1 MUST be a massive pattern-interrupt hook.
2. Pacing: Write 12 to 16 extremely short, punchy sentences. Maximum 4-6 words per sentence.
3. Audio Flow: Spell out all symbols (use "percent"). Inject natural rhythm using commas (,).

=== VISUAL TAXONOMY & PROVIDER AWARENESS RULES ===
You must generate highly optimized search arrays tailored to specific stock media APIs.
1. CONTEXT CONTINUITY: If Scene 1 is "A rocket launched", and Scene 2 is "The engine fired", Scene 2's queries MUST inherit context (e.g., "rocket engine firing", NOT just "engine").
2. PROVIDER BEHAVIOR:
   - Pexels/Pixabay: They prefer aesthetic, lifestyle, and broad nouns (e.g., "dark forest", "galaxy abstract", "macro spider").
   - NASA/Archive: They prefer scientific taxonomy and literal historical events (e.g., "nebula accretion disk", "apollo 11 launch", "arachnid close up").
3. CAMERA & MOTION INTENT: Explicitly define the shot type (Close-up, Macro, Wide, Drone, Satellite, Timelapse, Microscope, CGI) and motion (Pan, Slow motion, Static). Append these to the stock queries where relevant (e.g., "volcano drone aerial").
4. ENTITY EXTRACTION: Separate the primary subject from the background environment. 

Return ONLY VALID JSON mapping strictly to this structure:
{{
  "scenes": [
    {{
      "text": "The spoken sentence.",
      "primary_object": "exact main visual subject (e.g., 'volcano')",
      "secondary_objects": ["ash cloud", "lava"],
      "action": "erupting violently",
      "environment": "nighttime island",
      "camera": "drone aerial",
      "motion": "slow motion",
      "provider_queries": {{
          "pexels": ["volcano night", "lava slow motion", "nature disaster"],
          "pixabay": ["volcano eruption", "lava flow aerial"],
          "nasa": ["satellite thermal imaging", "pyroclastic flow"],
          "coverr": ["aerial lava", "volcano drone"]
      }},
      "fallback_queries": ["fire explosion", "smoke clouds nature"],
      "negative_queries": ["scientists", "people", "text", "city"],
      "image_prompt": "Drone aerial view: Foreground: Volcano erupting violently. Background: Nighttime island. Cinematic lighting."
    }}
  ]
}}"""

    agent_2_out = parse_native_json(ask_gemini_with_retry(creative_prompt, expect_json=True))
    if not agent_2_out or 'scenes' not in agent_2_out or not isinstance(agent_2_out['scenes'], list): 
        print("⚠️ Visual Intelligence Agent failed to output valid JSON. Falling back.")
        return selected_article, FALLBACK_SCRIPT
        
    script_text_full = " ".join([scene.get('text', '') for scene in agent_2_out['scenes']])

    # =================================================================
    # AGENT 3: THE PACKAGER (Metadata)
    # =================================================================
    print("📦 API CALL 3/3: The Packager (SEO & Metadata)...")
    packager_prompt = f"""Generate highly viral metadata for this science script:
{script_text_full}

Return ONLY VALID JSON mapping strictly to this structure:
{{
  "caption": "Viral hook here 🤯 #shorts",
  "youtube_title": "Visceral Title Here! #shorts",
  "youtube_tags": ["science", "physics"]
}}"""

    agent_3_out = parse_native_json(ask_gemini_with_retry(packager_prompt, expect_json=True))
    if not agent_3_out: 
        agent_3_out = {"caption": "#science", "youtube_title": "Fact #shorts", "youtube_tags": ["science"]}

    # Merge outputs
    final_data = agent_2_out
    final_data.update(agent_3_out)
    final_data['script_text_full'] = script_text_full
    
    return selected_article, final_data
