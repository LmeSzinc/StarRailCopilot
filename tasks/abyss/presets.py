"""Read numbered presets even when the player has renamed every team."""
from dataclasses import dataclass

import cv2
import numpy as np

from module.base.button import ClickButton
from module.base.utils import color_similar, crop, get_color, rgb2luma
from module.ui.scroll import Scroll
from tasks.abyss.assets.assets_abyss_editor import (
    PRESET_ACTIVE, PRESET_EMPTY_SEAT, PRESET_MEMBER_1, PRESET_MEMBER_2, PRESET_MEMBER_3, PRESET_MEMBER_4,
    PRESET_ROW, PRESET_ROW_DIM, PRESET_SCROLL,
)
from tasks.abyss.team import region, similarity

MEMBERS = (PRESET_MEMBER_1, PRESET_MEMBER_2, PRESET_MEMBER_3, PRESET_MEMBER_4)
# Inside the card, gold and purple rarity stripes score above 0.92 in luma.
# The closest unrelated edge scores below 0.87.
ROW_MATCH = 0.90
PRESET_MATCH = 0.90
# Empty rarity backgrounds reach 8.61. Dimmed preset faces can be as low as 11.28.
MIN_PRESET_CONTRAST = 10
# A 48 px card face spans 25-29 px in Starward Mode and 28-31 px in
# regular and Knight seats. The weakest replay match scores 0.747.
SEAT_WIDTHS = (25, 26, 27, 28, 29, 30, 31)
SEAT_MATCH = 0.72
# Neutral gray sampled along the unobstructed PRESET_SCROLL thumb.
PRESET_THUMB = (183, 180, 192)


@dataclass(eq=False)
class PresetRow:
    """A visible preset, including empty slots that still occupy a list position."""

    members: tuple
    button: ClickButton
    active: bool
    has_vacancy: bool

    @property
    def loaded(self):
        """Check that all four portraits have rendered over the rarity backgrounds."""
        return all(rgb2luma(face).std() >= MIN_PRESET_CONTRAST for face in self.members)


def preset_rows(image):
    """Find each visible card and read its four faces and active badge.

    Args:
        image: Current editor screenshot in RGB order.

    Returns:
        list[PresetRow]: Visible preset cards ordered from top to bottom.
    """
    # Search only inside the card. Luma preserves the stripe on both gold
    # and purple portraits, including the dimmed active preset.
    anchors = set()
    for marker in (PRESET_ROW, PRESET_ROW_DIM):
        search = rgb2luma(crop(image, marker.search, copy=False))
        scores = cv2.matchTemplate(search, marker.matched_button.image_luma, cv2.TM_CCOEFF_NORMED)
        left, top = marker.search[:2]
        anchors.update((left + x, top + y) for y, x in np.argwhere(scores >= ROW_MATCH))
    rows = []
    last = None
    for x, y in sorted(anchors, key=lambda point: point[1]):
        if last is not None and y - last < PRESET_ROW.height:
            continue
        last = y
        PRESET_ROW.load_offset(np.subtract((x, y), PRESET_ROW.area[:2]))
        seats = [region(member, PRESET_ROW) for member in MEMBERS]
        # A scrolled-out card can still expose its bottom border above the
        # first usable portrait row. Do not number or tap the tab bar.
        if seats[0].area[1] < PRESET_SCROLL.area[1] or seats[0].area[3] > PRESET_SCROLL.area[3]:
            continue
        members = tuple(crop(image, seat.area) for seat in seats)
        badge = region(PRESET_ACTIVE, PRESET_ROW)
        active = color_similar(get_color(image, badge.area), PRESET_ACTIVE.color, threshold=35)
        # Keep an incomplete card in the list so the next preset retains its number.
        strip = region(PRESET_EMPTY_SEAT, PRESET_ROW)
        empty = PRESET_EMPTY_SEAT.match_template_luma(crop(image, strip.area, copy=False), direct_match=True)
        rows.append(PresetRow(members, seats[0], active, empty))
    PRESET_ROW.clear_offset()
    return rows


