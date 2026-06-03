import os

GEMINI_KEY = os.getenv("GEMINI_KEY")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
PEXELS_KEY = os.getenv("PEXELS_KEY")
PIXABAY_KEY = os.getenv("PIXABAY_KEY") 
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "THEBOLDFONT-FREEVERSION.ttf" 

SCIENCE_FEEDS = [
    "https://www.quantamagazine.org/feed/",
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/",
    "https://www.sciencealert.com/feed",
    "https://www.iflscience.com/rss"
]

MAX_DAILY_CALLS = 200
USAGE_FILE = "usage.json"
MIN_SEMANTIC_SCORE = 0.25 

FALLBACK_SCRIPT = {"caption": "Mind-blowing universe facts! 🤯 #science", "youtube_title": "Black Holes Explained! #shorts", "youtube_tags": ["science"], "scenes": [{"text": "What happens in a black hole?", "use_ai": True, "search_query": "black hole absorbing light cinematic", "image_prompt": "cinematic highly detailed view of a supermassive black hole consuming a star"}, {"text": "Time slows down.", "use_ai": True, "search_query": "galaxy fast motion animation", "image_prompt": "surreal visualization of time bending in deep space glowing"}]}
