#!/usr/bin/env python3
"""
Toonistaan Mobile Studio — 100% Zero-Cost Hindi Cartoon Video Renderer
Image Priority:
1. Cloudflare Workers AI (if CF_ACCOUNT_ID & CF_API_TOKEN env vars set — 10k neurons/day free)
2. AI Horde (aihorde.net) — 100% Free, No Account / No Card Required!
3. Pollinations (if POLLINATIONS_API_KEY env var set)
4. Built-in 2D Cartoon Animation Engine (anim2d) fallback
Audio/Video: Hindi Multi-Voice TTS (edge-tts), procedural mood music, Hindi SRT subtitles, FFmpeg Ken Burns.
"""
import asyncio
import base64
import io
import json
import math
import os
import random
import subprocess
import sys
import time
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


def save_normalized_jpeg(raw_bytes: bytes, out_path: Path, w: int, h: int) -> bool:
    try:
        im = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
        if im.width < 256 or im.height < 256:
            return False
        stat = ImageStat.Stat(im)
        mean_b = sum(stat.mean) / 3.0
        if mean_b < 8 or mean_b > 250:
            return False
        im = im.resize((w, h), Image.Resampling.LANCZOS)
        im.save(out_path, "JPEG", quality=93)
        return True
    except Exception as e:
        print(f"  [IMG PARSE ERR] {e}")
        return False


def fetch_from_cloudflare(prompt: str, out_path: Path, w: int, h: int) -> bool:
    acc_id = os.environ.get("CF_ACCOUNT_ID", "").strip()
    token = os.environ.get("CF_API_TOKEN", "").strip()
    if not acc_id or not token:
        return False
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/@cf/stabilityai/stable-diffusion-xl-base-1.0"
    try:
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={"prompt": prompt},
            timeout=60,
        )
        if resp.status_code == 200 and len(resp.content) > 5000:
            if save_normalized_jpeg(resp.content, out_path, w, h):
                print(f"  [CF AI OK] {out_path.name}")
                return True
    except Exception as e:
        print(f"  [CF AI ERR] {e}")
    return False


def fetch_from_aihorde(prompt: str, out_path: Path, w: int, h: int, seed: int) -> bool:
    """100% Free crowdsourced AI Horde (no account or card required)."""
    api_key = os.environ.get("AI_HORDE_KEY", "0000000000").strip() or "0000000000"
    hw, hh = (320, 576) if h > w else (576, 320)
    headers = {
        "apikey": api_key,
        "Content-Type": "application/json",
        "Client-Agent": "ToonistaanStudio:1.0:github",
    }
    payload = {
        "prompt": f"{prompt}, 3D Pixar style cartoon illustration, vibrant colors, cinematic lighting, detailed ### ugly, blurry, deformed, text, watermark, signature",
        "params": {
            "width": hw,
            "height": hh,
            "steps": 18,
            "n": 1,
            "cfg_scale": 7.0,
            "seed": str(seed),
        },
        "nsfw": False,
        "censor_nsfw": True,
        "r2": True,
    }
    try:
        sub = requests.post(
            "https://aihorde.net/api/v2/generate/async",
            headers=headers,
            json=payload,
            timeout=30,
        )
        if sub.status_code not in (200, 202):
            print(f"  [HORDE SUBMIT ERR] {sub.status_code}: {sub.text[:200]}")
            return False
        job_id = sub.json().get("id")
        if not job_id:
            return False
        print(f"  [HORDE JOB] {job_id} queued...")

        for _ in range(40):  # up to ~120s
            time.sleep(3)
            chk = requests.get(
                f"https://aihorde.net/api/v2/generate/check/{job_id}",
                headers=headers,
                timeout=20,
            )
            if chk.status_code != 200:
                continue
            cdata = chk.json()
            if cdata.get("faulted"):
                print("  [HORDE FAULTED]")
                return False
            if cdata.get("done"):
                st = requests.get(
                    f"https://aihorde.net/api/v2/generate/status/{job_id}",
                    headers=headers,
                    timeout=30,
                )
                gens = st.json().get("generations", [])
                if not gens:
                    return False
                img_val = gens[0].get("img", "")
                if img_val.startswith("http"):
                    img_bytes = requests.get(img_val, timeout=45).content
                else:
                    img_bytes = base64.b64decode(img_val)
                if save_normalized_jpeg(img_bytes, out_path, w, h):
                    print(f"  [HORDE OK] {out_path.name}")
                    return True
                return False
        print("  [HORDE TIMEOUT]")
    except Exception as e:
        print(f"  [HORDE ERR] {e}")
    return False


