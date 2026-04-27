
"""
Hinglish Animated Subtitles Backend
Deploy to Render.com (free tier)
"""

from fastapi import FastAPI, File, UploadFile, Form, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import os
import shutil
import uuid
import subprocess
import json
from pathlib import Path
import tempfile
import threading
import time

app = FastAPI(title="Hinglish Subtitles API")

# Enable CORS for Android app
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Directories
UPLOAD_DIR = Path("uploads")
OUTPUT_DIR = Path("outputs")
UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

# Store job status
jobs = {}

def extract_audio(video_path, audio_path):
    """Extract audio from video using ffmpeg"""
    cmd = [
        "ffmpeg", "-y", "-i", str(video_path),
        "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
        str(audio_path)
    ]
    subprocess.run(cmd, capture_output=True, check=True)

def transcribe_with_whisper(audio_path):
    """Transcribe audio using Whisper"""
    import whisper

    # Use small model for free tier (balance of speed and accuracy)
    # For better Hinglish, use "small" or "medium" if memory allows
    model = whisper.load_model("small")

    result = model.transcribe(
        str(audio_path),
        language="hi",  # Hindi base, Whisper handles Hinglish well
        task="transcribe",
        word_timestamps=True,
        verbose=False
    )

    # Extract word-level timestamps
    words = []
    for segment in result["segments"]:
        if "words" in segment:
            for word in segment["words"]:
                words.append({
                    "text": word["word"].strip(),
                    "start": word["start"],
                    "end": word["end"]
                })
        else:
            # Fallback if word timestamps not available
            words.append({
                "text": segment["text"].strip(),
                "start": segment["start"],
                "end": segment["end"]
            })

    return words

def generate_subtitle_animation(video_path, words, style, output_path):
    """Generate animated subtitles based on style"""

    # Get video dimensions
    probe_cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height",
        "-of", "json", str(video_path)
    ]
    probe_result = subprocess.run(probe_cmd, capture_output=True, text=True)
    video_info = json.loads(probe_result.stdout)
    width = video_info["streams"][0]["width"]
    height = video_info["streams"][0]["height"]

    # Create ASS subtitle file based on style
    ass_path = output_path.with_suffix(".ass")
    create_ass_subtitle(words, style, width, height, ass_path)

    # Burn subtitles into video
    cmd = [
        "ffmpeg", "-y", "-i", str(video_path),
        "-vf", f"ass={ass_path}",
        "-c:a", "copy",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        str(output_path)
    ]
    subprocess.run(cmd, capture_output=True, check=True)

