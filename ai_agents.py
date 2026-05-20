import os
import sys
import time
import json
import re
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

def ask_gemini_with_retry(prompt_text):
    check_daily_limit()
    wait_for_rate_limit()
    
    # Try GitHub Models First
    if GITHUB_TOKEN:
        github_url = "https://models.inference.ai.azure.com/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {GITHUB_TOKEN}"
        }
        github_payload = {
            "model": "gpt-4o",
            "messages": [
                {"role": "user", "content": prompt_text}
            ],
            "temperature": 0.7
        }
        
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

    # Fallback to Gemini API
    models_to_try = ["gemini-3.1-flash-lite-preview", "gemini-2.5-flash", "gemini-1.5-flash"]
    payload = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "safetySettings": [
            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"}
        ]
    }
    
    for attempt in range(2):
        for m_name in models_to_try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_name}:generateContent?key={GEMINI_KEY}"
            try:
                res = session.post(url, json=payload, timeout=45).json()
                if 'error' in res:
                    if res['error'].get('code') == 429: time.sleep(15); continue 
                    continue
                if 'candidates' in res and 'content' in res['candidates'][0]:
                    return res['candidates'][0]['content']['parts'][0]['text'].strip()
            except: pass
        time.sleep(10)
    return None

def extract_safe_json(raw_text):
    if not raw_text: return None
    try:
        clean = re.sub(r'```json\n|```\n?', '', raw_text).strip()
        return json.loads(clean)
    except:
        match = re.search(r'(\{.*\}|\[.*\])', raw_text, re.DOTALL)
        if match:
            try: return json.loads(match.group(1))
            except: pass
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
    print("🧠 API CALL 1/4: The Analyst (Topic & Angle)...")
    selection_prompt = f"You are a viral YouTube Shorts data analyst. \n{viral_context}\n\nReview these recent science articles:\n"
    for i, c in enumerate(candidates): selection_prompt += f"[{i}] {c['title']} - {c['summary'][:150]}...\n"
    selection_prompt += """
TASK: Select the ONE topic with the absolute highest viral potential. If YouTube growth data was provided, you MUST pick an article that matches the themes of those past viral videos. Find a crazy 'Viral Angle' (curiosity gap, pattern interrupt, or shock value).
Return ONLY VALID JSON:
{"index": 0, "viral_angle": "Start by proving a common belief wrong, then explain..."}"""

    agent_1_out = extract_safe_json(ask_gemini_with_retry(selection_prompt))
    if not agent_1_out or 'index' not in agent_1_out: return candidates[0], FALLBACK_SCRIPT
    
    idx = min(max(int(agent_1_out['index']), 0), len(candidates) - 1)
    selected_article = candidates[idx]
    angle = agent_1_out.get('viral_angle', 'Make it mind-blowing.')
    print(f"🎯 Selected Topic: {selected_article['title']}")

    # =================================================================
    # AGENT 2: THE SCRIPTWRITER (Elite Retention & TTS Prosody)
    # =================================================================
    print("✍️ API CALL 2/4: The Scriptwriter (Elite Pacing & Viral Loop)...")
    script_prompt = f"""You are an elite, top-1% YouTube Shorts scriptwriter (think MrBeast or VSauce pacing). Your goal is absolute maximum retention.
Transform this topic into a viral 60-second script tailored for a highly distractible Gen-Z audience.

TITLE: {selected_article['title']}
SUMMARY: {selected_article['summary']}
VIRAL ANGLE: {angle}

STRICT VIRALITY & TTS PROSODY RULES:
1. THE HOOK (0-3s): BAN cliché hooks like "Everything you know is a lie." Start immediately with a visceral, high-stakes statement, a bizarre fact, or an impossible scenario.
2. ROLLERCOASTER PACING: Do NOT write only 4-word sentences. That sounds like a robot. Mix rapid 2-3 word punchlines with 8-12 word flowing explanations to create a dynamic, human rhythm.
3. THE ESCALATION: Introduce a twist immediately. Use bridging phrases to build rapid tension (e.g., "But here's the crazy part...", "It actually gets weirder...").
4. EXPRESSIVE NARRATION (TTS HACKS): Manipulate the AI voice using typography:
   - ALL CAPS for heavy emphasis on crucial words (e.g., "This changes EVERYTHING.").
   - Ellipses ("...") for dramatic, suspenseful pauses.
   - Question marks followed by exclamation marks ("?!") to force a sharp pitch raise.
   - Use natural breath/fillers sparingly and strategically ("Wait...", "Okay, so...").
5. THE PERFECT LOOP: The final sentence MUST end in a way that grammatically and logically flows seamlessly back into the first word of your hook.
6. TONE: No cringey Gen-Z slang. Just pure, fast-paced, breathless fascination. No visual instructions. ONLY output the spoken words.

Return ONLY A VALID JSON ARRAY of strings, where each string is a distinct pacing beat.
Example Format:
["Wait...", "This tiny jellyfish is biologically immortal.", "Meaning?!", "It can LITERALLY age backwards...", "But there is a terrifying catch..."]"""

    script_array = extract_safe_json(ask_gemini_with_retry(script_prompt))
    if not script_array or not isinstance(script_array, list): return selected_article, FALLBACK_SCRIPT
    script_text_full = " ".join(script_array)
    # =================================================================
    # AGENT 3: THE VISUAL DIRECTOR (Cinematic Documentary Framing)
    # =================================================================
    print("🎬 API CALL 3/4: The Visual Director (Documentary Framing)...")
    visual_prompt = f"""You are an elite Science Documentary Storyboard Artist. Map visual prompts to these script scenes.
{json.dumps(script_array)}

RULES FOR IMAGE PROMPTS:
1. NO GENERIC WALLPAPER: Focus on high-end, cinematic, Christopher Nolan-esque lighting, Oppenheimer-style physical effects, and ultra-realistic textures. 
2. COMPOSITIONAL ARCHETYPES: You MUST begin every image_prompt with one of these exact framing styles:
   - "Cross-section cutaway view:" 
   - "Extreme macro photography:" 
   - "Scale comparison:" 
   - "Process visualization:" 
   - "Environmental documentary shot:" 
3. PROMPT STRUCTURE: [Archetype]. Foreground: [Physical subject]. Background: [Environment]. [Cinematic lighting/style details].
4. "search_query" should be a simple B-roll keyword (e.g., "dark space clouds 4k").

Return ONLY VALID JSON mapping each scene exactly:
{{ "scenes": [ {{"text": "exact scene text", "use_ai": true, "search_query": "keyword", "image_prompt": "[Archetype]..."}} ] }}"""

    agent_3_out = extract_safe_json(ask_gemini_with_retry(visual_prompt))
    if not agent_3_out or 'scenes' not in agent_3_out: return selected_article, FALLBACK_SCRIPT

    # =================================================================
    # AGENT 4: THE PACKAGER (Metadata)
    # =================================================================
    print("📦 API CALL 4/4: The Packager (SEO & Metadata)...")
    packager_prompt = f"""Generate viral metadata for this script:
{script_text_full}
Return ONLY VALID JSON:
{{"caption": "Viral hook here 🤯 #shorts", "youtube_title": "Mind Blowing Fact! #shorts", "youtube_tags": ["science", "space"]}}"""

    agent_4_out = extract_safe_json(ask_gemini_with_retry(packager_prompt))
    if not agent_4_out: agent_4_out = {"caption": "#science", "youtube_title": "Fact #shorts", "youtube_tags": ["science"]}

    # MERGE DATA
    final_data = agent_3_out
    final_data.update(agent_4_out)
    return selected_article, final_data