def fetch_scene_image(prompt: str, out_path: Path, w: int, h: int, seed: int) -> bool:
    if fetch_from_cloudflare(prompt, out_path, w, h):
        return True
    if fetch_from_aihorde(prompt, out_path, w, h, seed):
        return True
    return False


# ---------------------------------------------------------------------------
# 2D CARTOON ANIMATION ENGINE (anim2d) — Last-resort offline fallback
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
    tw, th = int(22 * scale), int(110 * scale)
    draw.rectangle([x - tw // 2, ground_y - th, x + tw // 2, ground_y], fill=(102, 62, 36))
    if dry:
        draw.line([(x, ground_y - th), (x - int(45 * scale), ground_y - th - int(45 * scale))], fill=(92, 56, 32), width=max(3, int(8 * scale)))
        draw.line([(x, ground_y - th + 15), (x + int(42 * scale), ground_y - th - int(35 * scale))], fill=(92, 56, 32), width=max(3, int(7 * scale)))
    else:
        for dx, dy, r, col in [(-32, -15, 48, (34, 120, 52)), (32, -15, 48, (34, 120, 52)), (0, -45, 58, (46, 148, 66))]:
            rr = int(r * scale)
            cx, cy = int(x + dx * scale), int(ground_y - th + dy * scale)
            draw.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=col)


def _draw_hut(draw: ImageDraw.Draw, x: int, ground_y: int, scale: float):
    w, h = int(150 * scale), int(95 * scale)
    draw.rectangle([x - w // 2, ground_y - h, x + w // 2, ground_y], fill=(232, 208, 168), outline=(120, 84, 52), width=3)
    dw, dh = int(42 * scale), int(62 * scale)
    draw.rectangle([x - dw // 2, ground_y - dh, x + dw // 2, ground_y], fill=(112, 66, 36))
    over, rh = int(22 * scale), int(68 * scale)
    draw.polygon([(x - w // 2 - over, ground_y - h), (x, ground_y - h - rh), (x + w // 2 + over, ground_y - h)], fill=(184, 118, 48), outline=(110, 66, 24))


def _draw_character(draw: ImageDraw.Draw, cx: int, ground_y: int, scale: float, role: str, mouth_open: float, blink: bool, bob_y: int, wave_ang: float):
    y0 = ground_y + bob_y
    skin, outline = (232, 178, 134), (45, 32, 26)
    cloth, cloth2 = ((214, 58, 92), (248, 198, 72)) if role == "woman" else ((238, 152, 48), (245, 242, 232))
    leg_h = int(68 * scale)
    draw.rectangle([cx - int(22 * scale), y0 - leg_h, cx - int(6 * scale), y0], fill=cloth2, outline=outline, width=2)
    draw.rectangle([cx + int(6 * scale), y0 - leg_h, cx + int(22 * scale), y0], fill=cloth2, outline=outline, width=2)
    bw, bh = int(34 * scale), int(90 * scale)
    ty = y0 - leg_h - bh
    draw.rounded_rectangle([cx - bw, ty, cx + bw, y0 - leg_h + 6], radius=int(14 * scale), fill=cloth, outline=outline, width=3)
    arm_dy = int(math.sin(wave_ang) * 14 * scale)
    draw.line([(cx - bw, ty + int(18 * scale)), (cx - bw - int(26 * scale), ty + int(52 * scale) + arm_dy)], fill=skin, width=max(4, int(12 * scale)))
    draw.line([(cx + bw, ty + int(18 * scale)), (cx + bw + int(26 * scale), ty + int(52 * scale) - arm_dy)], fill=skin, width=max(4, int(12 * scale)))
    hr = int(34 * scale)
    hy = ty - hr + int(4 * scale)
    draw.ellipse([cx - hr, hy - hr, cx + hr, hy + hr], fill=skin, outline=outline, width=3)
    ex_off, ey, er = int(12 * scale), hy - int(4 * scale), max(3, int(5 * scale))
    for ex in [cx - ex_off, cx + ex_off]:
        if blink:
            draw.line([(ex - er, ey), (ex + er, ey)], fill=outline, width=3)
        else:
            draw.ellipse([ex - er - 2, ey - er - 2, ex + er + 2, ey + er + 2], fill=(255, 255, 255))
            draw.ellipse([ex - er // 2 - 1, ey - er // 2 - 1, ex + er // 2 + 1, ey + er // 2 + 1], fill=(20, 20, 20))
    my, mw, mh = hy + int(14 * scale), int(10 * scale), max(2, int(mouth_open * 11 * scale))
    if mouth_open > 0.18:
        draw.ellipse([cx - mw, my - mh // 2, cx + mw, my + mh], fill=(165, 42, 52), outline=outline, width=2)
    else:
        draw.arc([cx - mw, my - 4, cx + mw, my + 6], 0, 180, fill=outline, width=3)


def render_anim2d_clip(prompt: str, narration: str, speaker: str, audio_path: Path, out_mp4: Path, w: int, h: int, duration: float, scene_idx: int):
    fps = 24
    n_frames = max(24, int(math.ceil(duration * fps)))
    env = extract_audio_envelope(audio_path, fps, n_frames)
    ground_y = int(h * 0.72)
    scale = min(w, h) / 720.0

    backdrop = Image.new("RGB", (w, h))
    bdraw = ImageDraw.Draw(backdrop)
    for y in range(ground_y):
        bdraw.line([(0, y), (w, y)], fill=_lerp_color((78, 168, 238), (188, 232, 255), y / max(1, ground_y - 1)))
    bdraw.rectangle([0, ground_y, w, h], fill=(68, 156, 68))

    thumb_frame_path = out_mp4.with_suffix(".thumb.jpg")
    proc = subprocess.Popen(
        [
            "ffmpeg", "-y", "-f", "rawvideo", "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-i", str(audio_path),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
            "-pix_fmt", "yuv420p", "-t", f"{duration:.3f}", "-shortest", str(out_mp4),
        ],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for f in range(n_frames):
        t = f / fps
        frame = backdrop.copy()
        draw = ImageDraw.Draw(frame)
        _draw_cloud(draw, int((w * 0.2 + t * 20) % (w + 160)) - 80, int(h * 0.16), scale)
        _draw_tree(draw, int(w * 0.14), ground_y, scale)
        _draw_hut(draw, int(w * 0.30), ground_y, scale)
        _draw_character(draw, int(w * 0.54), ground_y + int(18 * scale), scale * 1.15, speaker, env[f], (f % 75) in (0, 1, 2), int(math.sin(t * 4.5) * 4 * scale), t * 3.5)
        if f == min(12, n_frames - 1):
            frame.save(thumb_frame_path, "JPEG", quality=90)
        try:
            proc.stdin.write(frame.tobytes())
        except BrokenPipeError:
            break
    try:
        proc.stdin.close()
    except Exception:
        pass
    proc.wait()


def render_kenburns_clip(img_path: Path, audio_path: Path, out_mp4: Path, w: int, h: int, duration: float, camera: str):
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
    visual_mode = episode.get("visual_mode", "auto")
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
        prompt = sc.get("image_prompt", "colorful 3D Pixar style cartoon forest scene")
        camera = sc.get("camera", "zoom_in")

        img_path = work_dir / f"scene_{sid:02d}.jpg"
        aud_path = work_dir / f"scene_{sid:02d}.mp3"
        clip_path = work_dir / f"clip_{sid:02d}.mp4"

        print(f"Scene {idx}/{len(scenes)}: Generating voice & AI visuals...")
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
            print(f"  [ANIM2D FALLBACK] Rendering 2D animation for scene {idx}...")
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