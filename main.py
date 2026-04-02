import requests, json, os, asyncio, edge_tts, re, platform, time, glob, hashlib
import concurrent.futures
from PIL import Image
from moviepy.editor import *
from moviepy.config import change_settings

# ---------- CONFIG ----------
if platform.system() == "Windows":
    change_settings({"IMAGEMAGICK_BINARY": r"C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe"})
else:
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})

GEMINI_KEY = os.getenv("GEMINI_KEY")
HF_TOKEN = os.getenv("HF_TOKEN")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")

CACHE_DIR = "engine_cache"
LOG_FILE = "engine.log"

os.makedirs(CACHE_DIR, exist_ok=True)
os.makedirs("music", exist_ok=True)

# ---------- UTIL ----------
def log(msg):
    print(msg)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(msg + "\n")

def get_hash(text):
    return hashlib.md5(text.encode()).hexdigest()

def retry_request(func, retries=3, delay=3, name="API"):
    for attempt in range(retries):
        try:
            return func()
        except Exception as e:
            log(f"⚠️ {name} attempt {attempt+1} failed: {e}")
            time.sleep(delay)
    raise ValueError(f"❌ {name} failed")

def fallback_script():
    return {
        "hook_title": "SPACE SECRET",
        "sentences": [
            {"text": "Space is completely silent.", "prompt": "outer space stars"},
            {"text": "No air means no sound travels.", "prompt": "vacuum illustration"},
            {"text": "Even explosions are silent.", "prompt": "space explosion"},
            {"text": "Astronauts use radio signals.", "prompt": "astronaut talking"},
            {"text": "It feels isolated and eerie.", "prompt": "lonely astronaut"},
            {"text": "Follow Daily SciDrop to uncover more secrets of the universe.", "prompt": "cosmic universe"}
        ]
    }

def cleanup():
    for f in glob.glob("*TEMP_MPY*") + ["final.mp4", "cover.jpg"]:
        try:
            os.remove(f)
        except:
            pass

# ---------- AUDIO ----------
async def generate_audio(text):
    audio_hash = get_hash(text)
    path = os.path.join(CACHE_DIR, f"{audio_hash}.mp3")

    if not os.path.exists(path):
        tts = edge_tts.Communicate(text, "en-IN-PrabhatNeural", rate="-12%")
        with open(path, "wb") as f:
            async for chunk in tts.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])

    return path

# ---------- IMAGE ----------
# ---------- IMAGE ----------
def generate_image(prompt, path):
    if not HF_TOKEN:
        log("❌ HF_TOKEN missing → using blank image")
        Image.new("RGB", (1080,1920),(20,20,25)).save(path)
        return

    if os.path.exists(path):
        return

    def call():
        res = requests.post(
            "https://router.huggingface.co/hf-inference/models/stabilityai/stable-diffusion-xl-base-1.0",
            headers={"Authorization": f"Bearer {HF_TOKEN}"},
            json={"inputs": prompt},
            timeout=60
        )
        if res.status_code != 200 or "image" not in res.headers.get("content-type",""):
            raise ValueError(res.text)
        return res

    try:
        res = retry_request(call, name="Image")
        with open(path, "wb") as f:
            f.write(res.content)

        img = Image.open(path).convert("RGB")
        img.resize((1080, 1920)).save(path)

    except Exception as e:
        log(f"Image fail: {e}")
        Image.new("RGB", (1080,1920),(20,20,25)).save(path)

# ---------- PARALLEL ----------
async def generate_assets(data):
    audio_tasks = [generate_audio(s["text"]) for s in data]
    audio = await asyncio.gather(*audio_tasks)

    images = [None]*len(data)

    def worker(i, prompt):
        p = os.path.join(CACHE_DIR, f"{get_hash(prompt)}.jpg")
        generate_image(prompt, p)
        return i, p

    with concurrent.futures.ThreadPoolExecutor(3) as ex:
        futures = [ex.submit(worker,i,s["prompt"]) for i,s in enumerate(data)]
        for f in concurrent.futures.as_completed(futures):
            i,p = f.result()
            images[i] = p

    return audio, images

