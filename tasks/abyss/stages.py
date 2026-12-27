from dataclasses import dataclass

import cv2
import numpy as np

from module.base.button import ButtonWrapper, ClickButton
from module.base.utils import area_pad, color_similar, crop, rgb2luma
from module.ocr.ocr import Ocr
from tasks.forgotten_hall.keywords import ForgottenHallStage


@dataclass
class Stage:
    number: ForgottenHallStage
    stars: int
    enterable: bool
    selected: bool
    button: ClickButton


class StageNumberOcr(Ocr):
    # Both maps use white two-digit numbers. Scale glyph widths and gaps by
    # the height of the reference number, not by the map's scroll position.
    MIN_BRIGHTNESS = 155
    MAX_CHANNEL_SPREAD = 42
    HEIGHT_TOLERANCE = 2
    GLYPH_WIDTH = (0.18, 0.86)
    MAX_GAP = 0.55
    MIN_CONFIDENCE = 0.75
    # Retain the thin border around paired digits on the floating floor maps.
    DIGIT_MARGIN = 3

    def digit_pairs(self, image, heights):
        """Locate paired stage numerals of the same height and baseline.

        Args:
            image: Current stage selection map.
            heights: Reference heights of regular and locked floor numbers.

        Returns:
            list[tuple[int, int, int, int]]: Candidate two-digit boxes in screen coordinates.
        """
        area = self.button.search
        left, top, _, _ = area
        region = crop(image, area, copy=False)
        low, high = region.min(axis=2), region.max(axis=2)
        mask = ((low > self.MIN_BRIGHTNESS) & (high - low < self.MAX_CHANNEL_SPREAD)).astype(np.uint8)
        stats = cv2.connectedComponentsWithStats(mask)[2][1:]
        narrow, wide = self.GLYPH_WIDTH
        digits = [(x + left, y + top, w, h) for x, y, w, h, size in stats
                  if any(abs(h - height) <= self.HEIGHT_TOLERANCE for height in heights)
                  and h * narrow < w < h * wide and size > h * 2]
        return [(x, min(y, y2), x2 + w2, max(y + h, y2 + h2)) for x, y, w, h in digits
                for x2, y2, w2, h2 in digits
                if 0 <= x2 - x - w <= h * self.MAX_GAP and abs(y2 - y) <= self.HEIGHT_TOLERANCE]

    def read_numbers(self, image, boxes, maximum):
        """Recognize the candidate pairs in one recognition pass.

        Args:
            image: Current screenshot.
            boxes: Number regions in screen coordinates.
            maximum: Last valid floor for the selected activity.

        Returns:
            list[tuple[ForgottenHallStage, tuple[int, int, int, int]]]: Recognized stages and boxes.
        """
        if not boxes:
            return []
        images = [crop(image, area_pad(box, pad=-self.DIGIT_MARGIN)) for box in boxes]
        results = []
        for box, (value, score) in zip(boxes, self.ocr_multi_lines(images)):
            # A glint between the two glyphs can appear as a decimal point.
            if len(value) == 3 and value[1] == '.':
                value = value[::2]
            if len(value) != 2 or not value.isascii() or not value.isdigit():
                continue
            if score >= self.MIN_CONFIDENCE and 1 <= int(value) <= maximum:
                results.append((ForgottenHallStage.find(int(value)), box))
        return results


# Gold and gray cores sampled in the regular MoC, PF and APOCALYPTIC_SHADOW slot strips.
GOLD_CORE = (255, 197, 114)
GRAY_CORE = (241, 227, 255)
GOLD_UNDERLINE = (213, 174, 117)
STAR_SHAPE_MIN = 0.40  # Dim, translucent stars retain their silhouette while scrolling.
STAR_CELL_LEFT = 0.25  # Half-cell tolerance for the paired stage-layout star assets.
STAR_CELL_RIGHT = 0.50
# The central five-pixel square excludes the glint on the star tips.
STAR_CORE_SIZE = (5, 5)


