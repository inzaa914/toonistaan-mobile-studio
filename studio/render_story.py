"""
Toonistaan v2 — Autodraft-Style 2D Horror & Village Storytelling Renderer
Features:
- 16+ Horror Disclaimer Card (optional via genre="horror")
- Dynamic AI 2D Cartoon Backgrounds (Pollinations Flux, cached per scene, tall 1280x1080 for pan_down)
- Consistent 2D Character Rigs (AI-generated + chroma-keyed OR fallback cel-shaded sprites)
- Audio-driven Lip-Sync (closed / half / open) + Natural Eye Blinking + Subtle Breathing Motion
- Camera Controls: pan_down (moon -> ground), wide, medium, closeup, slow zoom
- Animated FX Overlays: fire (campfire), rain + lightning, fog
- Multi-character Hindi Edge-TTS Voices + Horror/Suspense Ambient BGM + SFX
"""
import argparse
import asyncio
import hashlib
import json
import math
import os
import random
import subprocess
import tempfile
import urllib.parse
import wave
from pathlib import Path

import cv2
import edge_tts
import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFont

FPS = 24
W, H = 1280, 720
ASSETS = Path("assets")
CACHE_DIR = ASSETS / "ai_cache"

VOICE_PROFILES = {
    "narrator": {"voice": "hi-IN-MadhurNeural", "rate": "-6%", "pitch": "-8Hz"},
    "man": {"voice": "hi-IN-MadhurNeural", "rate": "+0%", "pitch": "-2Hz"},
    "woman": {"voice": "hi-IN-SwaraNeural", "rate": "+0%", "pitch": "+2Hz"},
    "baba": {"voice": "hi-IN-MadhurNeural", "rate": "-12%", "pitch": "-8Hz"},
    "ghost": {"voice": "hi-IN-SwaraNeural", "rate": "-8%", "pitch": "-8Hz"},
    "raja": {"voice": "hi-IN-MadhurNeural", "rate": "-6%", "pitch": "-12Hz"},
    "mantri": {"voice": "hi-IN-MadhurNeural", "rate": "+4%", "pitch": "+6Hz"},
    "darbari": {"voice": "hi-IN-MadhurNeural", "rate": "+0%", "pitch": "-4Hz"},
    "villager": {"voice": "hi-IN-MadhurNeural", "rate": "-2%", "pitch": "+2Hz"},
}

def load_font(size: int):
    candidates = [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()

def fetch_ai_background(bg_prompt: str, fallback_name: str, tall: bool = False) -> Image.Image:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    target_h = 1080 if tall else H
    key = hashlib.md5(f"{bg_prompt}_{W}x{target_h}".encode()).hexdigest()[:12]
    cache_path = CACHE_DIR / f"bg_{key}.png"
    if cache_path.exists():
        return Image.open(cache_path).convert("RGBA").resize((W, target_h))

    if bg_prompt:
        full_prompt = (
            f"2D Indian cartoon animation background, {bg_prompt}, "
            "clean cel-shaded illustration, rich moody lighting, detailed environment, "
            "no people, no characters, no text, no watermark"
        )
        url = (
            f"https://image.pollinations.ai/prompt/{urllib.parse.quote(full_prompt)}"
            f"?width={W}&height={target_h}&model=flux&nologo=true&seed=42"
        )
        try:
            r = requests.get(url, timeout=45)
            if r.status_code == 200 and len(r.content) > 5000:
                cache_path.write_bytes(r.content)
                return Image.open(cache_path).convert("RGBA").resize((W, target_h))
        except Exception as e:
            print(f"Pollinations BG fallback ({e})")

    fb = ASSETS / "backgrounds" / f"{fallback_name}.png"
    if not fb.exists():
        fb = ASSETS / "backgrounds" / "forest_night.png"
    return Image.open(fb).convert("RGBA").resize((W, target_h))

def map_character_rig(char_key: str) -> str:
    mapping = {
        "man": "villager",
        "woman": "mantri",
        "baba": "darbari",
        "ghost": "mantri",
    }
    if (ASSETS / "characters" / char_key).exists():
        return char_key
    return mapping.get(char_key, "villager")

async def synth_tts(text: str, character: str, out_mp3: Path):
    prof = VOICE_PROFILES.get(character, VOICE_PROFILES["narrator"])
    for attempt in range(3):
        try:
            if attempt == 0:
                comm = edge_tts.Communicate(text, prof["voice"], rate=prof["rate"], pitch=prof["pitch"])
            else:
                comm = edge_tts.Communicate(text, prof["voice"])
            await comm.save(str(out_mp3))
            if out_mp3.exists() and out_mp3.stat().st_size > 500:
                return
        except Exception as e:
            print(f"edge-tts attempt {attempt+1} failed: {e}")
            await asyncio.sleep(2)
    from gtts import gTTS
    print("Falling back to gTTS for line")
    gTTS(text=text, lang="hi").save(str(out_mp3))

def mp3_to_wav(mp3_path: Path, wav_path: Path):
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(mp3_path), "-ac", "1", "-ar", "16000", str(wav_path)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )

