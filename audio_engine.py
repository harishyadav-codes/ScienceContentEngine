import os
import re
import subprocess
import numpy as np
import soundfile as sf
from kokoro import KPipeline

# Whisper Sync Imports
try:
    from faster_whisper import WhisperModel
    WHISPER_AVAILABLE = True
except ImportError:
    print("⚠️ 'faster-whisper' not found. Subtitles will fail. Please update requirements.txt.")
    WHISPER_AVAILABLE = False

async def generate_perfect_sync_audio(text):
    # am_fenrir provides a highly dynamic, authoritative tone ideal for viral facts
    VOICE_NAME = "am_fenrir" 
    # Hyper-energetic pacing optimized natively within Kokoro
    speed_factor = 1.15 
    
    try:
        print("🎙️ Synthesizing Voiceover with Kokoro TTS...")
        
        # Initialize Kokoro Pipeline
        pipeline = KPipeline(lang_code='a')
        
        # Generate audio chunks
        generator = pipeline(
            text, voice=VOICE_NAME, speed=speed_factor, split_pattern=r'\n+'
        )
        
        audio_chunks = []
        for i, (gs, ps, audio) in enumerate(generator):
            if audio is not None:
                # SOUND ENGINEER FIX: Flatten array to prevent multi-channel memory interleaving
                audio_chunks.append(audio.flatten())
                
        if not audio_chunks:
            raise ValueError("Kokoro TTS generated no audio data.")
            
        # Aggregate the raw chunks
        final_audio = np.concatenate(audio_chunks)
        
        # SOUND ENGINEER FIX: Pad with 100ms of silence to prevent clipping transients at t=0
        silence_pad = np.zeros(int(24000 * 0.1), dtype=np.float32)
        final_audio = np.concatenate([silence_pad, final_audio, silence_pad])
        
        sf.write("voice_raw.wav", final_audio, 24000)
            
        print("⚡ Processing Pristine Audio Dynamics via FFmpeg...")
        
        # SOUND ENGINEER FIXES:
        # 1. aresample=48000 & aformat=...stereo : Forces audio to broadcast standard. 
        #    Mismatched sample rates in sidechaincompress cause the "continuous beep" buffer bug.
        # 2. makeup=2 : FFmpeg's makeup is a linear multiplier. The original 8 was +18dB, 
        #    causing catastrophic square-wave distortion.
        audio_filter_chain = (
            "aresample=48000,"
            "aformat=sample_fmts=fltp:channel_layouts=stereo,"
            "highpass=f=80,"
            "equalizer=f=150:width_type=o:width=1.5:g=3,"
            "equalizer=f=4000:width_type=o:width=2:g=4,"
            "equalizer=f=8000:width_type=o:width=2:g=2,"
            "acompressor=threshold=0.0625:ratio=4:attack=5:release=40:makeup=2,"
            "alimiter=limit=0.95"
        )
        
        # Explicitly declare -ar and -ac to override any MP3 encoder defaults
        subprocess.run([
            "ffmpeg", "-y", "-i", "voice_raw.wav", 
            "-ar", "48000", "-ac", "2",
            "-filter:a", audio_filter_chain, 
            "voice.mp3"
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        
        if os.path.exists("voice_raw.wav"): os.remove("voice_raw.wav")
            
        print("🧠 Running Faster-Whisper Acoustic Alignment...")
        word_timestamps = []
        
        # Whisper runs on the final gapless file, guaranteeing perfect visual sync
        if WHISPER_AVAILABLE:
            whisper_model = WhisperModel("base", device="cpu", compute_type="int8")
            segments, _ = whisper_model.transcribe("voice.mp3", word_timestamps=True)
            for segment in segments:
                for word in segment.words:
                    clean_word = word.word.strip()
                    if clean_word:
                        word_timestamps.append({
                            "word": clean_word,
                            "start": max(0.0, word.start),
                            "end": max(0.0, word.end)
                        })
            del whisper_model 
        else:
            print("🚨 Whisper not found. Subtitles will be empty!")
            
        return word_timestamps
        
    except Exception as e:
        print(f"DEBUG: Audio Generation Failed: {e}")
        return []

def get_audio_duration(filename):
    try:
        cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", filename]
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return float(res.stdout.strip())
    except Exception:
        return 60.0

def format_ass_time(seconds):
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    centiseconds = int((seconds * 100) % 100)
    return f"{hours}:{minutes:02}:{secs:02}.{centiseconds:02}"

def create_ass_subtitles(word_timestamps, filename="subs.ass"):
    print("DEBUG: Starting intelligent semantic ASS subtitle generation...")
    
    ass_header = """[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 1\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Main,The Bold Font,85,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,4,5,80,80,0,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"""
    
    with open(filename, "w", encoding="utf-8") as f:
        f.write(ass_header)
        
        valid_wts = []
        for wt in word_timestamps:
            # Strip invalid chars but preserve punctuation for grammatical alignment
            clean = re.sub(r"[^A-Z0-9\.,!\?'\s-]", '', wt['word'].upper()).strip()
            if clean:
                valid_wts.append({'word': clean, 'start': wt['start'], 'end': wt['end']})
                
        print(f"DEBUG: Synthesized {len(valid_wts)} valid timestamped words.")
        
        chunks = []
        current_chunk = []
        char_count = 0
        
        # 1. SMART SEGMENTATION: Break by grammar boundaries, not hard integers
        for wt in valid_wts:
            current_chunk.append(wt)
            word_str = wt['word']
            char_count += len(word_str)
            
            # Detect natural pause indicators
            has_punctuation = bool(re.search(r'[.,!?:]', word_str))
            
            # Force chunk bounds to prevent screen wrapping edge-cases 
            is_max_words = len(current_chunk) >= 4 
            is_max_chars = char_count >= 22
            
            if has_punctuation or is_max_words or is_max_chars:
                chunks.append(current_chunk)
                current_chunk = []
                char_count = 0
                
        if current_chunk:
            chunks.append(current_chunk)
            
        print(f"DEBUG: Subtitles perfectly segmented into {len(chunks)} contextual flow chunks.")

        # 2. RENDER SUBTITLES WITH MINIMIZED HORIZONTAL SHAKE
        for chunk_idx, chunk in enumerate(chunks):
            words_text = [w['word'] for w in chunk]
            
            for i, active_wt in enumerate(chunk):
                start = format_ass_time(active_wt['start'])
                
                # Dynamic duration alignment to prevent visual frame tearing between segments
                if i < len(chunk) - 1:
                    end_time = chunk[i+1]['start']
                else:
                    if chunk_idx < len(chunks) - 1:
                        next_chunk_start = chunks[chunk_idx+1][0]['start']
                        end_time = min(active_wt['end'] + 0.15, next_chunk_start)
                    else:
                        end_time = active_wt['end'] + 0.15
                
                end = format_ass_time(end_time)

                line_parts = []
                for j, word_str in enumerate(words_text):
                    if j == i:
                        # REDUCED HORIZONTAL SCALING: By limiting fscx to 105 and pushing fscy to 115, 
                        # the targeted word still "bounces" viscerally, but we prevent shifting 
                        # the bounding box layout of adjacent words outward under Alignment 5 (Center)
                        line_parts.append(f"{{\\c&H0000FFFF&\\fscx105\\fscy115}}{word_str}{{\\r}}")
                    else:
                        line_parts.append(word_str)

                full_text = " ".join(line_parts)
                
                # Coordinates remain structurally centered
                f.write(f"Dialogue: 0,{start},{end},Main,,0,0,0,,{{\\pos(540,1400)}}{full_text}\n")
