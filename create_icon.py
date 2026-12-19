"""Generate app icon as .ico file."""
from PIL import Image, ImageDraw

sizes = [256, 128, 64, 48, 32, 16]
images = []

for sz in sizes:
    img = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = sz / 64.0

    # Blue rounded rect background
    d.rounded_rectangle([0, 0, sz - 1, sz - 1], radius=int(14 * s), fill=(35, 131, 226))

    # Microphone body
    mic_x = int(22 * s)
    mic_y = int(8 * s)
    mic_w = int(20 * s)
    mic_h = int(28 * s)
    d.rounded_rectangle([mic_x, mic_y, mic_x + mic_w, mic_y + mic_h],
                        radius=int(10 * s), fill="white")

    # Arc (microphone holder)
    arc_x = int(16 * s)
    arc_y = int(18 * s)
    arc_w = int(32 * s)
    arc_h = int(26 * s)
    d.arc([arc_x, arc_y, arc_x + arc_w, arc_y + arc_h],
          start=0, end=180, fill="white", width=max(1, int(2.5 * s)))

    # Stand line
    cx = int(32 * s)
    d.line([cx, int(44 * s), cx, int(52 * s)], fill="white", width=max(1, int(2.5 * s)))

    # Base
    base_w = int(16 * s)
    d.line([cx - base_w // 2, int(52 * s), cx + base_w // 2, int(52 * s)],
           fill="white", width=max(1, int(2.5 * s)))

    images.append(img)

images[0].save("app_icon.ico", format="ICO", sizes=[(s, s) for s in sizes],
               append_images=images[1:])
print("app_icon.ico created")