def create_ass_subtitle(words, style, width, height, ass_path):
    """Create ASS subtitle file with animations"""

    # ASS Header
    ass_header = f"""[Script Info]
Title: Hinglish Animated Subtitles
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
"""

    # Style definitions based on selected animation
    styles = get_style_definitions(style)
    ass_header += styles

    # Events section
    ass_header += """
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    events = []

    for word in words:
        start = format_time(word["start"])
        end = format_time(word["end"])
        text = word["text"]

        # Apply animation effects based on style
        animated_text = apply_animation(text, word["start"], word["end"], style)

        events.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{animated_text}")

    with open(ass_path, "w", encoding="utf-8") as f:
        f.write(ass_header + "\n".join(events))

def get_style_definitions(style):
    """Get ASS style based on animation type"""

    base_style = "Style: Default,Arial,48,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,3,0,2,10,10,30,1"

    styles_map = {
        "glow": "Style: Default,Arial,48,&H00FFFFFF,&H000000FF,&H00FFFF00,&H00000000,-1,0,0,0,100,100,0,0,1,4,3,2,10,10,30,1",
        "gradient": "Style: Default,Arial,48,&H00FFFFFF,&H000000FF,&H00FF00FF,&H00000000,-1,0,0,0,100,100,0,0,1,3,0,2,10,10,30,1",
        "highlight": "Style: Default,Arial,48,&H00FFFFFF,&H000000FF,&H0000FFFF,&H00000000,-1,0,0,0,100,100,0,0,1,3,0,2,10,10,30,1",
        "neon": "Style: Default,Arial,48,&H00FFFFFF,&H000000FF,&H0000FF00,&H00000000,-1,0,0,0,100,100,0,0,1,5,2,2,10,10,30,1",
        "outline": "Style: Default,Arial,48,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,3,3,0,2,10,10,30,1",
        "shadow": "Style: Default,Arial,48,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,3,5,2,10,10,30,1",
        "typewriter": base_style,
        "bounce": base_style,
        "karaoke": "Style: Default,Arial,48,&H00FFFFFF,&H0000FFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,3,0,2,10,10,30,1",
        "pop": base_style,
        "fade": base_style,
    }

    return styles_map.get(style, base_style) + "\n"

def apply_animation(text, start, end, style):
    """Apply ASS animation tags based on style"""

    duration = end - start

    animations = {
        "glow": f"{{\t(0,{int(duration*1000)},\fscx120\fscy120\c&H00FFFF00\3c&H00FFFF00)}}{text}",
        "gradient": f"{{\t(0,{int(duration*1000)},\c&H00FF00FF\3c&H00FF00FF)}}{text}",
        "highlight": f"{{\t(0,{int(duration*1000)},\c&H0000FFFF\3c&H0000FFFF)}}{text}",
        "neon": f"{{\t(0,{int(duration*1000)},\c&H0000FF00\3c&H0000FF00\fscx110\fscy110)}}{text}",
        "outline": f"{{\t(0,{int(duration*1000)},\3c&H00FFFFFF\bord5)}}{text}",
        "shadow": f"{{\t(0,{int(duration*1000)},\shad10\4c&H00000000)}}{text}",
        "typewriter": f"{{\t(0,{int(duration*1000)},\clip(0,0,0,0))}}{text}",
        "bounce": f"{{\t(0,300,\fscx130\fscy130)\t(300,{int(duration*1000)},\fscx100\fscy100)}}{text}",
        "karaoke": f"{{\k{int(duration*100)}}}{text}",
        "pop": f"{{\t(0,200,\fscx150\fscy150\alpha&H00&)\t(200,{int(duration*1000)},\fscx100\fscy100\alpha&H00&)}}{text}",
        "fade": f"{{\fad(300,300)}}{text}",
    }

    return animations.get(style, text)

def format_time(seconds):
    """Format seconds to ASS time format"""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    centis = int((seconds % 1) * 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"

@app.post("/process")
async def process_video(
    file: UploadFile = File(...),
    style: str = Form("glow"),
    language: str = Form("hi")
):
    """Process video and generate animated subtitles"""

    job_id = str(uuid.uuid4())
    jobs[job_id] = {"status": "processing", "progress": 0}

    # Save uploaded file
    video_path = UPLOAD_DIR / f"{job_id}_{file.filename}"
    with open(video_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    jobs[job_id]["progress"] = 10

    # Extract audio
    audio_path = UPLOAD_DIR / f"{job_id}.wav"
    try:
        extract_audio(video_path, audio_path)
        jobs[job_id]["progress"] = 30
    except Exception as e:
        jobs[job_id] = {"status": "failed", "error": f"Audio extraction failed: {str(e)}"}
        raise HTTPException(status_code=500, detail="Audio extraction failed")

    # Transcribe
    try:
        words = transcribe_with_whisper(audio_path)
        jobs[job_id]["progress"] = 60
    except Exception as e:
        jobs[job_id] = {"status": "failed", "error": f"Transcription failed: {str(e)}"}
        raise HTTPException(status_code=500, detail="Transcription failed")

    # Generate animated video
    output_path = OUTPUT_DIR / f"{job_id}_output.mp4"
    try:
        generate_subtitle_animation(video_path, words, style, output_path)
        jobs[job_id]["progress"] = 100
        jobs[job_id]["status"] = "completed"
        jobs[job_id]["output_url"] = f"/download/{job_id}"
    except Exception as e:
        jobs[job_id] = {"status": "failed", "error": f"Video generation failed: {str(e)}"}
        raise HTTPException(status_code=500, detail="Video generation failed")

    # Cleanup
    try:
        os.remove(audio_path)
        os.remove(video_path)
    except:
        pass

    return JSONResponse({
        "job_id": job_id,
        "status": "completed",
        "download_url": f"/download/{job_id}"
    })

@app.get("/status/{job_id}")
async def get_status(job_id: str):
    """Get job status"""
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    return jobs[job_id]

@app.get("/download/{job_id}")
async def download_video(job_id: str):
    """Download processed video"""
    output_path = OUTPUT_DIR / f"{job_id}_output.mp4"
    if not output_path.exists():
        raise HTTPException(status_code=404, detail="Output not found")
    return FileResponse(output_path, media_type="video/mp4", filename="animated_subtitles.mp4")

@app.get("/health")
async def health_check():
    return {"status": "ok"}

# Cleanup old files periodically
def cleanup_old_files():
    while True:
        time.sleep(3600)  # Every hour
        current_time = time.time()
        for dir_path in [UPLOAD_DIR, OUTPUT_DIR]:
            for file_path in dir_path.iterdir():
                if current_time - file_path.stat().st_mtime > 3600:
                    try:
                        os.remove(file_path)
                    except:
                        pass

cleanup_thread = threading.Thread(target=cleanup_old_files, daemon=True)
cleanup_thread.start()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
