# Toonistaan 2D Cartoon Studio Upgrade

Is package ko apne `inzaa914/toonistaan-mobile-studio` GitHub repo me copy/merge karein:

1. `.github/workflows/render_cartoon.yml` → Repo ke `.github/workflows/` me replace karein.
   - Yeh workflow automatic `ffmpeg`, `edge-tts`, `pytoon`, aur `Automate-Animation/synctoon` install karta hai.
2. `studio/build_default_assets.py` aur `studio/render_story.py` → Repo ke `studio/` folder me rakhein.
3. `studio/sample_episode.json` → Test karne ke liye GitHub Actions me **Run workflow** dabake direct run kar sakte hain.
4. `mobile_app/gemini_prompt_template.txt` → Apne Flutter app ke Gemini prompt me yeh JSON schema use karein taaki app se bheja gaya har episode 2D lip-sync aur multi-voice ke saath render ho.
