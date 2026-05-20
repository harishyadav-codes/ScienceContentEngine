# config.py
import os

# API Keys
GEMINI_KEY = os.getenv("GEMINI_KEY")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
PEXELS_KEY = os.getenv("PEXELS_KEY")
PIXABAY_KEY = os.getenv("PIXABAY_KEY") 

# Instagram Credentials
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")

# File Paths and Settings
FONT_FILE = "THEBOLDFONT-FREEVERSION.ttf" 
USAGE_FILE = "usage.json"
MAX_DAILY_CALLS = 200
MIN_SEMANTIC_SCORE = 0.25 

# Feeds
SCIENCE_FEEDS = [
    "https://www.quantamagazine.org/feed/",
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "https://phys.org/rss-feed/",
    "https://bigthink.com/feed/",
    "https://www.sciencealert.com/feed",
    "https://www.iflscience.com/rss"
]

# Fallback Data
FALLBACK_SCRIPT = {
    "caption": "Mind-blowing universe facts! 🤯 #science", 
    "youtube_title": "Black Holes Explained! #shorts", 
    "youtube_tags": ["science"], 
    "scenes": [
        {"text": "What happens in a black hole?", "use_ai": True, "search_query": "black hole absorbing light cinematic", "image_prompt": "cinematic highly detailed view of a supermassive black hole consuming a star"}, 
        {"text": "Time slows down.", "use_ai": True, "search_query": "galaxy fast motion animation", "image_prompt": "surreal visualization of time bending in deep space glowing"}
    ]
}
