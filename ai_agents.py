def generate_unified_content(posted_links) -> tuple:
    """
    Execute the full 4-agent LLM pipeline.

    Returns
    ───────
    (selected_article: dict, data: dict)

    ``data`` always contains: scenes, caption, youtube_title,
    youtube_tags, script_text_full.

    Falls back to FALLBACK_SCRIPT on any unrecoverable agent failure.
    """

    # ── YouTube viral-topic context ────────────────────────────────────────
    viral_context = get_youtube_growth_analytics()

    # ── Multithreaded RSS ingestion ────────────────────────────────────────
    candidates: list = []
    seen_links: set  = set(posted_links)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for entries in pool.map(fetch_feed_task, SCIENCE_FEEDS):
            for e in entries:
                if e["link"] not in seen_links:
                    seen_links.add(e["link"])
                    candidates.append(e)

    if not candidates:
        log.warning("No fresh RSS candidates found. Using fallback script.")
        return {"title": "Black Holes", "link": "fallback"}, FALLBACK_SCRIPT

    random.shuffle(candidates)
    candidates = candidates[:15]

    # ═══════════════════════════════════════════════════════════════════════
    #  AGENT 1 — THE ANALYST   (topic selection + viral angle definition)
    # ═══════════════════════════════════════════════════════════════════════
    print("🧠 API CALL 1/4: The Analyst (Hunting Top 0.1% Viral Angle)...")

    feed_list = "\n".join(
        f"[{i}] {c['title']} — {c['summary'][:160]}..."
        for i, c in enumerate(candidates)
    )

    analyst_prompt = f"""You are a Top YouTube Shorts Producer. Identify the single most VIRAL-WORTHY science topic from this candidate list.
{viral_context}

CANDIDATE ARTICLES:
{feed_list}

SELECTION CRITERIA (ranked by importance):
1. Counter-intuitive, terrifying, or mind-bending angle. NOT a textbook definition.
2. Visually demonstrable — can be shown with stunning cinematic imagery.
3. Emotionally provocative — triggers awe, existential fear, or obsessive curiosity.
4. Broad appeal — no niche jargon; a curious 17-year-old must immediately care.

TASK: Pick ONE article index. Define one specific "Viral Angle" — the single most shocking angle on that topic that would stop someone mid-scroll.

Respond with ONLY this exact JSON object. No preamble. No explanation. No markdown:
{{"index": 0, "viral_angle": "The most terrifying or bizarre aspect stated as a punchy revelation..."}}"""

    agent1_raw = ask_gemini_with_retry(analyst_prompt, temperature=0.5)
    agent1_out = extract_safe_json(agent1_raw)

    if not agent1_out or "index" not in agent1_out:
        log.warning("Agent 1 failed JSON validation. Using fallback.")
        return candidates[0], FALLBACK_SCRIPT

    idx              = max(0, min(int(agent1_out.get("index", 0)), len(candidates) - 1))
    selected_article = candidates[idx]
    viral_angle      = (
        agent1_out.get("viral_angle") or
        "Highlight the most bizarre and terrifying aspect of this phenomenon."
    )
    print(f"🎯 Selected: {selected_article['title']}")

    # ═══════════════════════════════════════════════════════════════════════
    #  AGENT 2 — THE SCRIPTWRITER  (Smart Subtitle Chunking & TTS Sync)
    # ═══════════════════════════════════════════════════════════════════════
    print("✍️  API CALL 2/4: The Scriptwriter (Smart Subtitle Chunking + TTS Sync)...")

    script_prompt = f"""You are an elite YouTube Shorts Scriptwriter. Write a fast-paced, high-retention 60-second science script for a Gen-Z audience.

TOPIC:       {selected_article['title']}
SUMMARY:     {selected_article['summary']}
VIRAL ANGLE: {viral_angle}

═══ SMART SUBTITLE SEGMENTATION (CRITICAL) ═══
Instead of rigid sentences, you are writing EXACTLY how the subtitles will appear on screen.
• Each string in your JSON array represents ONE subtitle screen (a 'chunk').
• Group words by natural spoken phrases or logical clauses (3 to 7 words per chunk).
• NEVER mix the end of one sentence with the start of another in the same chunk.
• Keep short questions completely within a single chunk.
• BAD EXAMPLE: "amount after the Big Bang,", "BANG. BUT SOMEHOW MATTER"
• GOOD EXAMPLE: "amount after the Big Bang.", "But somehow matter won."

═══ MANDATORY STRUCTURE ═══
• Chunk 1  — MASSIVE pattern-interrupt hook. Must create instant fear or curiosity.
• Middle Chunks — Rapid escalating tension. ONE shocking revelation per chunk.
• Final Chunk — Thought-provoking loop-back that echoes the hook theme.

═══ TTS COMPATIBILITY — violations break the audio engine ═══
• NO apostrophes in contractions. Write: "do not" not "don't". "it is" not "it's".
• NO em-dashes (—). 
• NO percent signs. Write: "99 percent" not "99%".
• NO ampersands. Write: "and" not "&".
• NO exclamation mark chains. One exclamation maximum per chunk.
• ALLOWED punctuation only: period  comma  exclamation  question mark  ellipsis.

Respond with ONLY a valid JSON array of strings. No preamble. No explanation. No markdown fences.
Correct format: ["This thing should not exist.", "Everything you know is a lie.", "Here is why...", ...]"""

    script_raw   = ask_gemini_with_retry(script_prompt, temperature=0.85)
    script_array = extract_safe_json(script_raw)

    if not isinstance(script_array, list):
        log.warning("Agent 2 did not return a list. Falling back.")
        return selected_article, FALLBACK_SCRIPT

    # Clean each chunk and add strict telemetry for the rendering pipeline
    print("\n📊 --- [SUBTITLE TELEMETRY: SMART SEGMENTS] ---")
    cleaned_script_array = []
    for i, s in enumerate(script_array):
        if isinstance(s, str) and s.strip():
            clean_chunk = s.strip().strip('"').strip("'").strip()
            cleaned_script_array.append(clean_chunk)
            print(f"   Screen [{i+1:02d}]: {clean_chunk}")
    print("----------------------------------------------\n")
    
    script_array = cleaned_script_array

    # Clamp to ensure proper length for shorts
    script_array = script_array[:18]
    if len(script_array) < 4:
        log.warning("Script too short after cleaning (%d chunks). Falling back.", len(script_array))
        return selected_article, FALLBACK_SCRIPT

    script_text_full = " ".join(script_array)

    # Compute pacing metrics for Agent 3 context
    word_count   = len(script_text_full.split())
    est_duration = word_count / 2.5          # Kokoro TTS ~2.5 words/second
    scene_count  = len(script_array)         # 1 visual scene per script chunk
    log.info(
        "Script: %d subtitle chunks | ~%d words | est. %.1fs audio | %d scenes",
        len(script_array), word_count, est_duration, scene_count,
    )

    # ═══════════════════════════════════════════════════════════════════════
    #  AGENT 3 — THE VISUAL DIRECTOR  (cinematic storyboarding)
    # ═══════════════════════════════════════════════════════════════════════
    print("🎬 API CALL 3/4: The Visual Director (Cinematic Storyboarding)...")

    numbered_script = "\n".join(
        f"[{i}] {s}" for i, s in enumerate(script_array)
    )

    visual_prompt = f"""You are an elite Science Documentary Storyboard Artist. Map a cinematic visual to each of the {scene_count} script chunks below.

SCRIPT — you MUST produce exactly {scene_count} scenes, one per numbered chunk:
{numbered_script}

═══ IMAGE PROMPT RULES ═══

ARCHETYPE — every image_prompt MUST begin with EXACTLY ONE of:
  "Environmental documentary shot:"
  "Cross-section cutaway view:"
  "Extreme macro photography:"
  "Scale comparison:"
  "Process visualization:"

STRUCTURE after the archetype:
  [Archetype]: Foreground: [specific physical subject]. Background: [cinematic environment]. [Lighting/style — Christopher Nolan, IMAX, Oppenheimer practical effects, photorealistic].

QUALITY:
• Ultra-specific subjects. Never generic "space" or "lab".
• Name the exact scientific phenomenon depicted.
• Vary archetypes — never repeat the same one on consecutive scenes.
• Cinematic, high-contrast, photorealistic. No cartoon or illustration styles.

SEARCH QUERY:
• 3 to 6 words of B-roll keywords for stock footage search.
• Specific and cinematic: "neutron star plasma jets 4k" not "space".
• No quotation marks inside the search_query value.

Set use_ai to true for every scene.

═══ OUTPUT FORMAT — return ONLY this JSON with exactly {scene_count} scenes ═══
{{
  "scenes": [
    {{
      "text": "exact text from script chunk [0]",
      "use_ai": true,
      "search_query": "specific b-roll keywords 4k",
      "image_prompt": "[Archetype]: Foreground: ... Background: ... Cinematic style."
    }}
  ]
}}"""

    agent3_raw = ask_gemini_with_retry(visual_prompt, temperature=0.7)
    agent3_out = extract_safe_json(agent3_raw)

    if not agent3_out or "scenes" not in agent3_out:
        log.warning("Agent 3 failed JSON validation. Falling back.")
        return selected_article, FALLBACK_SCRIPT

    # Coerce every scene into a valid dict, then align count to script length
    raw_scenes = agent3_out.get("scenes") or []
    coerced    = [
        _validate_scene(
            s if isinstance(s, dict) else {},
            script_array[i] if i < len(script_array) else "",
            i,
        )
        for i, s in enumerate(raw_scenes)
    ]
    agent3_out["scenes"] = _align_scenes_to_script(coerced, script_array)

    # ═══════════════════════════════════════════════════════════════════════
    #  AGENT 4 — THE PACKAGER  (SEO metadata)
    # ═══════════════════════════════════════════════════════════════════════
    print("📦 API CALL 4/4: The Packager (SEO & Metadata)...")

    packager_prompt = f"""Generate viral SEO metadata for this high-retention YouTube Shorts science script.

TOPIC:  {selected_article['title']}
SCRIPT: {script_text_full}

RULES:
• youtube_title — max 70 characters, must end with #shorts.
  Must be visceral, specific, and curiosity-triggering.
• caption — 1 tight sentence teasing the content + 5 to 7 relevant hashtags + 1 or 2 emojis.
• youtube_tags — 8 to 12 lowercase tags mixing broad terms with topic-specific terms.

Respond with ONLY this exact JSON object. No preamble. No markdown fences:
{{"caption": "...", "youtube_title": "...", "youtube_tags": ["tag1", "tag2"]}}"""

    agent4_raw = ask_gemini_with_retry(packager_prompt, temperature=0.6)
    agent4_out = extract_safe_json(agent4_raw)

    if not agent4_out or not isinstance(agent4_out, dict):
        agent4_out = {}

    title_base = (selected_article.get("title") or "Science Fact")[:60]
    agent4_out.setdefault(
        "caption",
        f"🤯 {title_base} — you will not believe this. #science #space #shorts",
    )
    agent4_out.setdefault("youtube_title", f"{title_base} #shorts")
    agent4_out.setdefault(
        "youtube_tags",
        ["science", "space", "shorts", "physics", "facts", "universe", "mindblowing"],
    )

    title = agent4_out.get("youtube_title", "")
    if len(title) > 100:
        agent4_out["youtube_title"] = title[:97] + "..."

    # ── Assemble final data payload ────────────────────────────────────────
    final_data: dict = dict(agent3_out)
    final_data.update(agent4_out)
    final_data["script_text_full"] = script_text_full

    return selected_article, final_data
