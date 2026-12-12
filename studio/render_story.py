#!/usr/bin/env python3
"""
Toonistaan Mobile Studio — Zero-Cost Hindi Cartoon Video Renderer
Generates AI cartoon scenes (Pollinations + Pillow fallback), Hindi multi-voice TTS (edge-tts),
procedural mood music, Hindi SRT subtitles, and assembles final MP4 via FFmpeg.
"""
import asyncio
import json
import math
import os
import subprocess
import sys
import urllib.parse
import wave
from pathlib import Path

import edge_tts
import numpy as np
import requests
from PIL import Image, ImageDraw, ImageStat

VOICE_MAP = {
    "narrator": {"voice": "hi-IN-MadhurNeural", "rate": "-5%", "pitch": "+0Hz"},
    "man": {"voice": "hi-IN-MadhurNeural", "rate": "+0%", "pitch": "-4Hz"},
    "woman": {"voice": "hi-IN-SwaraNeural", "rate": "+0%", "pitch": "+2Hz"},
    "child": {"voice": "hi-IN-SwaraNeural", "rate": "+8%", "pitch": "+18Hz"},
    "elder": {"voice": "hi-IN-MadhurNeural", "rate": "-12%", "pitch": "-12Hz"},
}


def get_dimensions(aspect_ratio: str) -> tuple[int, int]:
    if aspect_ratio == "9:16":
        return 720, 1280
    return 1280, 720


def format_srt_time(seconds: float) -> str:
    ms = int(round((seconds - int(seconds)) * 1000))
    total = int(seconds)
    s = total % 60
    m = (total // 60) % 60
    h = total // 3600
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def probe_duration(media_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    return max(1.5, float(out))


def check_image_ok(img_path: Path) -> bool:
    try:
        with Image.open(img_path) as im:
            im.verify()
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            if w < 300 or h < 300:
                return False
            stat = ImageStat.Stat(rgb)
            mean_brightness = sum(stat.mean) / 3.0
            if mean_brightness < 8 or mean_brightness > 250:
                return False
        return True
    except Exception:
        return False


def create_fallback_image(out_path: Path, w: int, h: int, scene_idx: int):
    palettes = [
        ((24, 36, 72), (76, 130, 180)),
        ((42, 24, 68), (160, 82, 140)),
        ((20, 58, 48), (78, 168, 120)),
        ((70, 34, 22), (210, 125, 65)),
    ]
    c1, c2 = palettes[scene_idx % len(palettes)]
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(c1[0] * (1 - t) + c2[0] * t)
        g = int(c1[1] * (1 - t) + c2[1] * t)
        b = int(c1[2] * (1 - t) + c2[2] * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))
    # Soft moon/sun glow circle
    cx, cy = int(w * 0.72), int(h * 0.28)
    rad = min(w, h) // 7
    draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=(255, 240, 190))
    img.save(out_path, "JPEG", quality=92)


def fetch_scene_image(prompt: str, out_path: Path, w: int, h: int, seed: int):
    encoded = urllib.parse.quote(prompt)
    url = f"https://image.pollinations.ai/prompt/{encoded}?width={w}&height={h}&nologo=true&seed={seed}"
    for attempt in range(3):
        try:
            resp = requests.get(url, timeout=90)
            if resp.status_code == 200 and len(resp.content) > 5000:
                out_path.write_bytes(resp.content)
                if check_image_ok(out_path):
                    print(f"  [IMG OK] {out_path.name} (attempt {attempt + 1})")
                    return
        except Exception as e:
            print(f"  [IMG RETRY {attempt + 1}] {e}")
    print(f"  [IMG FALLBACK] Creating procedural backdrop for {out_path.name}")
    create_fallback_image(out_path, w, h, seed)


