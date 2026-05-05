from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class OutfitDefinition:
    outfit_id: str
    label: str


class OutfitRenderer(ABC):
    outfit_id = "none"
    label = "原装"
    supported_characters = ("cat", "pig")

    def display_label(self, character_id=None):
        return self.label

    def definition(self, character_id=None):
        return OutfitDefinition(self.outfit_id, self.display_label(character_id))

    def supports(self, character_id):
        return character_id in self.supported_characters

    @abstractmethod
    def draw(self, canvas, character_id, pose="idle", flip=False):
        raise NotImplementedError


def _x(canvas, flip, value):
    return canvas.width - value if flip else value


def _pts(canvas, flip, points):
    return [(_x(canvas, flip, px), py) for px, py in points]


def _pose_metrics(character_id, pose):
    if character_id == "pig":
        head_y = 50
        body_y = 81
        if pose == "idle2":
            head_y = 49
            body_y = 82
        elif pose == "idle3":
            head_y = 51
            body_y = 80
        elif pose == "walk1":
            head_y = 50
        elif pose == "walk2":
            head_y = 51
        elif pose == "walk3":
            head_y = 49
            body_y = 79
        elif pose == "walk4":
            head_y = 52
            body_y = 82
        elif pose == "happy":
            head_y = 47
        elif pose == "eat":
            head_y = 53
            body_y = 83
        elif pose == "love":
            head_y = 46
        elif pose == "spicy":
            head_y = 50
        elif pose == "dizzy":
            head_y = 50
            body_y = 82
        if pose in {"sleep", "sleep2"}:
            y_shift = 2 if pose == "sleep2" else 0
            return {
                "sleeping": True,
                "head_y": 68 + y_shift,
                "body_y": 89 + y_shift,
                "neck_y": 81 + y_shift,
            }
        return {
            "sleeping": False,
            "head_y": head_y,
            "body_y": body_y,
            "neck_y": head_y + 24,
        }

    head_y = 47
    body_y = 79
    if pose == "idle2":
        head_y = 46
        body_y = 80
    elif pose == "idle3":
        head_y = 48
        body_y = 78
    elif pose == "walk1":
        head_y = 48
    elif pose == "walk2":
        head_y = 49
    elif pose == "walk3":
        head_y = 47
        body_y = 78
    elif pose == "walk4":
        head_y = 50
        body_y = 81
    elif pose == "happy":
        head_y = 44
    elif pose == "eat":
        head_y = 51
        body_y = 82
    elif pose == "love":
        head_y = 43
    elif pose == "spicy":
        head_y = 48
    elif pose == "dizzy":
        head_y = 49
        body_y = 81
    if pose in {"sleep", "sleep2"}:
        y_shift = 2 if pose == "sleep2" else 0
        return {
            "sleeping": True,
            "head_y": 66 + y_shift,
            "body_y": 88 + y_shift,
            "neck_y": 79 + y_shift,
        }
    return {
        "sleeping": False,
        "head_y": head_y,
        "body_y": body_y,
        "neck_y": head_y + 24,
    }


class NoOutfitRenderer(OutfitRenderer):
    def draw(self, canvas, character_id, pose="idle", flip=False):
        return


class GlassesRenderer(OutfitRenderer):
    outfit_id = "glasses"
    label = "圆眼镜"

    def display_label(self, character_id=None):
        return "方眼镜" if character_id == "pig" else self.label

    def draw(self, canvas, character_id, pose="idle", flip=False):
        metrics = _pose_metrics(character_id, pose)
        head_y = metrics["head_y"]
        glass_y = head_y - 2 if not metrics["sleeping"] else head_y - 1
        if character_id == "pig":
            frame = (40, 40, 44, 255)
            lens = (223, 233, 238, 255)
            highlight = (248, 250, 252, 255)
            sheen = (204, 216, 222, 255)
            left = 55
            right = 73
            arm_y = glass_y - 1
            for cx in [left, right]:
                canvas.rect(_x(canvas, flip, cx - 8), glass_y - 6, _x(canvas, flip, cx + 8), glass_y + 6, frame)
                canvas.rect(_x(canvas, flip, cx - 6), glass_y - 4, _x(canvas, flip, cx + 6), glass_y + 4, lens)
                canvas.line(_x(canvas, flip, cx - 4), glass_y - 3, _x(canvas, flip, cx - 1), glass_y - 3, highlight, 1)
                canvas.line(_x(canvas, flip, cx - 5), glass_y - 1, _x(canvas, flip, cx - 1), glass_y - 1, highlight, 1)
                canvas.line(_x(canvas, flip, cx + 1), glass_y + 1, _x(canvas, flip, cx + 4), glass_y + 1, sheen, 1)
                canvas.line(_x(canvas, flip, cx + 3), glass_y - 3, _x(canvas, flip, cx + 3), glass_y + 2, sheen, 1)
            canvas.rect(_x(canvas, flip, 62), glass_y - 1, _x(canvas, flip, 66), glass_y + 1, frame)
            canvas.line(_x(canvas, flip, 48), glass_y, _x(canvas, flip, 42), arm_y, frame, 1)
            canvas.line(_x(canvas, flip, 80), glass_y, _x(canvas, flip, 86), arm_y, frame, 1)
        else:
            frame = (40, 40, 44, 255)
            lens = (230, 226, 228, 255)
            left = 54
            right = 74
            radius = 7
            arm_y = glass_y - 2
            for cx in [left, right]:
                canvas.circle(_x(canvas, flip, cx), glass_y, radius, frame)
                canvas.circle(_x(canvas, flip, cx), glass_y, radius - 2, lens)
            canvas.line(_x(canvas, flip, 61), glass_y, _x(canvas, flip, 67), glass_y, frame, 2)
            canvas.line(_x(canvas, flip, 48), glass_y, _x(canvas, flip, 43), arm_y, frame, 1)
            canvas.line(_x(canvas, flip, 80), glass_y, _x(canvas, flip, 85), arm_y, frame, 1)


