"""
Generates bold-outline, cel-shaded 2D Indian Cartoon character rigs & backgrounds
(Akbar-Birbal / Shemaroo storytelling style) so the studio works immediately out of the box.
You can replace any PNG in assets/characters/<name>/ or assets/backgrounds/ with custom art.
"""
from pathlib import Path
from PIL import Image, ImageDraw

ASSETS_DIR = Path("assets")
BG_DIR = ASSETS_DIR / "backgrounds"
CHAR_DIR = ASSETS_DIR / "characters"

OUTLINE = (22, 18, 16, 255)

def make_backgrounds():
    BG_DIR.mkdir(parents=True, exist_ok=True)
    W, H = 1280, 720

    # 1. palace_exterior.png
    img = Image.new("RGBA", (W, H), (110, 190, 245, 255))
    d = ImageDraw.Draw(img)
    for y in range(0, 420, 4):
        c = int(160 + (y / 420) * 70)
        d.rectangle([0, y, W, y + 4], fill=(100, min(230, c), 250, 255))
    d.rectangle([0, 460, W, H], fill=(224, 194, 148, 255))
    d.polygon([(520, 460), (760, 460), (960, H), (320, H)], fill=(198, 166, 122, 255), outline=OUTLINE)
    d.rectangle([160, 190, 1120, 460], fill=(186, 86, 66, 255), outline=OUTLINE, width=4)
    d.rectangle([490, 130, 790, 460], fill=(202, 98, 74, 255), outline=OUTLINE, width=4)
    d.pieslice([540, 210, 740, 390], 180, 360, fill=(48, 28, 28, 255), outline=OUTLINE, width=4)
    d.rectangle([540, 300, 740, 460], fill=(48, 28, 28, 255), outline=OUTLINE, width=4)
    for x in [220, 640, 1060]:
        r = 65 if x == 640 else 42
        top_y = 70 if x == 640 else 135
        d.pieslice([x - r, top_y, x + r, top_y + r * 2], 180, 360, fill=(246, 236, 210, 255), outline=OUTLINE, width=4)
        d.line([(x, top_y), (x, top_y - 25)], fill=(235, 185, 55, 255), width=5)
    for ax in range(210, 450, 75):
        d.rectangle([ax, 270, ax + 48, 370], fill=(75, 42, 38, 255), outline=OUTLINE, width=3)
    for ax in range(830, 1070, 75):
        d.rectangle([ax, 270, ax + 48, 370], fill=(75, 42, 38, 255), outline=OUTLINE, width=3)
    for gx in [250, 1030]:
        d.ellipse([gx - 110, 470, gx + 110, 560], fill=(72, 152, 68, 255), outline=OUTLINE, width=3)
    img.save(BG_DIR / "palace_exterior.png")

    # 2. darbar_hall.png
    img = Image.new("RGBA", (W, H), (235, 214, 178, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 520], fill=(224, 198, 158, 255))
    d.rectangle([0, 520, W, H], fill=(162, 38, 42, 255), outline=OUTLINE, width=4)
    for px in [110, 1090]:
        d.rectangle([px, 0, px + 80, 540], fill=(228, 178, 56, 255), outline=OUTLINE, width=4)
        d.rectangle([px - 12, 495, px + 92, 540], fill=(195, 145, 38, 255), outline=OUTLINE, width=3)
    d.pieslice([420, 40, 860, 480], 180, 360, fill=(46, 36, 98, 255), outline=(232, 182, 52, 255), width=10)
    d.rectangle([420, 260, 860, 520], fill=(46, 36, 98, 255), outline=(232, 182, 52, 255), width=6)
    d.polygon([(0, 0), (340, 0), (220, 360), (0, 460)], fill=(150, 28, 36, 255), outline=OUTLINE, width=4)
    d.polygon([(W, 0), (W - 340, 0), (W - 220, 360), (W, 460)], fill=(150, 28, 36, 255), outline=OUTLINE, width=4)
    img.save(BG_DIR / "darbar_hall.png")

    # 3. forest_night.png
    img = Image.new("RGBA", (W, H), (24, 34, 68, 255))
    d = ImageDraw.Draw(img)
    d.ellipse([960, 70, 1090, 200], fill=(248, 244, 204, 255), outline=OUTLINE, width=3)
    d.rectangle([0, 490, W, H], fill=(38, 68, 42, 255), outline=OUTLINE, width=4)
    for tx in [140, 340, 940, 1140]:
        d.rectangle([tx - 24, 240, tx + 24, 510], fill=(92, 58, 38, 255), outline=OUTLINE, width=3)
        d.ellipse([tx - 110, 100, tx + 110, 310], fill=(34, 96, 46, 255), outline=OUTLINE, width=4)
    img.save(BG_DIR / "forest_night.png")