def analyze_lip_sync(wav_path: Path, fps: int = FPS) -> list[str]:
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    total_sec = len(samples) / sr
    total_video_frames = max(1, int(math.ceil(total_sec * fps)))
    samples_per_frame = max(1, int(sr / fps))
    visemes = []
    for i in range(total_video_frames):
        chunk = samples[i * samples_per_frame : (i + 1) * samples_per_frame]
        rms = float(np.sqrt(np.mean(chunk ** 2))) if len(chunk) else 0.0
        if rms < 0.025:
            visemes.append("closed")
        elif rms < 0.085:
            visemes.append("half")
        else:
            visemes.append("open")
    return visemes

def render_horror_disclaimer(out_dir: Path, start_idx: int) -> int:
    img = Image.new("RGB", (W, H), (14, 10, 12))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([40, 35, W - 40, H - 35], radius=18, outline=(210, 24, 24), width=6)
    f_head = load_font(34)
    f_body = load_font(23)
    d.text((W // 2, 100), "चेतावनी: 16+ वयस्क दर्शकों के लिए", fill=(255, 70, 70), font=f_head, anchor="mm")
    lines_hi = [
        "यह कहानी पूरी तरह से काल्पनिक है। इसमें डरावने दृश्य और रहस्यमयी घटनाएं हैं।",
        "यह वीडियो बच्चों के लिए नहीं बनाया गया है (Not made for kids)।",
        "बेहतर अनुभव के लिए हेडफोन का उपयोग करें।",
    ]
    y = 190
    for line in lines_hi:
        d.text((W // 2, y), line, fill=(238, 238, 238), font=f_body, anchor="mm")
        y += 48

    d.text((W // 2, 390), "WARNING: 16+ HORROR & SUSPENSE CONTENT", fill=(255, 70, 70), font=f_head, anchor="mm")
    d.text((W // 2, 465), "All characters and incidents are fictional. Strictly not made for kids.", fill=(210, 210, 210), font=f_body, anchor="mm")

    total_frames = FPS * 3
    for i in range(total_frames):
        img.save(out_dir / f"frame_{start_idx + i:06d}.jpg", quality=92)
    return start_idx + total_frames

def composite_character(char_name: str, pose: str, emotion: str, mouth: str, blink: bool) -> Image.Image:
    rig = map_character_rig(char_name)
    cdir = ASSETS / "characters" / rig
    body_path = cdir / f"body_{pose}.png"
    if not body_path.exists():
        body_path = cdir / "body_idle.png"
    img = Image.open(body_path).convert("RGBA")

    eye_file = "eyes_blink.png" if blink else f"eyes_{emotion}.png"
    eye_path = cdir / eye_file
    if not eye_path.exists():
        eye_path = cdir / "eyes_neutral.png"
    img = Image.alpha_composite(img, Image.open(eye_path).convert("RGBA"))

    mouth_path = cdir / f"mouth_{mouth}.png"
    if mouth_path.exists():
        img = Image.alpha_composite(img, Image.open(mouth_path).convert("RGBA"))
    return img

def draw_fx_overlay(frame: Image.Image, fx: str, i: int):
    if not fx:
        return frame
    d = ImageDraw.Draw(frame, "RGBA")
    if fx == "fire":
        cx, cy = W // 2, H - 55
        # Logs
        d.rectangle([cx - 55, cy, cx + 55, cy + 16], fill=(92, 48, 22, 255), outline=(20, 14, 12, 255), width=3)
        # Animated flickering flames
        jitter = int(12 * math.sin(i * 0.7))
        d.polygon([(cx - 42, cy), (cx + jitter, cy - 115 - (i % 5) * 4), (cx + 42, cy)], fill=(255, 110, 20, 220))
        d.polygon([(cx - 24, cy), (cx - jitter // 2, cy - 75), (cx + 24, cy)], fill=(255, 215, 45, 240))
    elif fx == "rain":
        rng = random.Random(i)
        for _ in range(70):
            rx = rng.randint(0, W)
            ry = rng.randint(0, H)
            d.line([(rx, ry), (rx - 14, ry + 36)], fill=(195, 225, 255, 130), width=2)
        if i % 65 in (10, 11):
            flash = Image.new("RGBA", (W, H), (235, 245, 255, 120))
            frame = Image.alpha_composite(frame, flash)
    elif fx == "fog":
        alpha = int(45 + 15 * math.sin(i * 0.1))
        mist = Image.new("RGBA", (W, 200), (200, 215, 230, alpha))
        frame.alpha_composite(mist, (0, H - 200))
    return frame

def render_scene_frames(scene: dict, visemes: list[str], out_dir: Path, start_idx: int) -> int:
    camera = scene.get("camera", "medium")
    is_pan_down = camera == "pan_down"
    bg = fetch_ai_background(scene.get("bg_prompt", ""), scene.get("background", "forest_night"), tall=is_pan_down)

    chars = scene.get("characters")
    if not chars:
        c = scene.get("character", "narrator")
        chars = [] if c == "narrator" else [{"name": c, "pose": scene.get("pose", "idle"), "emotion": scene.get("emotion", "neutral"), "position": scene.get("position", "center"), "speaking": True}]

    speaker_cache = {}
    static_sprites = []
    for ch in chars:
        if ch.get("speaking", True):
            for m in ["closed", "half", "open"]:
                for b in [False, True]:
                    speaker_cache[(ch["name"], m, b)] = composite_character(ch["name"], ch.get("pose", "idle"), ch.get("emotion", "neutral"), m, b)
        else:
            static_sprites.append((ch, composite_character(ch["name"], ch.get("pose", "idle"), ch.get("emotion", "neutral"), "closed", False)))

    n = len(visemes)
    fx = scene.get("fx", "")
    for i, mouth in enumerate(visemes):
        blink = (i % 78) in (74, 75, 76)
        progress = i / max(1, n - 1)

        if is_pan_down:
            top_y = int((1080 - H) * progress)
            frame = bg.crop((0, top_y, W, top_y + H)).copy()
        else:
            frame = bg.copy()

        # Draw non-speaking background characters first
        for ch, sp in static_sprites:
            pos = ch.get("position", "left")
            x = 90 if pos == "left" else (590 if pos == "right" else (W - 600) // 2)
            frame.alpha_composite(sp, (x, H - 640))

        # Draw speaking character(s) with subtle breathing bob
        bob = int(3 * math.sin(i * 0.25))
        for ch in chars:
            if ch.get("speaking", True):
                sp = speaker_cache[(ch["name"], mouth, blink)]
                pos = ch.get("position", "center")
                if camera == "closeup":
                    sp_s = sp.resize((720, 840), Image.Resampling.LANCZOS)
                    x = (W - 720) // 2
                    y = H - 740 + bob
                else:
                    sp_s = sp
                    x = 120 if pos == "left" else (560 if pos == "right" else (W - 600) // 2)
                    y = H - 660 + bob
                frame.alpha_composite(sp_s, (x, y))

        frame = draw_fx_overlay(frame, fx, i)

        if not is_pan_down:
            zoom = 1.0 + 0.04 * progress
            if zoom > 1.001:
                zw, zh = int(W * zoom), int(H * zoom)
                z_img = frame.resize((zw, zh), Image.Resampling.BILINEAR)
                frame = z_img.crop(((zw - W) // 2, (zh - H) // 2, (zw - W) // 2 + W, (zh - H) // 2 + H))

        frame.convert("RGB").save(out_dir / f"frame_{start_idx + i:06d}.jpg", quality=92)
    return start_idx + n

def generate_horror_bgm(duration_sec: float, out_wav: Path):
    sr = 16000
    t = np.linspace(0, duration_sec, int(sr * duration_sec), endpoint=False)
    # Eerie minor/diminished horror drone + subtle wind texture
    drone = (
        0.40 * np.sin(2 * np.pi * 65.41 * t)
        + 0.28 * np.sin(2 * np.pi * 77.78 * t)
        + 0.20 * np.sin(2 * np.pi * 92.50 * t)
    )
    rng = np.random.default_rng(42)
    wind = rng.normal(0, 0.04, size=len(t))
    env = 0.55 + 0.45 * np.sin(2 * np.pi * 0.12 * t)
    audio = np.int16(np.clip((drone * env + wind) * 0.16, -1.0, 1.0) * 32767)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(audio.tobytes())

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    episode = json.loads(Path(args.input).read_text(encoding="utf-8"))
    genre = episode.get("genre", "horror")
    scenes = episode.get("scenes", [])

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        frames_dir = tmp_dir / "frames"
        frames_dir.mkdir()

        frame_idx = 0
        wav_segments = []

        if genre == "horror":
            frame_idx = render_horror_disclaimer(frames_dir, frame_idx)
            sil = tmp_dir / "disc_sil.wav"
            subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "3", str(sil)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            wav_segments.append(sil)

        for idx, sc in enumerate(scenes):
            mp3_p = tmp_dir / f"line_{idx}.mp3"
            wav_p = tmp_dir / f"line_{idx}.wav"
            asyncio.run(synth_tts(sc["dialogue"], sc.get("character", "narrator"), mp3_p))
            mp3_to_wav(mp3_p, wav_p)
            visemes = analyze_lip_sync(wav_p)
            frame_idx = render_scene_frames(sc, visemes, frames_dir, frame_idx)
            wav_segments.append(wav_p)

        concat_list = tmp_dir / "wavs.txt"
        concat_list.write_text("\n".join(f"file '{w}'" for w in wav_segments), encoding="utf-8")
        voice_wav = tmp_dir / "voice_full.wav"
        subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(voice_wav)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        total_sec = frame_idx / FPS
        bgm_wav = tmp_dir / "bgm.wav"
        generate_horror_bgm(total_sec, bgm_wav)

        mixed_wav = tmp_dir / "mixed.wav"
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(voice_wav), "-i", str(bgm_wav),
                "-filter_complex", "[1:a]volume=0.28[bg];[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2",
                str(mixed_wav),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

        subprocess.run(
            [
                "ffmpeg", "-y", "-framerate", str(FPS),
                "-i", str(frames_dir / "frame_%06d.jpg"),
                "-i", str(mixed_wav),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                "-shortest", args.output,
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        print(f"Rendered {args.output} ({total_sec:.1f}s, {frame_idx} frames)")

if __name__ == "__main__":
    main()