async def generate_tts(text: str, speaker: str, out_mp3: Path):
    cfg = VOICE_MAP.get(speaker, VOICE_MAP["narrator"])
    for attempt in range(3):
        try:
            comm = edge_tts.Communicate(
                text=text,
                voice=cfg["voice"],
                rate=cfg["rate"],
                pitch=cfg["pitch"],
            )
            await comm.save(str(out_mp3))
            if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                return
        except Exception as e:
            print(f"  [TTS RETRY {attempt + 1}] {e}")
            await asyncio.sleep(1.5)
    # Fallback silence if TTS fails completely
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
            "-t", "3", str(out_mp3),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def generate_mood_music(out_wav: Path, duration_sec: float, mood: str = "mystery"):
    sr = 22050
    n_samples = int(sr * (duration_sec + 2.0))
    t = np.linspace(0, duration_sec + 2.0, n_samples, endpoint=False)

    chords = {
        "happy": [261.63, 329.63, 392.00],
        "mystery": [220.00, 261.63, 311.13],
        "emotional": [196.00, 246.94, 293.66],
        "action": [146.83, 220.00, 293.66],
    }
    freqs = chords.get(mood, chords["mystery"])
    signal = np.zeros(n_samples, dtype=np.float64)
    for idx, f in enumerate(freqs):
        lfo = 0.65 + 0.35 * np.sin(2 * np.pi * (0.15 + idx * 0.07) * t)
        signal += np.sin(2 * np.pi * f * t) * lfo * 0.12

    # Gentle fade in/out
    fade_n = min(sr * 2, n_samples // 4)
    signal[:fade_n] *= np.linspace(0.0, 1.0, fade_n)
    signal[-fade_n:] *= np.linspace(1.0, 0.0, fade_n)

    pcm = np.int16(np.clip(signal, -1.0, 1.0) * 32767 * 0.35)
    with wave.open(str(out_wav), "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def render_scene_clip(
    img_path: Path,
    audio_path: Path,
    out_mp4: Path,
    w: int,
    h: int,
    duration: float,
    camera: str,
):
    fps = 24
    frames = max(24, int(math.ceil(duration * fps)))
    if camera == "zoom_out":
        zp = f"zoompan=z='if(lte(on,1),1.15,max(1.0,zoom-0.0012))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps}"
    elif camera == "pan_right":
        zp = f"zoompan=z='1.12':x='min(iw-iw/zoom,(iw-iw/zoom)*(on/{frames}))':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps}"
    elif camera == "pan_left":
        zp = f"zoompan=z='1.12':x='max(0,(iw-iw/zoom)*(1-on/{frames}))':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps}"
    else:  # zoom_in default
        zp = f"zoompan=z='min(zoom+0.0012,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps}"

    vf = (
        f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,"
        f"crop={w*2}:{h*2},{zp},format=yuv420p"
    )
    cmd = [
        "ffmpeg", "-y",
        "-loop", "1", "-i", str(img_path),
        "-i", str(audio_path),
        "-vf", vf,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-t", f"{duration:.3f}",
        "-shortest",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


async def main():
    if len(sys.argv) < 4:
        print("Usage: render_story.py <episode.json> <work_dir> <out_dir>")
        sys.exit(1)

    ep_path = Path(sys.argv[1])
    work_dir = Path(sys.argv[2])
    out_dir = Path(sys.argv[3])
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    episode = json.loads(ep_path.read_text(encoding="utf-8"))
    title = episode.get("title", "Toonistaan Story")
    aspect_ratio = episode.get("aspect_ratio", "16:9")
    mood = episode.get("music_mood", "mystery")
    scenes = episode.get("scenes", [])
    w, h = get_dimensions(aspect_ratio)

    print(f"Rendering '{title}' ({aspect_ratio}, {len(scenes)} scenes)...")

    clip_paths = []
    srt_lines = []
    cursor = 0.0

    for idx, sc in enumerate(scenes, start=1):
        sid = sc.get("scene_id", idx)
        narration = sc.get("narration", "").strip()
        speaker = sc.get("speaker", "narrator")
        prompt = sc.get("image_prompt", "colorful 3D cartoon forest scene")
        camera = sc.get("camera", "zoom_in")

        img_path = work_dir / f"scene_{sid:02d}.jpg"
        aud_path = work_dir / f"scene_{sid:02d}.mp3"
        clip_path = work_dir / f"clip_{sid:02d}.mp4"

        print(f"Scene {idx}/{len(scenes)}: Generating image & voice...")
        fetch_scene_image(prompt, img_path, w, h, seed=1000 + idx * 37)
        await generate_tts(narration, speaker, aud_path)

        dur = probe_duration(aud_path) + 0.45
        render_scene_clip(img_path, aud_path, clip_path, w, h, dur, camera)
        clip_paths.append(clip_path)

        start_s = format_srt_time(cursor)
        end_s = format_srt_time(cursor + dur - 0.1)
        srt_lines.append(f"{idx}\n{start_s} --> {end_s}\n{narration}\n")
        cursor += dur

    # Save thumbnail from scene 1
    first_img = work_dir / f"scene_{scenes[0].get('scene_id', 1):02d}.jpg"
    thumb_path = out_dir / "thumbnail.jpg"
    if first_img.exists():
        thumb_path.write_bytes(first_img.read_bytes())

    # Save SRT
    srt_path = out_dir / "final_story.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    # Concat clips
    concat_txt = work_dir / "concat.txt"
    concat_txt.write_text(
        "\n".join(f"file '{p.resolve()}'" for p in clip_paths), encoding="utf-8"
    )
    raw_mp4 = work_dir / "raw_merged.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", str(concat_txt), "-c", "copy", str(raw_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    # Generate background music
    bg_wav = work_dir / "bg_music.wav"
    generate_mood_music(bg_wav, cursor, mood)

    # Mix voice + soft background music + burn Hindi subtitles
    final_mp4 = out_dir / "final_story.mp4"
    srt_escaped = str(srt_path).replace(":", "\\:")
    sub_style = "FontName=Noto Sans Devanagari,FontSize=20,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=1,MarginV=28"
    cmd_final = [
        "ffmpeg", "-y",
        "-i", str(raw_mp4),
        "-i", str(bg_wav),
        "-filter_complex",
        f"[0:v]subtitles={srt_escaped}:force_style='{sub_style}'[v];"
        f"[1:a]volume=0.16[bg];[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2[a]",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "22",
        "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart",
        str(final_mp4),
    ]
    subprocess.run(cmd_final, check=True)
    print(f"DONE! Output saved to {final_mp4} ({final_mp4.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    asyncio.run(main())