class DressRenderer(OutfitRenderer):
    outfit_id = "dress"
    label = "小裙子"

    def draw(self, canvas, character_id, pose="idle", flip=False):
        metrics = _pose_metrics(character_id, pose)
        body_y = metrics["body_y"]
        sleeping = metrics["sleeping"]
        if character_id == "pig":
            cloth = (255, 154, 196, 255)
            trim = (255, 224, 236, 255)
            bow = (255, 122, 172, 255)
            if sleeping:
                waist_y = body_y + 6
                bodice = [(52, waist_y - 2), (76, waist_y - 2), (80, waist_y + 2), (48, waist_y + 2)]
                skirt = [(49, waist_y + 1), (79, waist_y + 1), (88, waist_y + 12), (40, waist_y + 12)]
                hem_y = waist_y + 10
            else:
                waist_y = body_y + 8
                bodice = [(51, waist_y - 2), (77, waist_y - 2), (81, waist_y + 2), (47, waist_y + 2)]
                skirt = [(48, waist_y + 1), (80, waist_y + 1), (91, waist_y + 17), (37, waist_y + 17)]
                hem_y = waist_y + 13
            canvas.polygon(_pts(canvas, flip, bodice), cloth)
            canvas.polygon(_pts(canvas, flip, skirt), cloth)
            for px in [40, 50, 61, 72, 83, 90]:
                canvas.circle(_x(canvas, flip, px), hem_y, 3, trim)
            canvas.circle(_x(canvas, flip, 64), waist_y + 1, 3, bow)
            canvas.polygon(_pts(canvas, flip, [(56, waist_y + 1), (61, waist_y - 3), (61, waist_y + 5)]), bow)
            canvas.polygon(_pts(canvas, flip, [(72, waist_y + 1), (67, waist_y - 3), (67, waist_y + 5)]), bow)
        else:
            cloth = (255, 142, 184, 255)
            trim = (255, 204, 226, 255)
            if sleeping:
                top = body_y + 6
                bodice = [(52, top - 2), (76, top - 2), (79, top + 2), (49, top + 2)]
                skirt = [(50, top + 1), (78, top + 1), (87, top + 10), (41, top + 10)]
                hem_y = top + 8
            else:
                top = body_y + 7
                bodice = [(51, top - 2), (77, top - 2), (80, top + 2), (48, top + 2)]
                skirt = [(49, top + 1), (79, top + 1), (88, top + 14), (40, top + 14)]
                hem_y = top + 11
            canvas.polygon(_pts(canvas, flip, bodice), cloth)
            canvas.polygon(_pts(canvas, flip, skirt), cloth)
            canvas.line(_x(canvas, flip, 54), top, _x(canvas, flip, 54), top + 8, trim, 1)
            canvas.line(_x(canvas, flip, 74), top, _x(canvas, flip, 74), top + 8, trim, 1)
            for px in [41, 50, 60, 69, 79, 88]:
                canvas.circle(_x(canvas, flip, px), hem_y, 2, trim)


