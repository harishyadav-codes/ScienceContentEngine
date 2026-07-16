import os

GEMINI_KEY = os.getenv("GEMINI_KEY")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
PEXELS_KEY = os.getenv("PEXELS_KEY")
PIXABAY_KEY = os.getenv("PIXABAY_KEY") 
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")
FONT_FILE = "THEBOLDFONT-FREEVERSION.ttf" 

# --- REPLACED: SCIENCE_FEEDS ---
# Utilizing EurekAlert & Phys.org for premium, peer-reviewed scientific diversity.
SCIENCE_FEEDS_BY_CATEGORY = {
    "space_physics": [
        "https://phys.org/rss-feed/space-news/astronomy/",
        "https://www.eurekalert.org/rss/space_planetary.xml"
    ],
    "biology_nature": [
        "https://phys.org/rss-feed/biology-news/",
        "https://www.eurekalert.org/rss/biology.xml"
    ],
    "earth_climate": [
        "https://www.eurekalert.org/rss/earth_science.xml",
        "https://phys.org/rss-feed/earth-news/"
    ],
    "technology_robotics": [
        "https://phys.org/rss-feed/technology-news/engineering/",
        "https://www.eurekalert.org/rss/technology_engineering.xml"
    ],
    "human_body_health": [
        "https://www.eurekalert.org/rss/medicine_health.xml",
        "https://medicalxpress.com/rss-feed/"
    ]
}
MAX_DAILY_CALLS = 200
USAGE_FILE = "usage.json"


