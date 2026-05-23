import os
import re
import subprocess
import soundfile as sf
import numpy as np
from kokoro import KPipeline

# Whisper Sync Imports
try:
    from faster_whisper import WhisperModel
    WHISPER_AVAILABLE = True
except ImportError:
    print("⚠️ 'faster-whisper' not found. Subtitles will fail. Please update requirements.txt.")
    WHISPER_AVAILABLE = False

def generate_perfect_sync_audio(text):
    # Top-tier Gen-Z optimized Kokoro voice (e.g., am_michael, af_heart, af_bella)
    VOICE_NAME = "am_michael" 
    # High-energy pacing for algorithmic retention
    speed_factor = 1.15 
    
    try:
        print("🎙️ Synthesizing Voiceover with Kokoro TTS...")
        
        # Initialize the American English pipeline
        pipeline = KPipeline(lang_code='a')
        
        # Generate audio chunks (Kokoro processes text in segments)
        audio_chunks = []
        generator = pipeline(text, voice=VOICE_NAME, speed=speed_factor, split_pattern=r'\n+')
        
        for i, (gs, ps, audio) in enumerate(generator):
            if audio is not None:
                audio_chunks.append(audio)
                
        if not audio_chunks:
            raise ValueError("Kokoro pipeline yielded no audio data.")
            
        # Concatenate all generated numpy arrays into a single pristine audio track
        final_audio = np.concatenate(audio_chunks)
        
        # Save as high-quality WAV at 24kHz (Kokoro's native sample rate)
        sf.write("voice_raw.wav", final_audio, 24000)
            
        print("⚡ Processing Pristine Audio Dynamics via FFmpeg...")
        
        # The viral mastering chain: EQ for smartphones -> Brickwall compress -> Limit
        # (Silenceremove and atempo stripped to preserve Kokoro's superior natural pacing)
        audio_filter_chain = (
            "highpass=f=80,"
            "equalizer=f=150:width_type=o:width=1.5:g=4,"
            "equalizer=f=4000:width_type=o:width=2:g=5,"
            "equalizer=f=8000:width_type=o:width=2:g=3,"
            "acompressor=threshold=-24dB:ratio=8:attack=5:release=40:makeup=8,"
            "alimiter=limit=-1dB"
        )
        
        subprocess.run([
            "ffmpeg", "-y", "-i", "voice_raw.wav", 
            "-filter:a", audio_filter_chain, 
            "voice.mp3"
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        
        if os.path.exists("voice_raw.wav"): os.remove("voice_raw.wav")
            
        print("🧠 Running Faster-Whisper Acoustic Alignment...")
        word_timestamps = []
        
        # Whisper runs on the final mastered MP3, guaranteeing perfect visual sync to the processed audio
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
    ass_header = """[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 1\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Main,The Bold Font,85,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,4,5,80,80,0,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"""
    with open(filename, "w", encoding="utf-8") as f:
        f.write(ass_header)
        
        valid_wts = []
        for wt in word_timestamps:
            clean = re.sub(r"[^A-Z0-9\.,!\?'\s]", '', wt['word'].upper()).strip()
            if clean:
                valid_wts.append({'word': clean, 'start': wt['start'], 'end': wt['end']})
        
        chunks = []
        current_chunk = []
        for wt in valid_wts:
            current_chunk.append(wt)
            if len(current_chunk) >= 3:
                chunks.append(current_chunk)
                current_chunk = []
        if current_chunk: chunks.append(current_chunk)

        for chunk_idx, chunk in enumerate(chunks):
            words_text = [w['word'] for w in chunk]
            
            for i, active_wt in enumerate(chunk):
                start = format_ass_time(active_wt['start'])
                
                if i < len(chunk) - 1:
                    end_time = chunk[i+1]['start']
                else:
                    if chunk_idx < len(chunks) - 1:
                        next_chunk_start = chunks[chunk_idx+1][0]['start']
                        end_time = min(active_wt['end'] + 0.2, next_chunk_start)
                    else:
                        end_time = active_wt['end'] + 0.2
                
                end = format_ass_time(end_time)

                line_parts = []
                for j, word_str in enumerate(words_text):
                    if j == i:
                        line_parts.append(f"{{\\c&H0000FFFF&\\fscx115\\fscy115}}{word_str}{{\\r}}")
                    else:
                        line_parts.append(word_str)

                full_text = " ".join(line_parts)
                f.write(f"Dialogue: 0,{start},{end},Main,,0,0,0,,{{\\pos(540,1400)}}{full_text}\n")
