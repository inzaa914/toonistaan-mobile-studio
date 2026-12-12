# Toonistaan Mobile Studio (100% Zero-Cost)

**Flutter Android App + GitHub Actions Cloud Cartoon Renderer**

यह प्रोजेक्ट आपके मोबाइल से ही पूरी तरह फ्री (₹0 खर्च) में हिंदी कार्टून स्टोरी वीडियो बनाने के लिए है:
- **Frontend:** Flutter Android App (`mobile_app/`)
- **AI Story Writer:** Gemini API (`gemini-3.5-flash-lite` — Free Tier)
- **Cloud Video Renderer:** GitHub Actions (Ubuntu Runner + Python + FFmpeg + Pollinations AI + Microsoft Edge Hindi TTS)

---

## Step 1: GitHub पर रिपॉजिटरी बनाएं और अपलोड करें (Termux से)

```bash
# 1. Zip को unzip करें (Downloads में से)
mkdir -p ~/toonistaan-mobile-studio
cd ~/toonistaan-mobile-studio
unzip /sdcard/Download/toonistaan-mobile-studio.zip

# 2. GitHub पर नया repo बनाएं (gh CLI से)
git init
git add .
git commit -m "Initial Toonistaan Mobile Studio"
gh repo create toonistaan-mobile-studio --public --source=. --push
```
*(Note: Public repo रखने से GitHub Actions अनलिमिटेड फ्री मिलता है; Private repo में 2,000 मिनट/महीना फ्री मिलते हैं।)*

---

## Step 2: Release APK बिल्ड और डाउनलोड करें

जैसे ही आप कोड पुश करेंगे, `.github/workflows/build_apk.yml` अपने आप APK बनाना शुरू कर देगा:

```bash
# Live build देखें
gh run watch

# Build पूरा होने पर APK डाउनलोड करें
gh run download -n toonistaan-mobile-apk -D /sdcard/Download/
```

`/sdcard/Download/app-release.apk` को अपने फोन में इंस्टॉल करें।

---

## Step 3: ऐप में Settings सेट करें (सिर्फ 1 बार)

1. **GitHub Username:** आपका GitHub यूज़रनेम
2. **Repo Name:** `toonistaan-mobile-studio`
3. **GitHub PAT (Token):** `github.com/settings/tokens` -> Fine-grained या Classic Token (`repo` + `workflow` permission के साथ)
4. **Gemini API Key:** Google AI Studio (`aistudio.google.com`) से फ्री API Key (`gemini-3.5-flash-lite` के लिए)

बस! अब ऐप में कोई भी कहानी का आइडिया लिखें -> **AI से कहानी बनाएं** -> **वीडियो रेंडर शुरू करें** -> और तैयार **MP4 वीडियो** सीधे फोन में डाउनलोड और प्ले करें!
