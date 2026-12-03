import numpy as np
from tyg.perception.glyphs import GlyphLibrary
from tyg.perception.tooltip import BOX_TOP_Y, TITLE_X, TooltipReader, title_glyphs, title_key, tooltip_present


def synthetic(shift: int = 0, with_box: bool = True) -> np.ndarray:
    f = np.full((1080, 1920, 3), 90, np.uint8)  # mid-grey "scene"
    if with_box:
        top = BOX_TOP_Y + shift
        f[top: top + 45, TITLE_X[0] - 7: TITLE_X[0] + 300] = 0
        x = TITLE_X[0] + 5
        for w in (6, 3, 8):  # three white "glyphs" on the title line
            f[top + 14: top + 30, x: x + w] = 255
            x += w + 4
    return f


def test_box_detection_and_absence():
    assert tooltip_present(synthetic())
    assert not tooltip_present(synthetic(with_box=False))
    assert title_glyphs(synthetic(with_box=False)) == []


def test_one_pixel_box_shift_gives_identical_title():
    a, b = synthetic(0), synthetic(-1)
    assert len(title_glyphs(a)) == 3
    assert title_key(a) == title_key(b)


def test_reader_reports_not_ok_without_box():
    t = TooltipReader(GlyphLibrary()).read(synthetic(with_box=False))
    assert not t.present and not t.ok


def test_item_panel_suffix_needs_confident_last_word():
    import numpy as np
    from tyg.perception.glyphs import Glyph, GlyphLibrary
    from tyg.perception.item_panel import ItemPanelReader

    def bm(seed):
        return np.random.default_rng(seed).random((20, 8)) > 0.5

    lib = GlyphLibrary()
    for ch, seed in zip("BALX", range(4), strict=True):
        lib.add(ch, bm(seed))
    r = ItemPanelReader(lib, suffix="BALL")
    word = [Glyph(0, 7, bm(3), 0), Glyph(20, 27, bm(0), 15), Glyph(30, 37, bm(1), 5),
            Glyph(40, 47, bm(2), 5), Glyph(50, 57, bm(2), 5)]
    assert r._suffix_ok(word)                       # "X BALL"
    word[1] = Glyph(20, 27, bm(0), 5)               # "XBALL": suffix is not its own word
    assert not r._suffix_ok(word)
    word[1] = Glyph(20, 27, bm(9), 15)              # unknown first letter of the suffix
    assert not r._suffix_ok(word)


def test_yellow_number_tile_is_part_of_the_title():
    import numpy as np
    from tyg.perception.tooltip import yellow_text_mask

    px = np.array([[[40, 200, 240], [255, 255, 255], [30, 40, 220]]], np.uint8)  # yellow, white, red (BGR)
    assert yellow_text_mask(px).tolist() == [[True, False, False]]
