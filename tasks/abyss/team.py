"""Read each team's seats relative to its currently visible row."""
from dataclasses import dataclass

import cv2
import numpy as np

from module.base.button import ButtonWrapper, ClickButton
from module.base.utils import area_offset, color_mask, crop, rgb2luma
from tasks.abyss.assets.assets_abyss_prep import EMPTY_MEMBER

FOCUS_WHITE = (238, 238, 238)
FOCUS_THRESHOLD = 50
FOCUS_COVERAGE = 0.8
PORTRAIT_MATCH = 0.85
# During entry the node badges can render before the portraits. The flat
# background has almost no contrast, even compared with dimmed team members.
MIN_PORTRAIT_CONTRAST = 8


def region(asset, anchor):
    """Snapshot a related button so matching the next row cannot move this one.

    Args:
        asset: Related asset from the same source frame as ``anchor``.
        anchor: Matched row anchor carrying the current offset.

    Returns:
        ClickButton: Static click button at the anchored position.
    """
    asset.load_offset(anchor)
    return ClickButton(asset.button, name=asset.name)


def similarity(first, second):
    """Compare the same portrait with different active-row lighting.

    Args:
        first: Previously saved portrait crop.
        second: Current portrait crop.

    Returns:
        float: Normalized cross-correlation similarity score.
    """
    return cv2.matchTemplate(first, second, cv2.TM_CCOEFF_NORMED)[0, 0]


def has_focus(image, area):
    """Read the continuous white edge along the long side of the focus region.

    Args:
        image: Current editor screenshot.
        area: Focus marker area loaded from the row anchor.

    Returns:
        bool: True when the row has the active focus highlight.
    """
    mask = color_mask(crop(image, area, copy=False), FOCUS_WHITE, threshold=FOCUS_THRESHOLD)
    axis = 0 if mask.shape[0] > mask.shape[1] else 1
    return np.count_nonzero(mask, axis=axis).max() >= mask.shape[axis] * FOCUS_COVERAGE


def seat_loaded(patch, contrast=MIN_PORTRAIT_CONTRAST):
    """Reject flat placeholders and the plus sign of a vacant seat.

    Args:
        patch: One cropped portrait seat.
        contrast: Minimum luma standard deviation for this layout.

    Returns:
        bool: True for a loaded, occupied seat.
    """
    return (rgb2luma(patch).std() >= contrast
            and not EMPTY_MEMBER.match_template_luma(patch, direct_match=True))


@dataclass
class TeamRow:
    index: int
    badge: ClickButton
    members: tuple
    maze_buff: ClickButton | None
    focused: bool
    portrait_areas: tuple

    def seat_crops(self, image):
        """Crop the full circles for comparison with the larger preset portraits.

        Args:
            image: Current editor screenshot.

        Returns:
            tuple: Full portraits in seat order.
        """
        return tuple(crop(image, area) for area in self.portrait_areas)

    def portraits(self, image):
        """Return the visible portraits only after ruling out a vacant seat.

        Args:
            image: Current editor screenshot.

        Returns:
            tuple or None: Portrait crops, or None when a seat is empty.
        """
        portraits = []
        for seat in self.members:
            patch = crop(image, seat.area)
            if not seat_loaded(patch):
                return None
            portraits.append(patch)
        return tuple(portraits)


@dataclass
class TeamLayout:
    origin: ButtonWrapper
    badges: tuple
    members: tuple
    focus: ButtonWrapper
    maze_buff: ButtonWrapper | None = None
    repeated: bool = False

    def anchors(self, image):
        """Find the numbered nodes, or the repeated preview arrows in a boss editor.

        Args:
            image: Current editor screenshot.

        Returns:
            list[ClickButton]: Matched node anchors ordered from top to bottom.
        """
        if self.repeated:
            self.badges[0].clear_offset()
            matches = self.badges[0].match_multi_template(image)
            return sorted(matches, key=lambda b: b.area[1]) if len(matches) == 2 else []
        matches = []
        for badge in self.badges:
            if not badge.match_template_luma(image):
                return []
            matches.append(ClickButton(badge.button, name=badge.name))
        return matches

    def rows(self, image):
        """Register each seat and its focus region to this frame's node badge.

        Args:
            image: Current editor screenshot.

        Returns:
            list[TeamRow]: Rows from exactly this layout's positive anchors.
        """
        rows = []
        for number, badge in enumerate(self.anchors(image), 1):
            self.origin.load_offset(np.subtract(badge.area[:2], self.origin.area[:2]))
            seats = tuple(region(asset, self.origin) for asset in self.members)
            areas = tuple(area_offset(asset.search, self.origin.button_offset) for asset in self.members)
            focus = region(self.focus, self.origin)
            socket = region(self.maze_buff, self.origin) if self.maze_buff else None
            target = seats[0] if self.repeated else badge
            rows.append(TeamRow(number, target, seats, socket, has_focus(image, focus.area), areas))
        return rows


def team_matches(saved, row, image):
    """Verify that each saved seat still contains the assigned character.

    Args:
        saved: Portrait crops captured immediately after assignment.
        row: Current team row with asset-relative portrait areas.
        image: Current editor screenshot.

    Returns:
        bool: True when every portrait matches the saved lineup.
    """
    current = row.portraits(image)
    return current is not None and len(saved) == len(current) and all(
        similarity(a, b) >= PORTRAIT_MATCH for a, b in zip(saved, current))
