# Video Clipping Pipeline v2

Turns source video into social-ready clips with captions, speed ramp, vertical crop, and hashtags.

## Quick Start

```bash
# Process local video
python clip-pipeline.py "C:\path\to\video.mp4"

# Auto-select clips
python clip-pipeline.py "C:\path\to\video.mp4" --auto-select

# YouTube download + process
python clip-pipeline.py --youtube "AI marketing tips" --auto-select

# TikTok download + process
python clip-pipeline.py --tiktok "https://tiktok.com/@user/video/xxx" --auto-select

# Instagram download + process
python clip-pipeline.py --instagram "https://instagram.com/reel/xxx" --auto-select

# Twitter/X download + process
python clip-pipeline.py --twitter "https://x.com/user/status/xxx" --auto-select

# Full features
python clip-pipeline.py video.mp4 --auto-select --speed 1.2 --vertical --hashtags --no-grading
```

## What It Does

1. **Ingest** - Reads video metadata (duration, resolution, codec)
2. **Download** - Downloads from YouTube/TikTok/Instagram/Twitter (optional)
3. **Transcribe** - Transcribes audio using Groq Whisper API (free tier)
4. **Select** - You pick which segments to clip (or auto-select)
5. **Cut** - Extracts selected segments into individual files
6. **Caption** - Generates SRT captions from transcript
7. **Burn** - Burns captions into video + applies color grading
8. **Hashtags** - Generates hook line, caption, and hashtags from transcript

## Options

| Flag | Description |
|------|-------------|
| `--auto-select` | Auto-split into 30-60s chunks |
| `--clips "0:00-0:30,1:15-1:45"` | Specific clip ranges |
| `--speed 1.2` | Speed multiplier (1.2 = 20% faster) |
| `--vertical` | Crop to 9:16 (1080x1920) |
| `--hashtags` | Generate hashtags and hook line |
| `--no-grading` | Skip color grading |
| `--output "D:\clips"` | Custom output directory |
| `--youtube "query"` | YouTube URL or search |
| `--tiktok "url"` | TikTok URL |
| `--instagram "url"` | Instagram Reel URL |
| `--twitter "url"` | Twitter/X post URL |

## Output Structure

```
clips_output/
├── final_clip_1_0s.mp4
├── final_clip_2_45s.mp4
├── temp/
│   ├── audio.wav
│   └── *.srt
└── manifest.json
```

## Requirements

- Python 3.12+
- FFmpeg (in PATH)
- yt-dlp (for social downloads)
- `requests` library (`pip install requests`)
- Groq API key (set `GROQ_API_KEY` env var, free tier)

## Brand Config

Edit `BRAND_CONFIG` in `clip-pipeline.py` to change:
- Caption font, size, color, position
- Color grading filter
- Brand name
