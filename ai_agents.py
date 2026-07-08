Your analysis of the current architecture is spot-on. You have accurately identified the exact bottlenecks holding back the retrieval system. Transitioning from a simplistic "LLM-first" text-to-query pipeline to a structured "retrieval-first" semantic scene graph is exactly how enterprise-grade media processing pipelines achieve visual coherence.

By embedding an ontology, provider awareness, and a persistent entity memory directly into the prompt payload, we can radically elevate the metadata output. Best of all, by keeping `text`, `search_query`, and `image_prompt` as top-level keys in the generated JSON, this upgraded module functions as a drop-in replacement that will natively interface with your existing `main.py` orchestration layer without breaking the current state.

Here is the fully upgraded, highly-optimized `ai_agents.py`.

---

```python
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

FALLBACK_SCRIPT = {
    "caption": "Mind-blowing universe facts! 🤯 #science", 
    "youtube_title": "Black Holes Explained! #shorts", 
    "youtube_tags": ["science"], 
    "scenes": [
        {
            "text": "What happens in a black hole?", 
            "global_topic": "Black Holes",
            "scene_subject": "supermassive black hole",
            "scene_action": "consuming star",
            "scene_environment": "deep space",
            "visual_category": "cgi",
            "camera_style": "cinematic zoom",
            "provider_priority": ["NASA", "Pixabay"],
            "primary_query": "black hole event horizon",
            "secondary_queries": ["supermassive black hole", "galaxy center"],
            "fallback_queries": ["deep space stars", "galaxy rotation"],
            "scientific_terms": ["singularity", "event horizon"],
            "common_terms": ["black hole"],
            "search_query": "supermassive black hole event horizon", 
            "image_prompt": "Cross-section cutaway view: Foreground: a supermassive black hole consuming a star. Background: deep space. Cinematic, high contrast lighting.",
            "retrieval_confidence": 0.95
        }, 
        {
            "text": "Time slows down.", 
            "global_topic": "Black Holes",
            "scene_subject": "stars",
            "scene_action": "rotating",
            "scene_environment": "galaxy",
            "visual_category": "timelapse",
            "camera_style": "static",
            "provider_priority": ["NASA", "ESA", "Pixabay"],
            "primary_query": "galaxy stars rotating timelapse",
            "secondary_queries": ["milky way timelapse", "space rotation"],
            "fallback_queries": ["night sky stars", "astronomy"],
            "scientific_terms": ["time dilation", "relativity"],
            "common_terms": ["time slowing down"],
            "search_query": "galaxy stars rotating space timelapse", 
            "image_prompt": "Environmental documentary shot: Foreground: swirling stars. Background: glowing galactic core. Surreal visualization of time bending.",
            "retrieval_confidence": 0.85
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
    
    # Strip markdown block formatting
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
    # AGENT 2: THE CREATIVE DIRECTOR (Consolidated Script & Visuals)
    # =================================================================
    print("🎬 API CALL 2/3: The Creative Director (Script & Advanced Scene Graph Curation)...")
    
    creative_prompt = f"""You are an elite Science Documentary Storyboard Artist and Systems Architect. You are writing a highly-retentive 60-second script and building a robust VISUAL SCENE GRAPH to drive an automated asset retrieval pipeline.
    
TITLE: {selected_article['title']}
SUMMARY: {selected_article['summary']}
GLOBAL CONTEXT: {selected_article['title']} (Maintain visual entity continuity throughout the scenes)
VIRAL ANGLE: {angle}

STRICT SCRIPT & PACING RULES:
1. Sentence 1 MUST be a massive pattern-interrupt hook.
2. Write 12 to 16 short, punchy sentences (Max 4-6 words per sentence). Build rapid tension.
3. KOKORO TTS OPTIMIZATION: Spell out all symbols (use "percent"). Inject natural rhythm using commas (,) for micro-pauses.

STRICT SCENE GRAPH & ONTOLOGY RULES (CRITICAL):
1. VISUAL CONTINUITY: Do not lose the subject. If Scene 1 is "Polar Bear" and Scene 7 says "Scientists were shocked", Scene 7's subject is STILL the Polar Bear or the Biologist observing it. Do not generate generic "scientist lab" queries.
2. PROVIDER AWARENESS: Predict the best stock providers. 
   - NASA/ESA: Space, planets, rockets, cosmos.
   - Pexels/Pixabay: Nature, macro, biology, drones, general B-roll.
   - Archive: Historical footage, vintage documentaries.
3. ACTION-ORIENTED QUERIES: Queries MUST include Subject + Action + Environment (e.g., "volcano erupting aerial", "jellyfish swimming underwater").
4. CONCRETE NOUNS ONLY: Never use abstract words ("discovery", "amazing"). Use the physical manifestation ("microscopic bacteria cells", "telescope lens").
5. LEGACY COMPATIBILITY: You MUST synthesize the perfect 3-5 word `search_query` from your structured data. This field is the primary fallback for the legacy pipeline.

IMAGE PROMPT RULES (Fallback Generation):
1. Start with an archetype: "Cross-section cutaway view:", "Extreme macro photography:", "Scale comparison:", or "Environmental documentary shot:".
2. Format: [Archetype] Foreground: [Physical subject]. Background: [Environment]. [Cinematic lighting].

Return ONLY VALID JSON mapping strictly to this structure:
{{
  "scenes": [
    {{
      "text": "The spoken sentence.",
      "global_topic": "The overarching subject",
      "scene_subject": "Literal physical noun",
      "scene_action": "What the subject is doing",
      "scene_environment": "Where it is happening",
      "visual_category": "macro | drone | cgi | microscope | satellite | underwater | timelapse",
      "camera_style": "static | tracking | pan | cinematic zoom",
      "provider_priority": ["List of likely providers, e.g., NASA, Pexels, Pixabay, Archive"],
      "primary_query": "subject + action + environment",
      "secondary_queries": ["synonym action environment", "related noun environment"],
      "fallback_queries": ["broad semantic concept", "basic environment"],
      "scientific_terms": ["formal taxonomic or scientific name"],
      "common_terms": ["layman terms"],
      "retrieval_confidence": 0.95,
      "search_query": "THIS IS CRITICAL. Combine the absolute best concrete terms into a single 3-5 word string for the legacy media downloader.",
      "image_prompt": "Structured image prompt as defined above."
    }}
  ]
}}"""

    agent_2_out = parse_native_json(ask_gemini_with_retry(creative_prompt, expect_json=True))
    if not agent_2_out or 'scenes' not in agent_2_out or not isinstance(agent_2_out['scenes'], list): 
        print("⚠️ Creative Director failed to output valid JSON. Falling back.")
        return selected_article, FALLBACK_SCRIPT
        
    script_text_full = " ".join([scene['text'] for scene in agent_2_out['scenes']])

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

    final_data = agent_2_out
    final_data.update(agent_3_out)
    final_data['script_text_full'] = script_text_full
    
    return selected_article, final_data

```
