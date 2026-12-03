import numpy as np
from tyg.perception.item_icons import IconCatalog, crosshair_crop, load_knowledge


def _icon(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = np.zeros((140, 140, 3), np.uint8)
    for _ in range(12):  # a few coloured blobs, distinct per seed
        x, y = rng.integers(10, 120, 2)
        img[y: y + 18, x: x + 18] = rng.integers(40, 255, 3)
    return img


def _frame_with(icon: np.ndarray, dx: int = 0, dy: int = 0) -> np.ndarray:
    f = np.full((1080, 1920, 3), 20, np.uint8)
    f[470 + dy: 610 + dy, 890 + dx: 1030 + dx] = icon
    return f


def test_an_item_hovered_once_is_recognised_from_its_picture():
    cat = IconCatalog()
    a, b = _icon(1), _icon(2)
    assert cat.learn("BOMB BALL", crosshair_crop(_frame_with(a)))
    assert cat.learn("RED PHONE", crosshair_crop(_frame_with(b)))
    assert not cat.learn("BOMB BALL", crosshair_crop(_frame_with(a)))  # same picture again: nothing new
    r = cat.recognize(crosshair_crop(_frame_with(a, 6, -5), (90, 90)))  # a few pixels off the crosshair
    assert r.name == "BOMB BALL" and r.score > 0.95


def test_an_unseen_item_is_unknown_and_must_be_hovered():
    cat = IconCatalog()
    cat.learn("BOMB BALL", crosshair_crop(_frame_with(_icon(1))))
    r = cat.recognize(crosshair_crop(_frame_with(_icon(3)), (90, 90)))
    assert r.name is None


def test_catalogue_round_trips_through_disk(tmp_path):
    cat = IconCatalog()
    cat.learn("SLINGSHOT", crosshair_crop(_frame_with(_icon(4))))
    cat.save(tmp_path / "icons.npz")
    again = IconCatalog.load(tmp_path / "icons.npz")
    assert again.recognize(crosshair_crop(_frame_with(_icon(4)), (90, 90))).name == "SLINGSHOT"


def test_knowledge_file_has_effects_for_known_items():
    k = load_knowledge()
    assert k["EMPTY FRAME"]["kind"] == "memento" and "x2" in k["EMPTY FRAME"]["effect"]
    assert k["BLOWFISH BALL"]["status"] == "CONFIRMED"
    assert all({"effect", "source", "status"} <= set(v) for v in k.values())