def star_lit(core):
    """Classify the star core independently of the list's edge shading.

    Args:
        core: The center color patch of one star asset.

    Returns:
        bool or None: Lit, unlit, or an unrecognized star.
    """
    color = np.mean(core, axis=(0, 1))
    peak = color.max()
    if peak:
        normalized = (color * 255 / peak).astype(int)
        if color_similar(normalized, GOLD_CORE, threshold=58):
            return True
        if color_similar(normalized, GRAY_CORE, threshold=70):
            return False
    return None


def count_stars(image, box, icon, spacing):
    """Locate each ordinary star in its own cell and classify its center.

    Args:
        image: Current activity-home screenshot.
        box: Star-band area loaded from the matching floor number.
        icon: Star asset used for template matching.
        spacing: Offset between the first and second star assets.

    Returns:
        int or None: Number of lit stars, or None when the band is not clear.
    """
    patch = crop(image, box, copy=False)
    template = icon.matched_button.image_luma
    height, width = template.shape
    band_height, band_width = patch.shape[:2]
    if band_height < height or band_width < width:
        return None
    result = cv2.matchTemplate(rgb2luma(patch), template, cv2.TM_CCOEFF_NORMED)
    count = 0
    for slot in range(3):
        # Leave half a glyph of tolerance for the varying first digit's bearing.
        left = max(0, round(slot * spacing - width * STAR_CELL_LEFT))
        right = round(slot * spacing + width * STAR_CELL_RIGHT)
        cell = result[:, left:right]
        if not cell.size:
            return None
        _, score, _, (x, y) = cv2.minMaxLoc(cell)
        if score < STAR_SHAPE_MIN:
            return None
        center = (x + left + width // 2, y + height // 2)
        lit = star_lit(cv2.getRectSubPix(patch, STAR_CORE_SIZE, center))
        if lit is None:
            return None
        count += int(lit)
    return count


@dataclass
class FloatingLayout:
    """Locate stars and lock markers relative to the detected floor number."""

    number: ButtonWrapper
    band: ButtonWrapper
    first_star: ButtonWrapper
    second_star: ButtonWrapper
    locked_number: ButtonWrapper
    lock_field: ButtonWrapper
    lock: ButtonWrapper

    def field(self, box, number, related=None):
        """Keep the baseline when a different numeral has a different height.

        Args:
            box: OCR bounding box for the current floor number.
            number: Number asset used as the anchor.
            related: Paired asset, or None for the number's own click area.

        Returns:
            tuple[int, int, int, int]: Shifted area for the target asset.
        """
        left, _, _, bottom = box
        origin_left, _, _, origin_bottom = number.area
        number.load_offset((left - origin_left, bottom - origin_bottom))
        if related is None:
            return number.button
        related.load_offset(number)
        return related.button

    def stars(self, image, box):
        """Read the three ordinary star slots beside this stage number.

        Args:
            image: Current activity-home screenshot.
            box: OCR bounding box for the current floor number.

        Returns:
            int or None: Number of lit stars, or None when unclear.
        """
        area = self.field(box, self.number, self.band)
        spacing = self.second_star.area[0] - self.first_star.area[0]
        return count_stars(image, area, self.first_star, spacing)

    def locked(self, image, box):
        """Recognize the locked stage marker below the number.

        Args:
            image: Current activity-home screenshot.
            box: OCR bounding box for the current floor number.

        Returns:
            bool: True when the stage shows a lock marker.
        """
        area = self.field(box, self.locked_number, self.lock_field)
        return self.lock.match_template_luma(crop(image, area, copy=False), direct_match=True)


def floating_stages(image, area, maximum, layout):
    """Read accessible, locked and cleared stages anchored to moving digit pairs.

    Args:
        image: Current activity-home screenshot.
        area: OCR search asset for the activity's stage list.
        maximum: Highest valid stage number.
        layout: Number, star-band and lock assets from one frame.

    Returns:
        list[Stage]: Recognized stage records.
    """
    reader = StageNumberOcr(area)
    stages = []
    boxes = reader.digit_pairs(image, {layout.number.height, layout.locked_number.height})
    for number, box in reader.read_numbers(image, boxes, maximum):
        locked = layout.locked(image, box)
        stars = 0 if locked else layout.stars(image, box)
        if stars is not None:
            target = box if locked else layout.field(box, layout.number)
            button = ClickButton(box, button=target, name=number.name)
            stages.append(Stage(number, stars, not locked, False, button))
    return stages
