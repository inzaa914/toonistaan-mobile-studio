#!/usr/bin/env python3
"""
Toonistaan Mobile Studio — Zero-Cost Hindi Cartoon Video Renderer
Supports:
1. AI Cartoon Scenes (Pollinations with browser headers) + Ken Burns 2.5D motion
2. Built-in 2D Cartoon Animation Engine (anim2d): layered parallax scenery,
   animated 2D cartoon characters (man/farmer, woman, elder, child, bird, fox),
   blinking eyes, audio-synced talking mouth, drifting clouds & sparkles!
3. Hindi Multi-Voice TTS (edge-tts), procedural mood music, Hindi SRT subtitles.
"""
import asyncio
import json
import math
import os
import random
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
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    return max(1.5, float(out))


def extract_audio_envelope(audio_path: Path, fps: int, n_frames: int) -> list[float]:
    """Extract normalized speech energy per video frame for lip-sync."""
    wav_tmp = audio_path.with_suffix(".env.wav")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(audio_path), "-ac", "1", "-ar", "8000", str(wav_tmp)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        with wave.open(str(wav_tmp), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        if len(samples) == 0:
            return [0.0] * n_frames
        samples = np.abs(samples) / 32768.0
        chunk = max(1, len(samples) // n_frames)
        env = []
        for i in range(n_frames):
            seg = samples[i * chunk : (i + 1) * chunk]
            val = float(np.mean(seg)) * 4.5 if len(seg) else 0.0
            env.append(min(1.0, val))
        return env
    except Exception:
        return [0.4 if (i % 6 < 3) else 0.05 for i in range(n_frames)]
    finally:
        if wav_tmp.exists():
            wav_tmp.unlink()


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
            mean_b = sum(stat.mean) / 3.0
            if mean_b < 8 or mean_b > 250:
                return False
        return True
    except Exception:
        return False


def fetch_scene_image(prompt: str, out_path: Path, w: int, h: int, seed: int) -> bool:
    """Try Pollinations AI with proper browser User-Agent; returns True if valid image saved."""
    encoded = urllib.parse.quote(prompt)
    urls = [
        f"https://image.pollinations.ai/prompt/{encoded}?width={w}&height={h}&nologo=true&model=flux&seed={seed}",
        f"https://image.pollinations.ai/prompt/{encoded}?width={w}&height={h}&nologo=true&seed={seed}",
    ]
    headers = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }
    for url in urls:
        for attempt in range(2):
            try:
                resp = requests.get(url, headers=headers, timeout=60)
                print(f"  [IMG TRY] status={resp.status_code} bytes={len(resp.content)}")
                if resp.status_code == 200 and len(resp.content) > 8000:
                    out_path.write_bytes(resp.content)
                    if check_image_ok(out_path):
                        print(f"  [IMG OK] {out_path.name}")
                        return True
            except Exception as e:
                print(f"  [IMG ERR] {e}")
    return False


# ---------------------------------------------------------------------------
# 2D CARTOON ANIMATION ENGINE (anim2d) — Zero external dependency!
# ---------------------------------------------------------------------------

def _lerp_color(c1, c2, t):
    return tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(3))


def _draw_cloud(draw: ImageDraw.Draw, cx: int, cy: int, scale: float, color=(255, 255, 255)):
    r = int(28 * scale)
    for dx, dy, rm in [(-1.2, 0.2, 0.8), (-0.4, -0.3, 1.0), (0.5, -0.2, 0.95), (1.3, 0.2, 0.75)]:
        rr = int(r * rm)
        x0, y0 = int(cx + dx * r - rr), int(cy + dy * r - rr)
        draw.ellipse([x0, y0, x0 + 2 * rr, y0 + 2 * rr], fill=color)


