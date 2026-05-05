import time


class HungerMeter:
    def __init__(self):
        self.hunger = 24.0
        self.last_update = time.time()

    def update(self):
        now = time.time()
        elapsed = now - self.last_update
        self.last_update = now
        self.hunger = min(100.0, self.hunger + elapsed / 18.0)

    def feed(self, amount=38.0):
        self.hunger = max(0.0, self.hunger - amount)

    @property
    def is_full(self):
        return self.hunger <= 8

    @property
    def speed_factor(self):
        return max(0.38, 1.0 - self.hunger * 0.0062)

    @property
    def fullness_percent(self):
        return round(100 - self.hunger)

    @property
    def is_very_hungry(self):
        return self.hunger >= 78

    @property
    def label(self):
        if self.hunger < 25:
            return "很饱"
        if self.hunger < 55:
            return "还好"
        if self.hunger < 78:
            return "有点饿"
        return "饿扁了"


class ThirstMeter:
    def __init__(self):
        self.thirst = 18.0
        self.last_update = time.time()

    def update(self):
        now = time.time()
        elapsed = now - self.last_update
        self.last_update = now
        self.thirst = min(100.0, self.thirst + elapsed / 14.0)

    def drink(self, amount=44.0):
        self.thirst = max(0.0, self.thirst - amount)

    @property
    def is_full(self):
        return self.thirst <= 8

    @property
    def speed_factor(self):
        return max(0.45, 1.0 - self.thirst * 0.0056)

    @property
    def hydration_percent(self):
        return round(100 - self.thirst)

    @property
    def is_very_thirsty(self):
        return self.thirst >= 76

    @property
    def label(self):
        if self.thirst < 24:
            return "不渴"
        if self.thirst < 52:
            return "还好"
        if self.thirst < 76:
            return "有点渴"
        return "渴坏了"
