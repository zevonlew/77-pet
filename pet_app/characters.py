import random
from abc import ABC
from dataclasses import dataclass


@dataclass(frozen=True)
class CharacterTheme:
    menu_bg: str
    menu_fg: str
    menu_active_bg: str
    menu_active_fg: str
    menu_select: str
    bubble_fill: str
    bubble_outline: str
    bubble_text: str


class CharacterBehavior(ABC):
    character_id = "cat"
    label = "小猫"
    default_name = "77"
    theme = CharacterTheme(
        menu_bg="#fff4df",
        menu_fg="#4f3128",
        menu_active_bg="#f7c98b",
        menu_active_fg="#3a211b",
        menu_select="#d9802e",
        bubble_fill="#fff7df",
        bubble_outline="#8d5d47",
        bubble_text="#5b3b33",
    )
    drag_messages = ("放这里也行", "我会自己走", "收到")
    cheer_messages = ("开心", "喵！", "再摸一下")
    click_messages = (
        "别戳啦",
        "在呢",
        "摸到了",
        "今天也要加油",
        "我在巡逻",
        "有吃的吗",
        "收到",
        "再摸一下",
        "你叫我？",
        "我很乖",
    )
    compliment_messages = (
        "你今天有一种很可靠的气场",
        "认真做事的你很闪闪发光",
        "你已经很棒了，慢慢来也没关系",
        "我刚刚巡逻过了，你是今天最可爱的人",
        "你的努力我都看见啦",
        "你处理事情的样子很让人安心",
        "今天的你也很值得被喜欢",
        "你身上有一种把事情变好的能力",
        "休息一下也没关系，你已经做了很多",
        "你是我的骄傲主人",
        "你不只是厉害，还很温柔",
        "和你待在一起，桌面都变亮了",
    )
    think_of_you_messages = (
        "你的宝儿可能想你了哦",
        "你的宝儿可能在等你摸摸头",
        "你的宝儿偷偷想你一下",
    )
    fun_event_texts = {
        "groom": "洗脸",
        "stretch": "伸懒腰",
        "inspect_mouse": "盯住你",
        "tiny_patrol": "巡逻",
        "daydream": "发呆中",
        "tail_chase": "转圈圈",
        "hide": "躲一下",
        "keyboard_guard": "守键盘",
        "sniff_food": "闻闻",
    }
    hungry_texts = {
        3: "{pet_name} 饿扁了",
        2: "{pet_name} 有点饿",
        1: "{pet_name} 想吃点东西",
    }
    thirsty_texts = {
        3: "{pet_name} 渴坏了",
        2: "{pet_name} 好渴，想喝水",
        1: "{pet_name} 想喝点水",
    }
    typing_message = "陪你写字"
    sound_message = "喵"
    surprise_message = "隐藏彩蛋：夸夸风暴启动！你把我点成小星星啦"
    rift_enter_message = "？"
    rift_exit_message = "晕乎乎"
    memo_ack_message = "收到"
    outing_invite_text = "{pet_name} 吃饱啦，想去外面找朋友玩一会儿，可以吗？"
    outing_depart_text = "好耶，那我出去找朋友玩一会儿。"
    outing_declined_text = "那我今天先不去了，有一点点失望。"
    outing_return_text = "我回来啦。"
    food_full_text = "{pet_name} 吃饱啦，下次吃吧。"
    drink_full_text = "{pet_name} 喝饱啦，下次再喝吧。"
    level_up_text = "{pet_name} 升到 Lv.{level} 啦！"
    food_keys = ("fish", "riceball", "milk", "cookie", "chili", "coffee", "water")

    def startup_text(self, pet_name):
        return f"{pet_name} 来了"

    def rename_text(self, pet_name):
        return f"我叫 {pet_name}"

    def random_drag_text(self):
        return random.choice(self.drag_messages)

    def random_cheer_text(self):
        return random.choice(self.cheer_messages)

    def random_click_text(self):
        return random.choice(self.click_messages)

    def random_compliment_text(self):
        return random.choice(self.compliment_messages)

    def random_think_of_you_text(self):
        return random.choice(self.think_of_you_messages)

    def fun_event_text(self, name):
        if name == "compliment":
            return self.random_compliment_text()
        return self.fun_event_texts.get(name, name)

    def hungry_text(self, level, pet_name):
        return self.hungry_texts[level].format(pet_name=pet_name)

    def thirsty_text(self, level, pet_name):
        return self.thirsty_texts[level].format(pet_name=pet_name)

    def switch_text(self, pet_name):
        return self.startup_text(pet_name)

    def outing_invite(self, pet_name):
        return self.outing_invite_text.format(pet_name=pet_name)

    def outing_depart(self, pet_name):
        return self.outing_depart_text.format(pet_name=pet_name)

    def outing_declined(self, pet_name):
        return self.outing_declined_text.format(pet_name=pet_name)

    def outing_return(self, pet_name):
        return self.outing_return_text.format(pet_name=pet_name)

    def full_food(self, pet_name):
        return self.food_full_text.format(pet_name=pet_name)

    def full_drink(self, pet_name):
        return self.drink_full_text.format(pet_name=pet_name)

    def level_up(self, pet_name, level):
        return self.level_up_text.format(pet_name=pet_name, level=level)


