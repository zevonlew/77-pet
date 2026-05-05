import sys
from pathlib import Path


if getattr(sys, "frozen", False):
    PROJECT_ROOT = Path(sys.executable).resolve().parent
else:
    PROJECT_ROOT = Path(__file__).resolve().parents[1]
ASSET_DIR = PROJECT_ROOT / "assets" / "pet"
FOOD_ASSET_DIR = PROJECT_ROOT / "assets" / "food"
TRANSPARENT_COLOR = "#ff00ff"

WINDOW_WIDTH = 128
SPRITE_SIZE = 128
BUBBLE_HEIGHT = 28
WINDOW_HEIGHT = SPRITE_SIZE + BUBBLE_HEIGHT

TICK_MS = 80
MOUSE_IDLE_FOLLOW_SECONDS = 1.0
LONG_IDLE_SECONDS = 12.0
