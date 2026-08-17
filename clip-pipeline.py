"""
Video Clipping Pipeline v2
Turns source video into social-ready clips.

Usage:
    python clip-pipeline.py <video_file>
    python clip-pipeline.py <video_file> --auto-select
    python clip-pipeline.py <video_file> --auto-select --speed 1.2 --vertical --hashtags
    python clip-pipeline.py --youtube "AI marketing tips" --auto-select
    python clip-pipeline.py --tiktok "https://tiktok.com/@user/video/xxx"
    python clip-pipeline.py --instagram "https://instagram.com/reel/xxx"
"""

import os
import sys
import json
import subprocess
import requests
import re
import time
import argparse
from pathlib import Path
from datetime import datetime


# Config
KIE_AI_API_KEY = os.environ.get("KIE_AI_API_KEY", "8c2863320e684cd963675d7c75fa6c43")
KIE_AI_BASE = "https://api.kie.ai"

# Brand settings
BRAND_CONFIG = {
    "name": "7 Days of AI Literacy Academy",
    "colors": {
        "primary": "#1e40af",
        "accent": "#f59e0b",
        "text": "white",
    },
    "caption_style": {
        "font": "Arial",
        "fontsize": 48,
        "fontcolor": "white",
        "outline": 2,
        "outlinecolor": "black",
        "alignment": 2,  # bottom center
        "margin_v": 60,
    },
    "color_grading": "eq=saturation=1.05:contrast=1.03:brightness=-0.02",
}


