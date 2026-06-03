import os
from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.http import MediaFileUpload
from instagrapi import Client

from config import INSTA_USER, INSTA_PASS

def upload_to_youtube(video_file, data):
    if not os.path.exists("youtube_token.json"): return
    print("🎥 Uploading to YouTube Shorts...")
    try:
        creds = Credentials.from_authorized_user_file('youtube_token.json')
        youtube = build('youtube', 'v3', credentials=creds)
        
        body = {
            'snippet': {
                'title': data.get('youtube_title', 'Science Fact #shorts'),
                'description': data.get('caption', '#shorts #science'),
                'tags': data.get('youtube_tags', ['science', 'education', 'shorts']),
                'categoryId': '28' 
            },
            'status': {
                'privacyStatus': 'public',
                'selfDeclaredMadeForKids': False
            }
        }
        
        media = MediaFileUpload(video_file, chunksize=-1, resumable=True, mimetype="video/mp4")
        request = youtube.videos().insert(part=",".join(body.keys()), body=body, media_body=media)
        res = request.execute()
        print(f"✅ YouTube Success! https://youtu.be/{res['id']}")
    except Exception as e: print(f"❌ YouTube Upload Failed: {e}")

def upload_to_instagram(video_file, caption, cover_image="cover.jpg"):
    if INSTA_USER and INSTA_PASS:
        print("📱 Uploading to Instagram...")
        cl = Client()
        if os.path.exists("session.json"): cl.load_settings("session.json")
        cl.login(INSTA_USER, INSTA_PASS)
        cl.dump_settings("session.json")
        try: cl.clip_upload(video_file, caption=caption, thumbnail=cover_image if os.path.exists(cover_image) else None)
        except Exception as e: print(f"❌ IG Upload failed: {e}")