class CatBehavior(CharacterBehavior):
    character_id = "cat"
    label = "小猫"
    default_name = "77"


class PinkPigBehavior(CharacterBehavior):
    character_id = "pig"
    label = "小粉猪"
    default_name = "猪猪"
    theme = CharacterTheme(
        menu_bg="#ffe9f2",
        menu_fg="#6a3748",
        menu_active_bg="#ffbfd8",
        menu_active_fg="#4f2032",
        menu_select="#de6f9a",
        bubble_fill="#fff1f7",
        bubble_outline="#d684a1",
        bubble_text="#6f3b4f",
    )
    drag_messages = ("这边软乎乎的", "放这里晒太阳", "哼唧，收到")
    cheer_messages = ("哼唧！", "开心到打滚", "再摸一下鼻子")
    click_messages = (
        "不要一直戳我肚皮啦",
        "哼唧，我在",
        "摸到小猪啦",
        "今天也一起加油",
        "我在慢慢巡逻",
        "有零食吗",
        "收到啦",
        "再摸一下",
        "你在叫我吗",
        "我超乖的",
    )
    compliment_messages = (
        "你今天也很有能量，我都想跟着哼哼两声",
        "你一认真起来，连小猪都觉得安心",
        "慢一点也没关系，你还是很厉害",
        "我刚刚偷偷观察了一下，你今天还是很棒",
        "你的努力不是白费的，我都记着呢",
        "和你待在一起，连空气都软乎乎的",
    )
    think_of_you_messages = (
        "小粉猪刚刚想你啦",
        "我在等你摸摸鼻子",
        "我偷偷在桌角想你一下",
    )
    typing_message = "陪你写字，我在边上哼唧"
    sound_message = "哼唧"
    surprise_message = "隐藏彩蛋：粉粉夸夸风暴启动！你把我点到冒小爱心啦"
    memo_ack_message = "哼唧，记下了"
    outing_invite_text = "{pet_name} 吃饱饱啦，想去外面找朋友玩一小会儿，可以嘛？"
    outing_depart_text = "好耶，我出去找朋友玩一会儿，很快就回来。"
    outing_declined_text = "那我先不出去啦，哼唧，有一点点小失落。"
    outing_return_text = "我回来啦，外面玩得可开心了。"
    food_full_text = "{pet_name} 已经吃饱饱啦，下次再吃。"
    drink_full_text = "{pet_name} 已经喝饱啦，下次再喝。"
    level_up_text = "{pet_name} 升级成 Lv.{level} 啦，哼唧！"
    hungry_texts = {
        3: "{pet_name} 饿得想拱饭盆了",
        2: "{pet_name} 有点饿，想找点吃的",
        1: "{pet_name} 想嚼点东西",
    }
    thirsty_texts = {
        3: "{pet_name} 渴得想吨吨喝水",
        2: "{pet_name} 有点渴，想喝水",
        1: "{pet_name} 想抿一口水",
    }
    food_keys = ("corn", "pumpkin", "soy_milk", "apple", "oats", "water")

    def switch_text(self, pet_name):
        return f"{pet_name} 过来陪你啦"


class CharacterFactory:
    _registry = {
        CatBehavior.character_id: CatBehavior,
        PinkPigBehavior.character_id: PinkPigBehavior,
    }

    @classmethod
    def normalize_id(cls, character_id):
        return character_id if character_id in cls._registry else CatBehavior.character_id

    @classmethod
    def create(cls, character_id):
        normalized = cls.normalize_id(character_id)
        return cls._registry[normalized]()

    @classmethod
    def all_characters(cls):
        return [builder() for builder in cls._registry.values()]


def default_character_names():
    return {
        character.character_id: character.default_name
        for character in CharacterFactory.all_characters()
    }