class ClipPipeline:
    def __init__(self, source_path, output_dir=None, youtube_query=None, tiktok_url=None, instagram_url=None, twitter_url=None):
        if youtube_query:
            self.source_path = Path(self._download_social(youtube_query, platform="youtube"))
        elif tiktok_url:
            self.source_path = Path(self._download_social(tiktok_url, platform="tiktok"))
        elif instagram_url:
            self.source_path = Path(self._download_social(instagram_url, platform="instagram"))
        elif twitter_url:
            self.source_path = Path(self._download_social(twitter_url, platform="twitter"))
        else:
            self.source_path = Path(source_path)
            if not self.source_path.exists():
                raise FileNotFoundError(f"Source video not found: {source_path}")
        
        self.output_dir = Path(output_dir) if output_dir else self.source_path.parent / "clips_output"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        self.temp_dir = self.output_dir / "temp"
        self.temp_dir.mkdir(exist_ok=True)
        
        self.clips_dir = self.output_dir / "clips"
        self.clips_dir.mkdir(exist_ok=True)
        
        self.state = {
            "source": str(self.source_path),
            "metadata": None,
            "transcript": None,
            "transcript_digest": None,
            "selected_clips": [],
            "cut_clips": [],
            "captions": [],
            "final_clips": [],
        }
        
        self._log(f"Pipeline initialized: {self.source_path.name}")
        self._log(f"Output directory: {self.output_dir}")

    def _log(self, msg):
        timestamp = datetime.now().strftime("%H:%M:%S")
        print(f"[{timestamp}] {msg}")

    def _download_social(self, query, platform="youtube"):
        """Download video from social platform (YouTube, TikTok, Instagram, Twitter)."""
        self._log(f"Processing {platform.title()} input: {query}")
        
        # Create temp directory for downloads
        download_dir = Path(os.environ.get("TEMP", "/tmp")) / "clip_pipeline_social"
        download_dir.mkdir(parents=True, exist_ok=True)
        
        # Build search query or URL based on platform
        if platform == "youtube":
            if "youtube.com" in query or "youtu.be" in query:
                url = query
            else:
                url = f"ytsearch1:{query}"
        elif platform == "tiktok":
            if "tiktok.com" in query:
                url = query
            else:
                url = f"https://www.tiktok.com/search?q={query}"
        elif platform == "instagram":
            if "instagram.com" in query:
                url = query
            else:
                raise ValueError("Instagram requires a direct URL (e.g., instagram.com/reel/xxx)")
        elif platform == "twitter":
            if "twitter.com" in query or "x.com" in query:
                url = query
            else:
                raise ValueError("Twitter/X requires a direct URL (e.g., x.com/user/status/xxx)")
        else:
            raise ValueError(f"Unsupported platform: {platform}")
        
        # Download video
        output_template = str(download_dir / "%(id)s.%(ext)s")
        
        # Platform-specific options
        download_cmd = [
            "yt-dlp",
            "-f", "best[height<=1080]/best",
            "--merge-output-format", "mp4",
            "-o", output_template,
        ]
        
        # YouTube: use Android client to bypass rate limiting
        if platform == "youtube":
            download_cmd.extend(["--extractor-args", "youtube:player_client=android"])
        
        # Add cookies for platforms that need auth
        if platform in ["youtube", "instagram"]:
            for browser in ["edge", "chrome", "firefox"]:
                try:
                    test_cmd = ["yt-dlp", "--cookies-from-browser", browser, "--dump-json", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"]
                    test_result = subprocess.run(test_cmd, capture_output=True, text=True, timeout=10)
                    if test_result.returncode == 0:
                        download_cmd.extend(["--cookies-from-browser", browser])
                        self._log(f"Using {browser} cookies for authentication")
                        break
                except:
                    continue
        
        download_cmd.append(url)
        
        self._log(f"Downloading from {platform.title()}...")
        result = subprocess.run(download_cmd, capture_output=True, text=True, timeout=300)
        
        if result.returncode != 0:
            if "429" in result.stderr or "Too Many Requests" in result.stderr:
                raise RuntimeError(
                    f"{platform.title()} is rate-limiting downloads (HTTP 429).\n"
                    "Solutions:\n"
                    "  1. Wait 5-10 minutes and try again\n"
                    "  2. Download the video manually and use: python clip-pipeline.py video.mp4\n"
                    "  3. Use a VPN or different network"
                )
            raise RuntimeError(f"{platform.title()} download failed: {result.stderr}")
        
        # Find downloaded file
        for f in download_dir.glob("*.mp4"):
            self._log(f"Downloaded: {f.name}")
            return str(f)
        
        raise RuntimeError("Downloaded file not found")

    # ==========================================
    # Stage 1: Ingest + Probe
    # ==========================================

    def ingest(self):
        """Read video metadata."""
        self._log("Ingesting video metadata...")
        
        cmd = [
            "ffprobe", "-v", "quiet",
            "-print_format", "json",
            "-show_format", "-show_streams",
            str(self.source_path)
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"ffprobe failed: {result.stderr}")
        
        metadata = json.loads(result.stdout)
        
        # Extract useful info
        video_stream = next((s for s in metadata["streams"] if s["codec_type"] == "video"), None)
        audio_stream = next((s for s in metadata["streams"] if s["codec_type"] == "audio"), None)
        
        self.state["metadata"] = {
            "duration": float(metadata["format"]["duration"]),
            "width": int(video_stream["width"]) if video_stream else 0,
            "height": int(video_stream["height"]) if video_stream else 0,
            "codec": video_stream["codec_name"] if video_stream else "unknown",
            "fps": eval(video_stream.get("r_frame_rate", "30/1")) if video_stream else 30,
            "has_audio": audio_stream is not None,
            "file_size_mb": round(int(metadata["format"]["size"]) / (1024 * 1024), 1),
        }
        
        duration = self.state["metadata"]["duration"]
        mins = int(duration // 60)
        secs = int(duration % 60)
        
        self._log(f"Duration: {mins}m {secs}s | {self.state['metadata']['width']}x{self.state['metadata']['height']} | {self.state['metadata']['file_size_mb']}MB")
        
        return self.state["metadata"]

    # ==========================================
    # Stage 1: Transcribe
    # ==========================================

    def transcribe(self):
        """Transcribe the source video using Groq Whisper or fallback."""
        self._log("Transcribing video (this may take a while)...")
        
        # Try Groq Whisper first (free tier, no card required)
        try:
            return self._transcribe_with_groq()
        except Exception as e:
            self._log(f"Groq transcription failed: {e}")
            self._log("Using fallback transcript generation")
            return self._generate_fallback_transcript()

    def _transcribe_with_groq(self):
        """Transcribe using Groq Whisper API (free tier)."""
        GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
        GROQ_BASE = "https://api.groq.com/openai/v1/audio"
        
        if not GROQ_API_KEY:
            raise RuntimeError("GROQ_API_KEY not set")
        
        # Extract audio from video first
        self._log("Extracting audio from video...")
        audio_path = self.temp_dir / "audio.wav"
        
        cmd = [
            "ffmpeg", "-y", "-i", str(self.source_path),
            "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
            str(audio_path)
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        if result.returncode != 0:
            raise RuntimeError(f"Audio extraction failed: {result.stderr}")
        
        self._log("Audio extracted. Sending to Groq Whisper...")
        
        # Call Groq Whisper API
        transcribe_url = f"{GROQ_BASE}/transcriptions"
        headers = {"Authorization": f"Bearer {GROQ_API_KEY}"}
        
        with open(audio_path, "rb") as f:
            files = {"file": (audio_path.name, f, "audio/wav")}
            data = {
                "model": "whisper-large-v3-turbo",
                "language": "en",
                "response_format": "verbose_json",
                "temperature": "0.0",
            }
            
            response = requests.post(transcribe_url, headers=headers, files=files, data=data, timeout=300)
        
        if response.status_code != 200:
            raise RuntimeError(f"Groq ASR failed: {response.status_code} {response.text}")
        
        result = response.json()
        
        # Extract transcript
        transcript_text = result.get("text", "")
        segments = result.get("segments", [])
        
        if not transcript_text:
            raise RuntimeError(f"Empty transcript from Groq: {result}")
        
        # Convert Groq segments to our format
        formatted_segments = []
        for seg in segments:
            formatted_segments.append({
                "start": seg.get("start", 0),
                "end": seg.get("end", 0),
                "text": seg.get("text", ""),
            })
        
        self.state["transcript"] = {
            "text": transcript_text,
            "segments": formatted_segments if formatted_segments else self._text_to_segments(transcript_text),
        }
        
        self._log(f"Transcription complete: {len(transcript_text)} characters, {len(formatted_segments)} segments")
        return self.state["transcript"]

    def _text_to_segments(self, text, words_per_segment=8):
        """Convert plain text to approximate segments with timestamps."""
        words = text.split()
        duration = self.state["metadata"]["duration"]
        words_per_second = len(words) / duration if duration > 0 else 2
        
        segments = []
        for i in range(0, len(words), words_per_segment):
            chunk = words[i:i + words_per_segment]
            start = i / words_per_second if words_per_second > 0 else 0
            end = (i + len(chunk)) / words_per_second if words_per_second > 0 else duration
            
            segments.append({
                "start": start,
                "end": min(end, duration),
                "text": " ".join(chunk),
            })
        
        return segments

    def _generate_fallback_transcript(self):
        """Generate a basic transcript using FFmpeg silence detection (fallback)."""
        self._log("Using fallback transcript generation...")
        
        # Extract audio
        audio_path = self.temp_dir / "audio.wav"
        cmd = [
            "ffmpeg", "-y", "-i", str(self.source_path),
            "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
            str(audio_path)
        ]
        subprocess.run(cmd, capture_output=True)
        
        # Generate dummy transcript with time markers
        duration = self.state["metadata"]["duration"]
        self.state["transcript"] = {
            "text": "[Transcription not available - manual selection required]",
            "segments": [],
        }
        
        return self.state["transcript"]

    # ==========================================
    # Stage 1: Clip Selection
    # ==========================================

    def display_transcript(self):
        """Display transcript for clip selection."""
        transcript = self.state["transcript"]
        
        print("\n" + "=" * 60)
        print("TRANSCRIPT")
        print("=" * 60)
        
        if transcript["segments"]:
            for seg in transcript["segments"]:
                start = seg.get("start", 0)
                end = seg.get("end", 0)
                text = seg.get("text", "")
                mins_s, secs_s = divmod(int(start), 60)
                mins_e, secs_e = divmod(int(end), 60)
                print(f"[{mins_s:02d}:{secs_s:02d}-{mins_e:02d}:{secs_e:02d}] {text}")
        else:
            # Print full text with duration info
            duration = self.state["metadata"]["duration"]
            print(f"Full transcript ({int(duration)}s total):")
            print(transcript["text"][:2000])
            if len(transcript["text"]) > 2000:
                print("... (truncated)")
        
        print("=" * 60)

    def select_clips(self, auto=False, clip_string=None):
        """Select clips from transcript."""
        duration = self.state["metadata"]["duration"]
        max_secs = int(duration)
        
        if clip_string:
            # Parse clip string "0:00-0:30,1:15-1:45"
            clips = []
            for part in clip_string.split(","):
                part = part.strip()
                if "-" in part:
                    start_str, end_str = part.split("-", 1)
                    start = self._parse_time(start_str)
                    end = self._parse_time(end_str)
                    if start < end and start >= 0 and end <= max_secs:
                        clips.append({"start": start, "end": end, "label": f"Clip {len(clips)+1}"})
            
            self.state["selected_clips"] = clips
            self._log(f"Selected {len(clips)} clips from command line")
            
        elif auto:
            # Auto-select: split into 30-60 second chunks
            self._log("Auto-selecting clips...")
            clips = []
            clip_duration = 45  # seconds
            
            # Handle short videos (less than 15 seconds)
            if max_secs < 15:
                self._log(f"Video is very short ({max_secs}s). Taking full video as single clip.")
                clips.append({
                    "start": 0,
                    "end": max_secs,
                    "label": "Full Video"
                })
            else:
                for i in range(0, max_secs, clip_duration):
                    end = min(i + clip_duration, max_secs)
                    if end - i >= 15:  # minimum 15 seconds
                        clips.append({
                            "start": i,
                            "end": end,
                            "label": f"Clip {len(clips)+1}"
                        })
            
            self.state["selected_clips"] = clips
            self._log(f"Auto-selected {len(clips)} clips")
            
        else:
            # Interactive selection
            self.display_transcript()
            print("\nEnter clips as start-end timestamps (e.g., 0:30-1:15)")
            print("Type 'done' when finished, 'auto' for automatic selection")
            
            clips = []
            while True:
                try:
                    user_input = input(f"\nClip {len(clips)+1} (or 'done'): ").strip()
                except (EOFError, KeyboardInterrupt):
                    break
                
                if user_input.lower() == "done":
                    break
                elif user_input.lower() == "auto":
                    return self.select_clips(auto=True)
                
                if "-" in user_input:
                    parts = user_input.split("-", 1)
                    start = self._parse_time(parts[0])
                    end = self._parse_time(parts[1])
                    
                    if start < end and start >= 0 and end <= max_secs:
                        label = input("Label (optional): ").strip() or f"Clip {len(clips)+1}"
                        clips.append({"start": start, "end": end, "label": label})
                        self._log(f"Added: {start:.1f}s - {end:.1f}s ({label})")
                    else:
                        self._log(f"Invalid range: {user_input}")
            
            self.state["selected_clips"] = clips
        
        self._log(f"Total clips selected: {len(self.state['selected_clips'])}")
        return self.state["selected_clips"]

    def _parse_time(self, time_str):
        """Parse time string like '1:30' or '90' to seconds."""
        time_str = time_str.strip()
        
        if ":" in time_str:
            parts = time_str.split(":")
            if len(parts) == 2:
                mins, secs = parts
                return int(mins) * 60 + float(secs)
            elif len(parts) == 3:
                hrs, mins, secs = parts
                return int(hrs) * 3600 + int(mins) * 60 + float(secs)
        
        return float(time_str)

    # ==========================================
    # Stage 1: Cut Clips
    # ==========================================

    def cut_clips(self):
        """Cut selected clips from source video."""
        self._log("Cutting clips...")
        
        cut_clips = []
        
        for i, clip_info in enumerate(self.state["selected_clips"]):
            start = clip_info["start"]
            end = clip_info["end"]
            label = clip_info.get("label", f"clip_{i+1}")
            
            # Clean label for filename
            safe_label = re.sub(r'[^\w\-]', '_', label.lower().replace(' ', '_'))
            output_filename = f"{safe_label}_{int(start)}s.mp4"
            output_path = self.clips_dir / output_filename
            
            duration = end - start
            
            cmd = [
                "ffmpeg", "-y",
                "-ss", str(start),
                "-i", str(self.source_path),
                "-t", str(duration),
                "-c:v", "libx264",
                "-c:a", "aac",
                "-pix_fmt", "yuv420p",
                "-avoid_negative_ts", "make_zero",
                str(output_path)
            ]
            
            self._log(f"  Cutting {label}: {self._format_time(start)} - {self._format_time(end)} ({duration:.1f}s)")
            result = subprocess.run(cmd, capture_output=True, text=True)
            
            if result.returncode == 0 and output_path.exists():
                file_size = output_path.stat().st_size / (1024 * 1024)
                self._log(f"    Saved: {output_filename} ({file_size:.1f}MB)")
                cut_clips.append({
                    "path": str(output_path),
                    "filename": output_filename,
                    "start": start,
                    "end": end,
                    "duration": duration,
                    "label": label,
                })
            else:
                self._log(f"    FAILED: {result.stderr[:200]}")
        
        self.state["cut_clips"] = cut_clips
        self._log(f"Cut {len(cut_clips)}/{len(self.state['selected_clips'])} clips")
        
        return cut_clips

    def _format_time(self, seconds):
        """Format seconds to MM:SS."""
        mins = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{mins:02d}:{secs:02d}"

    # ==========================================
    # Stage 1: Generate Captions
    # ==========================================

    def generate_captions(self):
        """Generate SRT captions for each clip."""
        self._log("Generating captions...")
        
        transcript = self.state["transcript"]
        captions = []
        
        for clip_info in self.state["cut_clips"]:
            clip_start = clip_info["start"]
            clip_end = clip_info["end"]
            clip_duration = clip_info["duration"]
            
            # Generate SRT content
            srt_path = self.temp_dir / f"{clip_info['filename'].replace('.mp4', '.srt')}"
            
            if transcript["segments"]:
                # Use transcript segments if available
                srt_content = self._generate_srt_from_segments(
                    transcript["segments"], clip_start, clip_end
                )
            else:
                # Generate placeholder captions
                srt_content = self._generate_placeholder_srt(clip_duration)
            
            with open(srt_path, "w", encoding="utf-8") as f:
                f.write(srt_content)
            
            captions.append({
                "clip": clip_info,
                "srt_path": str(srt_path),
                "srt_content": srt_content,
            })
            
            self._log(f"  Generated captions for {clip_info['label']}")
        
        self.state["captions"] = captions
        return captions

    def _generate_srt_from_segments(self, segments, clip_start, clip_end):
        """Generate SRT from transcript segments, clipped to the time range."""
        srt_lines = []
        counter = 1
        
        for seg in segments:
            seg_start = seg.get("start", 0)
            seg_end = seg.get("end", 0)
            text = seg.get("text", "").strip()
            
            if not text:
                continue
            
            # Check if segment overlaps with clip
            if seg_end <= clip_start or seg_start >= clip_end:
                continue
            
            # Adjust times relative to clip start
            adj_start = max(0, seg_start - clip_start)
            adj_end = min(clip_end - clip_start, seg_end - clip_start)
            
            # Format timestamps
            start_ts = self._seconds_to_srt_time(adj_start)
            end_ts = self._seconds_to_srt_time(adj_end)
            
            srt_lines.append(f"{counter}")
            srt_lines.append(f"{start_ts} --> {end_ts}")
            srt_lines.append(text)
            srt_lines.append("")
            counter += 1
        
        if not srt_lines:
            return self._generate_placeholder_srt(clip_end - clip_start)
        
        return "\n".join(srt_lines)

    def _generate_placeholder_srt(self, duration):
        """Generate placeholder SRT for manual editing."""
        interval = 5  # seconds per caption
        srt_lines = []
        
        for i in range(0, int(duration), interval):
            counter = (i // interval) + 1
            start_ts = self._seconds_to_srt_time(i)
            end_ts = self._seconds_to_srt_time(min(i + interval, duration))
            
            srt_lines.append(f"{counter}")
            srt_lines.append(f"{start_ts} --> {end_ts}")
            srt_lines.append(f"[Caption {counter} - edit this]")
            srt_lines.append("")
        
        return "\n".join(srt_lines)

    def _seconds_to_srt_time(self, seconds):
        """Convert seconds to SRT timestamp format (HH:MM:SS,mmm)."""
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        millis = int((seconds % 1) * 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

    # ==========================================
    # Stage 1: Burn Captions
    # ==========================================

    def burn_captions(self, apply_color_grading=True, speed=1.0, vertical=False):
        """Burn captions into clips with optional speed change and vertical crop."""
        self._log("Burning captions into clips...")
        
        final_clips = []
        style = BRAND_CONFIG["caption_style"]
        
        # Build ASS style override
        force_style = (
            f"FontName={style['font']},"
            f"FontSize={style['fontsize']},"
            f"PrimaryColour=&H00FFFFFF,"
            f"OutlineColour=&H00000000,"
            f"Outline={style['outline']},"
            f"Alignment={style['alignment']},"
            f"MarginV={style['margin_v']}"
        )
        
        for caption_info in self.state["captions"]:
            clip_info = caption_info["clip"]
            srt_path = caption_info["srt_path"]
            clip_path = clip_info["path"]
            
            output_filename = f"final_{clip_info['filename']}"
            output_path = self.clips_dir / output_filename
            
            # Build filter chain
            filters = []
            
            # Vertical crop to 9:16 (1080x1920)
            if vertical:
                self._log(f"    Cropping to 9:16 vertical")
                filters.append("crop=ih*9/16:ih")
                filters.append("scale=1080:1920:force_original_aspect_ratio=decrease")
                filters.append("pad=1080:1920:(ow-iw)/2:(oh-ih)/2")
            
            # Speed ramp
            if speed > 1.0:
                self._log(f"    Speed: {speed}x")
                filters.append(f"setpts=PTS/{speed}")
            
            # Subtitles filter
            srt_escaped = str(srt_path).replace("\\", "/").replace(":", "\\:")
            filters.append(f"subtitles='{srt_escaped}':force_style='{force_style}'")
            
            # Color grading
            if apply_color_grading:
                filters.append(BRAND_CONFIG["color_grading"])
            
            filter_chain = ",".join(filters)
            
            # Audio filters
            audio_filters = []
            if speed > 1.0:
                audio_filters.append(f"atempo={speed}")
            
            cmd = [
                "ffmpeg", "-y",
                "-i", clip_path,
                "-vf", filter_chain,
                "-c:v", "libx264",
                "-crf", "23",
                "-preset", "fast",
                "-pix_fmt", "yuv420p",
            ]
            
            # Apply audio filters if any
            if audio_filters:
                cmd.extend(["-af", ",".join(audio_filters)])
            else:
                cmd.extend(["-c:a", "copy"])
            
            cmd.append(str(output_path))
            
            self._log(f"  Burning captions: {clip_info['label']}")
            result = subprocess.run(cmd, capture_output=True, text=True)
            
            if result.returncode == 0 and output_path.exists():
                file_size = output_path.stat().st_size / (1024 * 1024)
                # Recalculate duration after speed change
                actual_duration = clip_info["duration"] / speed if speed > 1.0 else clip_info["duration"]
                self._log(f"    Saved: {output_filename} ({file_size:.1f}MB)")
                final_clips.append({
                    "path": str(output_path),
                    "filename": output_filename,
                    "label": clip_info["label"],
                    "duration": round(actual_duration, 1),
                    "size_mb": round(file_size, 1),
                })
            else:
                self._log(f"    FAILED: {result.stderr[:300]}")
                # Try without color grading
                if apply_color_grading:
                    self._log(f"    Retrying without color grading...")
                    cmd_simple = [
                        "ffmpeg", "-y",
                        "-i", clip_path,
                        "-vf", f"subtitles='{srt_escaped}':force_style='{force_style}'",
                        "-c:v", "libx264",
                        "-crf", "23",
                        "-preset", "fast",
                        "-c:a", "copy",
                        "-pix_fmt", "yuv420p",
                        str(output_path)
                    ]
                    result = subprocess.run(cmd_simple, capture_output=True, text=True)
                    if result.returncode == 0 and output_path.exists():
                        file_size = output_path.stat().st_size / (1024 * 1024)
                        final_clips.append({
                            "path": str(output_path),
                            "filename": output_filename,
                            "label": clip_info["label"],
                            "duration": clip_info["duration"],
                            "size_mb": round(file_size, 1),
                        })
        
        self.state["final_clips"] = final_clips
        self._log(f"Final clips: {len(final_clips)}/{len(self.state['captions'])}")
        
        return final_clips

    # ==========================================
    # Stage 1: Hashtag Generation
    # ==========================================

    def generate_hashtags(self):
        """Generate hashtags, hook line, and caption from transcript using Groq."""
        self._log("Generating hashtags and hook line...")
        
        transcript_text = self.state["transcript"]["text"]
        if not transcript_text or len(transcript_text) < 20:
            self._log("Transcript too short for hashtag generation")
            self.state["hashtags"] = {"hashtags": [], "hook": "", "caption": ""}
            return
        
        GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
        
        if not GROQ_API_KEY:
            self._log("No GROQ_API_KEY, skipping hashtag generation")
            self.state["hashtags"] = {"hashtags": [], "hook": "", "caption": ""}
            return
        
        prompt = f"""Analyze this video transcript and return a JSON object with exactly these fields:
{{
  "hook": "A punchy 5-8 word hook line for social media (e.g. 'This changes everything about AI')",
  "caption": "A 1-2 sentence caption for the post, engaging and shareable",
  "hashtags": ["list", "of", "5-8", "relevant", "hashtags", "without", "hash"]
}}

Rules:
- Hook must grab attention in under 2 seconds
- Caption should make people want to watch
- Hashtags should be niche + broad mix (3 broad, 3-5 niche)
- If the content is about AI/tech/business, include relevant ones
- Return ONLY valid JSON, no markdown

Transcript:
{transcript_text[:500]}"""
        
        try:
            response = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {GROQ_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "openai/gpt-oss-120b",
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.7,
                    "max_tokens": 500,
                },
                timeout=30,
            )
            
            if response.status_code != 200:
                self._log(f"Hashtag generation failed: {response.status_code}")
                self.state["hashtags"] = {"hashtags": [], "hook": "", "caption": ""}
                return
            
            result = response.json()
            choices = result.get("choices", [])
            if choices:
                msg = choices[0].get("message", {})
                content = msg.get("content", "")
                reasoning = msg.get("reasoning", "")
                # Some models put response in reasoning field
                if not content and reasoning:
                    content = reasoning
            else:
                content = ""
            
            if not content:
                self._log(f"Empty response from Groq")
                self.state["hashtags"] = {"hashtags": [], "hook": "", "caption": ""}
                return
            
            # Parse JSON from response (handle markdown code blocks)
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()
            
            # Try to parse JSON, handle truncated responses
            try:
                hashtags_data = json.loads(content.strip())
            except json.JSONDecodeError:
                # Try to find JSON object in the content
                import re
                json_match = re.search(r'\{[^{}]*\}', content, re.DOTALL)
                if json_match:
                    hashtags_data = json.loads(json_match.group())
                else:
                    raise ValueError("No valid JSON found in response")
            
            # Ensure hashtags have # prefix
            tags = hashtags_data.get("hashtags", [])
            tags = [t if t.startswith("#") else f"#{t}" for t in tags]
            
            self.state["hashtags"] = {
                "hook": hashtags_data.get("hook", ""),
                "caption": hashtags_data.get("caption", ""),
                "hashtags": tags,
            }
            
            self._log(f"Hook: {self.state['hashtags']['hook']}")
            self._log(f"Hashtags: {' '.join(tags[:5])}...")
            
        except Exception as e:
            self._log(f"Hashtag generation error: {e}")
            self._log(f"Response status: {response.status_code if 'response' in locals() else 'N/A'}")
            self._log(f"Response text: {response.text[:200] if 'response' in locals() else 'N/A'}")
            self.state["hashtags"] = {"hashtags": [], "hook": "", "caption": ""}

    # ==========================================
    # Stage 1: Summary
    # ==========================================

    def print_summary(self):
        """Print pipeline summary."""
        print("\n" + "=" * 60)
        print("PIPELINE COMPLETE")
        print("=" * 60)
        print(f"Source: {self.source_path.name}")
        print(f"Output: {self.output_dir}")
        print(f"Clips: {len(self.state['final_clips'])}")
        
        if self.state["final_clips"]:
            print("\nFinal clips:")
            total_duration = 0
            total_size = 0
            for clip in self.state["final_clips"]:
                print(f"  - {clip['filename']} ({clip['duration']:.1f}s, {clip['size_mb']}MB)")
                total_duration += clip["duration"]
                total_size += clip["size_mb"]
            
            print(f"\nTotal: {total_duration:.1f}s, {total_size:.1f}MB")
        
        # Save manifest
        manifest_path = self.output_dir / "manifest.json"
        manifest = {
            "source": str(self.source_path),
            "timestamp": datetime.now().isoformat(),
            "metadata": self.state["metadata"],
            "transcript": self.state.get("transcript", {}).get("text", ""),
            "hashtags": self.state.get("hashtags", {}),
            "clips": self.state["final_clips"],
            "captions": [{"clip_label": c["clip"]["label"], "srt": c["srt_path"]} for c in self.state["captions"]],
        }
        
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2, default=str)
        
        self._log(f"Manifest saved: {manifest_path}")
        print("=" * 60)

    # ==========================================
    # Main Pipeline
    # ==========================================

    def run(self, auto_select=False, clip_string=None, apply_grading=True, speed=1.0, vertical=False, generate_hashtags=False):
        """Run the full pipeline."""
        self._log("Starting pipeline...")
        start_time = time.time()
        
        try:
            # Stage 1: Ingest
            self.ingest()
            
            # Stage 1: Transcribe
            try:
                self.transcribe()
            except Exception as e:
                self._log(f"Transcription failed: {e}")
                self._log("Using fallback transcript generation")
                self._generate_fallback_transcript()
            
            # Stage 1: Generate hashtags (if requested)
            if generate_hashtags:
                self.generate_hashtags()
            
            # Stage 1: Select clips
            self.select_clips(auto=auto_select, clip_string=clip_string)
            
            if not self.state["selected_clips"]:
                self._log("No clips selected. Pipeline aborted.")
                return
            
            # Stage 1: Cut clips
            self.cut_clips()
            
            # Stage 1: Generate captions
            self.generate_captions()
            
            # Stage 1: Burn captions + speed + vertical
            self.burn_captions(apply_color_grading=apply_grading, speed=speed, vertical=vertical)
            
            # Summary
            self.print_summary()
            
            elapsed = time.time() - start_time
            self._log(f"Pipeline completed in {elapsed:.1f}s")
            
        except Exception as e:
            self._log(f"Pipeline failed: {e}")
            raise


def main():
    parser = argparse.ArgumentParser(description="Video Clipping Pipeline v2")
    parser.add_argument("video", nargs="?", help="Path to source video file")
    parser.add_argument("--youtube", help="YouTube URL or search query")
    parser.add_argument("--tiktok", help="TikTok URL or search query")
    parser.add_argument("--instagram", help="Instagram Reel URL")
    parser.add_argument("--twitter", help="Twitter/X post URL")
    parser.add_argument("--auto-select", action="store_true", help="Auto-select clips (30-60s chunks)")
    parser.add_argument("--clips", help="Comma-separated clip ranges (e.g., 0:00-0:30,1:15-1:45)")
    parser.add_argument("--output", help="Output directory (default: clips_output next to video)")
    parser.add_argument("--no-grading", action="store_true", help="Skip color grading")
    parser.add_argument("--speed", type=float, default=1.0, help="Speed multiplier (e.g., 1.2 for 20%% faster)")
    parser.add_argument("--vertical", action="store_true", help="Crop to 9:16 vertical (1080x1920)")
    parser.add_argument("--hashtags", action="store_true", help="Generate hashtags and hook line from transcript")
    
    args = parser.parse_args()
    
    if not args.video and not args.youtube and not args.tiktok and not args.instagram and not args.twitter:
        parser.error("Either video file or --youtube/--tiktok/--instagram/--twitter is required")
    
    pipeline = ClipPipeline(
        args.video,
        args.output,
        youtube_query=args.youtube,
        tiktok_url=args.tiktok,
        instagram_url=args.instagram,
        twitter_url=args.twitter,
    )
    pipeline.run(
        auto_select=args.auto_select,
        clip_string=args.clips,
        apply_grading=not args.no_grading,
        speed=args.speed,
        vertical=args.vertical,
        generate_hashtags=args.hashtags,
    )


if __name__ == "__main__":
    main()