def make_character_rig(name: str, skin: tuple, robe: tuple, turban: tuple, has_beard: bool = False, has_crown_feather: bool = False):
    cdir = CHAR_DIR / name
    cdir.mkdir(parents=True, exist_ok=True)
    W, H = 600, 700

    for pose in ["idle", "explain", "namaste"]:
        body = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(body)
        d.polygon([(140, 420), (460, 420), (510, 700), (90, 700)], fill=robe, outline=OUTLINE, width=5)
        d.polygon([(250, 420), (350, 420), (300, 560)], fill=(242, 224, 172, 255), outline=OUTLINE, width=4)
        d.arc([230, 410, 370, 500], 0, 180, fill=(245, 205, 70, 255), width=7)

        if pose == "explain":
            d.polygon([(430, 450), (505, 360), (535, 380), (470, 520)], fill=robe, outline=OUTLINE, width=4)
            d.ellipse([495, 330, 540, 375], fill=skin, outline=OUTLINE, width=4)
            d.rectangle([512, 290, 526, 340], fill=skin, outline=OUTLINE, width=3)
        elif pose == "namaste":
            d.polygon([(170, 470), (285, 530), (275, 585), (150, 540)], fill=robe, outline=OUTLINE, width=4)
            d.polygon([(430, 470), (315, 530), (325, 585), (450, 540)], fill=robe, outline=OUTLINE, width=4)
            d.polygon([(280, 490), (300, 445), (320, 490), (315, 565), (285, 565)], fill=skin, outline=OUTLINE, width=4)

        d.rectangle([262, 360, 338, 435], fill=skin, outline=OUTLINE, width=4)
        d.ellipse([205, 165, 395, 385], fill=skin, outline=OUTLINE, width=5)
        d.ellipse([188, 255, 215, 305], fill=skin, outline=OUTLINE, width=4)
        d.ellipse([385, 255, 412, 305], fill=skin, outline=OUTLINE, width=4)
        d.ellipse([194, 302, 208, 320], fill=(248, 240, 210, 255), outline=OUTLINE, width=2)
        d.ellipse([392, 302, 406, 320], fill=(248, 240, 210, 255), outline=OUTLINE, width=2)

        d.pieslice([178, 78, 422, 255], 175, 365, fill=turban, outline=OUTLINE, width=5)
        d.chord([182, 130, 418, 225], 170, 10, fill=turban, outline=OUTLINE, width=4)
        d.ellipse([284, 118, 316, 154], fill=(220, 36, 48, 255), outline=(245, 200, 65, 255), width=4)
        if has_crown_feather:
            d.polygon([(300, 118), (332, 42), (344, 58), (310, 122)], fill=(232, 48, 56, 255), outline=OUTLINE, width=3)

        if has_beard:
            d.polygon([(215, 300), (245, 378), (300, 395), (355, 378), (385, 300), (350, 335), (300, 345), (250, 335)],
                      fill=(38, 32, 30, 255), outline=OUTLINE, width=3)
        d.polygon([(245, 305), (298, 295), (298, 312), (242, 318)], fill=(24, 20, 20, 255))
        d.polygon([(355, 305), (302, 295), (302, 312), (358, 318)], fill=(24, 20, 20, 255))
        d.line([(300, 245), (292, 286), (310, 288)], fill=OUTLINE, width=4)
        body.save(cdir / f"body_{pose}.png")

    for emo in ["neutral", "angry", "worried", "blink"]:
        eyes = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(eyes)
        if emo == "blink":
            d.line([(242, 245), (278, 245)], fill=OUTLINE, width=5)
            d.line([(322, 245), (358, 245)], fill=OUTLINE, width=5)
        else:
            for ex in [260, 340]:
                d.ellipse([ex - 18, 232, ex + 18, 258], fill=(255, 255, 255, 255), outline=OUTLINE, width=3)
                d.ellipse([ex - 7, 238, ex + 7, 252], fill=(20, 18, 18, 255))
            if emo == "angry":
                d.line([(238, 218), (280, 230)], fill=OUTLINE, width=6)
                d.line([(362, 218), (320, 230)], fill=OUTLINE, width=6)
            elif emo == "worried":
                d.line([(238, 230), (280, 218)], fill=OUTLINE, width=5)
                d.line([(362, 230), (320, 218)], fill=OUTLINE, width=5)
            else:
                d.arc([238, 214, 282, 234], 180, 360, fill=OUTLINE, width=5)
                d.arc([318, 214, 362, 234], 180, 360, fill=OUTLINE, width=5)
        eyes.save(cdir / f"eyes_{emo}.png")

    for m in ["closed", "half", "open"]:
        mouth = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(mouth)
        if m == "closed":
            d.arc([276, 318, 324, 336], 10, 170, fill=OUTLINE, width=4)
        elif m == "half":
            d.ellipse([280, 320, 320, 338], fill=(128, 28, 34, 255), outline=OUTLINE, width=3)
            d.line([(284, 324), (316, 324)], fill=(255, 255, 255, 255), width=3)
        else:
            d.ellipse([276, 316, 324, 348], fill=(120, 20, 28, 255), outline=OUTLINE, width=4)
            d.rectangle([286, 319, 314, 325], fill=(255, 255, 255, 255))
            d.ellipse([288, 336, 312, 346], fill=(215, 85, 95, 255))
        mouth.save(cdir / f"mouth_{m}.png")


def main():
    make_backgrounds()
    make_character_rig("raja", skin=(226, 178, 134, 255), robe=(168, 28, 36, 255), turban=(42, 132, 68, 255), has_beard=False, has_crown_feather=True)
    make_character_rig("mantri", skin=(234, 188, 146, 255), robe=(236, 178, 38, 255), turban=(196, 36, 52, 255), has_beard=False, has_crown_feather=False)
    make_character_rig("darbari", skin=(212, 162, 120, 255), robe=(118, 52, 108, 255), turban=(162, 78, 34, 255), has_beard=True, has_crown_feather=False)
    make_character_rig("villager", skin=(204, 152, 112, 255), robe=(56, 118, 168, 255), turban=(234, 186, 54, 255), has_beard=True, has_crown_feather=False)
    print("Default 2D cartoon assets generated in assets/")

if __name__ == "__main__":
    main()