class BikiniRenderer(OutfitRenderer):
    outfit_id = "bikini"
    label = "比基尼"

    def draw(self, canvas, character_id, pose="idle", flip=False):
        metrics = _pose_metrics(character_id, pose)
        body_y = metrics["body_y"]
        head_y = metrics["head_y"]
        if character_id == "pig":
            top_color = (76, 194, 227, 255)
            trim = (247, 252, 255, 255)
            outline = (46, 145, 175, 255)
        else:
            top_color = (255, 96, 138, 255)
            trim = (255, 240, 245, 255)
            outline = (210, 70, 110, 255)
        if metrics["sleeping"]:
            top_y = body_y if character_id == "pig" else body_y - 1
            bottom_y = body_y + 8
        else:
            top_y = head_y + (34 if character_id == "pig" else 32)
            bottom_y = body_y + 9
        canvas.polygon(_pts(canvas, flip, [(48, top_y), (59, top_y), (54, top_y + 9)]), outline)
        canvas.polygon(_pts(canvas, flip, [(69, top_y), (80, top_y), (75, top_y + 9)]), outline)
        canvas.polygon(_pts(canvas, flip, [(49, top_y + 1), (58, top_y + 1), (54, top_y + 8)]), top_color)
        canvas.polygon(_pts(canvas, flip, [(70, top_y + 1), (79, top_y + 1), (75, top_y + 8)]), top_color)
        canvas.line(_x(canvas, flip, 54), top_y + 1, _x(canvas, flip, 64), top_y - 6, trim, 1)
        canvas.line(_x(canvas, flip, 75), top_y + 1, _x(canvas, flip, 64), top_y - 6, trim, 1)
        canvas.line(_x(canvas, flip, 46), top_y + 3, _x(canvas, flip, 82), top_y + 3, trim, 1)
        canvas.rect(_x(canvas, flip, 48), bottom_y, _x(canvas, flip, 80), bottom_y + 7, outline)
        canvas.rect(_x(canvas, flip, 49), bottom_y + 1, _x(canvas, flip, 79), bottom_y + 6, top_color)
        canvas.line(_x(canvas, flip, 44), bottom_y + 3, _x(canvas, flip, 49), bottom_y + 3, trim, 1)
        canvas.line(_x(canvas, flip, 79), bottom_y + 3, _x(canvas, flip, 84), bottom_y + 3, trim, 1)
        if character_id == "cat":
            canvas.circle(_x(canvas, flip, 54), top_y + 2, 1, trim)
            canvas.circle(_x(canvas, flip, 75), top_y + 2, 1, trim)
            canvas.line(_x(canvas, flip, 57), bottom_y + 2, _x(canvas, flip, 71), bottom_y + 2, trim, 1)
        else:
            canvas.line(_x(canvas, flip, 54), bottom_y + 2, _x(canvas, flip, 75), bottom_y + 2, trim, 1)
            canvas.line(_x(canvas, flip, 54), top_y + 5, _x(canvas, flip, 75), top_y + 5, trim, 1)


class BowTieRenderer(OutfitRenderer):
    outfit_id = "bowtie"
    label = "领结"

    def draw(self, canvas, character_id, pose="idle", flip=False):
        metrics = _pose_metrics(character_id, pose)
        neck_y = metrics["neck_y"]
        if character_id == "pig":
            bow = (255, 126, 170, 255)
            center = (255, 241, 152, 255)
            canvas.polygon(_pts(canvas, flip, [(51, neck_y), (60, neck_y - 6), (60, neck_y + 6)]), bow)
            canvas.polygon(_pts(canvas, flip, [(77, neck_y), (68, neck_y - 6), (68, neck_y + 6)]), bow)
            canvas.rect(_x(canvas, flip, 60), neck_y - 3, _x(canvas, flip, 68), neck_y + 3, center)
        else:
            bow = (255, 98, 124, 255)
            center = (255, 214, 92, 255)
            canvas.polygon(_pts(canvas, flip, [(52, neck_y), (60, neck_y - 5), (60, neck_y + 5)]), bow)
            canvas.polygon(_pts(canvas, flip, [(76, neck_y), (68, neck_y - 5), (68, neck_y + 5)]), bow)
            canvas.rect(_x(canvas, flip, 60), neck_y - 3, _x(canvas, flip, 68), neck_y + 3, center)


class ScarfRenderer(OutfitRenderer):
    outfit_id = "scarf"
    label = "围巾"

    def draw(self, canvas, character_id, pose="idle", flip=False):
        metrics = _pose_metrics(character_id, pose)
        neck_y = metrics["neck_y"]
        if character_id == "pig":
            cloth = (247, 183, 94, 255)
            accent = (255, 245, 201, 255)
            canvas.rect(_x(canvas, flip, 47), neck_y - 4, _x(canvas, flip, 81), neck_y + 3, cloth)
            canvas.line(_x(canvas, flip, 50), neck_y - 1, _x(canvas, flip, 78), neck_y - 1, accent, 1)
            tail_x = 58 if not flip else 64
            canvas.rect(_x(canvas, flip, tail_x), neck_y + 3, _x(canvas, flip, tail_x + 6), neck_y + 16, cloth)
            canvas.line(_x(canvas, flip, tail_x + 1), neck_y + 12, _x(canvas, flip, tail_x + 5), neck_y + 12, accent, 1)
        else:
            cloth = (116, 180, 120, 255)
            accent = (228, 246, 220, 255)
            canvas.rect(_x(canvas, flip, 46), neck_y - 4, _x(canvas, flip, 82), neck_y + 3, cloth)
            canvas.line(_x(canvas, flip, 50), neck_y - 1, _x(canvas, flip, 78), neck_y - 1, accent, 1)
            tail_x = 55 if not flip else 73
            canvas.rect(_x(canvas, flip, tail_x), neck_y + 3, _x(canvas, flip, tail_x + 6), neck_y + 17, cloth)
            canvas.line(_x(canvas, flip, tail_x + 1), neck_y + 14, _x(canvas, flip, tail_x + 5), neck_y + 14, accent, 1)


