from abc import ABC, abstractmethod

from .assets import FOOD_TYPES, SpriteCanvas, draw_food_icon, draw_heart, draw_star, render_pet_frame
from .config import ASSET_DIR, FOOD_ASSET_DIR
from .wardrobe import OutfitFactory


CHARACTER_ASSET_VERSION = "8"
FOOD_ASSET_VERSION = "2"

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


class CharacterSpriteRenderer(ABC):
    character_id = "cat"

    def sprite_manifest(self):
        return SPRITES

    def base_asset_dir(self):
        return ASSET_DIR / self.character_id

    def asset_dir(self, outfit_id="none"):
        outfit_id = OutfitFactory.normalize_id(outfit_id, self.character_id)
        if outfit_id == "none":
            return self.base_asset_dir()
        return self.base_asset_dir() / "outfits" / outfit_id

    def version_tag(self, outfit_id="none"):
        outfit_id = OutfitFactory.normalize_id(outfit_id, self.character_id)
        return f"{CHARACTER_ASSET_VERSION}:{self.character_id}:{outfit_id}"

    def needs_refresh(self, outfit_id="none"):
        version_file = self.asset_dir(outfit_id) / ".version"
        return (
            not version_file.exists()
            or version_file.read_text(encoding="utf-8").strip() != self.version_tag(outfit_id)
        )

    def write_version(self, outfit_id="none"):
        (self.asset_dir(outfit_id) / ".version").write_text(self.version_tag(outfit_id), encoding="utf-8")

    @abstractmethod
    def draw_frame(self, path, pose="idle", flip=False, outfit_id="none"):
        raise NotImplementedError


class CatSpriteRenderer(CharacterSpriteRenderer):
    character_id = "cat"

    def draw_frame(self, path, pose="idle", flip=False, outfit_id="none"):
        canvas = SpriteCanvas()
        render_pet_frame(canvas, pose, flip)
        OutfitFactory.create(outfit_id, self.character_id).draw(canvas, self.character_id, pose, flip)
        canvas.save(path)


class PigSpriteRenderer(CharacterSpriteRenderer):
    character_id = "pig"

    def draw_frame(self, path, pose="idle", flip=False, outfit_id="none"):
        canvas = SpriteCanvas()
        render_pig_frame(canvas, pose, flip)
        OutfitFactory.create(outfit_id, self.character_id).draw(canvas, self.character_id, pose, flip)
        canvas.save(path)


SPRITE_RENDERERS = {
    "cat": CatSpriteRenderer(),
    "pig": PigSpriteRenderer(),
}


def normalize_character_id(character_id):
    return character_id if character_id in SPRITE_RENDERERS else "cat"


def get_character_asset_dir(character_id, outfit_id="none"):
    renderer = SPRITE_RENDERERS[normalize_character_id(character_id)]
    return renderer.asset_dir(outfit_id)


def get_sprite_manifest(character_id):
    return SPRITE_RENDERERS[normalize_character_id(character_id)].sprite_manifest()


def ensure_food_assets(force=False):
    FOOD_ASSET_DIR.mkdir(parents=True, exist_ok=True)
    version_file = FOOD_ASSET_DIR / ".version"
    if not force and (
        not version_file.exists()
        or version_file.read_text(encoding="utf-8").strip() != FOOD_ASSET_VERSION
    ):
        force = True
    for key in FOOD_TYPES:
        path = FOOD_ASSET_DIR / FOOD_TYPES[key]["filename"]
        if force or not path.exists():
            draw_food_icon(path, key)
    version_file.write_text(FOOD_ASSET_VERSION, encoding="utf-8")


def ensure_assets(force=False, character_ids=None, outfit_ids=None):
    ensure_food_assets(force=force)
    target_ids = character_ids or list(SPRITE_RENDERERS)
    requested_outfits = outfit_ids or ("none",)
    for character_id in target_ids:
        renderer = SPRITE_RENDERERS[normalize_character_id(character_id)]
        for outfit_id in requested_outfits:
            normalized_outfit = OutfitFactory.normalize_id(outfit_id, renderer.character_id)
            asset_dir = renderer.asset_dir(normalized_outfit)
            asset_dir.mkdir(parents=True, exist_ok=True)
            renderer_force = force or renderer.needs_refresh(normalized_outfit)
            for filename, pose, flip in renderer.sprite_manifest().values():
                path = asset_dir / filename
                if renderer_force or not path.exists():
                    renderer.draw_frame(path, pose, flip, normalized_outfit)
            renderer.write_version(normalized_outfit)