def member_in_seat(member, seat):
    """Locate a preset face in a smaller circular portrait with variable framing.

    Args:
        member: Preset face.
        seat: Team editor portrait.

    Returns:
        bool: Whether this character occupies the seat.
    """
    if member is None or seat is None or not member.size or not seat.size:
        return False
    if member.shape == seat.shape:
        return similarity(member, seat) >= PRESET_MATCH
    member_height, member_width = member.shape[:2]
    seat_height, seat_width = seat.shape[:2]
    for width in SEAT_WIDTHS:
        height = round(width * member_height / member_width)
        if height > seat_height or width > seat_width:
            continue
        face = cv2.resize(member, (width, height), interpolation=cv2.INTER_AREA)
        if cv2.matchTemplate(seat, face, cv2.TM_CCOEFF_NORMED).max() >= SEAT_MATCH:
            return True
    return False


def preset_matches(preset_members, seat_crops):
    """Check every character in order, including the last seat.

    Args:
        preset_members: Four faces on the saved preset card.
        seat_crops: Corresponding portraits from the team editor.

    Returns:
        bool: True only for the complete ordered lineup.
    """
    if preset_members is None or seat_crops is None:
        return False
    return len(preset_members) == len(seat_crops) == len(MEMBERS) and all(
        member_in_seat(member, seat) for member, seat in zip(preset_members, seat_crops))


def shared_member(first, second):
    """Recognize a common face across two preset cards with different lighting.

    Args:
        first: Member crops from the first preset.
        second: Member crops from another preset or occupied seats.

    Returns:
        bool: True when any character portrait appears in both presets.
    """
    return any(member_in_seat(a, b) for a in first for b in second)


def same_preset(first, second):
    """Verify all four faces when numbering rows across a page boundary.

    Args:
        first: Previously numbered preset row.
        second: Current visible preset row.

    Returns:
        bool: True when all four seats match.
    """
    return all(similarity(a, b) >= PRESET_MATCH
               for a, b in zip(first.members, second.members))


def after_scroll(previous, visible):
    """Assign ordinals only when overlapping rows give one unambiguous offset.

    Args:
        previous: Rows and ordinals from the preceding page.
        visible: Rows on the current page.

    Returns:
        dict[int, PresetRow]: Numbered visible rows, or an empty dict if ambiguous.
    """
    offsets = set()
    for index, row in enumerate(visible):
        for ordinal, old in previous.items():
            if same_preset(row, old):
                offsets.add(ordinal - index)
    if len(offsets) == 1:
        return dict(enumerate(visible, offsets.pop()))
    return {}


def stationary_page(previous, visible):
    """Recover unmoved cards even if a toast hides the top of the scroll thumb.

    Args:
        previous: Most recent reliable ordinal mapping.
        visible: Currently visible cards.

    Returns:
        dict: Verified cards in their previous positions, or an empty mapping.
    """
    by_area = {row.button.area: number for number, row in previous.items()}
    page = {}
    for row in visible:
        number = by_area.get(row.button.area)
        if number is None or not same_preset(previous[number], row):
            return {}
        page[number] = row
    return page


class PresetScroll(Scroll):
    """Bound stock scrolling even when the thumb stays visible but cannot move."""

    def __init__(self, budget):
        super().__init__(PRESET_SCROLL, color=PRESET_THUMB, name='PresetScroll')
        self.budget = budget
        self.deadline = None
        self.reliable_length = 0
        self.top_page = {}

    def obscured(self, at_top):
        """Check for a shortened thumb relative to the last visible top edge.

        Args:
            at_top: Whether the current thumb touches the top edge.

        Returns:
            bool: A possible occlusion, subject to independent card verification.
        """
        if at_top:
            self.reliable_length = self.length
        return self.length < self.reliable_length

    def set(self, position, main, **kwargs):
        """Stop a stalled drag without changing the framework's scroll timers.

        Args:
            position: Fraction of the track to reach.
            main: Editor displaying the preset drawer.
            **kwargs: Scroll options for the current gesture.

        Returns:
            int: Number of drags performed.
        """
        self.deadline = self.budget.limited(6)
        try:
            return super().set(position, main, **kwargs)
        finally:
            self.deadline = None

    def cal_position(self, main):
        """Check the movement deadline whenever the scroll controller reads a new frame.

        Args:
            main: Editor displaying the preset drawer.

        Returns:
            float: Current normalized scroll position.

        Raises:
            AbyssTimeout: If scrolling stalls or the run budget expires.
        """
        if self.deadline is not None:
            self.deadline.check()
        return super().cal_position(main)