class CrownRenderer(OutfitRenderer):
    outfit_id = "crown"
    label = "小皇冠"

    def draw(self, canvas, character_id, pose="idle", flip=False):
        metrics = _pose_metrics(character_id, pose)
        crown_y = metrics["head_y"] - (31 if not metrics["sleeping"] else 22)
        if character_id == "pig":
            gold = (255, 214, 108, 255)
            gem = (255, 154, 196, 255)
            canvas.polygon(
                _pts(
                    canvas,
                    flip,
                    [
                        (52, crown_y + 9),
                        (57, crown_y + 1),
                        (63, crown_y + 8),
                        (64, crown_y - 1),
                        (65, crown_y + 8),
                        (71, crown_y + 1),
                        (76, crown_y + 9),
                    ],
                ),
                gold,
            )
            canvas.rect(_x(canvas, flip, 52), crown_y + 8, _x(canvas, flip, 76), crown_y + 12, gold)
            canvas.circle(_x(canvas, flip, 64), crown_y + 5, 2, gem)
        else:
            gold = (246, 204, 74, 255)
            gem = (255, 106, 140, 255)
            canvas.polygon(
                _pts(
                    canvas,
                    flip,
                    [
                        (49, crown_y + 9),
                        (54, crown_y),
                        (61, crown_y + 7),
                        (64, crown_y - 2),
                        (67, crown_y + 7),
                        (74, crown_y),
                        (79, crown_y + 9),
                    ],
                ),
                gold,
            )
            canvas.rect(_x(canvas, flip, 49), crown_y + 8, _x(canvas, flip, 79), crown_y + 12, gold)
            canvas.circle(_x(canvas, flip, 64), crown_y + 5, 2, gem)


class StrawHatRenderer(OutfitRenderer):
    outfit_id = "straw_hat"
    label = "草帽"

    def draw(self, canvas, character_id, pose="idle", flip=False):
        metrics = _pose_metrics(character_id, pose)
        top_y = metrics["head_y"] - (27 if not metrics["sleeping"] else 18)
        if character_id == "pig":
            brim = (246, 212, 140, 255)
            top = (255, 229, 176, 255)
            ribbon = (255, 154, 196, 255)
            canvas.ellipse(_x(canvas, flip, 64), top_y + 12, 23, 6, brim)
            canvas.ellipse(_x(canvas, flip, 64), top_y + 7, 15, 8, top)
            canvas.rect(_x(canvas, flip, 51), top_y + 8, _x(canvas, flip, 77), top_y + 10, ribbon)
            canvas.circle(_x(canvas, flip, 76), top_y + 9, 3, ribbon)
        else:
            brim = (229, 196, 118, 255)
            top = (242, 216, 151, 255)
            ribbon = (199, 102, 114, 255)
            canvas.ellipse(_x(canvas, flip, 64), top_y + 12, 25, 6, brim)
            canvas.ellipse(_x(canvas, flip, 64), top_y + 6, 16, 9, top)
            canvas.rect(_x(canvas, flip, 50), top_y + 8, _x(canvas, flip, 78), top_y + 11, ribbon)


class OutfitFactory:
    _registry = {
        renderer.outfit_id: renderer
        for renderer in [
            NoOutfitRenderer(),
            GlassesRenderer(),
            DressRenderer(),
            BikiniRenderer(),
            BowTieRenderer(),
            ScarfRenderer(),
            CrownRenderer(),
            StrawHatRenderer(),
        ]
    }

    @classmethod
    def normalize_id(cls, outfit_id, character_id=None):
        renderer = cls._registry.get(outfit_id)
        if renderer and (character_id is None or renderer.supports(character_id)):
            return outfit_id
        return "none"

    @classmethod
    def create(cls, outfit_id, character_id=None):
        normalized = cls.normalize_id(outfit_id, character_id)
        return cls._registry[normalized]

    @classmethod
    def available_outfits(cls, character_id):
        return [
            renderer.definition(character_id)
            for renderer in cls._registry.values()
            if renderer.supports(character_id)
        ]


def default_character_outfits():
    return {"cat": "none", "pig": "none"}
