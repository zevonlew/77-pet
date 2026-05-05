import math
import struct
import zlib

from .config import ASSET_DIR, FOOD_ASSET_DIR


ASSET_VERSION = "7"


def write_png(path, width, height, rgba):
    def chunk(kind, data):
        body = kind + data
        return (
            struct.pack(">I", len(data))
            + body
            + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
        )

    raw = bytearray()
    row_len = width * 4
    for y in range(height):
        raw.append(0)
        raw.extend(rgba[y * row_len : (y + 1) * row_len])

    png = bytearray()
    png.extend(b"\x89PNG\r\n\x1a\n")
    png.extend(chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)))
    png.extend(chunk(b"IDAT", zlib.compress(bytes(raw), 9)))
    png.extend(chunk(b"IEND", b""))
    path.write_bytes(png)


class SpriteCanvas:
    def __init__(self, width=128, height=128, scale=2):
        self.width = width
        self.height = height
        self.scale = scale
        self.pixel_width = width * scale
        self.pixel_height = height * scale
        self.data = bytearray(self.pixel_width * self.pixel_height * 4)

    def set_pixel(self, x, y, color):
        if not (0 <= x < self.width and 0 <= y < self.height):
            return
        for yy in range(self.scale):
            for xx in range(self.scale):
                px = x * self.scale + xx
                py = y * self.scale + yy
                i = (py * self.pixel_width + px) * 4
                self.data[i : i + 4] = bytes(color)

    def ellipse(self, cx, cy, rx, ry, color):
        x0 = max(0, int(cx - rx - 1))
        x1 = min(self.width - 1, int(cx + rx + 1))
        y0 = max(0, int(cy - ry - 1))
        y1 = min(self.height - 1, int(cy + ry + 1))
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                if ((x + 0.5 - cx) / rx) ** 2 + ((y + 0.5 - cy) / ry) ** 2 <= 1:
                    self.set_pixel(x, y, color)

    def circle(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def rect(self, x0, y0, x1, y1, color):
        left = max(0, int(min(x0, x1)))
        right = min(self.width - 1, int(max(x0, x1)))
        top = max(0, int(min(y0, y1)))
        bottom = min(self.height - 1, int(max(y0, y1)))
        for y in range(top, bottom + 1):
            for x in range(left, right + 1):
                self.set_pixel(x, y, color)

    def polygon(self, points, color):
        min_y = max(0, int(min(p[1] for p in points)))
        max_y = min(self.height - 1, int(max(p[1] for p in points)))
        for y in range(min_y, max_y + 1):
            xs = []
            for i, (x1, y1) in enumerate(points):
                x2, y2 = points[(i + 1) % len(points)]
                if y1 == y2:
                    continue
                if (y1 <= y < y2) or (y2 <= y < y1):
                    xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for i in range(0, len(xs), 2):
                if i + 1 >= len(xs):
                    break
                for x in range(math.ceil(xs[i]), math.floor(xs[i + 1]) + 1):
                    self.set_pixel(x, y, color)

    def line(self, x1, y1, x2, y2, color, width=1):
        steps = max(abs(x2 - x1), abs(y2 - y1), 1)
        for i in range(steps + 1):
            t = i / steps
            x = round(x1 + (x2 - x1) * t)
            y = round(y1 + (y2 - y1) * t)
            self.circle(x, y, max(1, width // 2), color)

    def save(self, path):
        write_png(path, self.pixel_width, self.pixel_height, self.data)


def render_pet_frame(canvas, pose="idle", flip=False):
    c = canvas
    fur = (255, 220, 144, 255)
    fur_shadow = (232, 178, 104, 255)
    inner = (255, 168, 162, 255)
    cheek = (255, 143, 153, 210)
    dark = (82, 54, 46, 255)
    white = (255, 248, 230, 255)
    paw = (244, 146, 128, 255)

    body_y = 79
    head_y = 47
    leg_shift = 0
    tail_up = 0
    eye_mode = "open"
    mouth = "smile"
    accent = None

    if pose == "idle2":
        head_y = 46
        body_y = 80
        tail_up = 2
    elif pose == "idle3":
        head_y = 48
        body_y = 78
        tail_up = -3
    elif pose == "walk1":
        leg_shift = -5
        head_y = 48
        tail_up = 4
    elif pose == "walk2":
        leg_shift = 5
        head_y = 49
        tail_up = -2
    elif pose == "walk3":
        leg_shift = -8
        head_y = 47
        body_y = 78
        tail_up = 8
    elif pose == "walk4":
        leg_shift = 8
        head_y = 50
        body_y = 81
        tail_up = -5
    elif pose == "blink":
        eye_mode = "blink"
    elif pose == "wink":
        eye_mode = "wink"
    elif pose == "sleep":
        eye_mode = "sleep"
        mouth = "tiny"
        body_y = 83
        head_y = 52
    elif pose == "sleep2":
        eye_mode = "sleep"
        mouth = "tiny"
        body_y = 84
        head_y = 53
        tail_up = -4
    elif pose == "happy":
        eye_mode = "happy"
        mouth = "open"
        head_y = 44
        tail_up = 7
    elif pose == "eat":
        eye_mode = "happy"
        mouth = "open"
        head_y = 51
        body_y = 82
    elif pose == "love":
        eye_mode = "happy"
        mouth = "open"
        head_y = 43
        tail_up = 10
        accent = "hearts"
    elif pose == "spicy":
        eye_mode = "spicy"
        mouth = "open"
        head_y = 48
        tail_up = 11
        accent = "sweat"
    elif pose == "dizzy":
        eye_mode = "dizzy"
        mouth = "tiny"
        body_y = 81
        head_y = 49
        accent = "stars"

    def x(v):
        return c.width - v if flip else v

    def pts(items):
        return [(x(px), py) for px, py in items]

    if pose in {"sleep", "sleep2"}:
        draw_prone_pet(c, x, pts, variant=2 if pose == "sleep2" else 1)
        return

    c.ellipse(x(64), 116, 39, 7, (224, 226, 228, 255))

    tail_points = pts(
        [
            (88, 73),
            (105, 64 - tail_up),
            (116, 70 - tail_up),
            (110, 79),
            (94, 84),
        ]
    )
    c.polygon(tail_points, fur_shadow)
    c.line(x(92), 76, x(111), 70 - tail_up, dark, 2)

    c.ellipse(x(62), body_y, 34, 28, fur)
    c.ellipse(x(42), body_y + 9, 12, 8, fur)
    c.ellipse(x(84), body_y + 9, 12, 8, fur)
    c.ellipse(x(41), body_y + 11, 7, 4, paw)
    c.ellipse(x(85), body_y + 11, 7, 4, paw)
    c.line(x(39), body_y + 11, x(45), body_y + 11, (210, 118, 100, 255), 1)
    c.line(x(82), body_y + 11, x(88), body_y + 11, (210, 118, 100, 255), 1)
    c.ellipse(x(52 + leg_shift), 103, 12, 9, fur_shadow)
    c.ellipse(x(75 - leg_shift), 103, 12, 9, fur_shadow)
    c.ellipse(x(51 + leg_shift), 103, 7, 4, paw)
    c.ellipse(x(76 - leg_shift), 103, 7, 4, paw)
    c.ellipse(x(62), body_y + 7, 20, 18, white)

    c.polygon(pts([(34, head_y - 10), (43, head_y - 37), (56, head_y - 13)]), fur)
    c.polygon(pts([(72, head_y - 13), (85, head_y - 37), (94, head_y - 10)]), fur)
    c.polygon(pts([(40, head_y - 13), (44, head_y - 28), (52, head_y - 13)]), inner)
    c.polygon(pts([(77, head_y - 13), (84, head_y - 28), (88, head_y - 13)]), inner)
    c.ellipse(x(64), head_y, 34, 29, fur)
    c.ellipse(x(49), head_y + 7, 8, 7, cheek)
    c.ellipse(x(79), head_y + 7, 8, 7, cheek)
    c.ellipse(x(64), head_y + 11, 13, 9, white)

    c.line(x(56), head_y - 24, x(54), head_y - 13, fur_shadow, 3)
    c.line(x(64), head_y - 27, x(64), head_y - 15, fur_shadow, 3)
    c.line(x(72), head_y - 24, x(74), head_y - 13, fur_shadow, 3)

    if eye_mode == "blink":
        c.line(x(51), head_y - 3, x(58), head_y - 3, dark, 2)
        c.line(x(70), head_y - 3, x(77), head_y - 3, dark, 2)
    elif eye_mode == "wink":
        c.line(x(50), head_y - 3, x(59), head_y - 3, dark, 2)
        c.circle(x(74), head_y - 2, 4, dark)
        c.circle(x(75), head_y - 4, 1, white)
    elif eye_mode == "sleep":
        c.line(x(50), head_y - 2, x(58), head_y + 1, dark, 2)
        c.line(x(70), head_y + 1, x(78), head_y - 2, dark, 2)
    elif eye_mode == "happy":
        c.line(x(50), head_y - 2, x(55), head_y + 3, dark, 2)
        c.line(x(55), head_y + 3, x(60), head_y - 2, dark, 2)
        c.line(x(68), head_y - 2, x(73), head_y + 3, dark, 2)
        c.line(x(73), head_y + 3, x(78), head_y - 2, dark, 2)
    elif eye_mode == "spicy":
        c.line(x(49), head_y - 4, x(59), head_y + 1, dark, 2)
        c.line(x(69), head_y + 1, x(79), head_y - 4, dark, 2)
        c.ellipse(x(49), head_y + 8, 9, 8, (255, 80, 88, 220))
        c.ellipse(x(79), head_y + 8, 9, 8, (255, 80, 88, 220))
    elif eye_mode == "dizzy":
        c.line(x(49), head_y - 5, x(58), head_y + 4, dark, 2)
        c.line(x(58), head_y - 5, x(49), head_y + 4, dark, 2)
        c.line(x(70), head_y - 5, x(79), head_y + 4, dark, 2)
        c.line(x(79), head_y - 5, x(70), head_y + 4, dark, 2)
    else:
        c.circle(x(54), head_y - 2, 4, dark)
        c.circle(x(74), head_y - 2, 4, dark)
        c.circle(x(55), head_y - 4, 1, white)
        c.circle(x(75), head_y - 4, 1, white)

    c.polygon(pts([(61, head_y + 6), (67, head_y + 6), (64, head_y + 10)]), paw)
    c.line(x(64), head_y + 10, x(64), head_y + 14, dark, 1)

    if mouth == "open":
        c.ellipse(x(64), head_y + 17, 5, 4, (170, 78, 70, 255))
    elif mouth == "tiny":
        c.line(x(61), head_y + 15, x(67), head_y + 15, dark, 1)
    else:
        c.line(x(64), head_y + 14, x(58), head_y + 17, dark, 1)
        c.line(x(64), head_y + 14, x(70), head_y + 17, dark, 1)

    c.line(x(48), head_y + 9, x(31), head_y + 6, dark, 1)
    c.line(x(48), head_y + 13, x(31), head_y + 15, dark, 1)
    c.line(x(80), head_y + 9, x(97), head_y + 6, dark, 1)
    c.line(x(80), head_y + 13, x(97), head_y + 15, dark, 1)

    if pose == "sleep":
        for i, size in enumerate([4, 6, 8]):
            ox = 90 + i * 11
            oy = 26 - i * 7
            c.circle(x(ox), oy, size, (140, 170, 225, 230))
            c.line(x(ox - size // 2), oy, x(ox + size // 2), oy, white, 1)
    elif pose == "sleep2":
        for i, size in enumerate([5, 7, 9]):
            ox = 88 + i * 12
            oy = 30 - i * 8
            c.circle(x(ox), oy, size, (140, 170, 225, 230))
            c.line(x(ox - size // 2), oy, x(ox + size // 2), oy, white, 1)

    if accent == "hearts":
        draw_heart(c, x(31), 27, 7, (255, 91, 128, 235))
        draw_heart(c, x(98), 21, 5, (255, 117, 153, 225))
    elif accent == "sweat":
        c.polygon(pts([(92, 29), (99, 42), (88, 42)]), (96, 182, 255, 230))
        c.circle(x(94), 42, 5, (96, 182, 255, 230))
    elif accent == "stars":
        draw_star(c, x(30), 27, 7, (255, 218, 86, 240))
        draw_star(c, x(98), 31, 5, (255, 218, 86, 220))

def draw_pet_frame(path, pose="idle", flip=False):
    c = SpriteCanvas()
    render_pet_frame(c, pose, flip)
    c.save(path)


def draw_prone_pet(canvas, x, pts, variant=1):
    fur = (255, 220, 144, 255)
    fur_shadow = (232, 178, 104, 255)
    inner = (255, 168, 162, 255)
    dark = (82, 54, 46, 255)
    white = (255, 248, 230, 255)
    paw = (244, 146, 128, 255)
    y_shift = 2 if variant == 2 else 0

    canvas.ellipse(x(64), 116, 43, 7, (224, 226, 228, 255))
    canvas.ellipse(x(66), 88 + y_shift, 42, 18, fur)
    canvas.ellipse(x(56), 94 + y_shift, 29, 10, white)
    canvas.ellipse(x(43), 91 + y_shift, 12, 7, fur)
    canvas.ellipse(x(80), 92 + y_shift, 12, 7, fur)
    canvas.ellipse(x(42), 93 + y_shift, 7, 3, paw)
    canvas.ellipse(x(81), 94 + y_shift, 7, 3, paw)
    canvas.ellipse(x(38), 101 + y_shift, 11, 6, fur_shadow)
    canvas.ellipse(x(82), 102 + y_shift, 13, 6, fur_shadow)
    canvas.ellipse(x(38), 103 + y_shift, 6, 3, paw)
    canvas.ellipse(x(82), 104 + y_shift, 7, 3, paw)
    canvas.polygon(pts([(94, 83 + y_shift), (114, 77 + y_shift), (119, 88 + y_shift), (101, 94 + y_shift)]), fur_shadow)
    canvas.line(x(96), 86 + y_shift, x(116), 84 + y_shift, dark, 2)

    head_y = 66 + y_shift
    canvas.polygon(pts([(34, head_y - 6), (43, head_y - 28), (55, head_y - 5)]), fur)
    canvas.polygon(pts([(72, head_y - 5), (84, head_y - 28), (94, head_y - 6)]), fur)
    canvas.polygon(pts([(41, head_y - 8), (44, head_y - 20), (51, head_y - 7)]), inner)
    canvas.polygon(pts([(78, head_y - 7), (84, head_y - 20), (88, head_y - 8)]), inner)
    canvas.ellipse(x(64), head_y, 33, 25, fur)
    canvas.ellipse(x(64), head_y + 9, 13, 8, white)
    canvas.line(x(50), head_y - 1, x(58), head_y + 2, dark, 2)
    canvas.line(x(70), head_y + 2, x(78), head_y - 1, dark, 2)
    canvas.polygon(pts([(61, head_y + 7), (67, head_y + 7), (64, head_y + 10)]), paw)
    canvas.line(x(60), head_y + 15, x(68), head_y + 15, dark, 1)
    canvas.line(x(48), head_y + 10, x(31), head_y + 8, dark, 1)
    canvas.line(x(80), head_y + 10, x(97), head_y + 8, dark, 1)

def draw_heart(canvas, cx, cy, size, color):
    canvas.circle(cx - size * 0.35, cy - size * 0.15, size * 0.38, color)
    canvas.circle(cx + size * 0.35, cy - size * 0.15, size * 0.38, color)
    canvas.polygon(
        [
            (cx - size * 0.85, cy),
            (cx + size * 0.85, cy),
            (cx, cy + size * 1.05),
        ],
        color,
    )


def draw_star(canvas, cx, cy, size, color):
    points = []
    for i in range(10):
        radius = size if i % 2 == 0 else size * 0.42
        angle = -math.pi / 2 + i * math.pi / 5
        points.append((cx + math.cos(angle) * radius, cy + math.sin(angle) * radius))
    canvas.polygon(points, color)


FOOD_TYPES = {
    "fish": {
        "filename": "fish.png",
        "label": "小鱼干",
        "amount": 42,
        "reaction": "love",
        "message": "小鱼干！",
    },
    "riceball": {
        "filename": "riceball.png",
        "label": "饭团",
        "amount": 34,
        "reaction": "eat",
        "message": "吃饱一点",
    },
    "milk": {
        "filename": "milk.png",
        "label": "牛奶",
        "amount": 28,
        "reaction": "sleep",
        "message": "暖乎乎",
    },
    "cookie": {
        "filename": "cookie.png",
        "label": "饼干",
        "amount": 22,
        "reaction": "happy",
        "message": "脆脆的",
    },
    "chili": {
        "filename": "chili.png",
        "label": "辣椒",
        "amount": 8,
        "reaction": "spicy",
        "message": "好辣！",
    },
    "coffee": {
        "filename": "coffee.png",
        "label": "咖啡",
        "amount": 14,
        "reaction": "boost",
        "message": "精神了",
    },
    "water": {
        "filename": "water.png",
        "label": "喝水",
        "amount": 40,
        "reaction": "drink",
        "message": "吨吨吨，舒服多啦",
    },
    "corn": {
        "filename": "corn.png",
        "label": "玉米棒",
        "amount": 42,
        "reaction": "love",
        "message": "香香玉米！",
    },
    "pumpkin": {
        "filename": "pumpkin.png",
        "label": "南瓜泥",
        "amount": 34,
        "reaction": "eat",
        "message": "软糯糯的，喜欢",
    },
    "soy_milk": {
        "filename": "soy_milk.png",
        "label": "豆浆",
        "amount": 28,
        "reaction": "sleep",
        "message": "暖暖的，想打盹",
    },
    "apple": {
        "filename": "apple.png",
        "label": "苹果片",
        "amount": 22,
        "reaction": "happy",
        "message": "甜脆甜脆",
    },
    "oats": {
        "filename": "oats.png",
        "label": "燕麦碗",
        "amount": 14,
        "reaction": "boost",
        "message": "哼唧，能量满满",
    },
}


def draw_food_icon(path, kind):
    c = SpriteCanvas(64, 64)
    shadow = (72, 48, 36, 58)
    dark = (88, 55, 42, 255)
    white = (255, 250, 235, 255)

    c.ellipse(32, 54, 19, 5, shadow)
    if kind == "fish":
        c.ellipse(29, 32, 18, 9, (115, 184, 220, 255))
        c.polygon([(46, 32), (58, 22), (58, 43)], (89, 154, 205, 255))
        c.circle(19, 30, 2, dark)
        c.line(24, 39, 38, 39, (245, 247, 255, 255), 2)
    elif kind == "riceball":
        c.polygon([(32, 11), (55, 49), (9, 49)], white)
        c.polygon([(25, 35), (39, 35), (42, 51), (22, 51)], (52, 86, 73, 255))
        c.line(18, 43, 46, 43, (225, 218, 205, 255), 1)
    elif kind == "milk":
        c.rect(20, 18, 45, 52, (245, 250, 255, 255))
        c.polygon([(20, 18), (29, 8), (45, 18)], (216, 235, 255, 255))
        c.rect(24, 30, 41, 42, (116, 181, 239, 255))
        c.rect(26, 32, 39, 36, white)
        c.line(20, 18, 45, 18, dark, 1)
    elif kind == "cookie":
        c.circle(32, 32, 20, (210, 146, 78, 255))
        c.circle(32, 32, 15, (232, 170, 96, 100))
        c.circle(24, 27, 3, dark)
        c.circle(37, 23, 3, dark)
        c.circle(41, 37, 3, dark)
        c.circle(29, 42, 2, dark)
    elif kind == "chili":
        c.ellipse(32, 34, 10, 22, (230, 58, 62, 255))
        c.ellipse(38, 30, 8, 17, (246, 82, 76, 255))
        c.line(35, 14, 45, 8, (70, 142, 78, 255), 4)
        c.circle(45, 8, 3, (70, 142, 78, 255))
    elif kind == "coffee":
        c.rect(18, 26, 44, 49, (246, 239, 218, 255))
        c.ellipse(31, 26, 14, 5, (111, 71, 45, 255))
        c.line(44, 32, 54, 35, dark, 3)
        c.line(54, 35, 45, 43, dark, 3)
        c.line(25, 17, 24, 10, (150, 150, 150, 190), 1)
        c.line(34, 17, 35, 10, (150, 150, 150, 190), 1)
    elif kind == "water":
        c.polygon([(32, 10), (45, 29), (40, 46), (32, 54), (24, 46), (19, 29)], (102, 196, 255, 245))
        c.ellipse(32, 38, 12, 13, (138, 220, 255, 220))
        c.line(27, 24, 24, 33, white, 2)
        c.line(24, 33, 28, 31, white, 2)
    elif kind == "corn":
        c.rect(27, 16, 37, 48, (246, 207, 76, 255))
        for yy in [20, 27, 34, 41]:
            c.line(28, yy, 36, yy, (255, 229, 126, 255), 1)
        c.polygon([(27, 44), (18, 56), (30, 54)], (92, 170, 88, 255))
        c.polygon([(37, 44), (46, 56), (34, 54)], (92, 170, 88, 255))
    elif kind == "pumpkin":
        c.circle(32, 34, 16, (245, 152, 70, 255))
        c.line(26, 20, 26, 48, (232, 126, 48, 255), 2)
        c.line(32, 18, 32, 50, (232, 126, 48, 255), 2)
        c.line(38, 20, 38, 48, (232, 126, 48, 255), 2)
        c.line(32, 14, 36, 8, (88, 136, 62, 255), 3)
    elif kind == "soy_milk":
        c.rect(22, 18, 43, 52, (255, 244, 221, 255))
        c.rect(25, 28, 40, 39, (244, 214, 160, 255))
        c.line(43, 26, 52, 18, (188, 118, 80, 255), 2)
        c.line(43, 30, 51, 22, (188, 118, 80, 255), 2)
        c.line(22, 18, 43, 18, dark, 1)
    elif kind == "apple":
        c.circle(32, 33, 17, (228, 88, 102, 255))
        c.circle(38, 29, 9, (242, 126, 138, 180))
        c.line(32, 16, 35, 9, (118, 78, 54, 255), 2)
        c.polygon([(36, 12), (47, 15), (39, 23)], (96, 170, 92, 255))
    elif kind == "oats":
        c.ellipse(32, 40, 18, 8, (192, 116, 80, 255))
        c.rect(14, 32, 50, 40, (230, 170, 122, 255))
        c.ellipse(32, 32, 18, 7, (244, 224, 170, 255))
        c.line(23, 27, 28, 19, (201, 164, 94, 255), 2)
        c.line(32, 27, 32, 18, (201, 164, 94, 255), 2)
        c.line(39, 27, 44, 19, (201, 164, 94, 255), 2)
    else:
        c.circle(32, 32, 18, (246, 186, 98, 255))

    c.save(path)


SPRITES = {
    "idle": ("idle.png", "idle", False),
    "idle2": ("idle2.png", "idle2", False),
    "idle3": ("idle3.png", "idle3", False),
    "blink": ("blink.png", "blink", False),
    "wink": ("wink.png", "wink", False),
    "walk1": ("walk1.png", "walk1", False),
    "walk2": ("walk2.png", "walk2", False),
    "walk3": ("walk3.png", "walk3", False),
    "walk4": ("walk4.png", "walk4", False),
    "sleep": ("sleep.png", "sleep", False),
    "sleep2": ("sleep2.png", "sleep2", False),
    "happy": ("happy.png", "happy", False),
    "eat": ("eat.png", "eat", False),
    "love": ("love.png", "love", False),
    "spicy": ("spicy.png", "spicy", False),
    "dizzy": ("dizzy.png", "dizzy", False),
    "idle_left": ("idle_left.png", "idle", True),
    "idle3_left": ("idle3_left.png", "idle3", True),
    "wink_left": ("wink_left.png", "wink", True),
    "walk1_left": ("walk1_left.png", "walk1", True),
    "walk2_left": ("walk2_left.png", "walk2", True),
    "walk3_left": ("walk3_left.png", "walk3", True),
    "walk4_left": ("walk4_left.png", "walk4", True),
    "dizzy_left": ("dizzy_left.png", "dizzy", True),
}


def ensure_assets(force=False):
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    FOOD_ASSET_DIR.mkdir(parents=True, exist_ok=True)
    version_file = ASSET_DIR / ".version"
    if not force and (not version_file.exists() or version_file.read_text(encoding="utf-8").strip() != ASSET_VERSION):
        force = True
    for filename, pose, flip in SPRITES.values():
        path = ASSET_DIR / filename
        if force or not path.exists():
            draw_pet_frame(path, pose, flip)
    for key, food in FOOD_TYPES.items():
        path = FOOD_ASSET_DIR / food["filename"]
        if force or not path.exists():
            draw_food_icon(path, key)
    version_file.write_text(ASSET_VERSION, encoding="utf-8")