def render_pig_frame(canvas, pose="idle", flip=False):
    skin = (255, 190, 204, 255)
    skin_shadow = (230, 148, 172, 255)
    inner = (255, 142, 170, 255)
    cheek = (255, 132, 168, 210)
    dark = (103, 63, 80, 255)
    light = (255, 235, 242, 255)
    hoof = (209, 118, 145, 255)
    snout = (247, 149, 180, 255)
    mouth_dark = (166, 83, 108, 255)

    body_y = 81
    head_y = 50
    leg_shift = 0
    tail_up = 0
    eye_mode = "open"
    mouth = "smile"
    accent = None

    if pose == "idle2":
        head_y = 49
        body_y = 82
        tail_up = 2
    elif pose == "idle3":
        head_y = 51
        body_y = 80
        tail_up = -2
    elif pose == "walk1":
        leg_shift = -4
        head_y = 50
        tail_up = 4
    elif pose == "walk2":
        leg_shift = 4
        head_y = 51
        tail_up = -1
    elif pose == "walk3":
        leg_shift = -7
        head_y = 49
        body_y = 79
        tail_up = 7
    elif pose == "walk4":
        leg_shift = 7
        head_y = 52
        body_y = 82
        tail_up = -4
    elif pose == "blink":
        eye_mode = "blink"
    elif pose == "wink":
        eye_mode = "wink"
    elif pose == "sleep":
        eye_mode = "sleep"
        mouth = "tiny"
    elif pose == "sleep2":
        eye_mode = "sleep"
        mouth = "tiny"
    elif pose == "happy":
        eye_mode = "happy"
        mouth = "open"
        head_y = 47
        tail_up = 8
    elif pose == "eat":
        eye_mode = "happy"
        mouth = "open"
        head_y = 53
        body_y = 83
    elif pose == "love":
        eye_mode = "happy"
        mouth = "open"
        head_y = 46
        tail_up = 10
        accent = "hearts"
    elif pose == "spicy":
        eye_mode = "spicy"
        mouth = "open"
        accent = "sweat"
    elif pose == "dizzy":
        eye_mode = "dizzy"
        mouth = "tiny"
        body_y = 82
        accent = "stars"

    def x(value):
        return canvas.width - value if flip else value

    def pts(points):
        return [(x(px), py) for px, py in points]

    if pose in {"sleep", "sleep2"}:
        draw_prone_pig(canvas, x, variant=2 if pose == "sleep2" else 1)
        return

    canvas.ellipse(x(64), 116, 40, 7, (224, 226, 228, 255))
    canvas.line(x(95), body_y - 7, x(107), body_y - 17 - tail_up, dark, 2)
    canvas.line(x(107), body_y - 17 - tail_up, x(114), body_y - 12 - tail_up, dark, 2)
    canvas.line(x(114), body_y - 12 - tail_up, x(110), body_y - 6 - tail_up, dark, 2)
    canvas.circle(x(109), body_y - 7 - tail_up, 3, skin_shadow)

    canvas.ellipse(x(62), body_y, 35, 27, skin)
    canvas.ellipse(x(62), body_y + 8, 21, 15, light)
    canvas.ellipse(x(42), body_y + 9, 12, 8, skin)
    canvas.ellipse(x(84), body_y + 9, 12, 8, skin)
    canvas.ellipse(x(42), body_y + 12, 7, 4, hoof)
    canvas.ellipse(x(84), body_y + 12, 7, 4, hoof)
    canvas.ellipse(x(51 + leg_shift), 103, 12, 9, skin_shadow)
    canvas.ellipse(x(76 - leg_shift), 103, 12, 9, skin_shadow)
    canvas.ellipse(x(51 + leg_shift), 103, 7, 4, hoof)
    canvas.ellipse(x(76 - leg_shift), 103, 7, 4, hoof)

    canvas.circle(x(42), head_y - 24, 8, skin)
    canvas.circle(x(86), head_y - 24, 8, skin)
    canvas.circle(x(42), head_y - 24, 4, inner)
    canvas.circle(x(86), head_y - 24, 4, inner)
    canvas.ellipse(x(64), head_y, 33, 28, skin)
    canvas.ellipse(x(47), head_y + 7, 8, 6, cheek)
    canvas.ellipse(x(81), head_y + 7, 8, 6, cheek)
    canvas.ellipse(x(64), head_y + 10, 15, 10, snout)
    canvas.ellipse(x(59), head_y + 10, 2, 3, dark)
    canvas.ellipse(x(69), head_y + 10, 2, 3, dark)

    if eye_mode == "blink":
        canvas.line(x(52), head_y - 3, x(58), head_y - 3, dark, 2)
        canvas.line(x(70), head_y - 3, x(76), head_y - 3, dark, 2)
    elif eye_mode == "wink":
        canvas.line(x(51), head_y - 3, x(59), head_y - 3, dark, 2)
        canvas.circle(x(73), head_y - 2, 4, dark)
        canvas.circle(x(74), head_y - 4, 1, light)
    elif eye_mode == "sleep":
        canvas.line(x(51), head_y - 2, x(58), head_y + 1, dark, 2)
        canvas.line(x(70), head_y + 1, x(77), head_y - 2, dark, 2)
    elif eye_mode == "happy":
        canvas.line(x(51), head_y - 2, x(56), head_y + 3, dark, 2)
        canvas.line(x(56), head_y + 3, x(61), head_y - 2, dark, 2)
        canvas.line(x(67), head_y - 2, x(72), head_y + 3, dark, 2)
        canvas.line(x(72), head_y + 3, x(77), head_y - 2, dark, 2)
    elif eye_mode == "spicy":
        canvas.line(x(50), head_y - 4, x(59), head_y + 1, dark, 2)
        canvas.line(x(69), head_y + 1, x(78), head_y - 4, dark, 2)
        canvas.ellipse(x(48), head_y + 7, 8, 7, (255, 88, 120, 210))
        canvas.ellipse(x(80), head_y + 7, 8, 7, (255, 88, 120, 210))
    elif eye_mode == "dizzy":
        canvas.line(x(50), head_y - 5, x(58), head_y + 4, dark, 2)
        canvas.line(x(58), head_y - 5, x(50), head_y + 4, dark, 2)
        canvas.line(x(70), head_y - 5, x(78), head_y + 4, dark, 2)
        canvas.line(x(78), head_y - 5, x(70), head_y + 4, dark, 2)
    else:
        canvas.circle(x(55), head_y - 2, 4, dark)
        canvas.circle(x(73), head_y - 2, 4, dark)
        canvas.circle(x(56), head_y - 4, 1, light)
        canvas.circle(x(74), head_y - 4, 1, light)

    if mouth == "open":
        canvas.ellipse(x(64), head_y + 22, 5, 4, mouth_dark)
    elif mouth == "tiny":
        canvas.line(x(61), head_y + 19, x(67), head_y + 19, dark, 1)
    else:
        canvas.line(x(64), head_y + 18, x(58), head_y + 21, dark, 1)
        canvas.line(x(64), head_y + 18, x(70), head_y + 21, dark, 1)

    if accent == "hearts":
        draw_heart(canvas, x(31), 27, 7, (255, 91, 128, 235))
        draw_heart(canvas, x(98), 21, 5, (255, 117, 153, 225))
    elif accent == "sweat":
        canvas.polygon(pts([(92, 29), (99, 42), (88, 42)]), (96, 182, 255, 230))
        canvas.circle(x(94), 42, 5, (96, 182, 255, 230))
    elif accent == "stars":
        draw_star(canvas, x(30), 27, 7, (255, 218, 86, 240))
        draw_star(canvas, x(98), 31, 5, (255, 218, 86, 220))


