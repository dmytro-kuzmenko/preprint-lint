"""Common conference names and abbreviations."""

from .parser import normalize_title

ALIASES = {
    "neurips": (
        "nips",
        "advances in neural information processing systems",
        "neural information processing systems",
    ),
    "cvpr": (
        "conference on computer vision and pattern recognition",
        "computer vision and pattern recognition",
    ),
    "icml": ("international conference on machine learning",),
    "iclr": ("international conference on learning representations",),
    "corl": ("conference on robot learning",),
    "rss": ("robotics science and systems",),
    "icra": ("international conference on robotics and automation",),
    "iros": ("international conference on intelligent robots and systems",),
    "eccv": ("european conference on computer vision",),
    "iccv": ("international conference on computer vision",),
    "aaai": ("aaai conference on artificial intelligence",),
}


def normalize_venue(value: str) -> str:
    name = normalize_title(value)
    for code, aliases in ALIASES.items():
        if any(f" {alias} " in f" {name} " for alias in (code, *aliases)):
            return code
    return name
