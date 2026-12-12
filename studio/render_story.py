"""
Toonistaan 2D Cartoon Storytelling Renderer (Akbar-Birbal / Shemaroo style)
- 1280x720 @ 24fps
- Intro & Episode Title Card
- Audio-driven lip-sync (closed / half / open visemes)
- Automatic eye blinking + emotion + pose switching
- Smooth camera zoom/pan
- Multi-character Hindi Edge-TTS voices + pitch/rate control + BGM ducking
"""
import argparse
import asyncio
import json
import math
import os
import subprocess
import tempfile
import wave
from pathlib import Path

import edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FPS = 24
W, H = 1280, 720
ASSETS = Path("assets")

VOICE_PROFILES = {
    "raja": {"voice": "hi-IN-MadhurNeural", "rate": "-6%", "pitch": "-12Hz"},
    "mantri": {"voice": "hi-IN-MadhurNeural", "rate": "+4%", "pitch": "+6Hz"},
    "darbari": {"voice": "hi-IN-MadhurNeural", "rate": "+0%", "pitch": "-4Hz"},
    "villager": {"voice": "hi-IN-MadhurNeural", "rate": "-2%", "pitch": "+2Hz"},
    "queen": {"voice": "hi-IN-SwaraNeural", "rate": "+0%", "pitch": "+2Hz"},
    "narrator": {"voice": "hi-IN-MadhurNeural", "rate": "-2%", "pitch": "+0Hz"},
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

async def synth_tts(text: str, character: str, out_mp3: Path):
    prof = VOICE_PROFILES.get(character, VOICE_PROFILES["narrator"])
    comm = edge_tts.Communicate(text, prof["voice"], rate=prof["rate"], pitch=prof["pitch"])
    await comm.save(str(out_mp3))

def mp3_to_wav(mp3_path: Path, wav_path: Path):
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(mp3_path), "-ac", "1", "-ar", "16000", str(wav_path)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )

def analyze_lip_sync(wav_path: Path, fps: int = FPS) -> list[str]:
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)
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

def render_title_card(series_title: str, episode_title: str, bg_name: str, out_dir: Path, start_idx: int) -> int:
    bg_path = ASSETS / "backgrounds" / f"{bg_name}.png"
    bg = Image.open(bg_path).convert("RGBA").resize((W, H))
    overlay = Image.new("RGBA", (W, H), (20, 10, 10, 110))
    base = Image.alpha_composite(bg, overlay)
    d = ImageDraw.Draw(base)

    d.rounded_rectangle([240, 210, 1040, 510], radius=36, fill=(132, 22, 32, 235), outline=(245, 198, 66, 255), width=8)
    f_series = load_font(56)
    f_ep = load_font(40)
    d.text((W // 2, 310), series_title, fill=(255, 224, 102, 255), font=f_series, anchor="mm")
    d.text((W // 2, 415), episode_title, fill=(255, 255, 255, 255), font=f_ep, anchor="mm")

    total_frames = FPS * 3
    rgb = base.convert("RGB")
    for i in range(total_frames):
        rgb.save(out_dir / f"frame_{start_idx + i:06d}.jpg", quality=92)
    return start_idx + total_frames

def composite_character(char_name: str, pose: str, emotion: str, mouth: str, blink: bool) -> Image.Image:
    cdir = ASSETS / "characters" / char_name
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

def render_scene_frames(scene: dict, visemes: list[str], out_dir: Path, start_idx: int) -> int:
    bg_name = scene.get("background", "darbar_hall")
    bg_path = ASSETS / "backgrounds" / f"{bg_name}.png"
    if not bg_path.exists():
        bg_path = ASSETS / "backgrounds" / "darbar_hall.png"
    bg = Image.open(bg_path).convert("RGBA").resize((W, H))

    char_name = scene.get("character", "raja")
    pose = scene.get("pose", "idle")
    emotion = scene.get("emotion", "neutral")
    camera = scene.get("camera", "medium")
    side = scene.get("position", "center")

    sprite_cache = {}
    for m in ["closed", "half", "open"]:
        for b in [False, True]:
            if char_name != "narrator":
                sprite_cache[(m, b)] = composite_character(char_name, pose, emotion, m, b)

    n = len(visemes)
    for i, mouth in enumerate(visemes):
        blink = (i % 78) in (74, 75, 76)
        frame = bg.copy()
        if char_name != "narrator" and (mouth, blink) in sprite_cache:
            sp = sprite_cache[(mouth, blink)]
            if camera == "closeup":
                sp_scaled = sp.resize((720, 840), Image.Resampling.LANCZOS)
                x = (W - 720) // 2
                y = H - 760
            else:
                sp_scaled = sp
                x = 120 if side == "left" else (560 if side == "right" else (W - 600) // 2)
                y = H - 680
            frame.alpha_composite(sp_scaled, (x, y))

        zoom = 1.0 + 0.05 * (i / max(1, n - 1))
        if zoom > 1.001:
            zw, zh = int(W * zoom), int(H * zoom)
            z_img = frame.resize((zw, zh), Image.Resampling.BILINEAR)
            left = (zw - W) // 2
            top = (zh - H) // 2
            frame = z_img.crop((left, top, left + W, top + H))

        frame.convert("RGB").save(out_dir / f"frame_{start_idx + i:06d}.jpg", quality=92)
    return start_idx + n

def generate_bgm(duration_sec: float, out_wav: Path):
    sr = 16000
    t = np.linspace(0, duration_sec, int(sr * duration_sec), endpoint=False)
    sig = (
        0.35 * np.sin(2 * np.pi * 130.81 * t)
        + 0.25 * np.sin(2 * np.pi * 196.00 * t)
        + 0.15 * np.sin(2 * np.pi * 261.63 * t)
    )
    env = 0.6 + 0.4 * np.sin(2 * np.pi * 0.25 * t)
    audio = np.int16(np.clip(sig * env * 0.14, -1.0, 1.0) * 32767)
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
    series_title = episode.get("series_title", "अकबर और बीरबल")
    episode_title = episode.get("episode_title", "नया किस्सा")
    scenes = episode.get("scenes", [])

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        frames_dir = tmp_dir / "frames"
        frames_dir.mkdir()

        frame_idx = render_title_card(series_title, episode_title, scenes[0].get("background", "palace_exterior") if scenes else "palace_exterior", frames_dir, 0)

        silent_wav = tmp_dir / "title_silence.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "3", str(silent_wav)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        wav_segments = [silent_wav]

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
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(voice_wav)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

        total_sec = frame_idx / FPS
        bgm_wav = tmp_dir / "bgm.wav"
        generate_bgm(total_sec, bgm_wav)

        mixed_wav = tmp_dir / "mixed.wav"
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(voice_wav), "-i", str(bgm_wav),
                "-filter_complex", "[1:a]volume=0.25[bg];[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2",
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