def draw_prone_pig(canvas, x, variant=1):
    skin = (255, 190, 204, 255)
    skin_shadow = (230, 148, 172, 255)
    inner = (255, 142, 170, 255)
    dark = (103, 63, 80, 255)
    light = (255, 235, 242, 255)
    hoof = (209, 118, 145, 255)
    snout = (247, 149, 180, 255)
    y_shift = 2 if variant == 2 else 0

    canvas.ellipse(x(64), 116, 42, 7, (224, 226, 228, 255))
    canvas.ellipse(x(66), 89 + y_shift, 42, 18, skin)
    canvas.ellipse(x(56), 94 + y_shift, 29, 10, light)
    canvas.ellipse(x(43), 91 + y_shift, 12, 7, skin)
    canvas.ellipse(x(80), 92 + y_shift, 12, 7, skin)
    canvas.ellipse(x(42), 93 + y_shift, 7, 3, hoof)
    canvas.ellipse(x(81), 94 + y_shift, 7, 3, hoof)
    canvas.ellipse(x(38), 101 + y_shift, 11, 6, skin_shadow)
    canvas.ellipse(x(82), 102 + y_shift, 13, 6, skin_shadow)
    canvas.ellipse(x(38), 103 + y_shift, 6, 3, hoof)
    canvas.ellipse(x(82), 104 + y_shift, 7, 3, hoof)
    canvas.line(x(96), 87 + y_shift, x(108), 81 + y_shift, dark, 2)
    canvas.line(x(108), 81 + y_shift, x(115), 85 + y_shift, dark, 2)
    canvas.line(x(115), 85 + y_shift, x(111), 90 + y_shift, dark, 2)

    head_y = 68 + y_shift
    canvas.circle(x(43), head_y - 19, 7, skin)
    canvas.circle(x(85), head_y - 19, 7, skin)
    canvas.circle(x(43), head_y - 19, 3, inner)
    canvas.circle(x(85), head_y - 19, 3, inner)
    canvas.ellipse(x(64), head_y, 34, 24, skin)
    canvas.ellipse(x(64), head_y + 9, 14, 9, snout)
    canvas.ellipse(x(59), head_y + 9, 2, 3, dark)
    canvas.ellipse(x(69), head_y + 9, 2, 3, dark)
    canvas.line(x(51), head_y - 1, x(58), head_y + 2, dark, 2)
    canvas.line(x(70), head_y + 2, x(77), head_y - 1, dark, 2)
    canvas.line(x(61), head_y + 18, x(67), head_y + 18, dark, 1)