def _draw_tree(draw: ImageDraw.Draw, x: int, ground_y: int, scale: float, dry: bool = False):
    tw = int(22 * scale)
    th = int(110 * scale)
    draw.rectangle([x - tw // 2, ground_y - th, x + tw // 2, ground_y], fill=(102, 62, 36))
    if dry:
        draw.line([(x, ground_y - th), (x - int(45 * scale), ground_y - th - int(45 * scale))], fill=(92, 56, 32), width=max(3, int(8 * scale)))
        draw.line([(x, ground_y - th + 15), (x + int(42 * scale), ground_y - th - int(35 * scale))], fill=(92, 56, 32), width=max(3, int(7 * scale)))
    else:
        for dx, dy, r, col in [
            (-32, -15, 48, (34, 120, 52)),
            (32, -15, 48, (34, 120, 52)),
            (0, -45, 58, (46, 148, 66)),
            (-12, -55, 36, (72, 178, 88)),
        ]:
            rr = int(r * scale)
            cx, cy = int(x + dx * scale), int(ground_y - th + dy * scale)
            draw.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=col)


def _draw_hut(draw: ImageDraw.Draw, x: int, ground_y: int, scale: float):
    w = int(150 * scale)
    h = int(95 * scale)
    # Walls
    draw.rectangle([x - w // 2, ground_y - h, x + w // 2, ground_y], fill=(232, 208, 168), outline=(120, 84, 52), width=3)
    # Door
    dw, dh = int(42 * scale), int(62 * scale)
    draw.rectangle([x - dw // 2, ground_y - dh, x + dw // 2, ground_y], fill=(112, 66, 36))
    # Window
    ws = int(24 * scale)
    draw.rectangle([x + w // 4 - ws // 2, ground_y - h + 24, x + w // 4 + ws // 2, ground_y - h + 24 + ws], fill=(255, 226, 130), outline=(112, 66, 36), width=2)
    # Thatched roof
    over = int(22 * scale)
    rh = int(68 * scale)
    draw.polygon([(x - w // 2 - over, ground_y - h), (x, ground_y - h - rh), (x + w // 2 + over, ground_y - h)], fill=(184, 118, 48), outline=(110, 66, 24))


def _draw_well(draw: ImageDraw.Draw, x: int, ground_y: int, scale: float, glow: float = 1.0):
    w, h = int(110 * scale), int(58 * scale)
    # Glow aura
    gr = int(75 * scale * (0.9 + 0.15 * glow))
    draw.ellipse([x - gr, ground_y - h - gr // 2, x + gr, ground_y - h + gr // 2], fill=(110, 215, 255))
    # Stone base
    draw.rectangle([x - w // 2, ground_y - h, x + w // 2, ground_y], fill=(132, 138, 148), outline=(70, 74, 82), width=3)
    draw.ellipse([x - w // 2, ground_y - h - 14, x + w // 2, ground_y - h + 14], fill=(64, 175, 235), outline=(70, 74, 82), width=3)


def _draw_character(
    draw: ImageDraw.Draw,
    cx: int,
    ground_y: int,
    scale: float,
    role: str,
    mouth_open: float,
    blink: bool,
    bob_y: int,
    wave_ang: float,
):
    y0 = ground_y + bob_y
    skin = (232, 178, 134)
    outline = (45, 32, 26)

    if role == "woman":
        cloth = (214, 58, 92)
        cloth2 = (248, 198, 72)
    elif role == "elder":
        cloth = (240, 236, 224)
        cloth2 = (165, 118, 72)
    elif role == "child":
        cloth = (58, 152, 224)
        cloth2 = (255, 205, 64)
        scale *= 0.78
    else:  # man / narrator farmer
        cloth = (238, 152, 48)
        cloth2 = (245, 242, 232)

    # Legs
    leg_h = int(68 * scale)
    draw.rectangle([cx - int(22 * scale), y0 - leg_h, cx - int(6 * scale), y0], fill=cloth2, outline=outline, width=2)
    draw.rectangle([cx + int(6 * scale), y0 - leg_h, cx + int(22 * scale), y0], fill=cloth2, outline=outline, width=2)

    # Torso / Kurta or Saree
    bw = int(34 * scale)
    bh = int(90 * scale)
    ty = y0 - leg_h - bh
    draw.rounded_rectangle([cx - bw, ty, cx + bw, y0 - leg_h + 6], radius=int(14 * scale), fill=cloth, outline=outline, width=3)

    # Arms (with gentle gesture)
    arm_dy = int(math.sin(wave_ang) * 14 * scale)
    draw.line([(cx - bw, ty + int(18 * scale)), (cx - bw - int(26 * scale), ty + int(52 * scale) + arm_dy)], fill=skin, width=max(4, int(12 * scale)))
    draw.line([(cx + bw, ty + int(18 * scale)), (cx + bw + int(26 * scale), ty + int(52 * scale) - arm_dy)], fill=skin, width=max(4, int(12 * scale)))

    # Head
    hr = int(34 * scale)
    hy = ty - hr + int(4 * scale)
    draw.ellipse([cx - hr, hy - hr, cx + hr, hy + hr], fill=skin, outline=outline, width=3)

    # Hair / Turban / Beard
    if role == "woman":
        draw.arc([cx - hr - 2, hy - hr - 4, cx + hr + 2, hy + hr // 2], 180, 360, fill=(32, 24, 24), width=max(5, int(12 * scale)))
        draw.ellipse([cx + hr - 8, hy - 8, cx + hr + 12, hy + 14], fill=(32, 24, 24))
    elif role == "elder":
        draw.arc([cx - hr - 2, hy - hr - 2, cx + hr + 2, hy], 180, 360, fill=(225, 225, 230), width=max(5, int(10 * scale)))
        draw.polygon([(cx - 18 * scale, hy + 8 * scale), (cx, hy + hr + 14 * scale), (cx + 18 * scale, hy + 8 * scale)], fill=(235, 235, 240))
    else:
        draw.arc([cx - hr, hy - hr - 2, cx + hr, hy], 180, 360, fill=(36, 26, 22), width=max(5, int(11 * scale)))

    # Eyes
    ex_off = int(12 * scale)
    ey = hy - int(4 * scale)
    er = max(3, int(5 * scale))
    if blink:
        draw.line([(cx - ex_off - er, ey), (cx - ex_off + er, ey)], fill=outline, width=3)
        draw.line([(cx + ex_off - er, ey), (cx + ex_off + er, ey)], fill=outline, width=3)
    else:
        for ex in [cx - ex_off, cx + ex_off]:
            draw.ellipse([ex - er - 2, ey - er - 2, ex + er + 2, ey + er + 2], fill=(255, 255, 255))
            draw.ellipse([ex - er // 2 - 1, ey - er // 2 - 1, ex + er // 2 + 1, ey + er // 2 + 1], fill=(20, 20, 20))

    # Mouth (lip-sync to audio)
    my = hy + int(14 * scale)
    mw = int(10 * scale)
    mh = max(2, int(mouth_open * 11 * scale))
    if mouth_open > 0.18:
        draw.ellipse([cx - mw, my - mh // 2, cx + mw, my + mh], fill=(165, 42, 52), outline=outline, width=2)
    else:
        draw.arc([cx - mw, my - 4, cx + mw, my + 6], 0, 180, fill=outline, width=3)


def _draw_bird(draw: ImageDraw.Draw, bx: int, by: int, scale: float, flap: float, golden: bool = True):
    body_col = (255, 204, 42) if golden else (235, 110, 48)
    wing_col = (255, 238, 125) if golden else (255, 172, 92)
    r = int(18 * scale)
    # Body + Head
    draw.ellipse([bx - r, by - int(r * 0.7), bx + r, by + int(r * 0.7)], fill=body_col, outline=(80, 50, 12), width=2)
    draw.ellipse([bx + r - 8, by - r, bx + r + int(14 * scale), by + 4], fill=body_col, outline=(80, 50, 12), width=2)
    # Beak & Eye
    draw.polygon([(bx + r + int(13 * scale), by - 5), (bx + r + int(23 * scale), by - 2), (bx + r + int(13 * scale), by + 2)], fill=(245, 92, 32))
    draw.ellipse([bx + r, by - 9, bx + r + 5, by - 4], fill=(20, 20, 20))
    # Flapping Wing
    wy = int(math.sin(flap) * 18 * scale)
    draw.polygon([(bx - 6, by), (bx - int(18 * scale), by - int(18 * scale) + wy), (bx + 8, by - 4)], fill=wing_col, outline=(80, 50, 12))


def render_anim2d_clip(
    prompt: str,
    narration: str,
    speaker: str,
    audio_path: Path,
    out_mp4: Path,
    w: int,
    h: int,
    duration: float,
    scene_idx: int,
):
    """Render a true 24fps 2D cartoon animation clip with parallax, characters & lip-sync."""
    fps = 24
    n_frames = max(24, int(math.ceil(duration * fps)))
    env = extract_audio_envelope(audio_path, fps, n_frames)

    text_all = f"{prompt} {narration}".lower()
    is_night = any(k in text_all for k in ["night", "moon", "रात", "चाँद", "अंधेरा", "mystery", "जादुई"])
    is_dry = any(k in text_all for k in ["dry", "सूखे", "सूखा", "गरीब", "drought"])
    has_bird = any(k in text_all for k in ["bird", "चिड़िया", "पक्षी", "chidiya", "sparrow"])
    has_well = any(k in text_all for k in ["well", "कुआँ", "कुआं", "कुएँ"])
    has_hut = any(k in text_all for k in ["village", "गाँव", "गांव", "hut", "घर", "किसान", "farmer"])

    sky_top = (18, 28, 68) if is_night else (78, 168, 238)
    sky_bot = (64, 96, 158) if is_night else (188, 232, 255)
    ground_col = (142, 118, 76) if is_dry else (68, 156, 68)
    hill_col = (46, 72, 108) if is_night else (82, 168, 96)

    ground_y = int(h * 0.72)
    scale = min(w, h) / 720.0

    # Pre-render static sky + hills backdrop for speed
    backdrop = Image.new("RGB", (w, h))
    bdraw = ImageDraw.Draw(backdrop)
    for y in range(ground_y):
        t = y / max(1, ground_y - 1)
        bdraw.line([(0, y), (w, y)], fill=_lerp_color(sky_top, sky_bot, t))
    # Sun or Moon
    cel_x, cel_y = int(w * 0.82), int(h * 0.18)
    cel_r = int(42 * scale)
    bdraw.ellipse([cel_x - cel_r, cel_y - cel_r, cel_x + cel_r, cel_y + cel_r], fill=(255, 246, 195) if is_night else (255, 224, 72))
    # Rolling hills
    bdraw.ellipse([-int(w * 0.2), ground_y - int(110 * scale), int(w * 0.65), ground_y + int(120 * scale)], fill=hill_col)
    bdraw.ellipse([int(w * 0.35), ground_y - int(130 * scale), int(w * 1.2), ground_y + int(120 * scale)], fill=hill_col)
    # Ground
    bdraw.rectangle([0, ground_y, w, h], fill=ground_col)

    # Save first frame as scene thumbnail candidate
    thumb_frame_path = out_mp4.with_suffix(".thumb.jpg")

    ffmpeg_cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
        "-i", "-",
        "-i", str(audio_path),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-pix_fmt", "yuv420p",
        "-t", f"{duration:.3f}", "-shortest",
        str(out_mp4),
    ]
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    rng = random.Random(100 + scene_idx)
    sparkles = [(rng.randint(int(w * 0.15), int(w * 0.85)), rng.randint(int(h * 0.25), ground_y - 20), rng.uniform(0, 6.28)) for _ in range(10)]

    for f in range(n_frames):
        t = f / fps
        frame = backdrop.copy()
        draw = ImageDraw.Draw(frame)

        # Drifting clouds
        c1x = int((w * 0.2 + t * 22) % (w + 160)) - 80
        c2x = int((w * 0.65 + t * 14) % (w + 160)) - 80
        cloud_col = (140, 160, 200) if is_night else (255, 255, 255)
        _draw_cloud(draw, c1x, int(h * 0.16), scale * 1.1, cloud_col)
        _draw_cloud(draw, c2x, int(h * 0.26), scale * 0.85, cloud_col)

        # Scenery props
        _draw_tree(draw, int(w * 0.14), ground_y, scale * 1.05, dry=is_dry)
        _draw_tree(draw, int(w * 0.88), ground_y, scale * 0.9, dry=is_dry)
        if has_hut:
            _draw_hut(draw, int(w * 0.30), ground_y, scale * 1.0)
        if has_well:
            _draw_well(draw, int(w * 0.72), ground_y, scale * 1.0, glow=math.sin(t * 4) * 0.5 + 0.5)

        # Animated Main Character
        char_x = int(w * 0.48) if (has_bird or has_well) else int(w * 0.52)
        bob = int(math.sin(t * 4.5) * 4 * scale)
        blink = (f % 75) in (0, 1, 2)
        _draw_character(
            draw,
            cx=char_x,
            ground_y=ground_y + int(18 * scale),
            scale=scale * 1.15,
            role=speaker,
            mouth_open=env[f],
            blink=blink,
            bob_y=bob,
            wave_ang=t * 3.5,
        )

        # Animated Bird if mentioned
        if has_bird:
            bx = int(w * 0.68 + math.sin(t * 1.6) * 35 * scale)
            by = int(ground_y - 110 * scale + math.cos(t * 3.2) * 18 * scale)
            _draw_bird(draw, bx, by, scale * 1.15, flap=t * 14.0, golden=True)

        # Magical sparkles for night/mystery scenes
        if is_night or has_well or has_bird:
            for sx, sy, ph in sparkles:
                pulse = 0.5 + 0.5 * math.sin(t * 5.0 + ph)
                sr = max(2, int(5 * scale * pulse))
                draw.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(255, 244, 150))

        if f == min(12, n_frames - 1):
            frame.save(thumb_frame_path, "JPEG", quality=90)

        proc.stdin.write(frame.tobytes())

    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg anim2d failed with exit code {proc.returncode}")


def render_kenburns_clip(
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
    else:
        zp = f"zoompan=z='min(zoom+0.0012,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps}"

    vf = f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},{zp},format=yuv420p"
    cmd = [
        "ffmpeg", "-y", "-loop", "1", "-i", str(img_path), "-i", str(audio_path),
        "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-t", f"{duration:.3f}", "-shortest", str(out_mp4),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


async def generate_tts(text: str, speaker: str, out_mp3: Path):
    cfg = VOICE_MAP.get(speaker, VOICE_MAP["narrator"])
    for attempt in range(3):
        try:
            comm = edge_tts.Communicate(text=text, voice=cfg["voice"], rate=cfg["rate"], pitch=cfg["pitch"])
            await comm.save(str(out_mp3))
            if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                return
        except Exception as e:
            print(f"  [TTS RETRY {attempt + 1}] {e}")
            await asyncio.sleep(1.5)
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "3", str(out_mp3)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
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
    fade_n = min(sr * 2, n_samples // 4)
    signal[:fade_n] *= np.linspace(0.0, 1.0, fade_n)
    signal[-fade_n:] *= np.linspace(1.0, 0.0, fade_n)
    pcm = np.int16(np.clip(signal, -1.0, 1.0) * 32767 * 0.35)
    with wave.open(str(out_wav), "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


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
    visual_mode = episode.get("visual_mode", "auto")  # "auto", "anim2d", or "ai"
    scenes = episode.get("scenes", [])
    w, h = get_dimensions(aspect_ratio)

    print(f"Rendering '{title}' ({aspect_ratio}, {len(scenes)} scenes, mode={visual_mode})...")

    clip_paths = []
    srt_lines = []
    cursor = 0.0
    thumb_candidate = None

    for idx, sc in enumerate(scenes, start=1):
        sid = sc.get("scene_id", idx)
        narration = sc.get("narration", "").strip()
        speaker = sc.get("speaker", "narrator")
        prompt = sc.get("image_prompt", "colorful 3D cartoon forest scene")
        camera = sc.get("camera", "zoom_in")

        img_path = work_dir / f"scene_{sid:02d}.jpg"
        aud_path = work_dir / f"scene_{sid:02d}.mp3"
        clip_path = work_dir / f"clip_{sid:02d}.mp4"

        print(f"Scene {idx}/{len(scenes)}: Generating voice & visuals...")
        await generate_tts(narration, speaker, aud_path)
        dur = probe_duration(aud_path) + 0.45

        used_ai = False
        if visual_mode != "anim2d":
            used_ai = fetch_scene_image(prompt, img_path, w, h, seed=1000 + idx * 37)

        if used_ai:
            render_kenburns_clip(img_path, aud_path, clip_path, w, h, dur, camera)
            if thumb_candidate is None:
                thumb_candidate = img_path
        else:
            print(f"  [ANIM2D] Rendering 2D cartoon animation for scene {idx}...")
            render_anim2d_clip(prompt, narration, speaker, aud_path, clip_path, w, h, dur, idx)
            if thumb_candidate is None:
                thumb_candidate = clip_path.with_suffix(".thumb.jpg")

        clip_paths.append(clip_path)
        start_s = format_srt_time(cursor)
        end_s = format_srt_time(cursor + dur - 0.1)
        srt_lines.append(f"{idx}\n{start_s} --> {end_s}\n{narration}\n")
        cursor += dur

    thumb_path = out_dir / "thumbnail.jpg"
    if thumb_candidate and thumb_candidate.exists():
        thumb_path.write_bytes(thumb_candidate.read_bytes())

    srt_path = out_dir / "final_story.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    concat_txt = work_dir / "concat.txt"
    concat_txt.write_text("\n".join(f"file '{p.resolve()}'" for p in clip_paths), encoding="utf-8")
    raw_mp4 = work_dir / "raw_merged.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(raw_mp4)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    bg_wav = work_dir / "bg_music.wav"
    generate_mood_music(bg_wav, cursor, mood)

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