# ---------- MAIN ----------
def generate_script_with_fallback(prompt):
    models = [
        "gemini-3.1-pro",
        "gemini-3.1-flash",
        "gemini-3.0-pro",
        "gemini-3.0-flash"
    ]

    for model in models:
        try:
            log(f"⚡ Trying model: {model}")

            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_KEY}"

            response = requests.post(
                url,
                json={"contents":[{"parts":[{"text": prompt}]}]},
                timeout=20
            )

            if response.status_code != 200:
                raise ValueError(response.text)

            r = response.json()

            try:
                raw = r['candidates'][0]['content']['parts'][0]['text']
            except (KeyError, IndexError):
                raise ValueError(f"Bad response: {r}")

            match = re.search(r'\{.*\}', raw, re.DOTALL)
            if not match:
                raise ValueError("Invalid JSON")

            data = json.loads(match.group(0))

            log(f"✅ Success with {model}")
            return data

        except Exception as e:
            log(f"❌ {model} failed: {e}")

    log("⚠️ All Gemini models failed → using fallback script")
    return fallback_script()
    
def job():
    log("🚀 START")

    if not GEMINI_KEY:
        raise ValueError("No GEMINI_KEY")
    prompt = f"""
    Create a highly engaging 40s viral documentary script about a fascinating space/science fact.

    Rules:
    1. First sentence MUST be a dramatic hook.
    2. Exactly 6 short sentences.
    3. Sentence 6 MUST EXACTLY BE: "Follow Daily SciDrop to uncover more secrets of the universe."
    4. Provide an AI image prompt for EVERY sentence.

    Return strict JSON:
    {{
      "hook_title": "THE 3-WORD TITLE",
      "sentences": [
        {{"text": "Sentence 1...", "prompt": "Image prompt..."}}
      ]
    }}
    """

    # GEMINI
    data = generate_script_with_fallback(prompt)

    # ASSETS
    try:
        audio, images = asyncio.run(generate_assets(data["sentences"]))
    except RuntimeError:
        loop = asyncio.get_event_loop()
        audio, images = loop.run_until_complete(generate_assets(data["sentences"]))

    # AUDIO COMBINE
    clips = []
    audio_clips = []

    for a in audio:
        a_clip = AudioFileClip(a)
        audio_clips.append(a_clip)

        clips.append(a_clip)
        clips.append(AudioClip(lambda t: 0, duration=0.2))
    final_audio = concatenate_audioclips(clips)

    # VIDEO
    vids = []
    for i, (img, aud) in enumerate(zip(images, audio)):
        a_clip = AudioFileClip(aud)
        duration = a_clip.duration + 0.2  # same gap as audio
        a_clip.close()
        clip = ImageClip(img).set_duration(duration)
        vids.append(clip)


    video = concatenate_videoclips(vids)

    final = CompositeVideoClip([video]).set_audio(final_audio)

    # RENDER SAFE
    try:
        final.write_videofile("final.mp4", fps=24)
    except Exception as e:
        log(f"Render failed: {e}")
        return
    # THUMB
    Image.fromarray(final.get_frame(1)).save("cover.jpg")
    final.close()
    video.close()

    for clip in audio_clips:
        try:
            clip.close()
        except:
            pass

    # INSTAGRAM
    try:
        if INSTA_USER and INSTA_PASS:
            from instagrapi import Client
            cl = Client()
            if os.path.exists("session.json"):
                cl.load_settings("session.json")

            cl.login(INSTA_USER, INSTA_PASS)
            cl.dump_settings("session.json")

            cl.clip_upload("final.mp4", caption="Follow @DailySciDrop 🚀", thumbnail="cover.jpg")
            log("✅ Uploaded")
        else:
            log("⚠️ No IG creds")

    except Exception as e:
        log(f"IG fail: {e}")

    cleanup()
    log("✅ DONE")

if __name__ == "__main__":
    job()
