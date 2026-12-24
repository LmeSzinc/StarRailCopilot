from dataclasses import dataclass, field

import cv2

from module.base.timer import Timer
from module.base.utils import color_mask, crop
from module.logger import logger
from tasks.abyss.assets.assets_abyss_editor import PRESET_MEMBER_1
from tasks.abyss.assets.assets_abyss_prep import (
    MAZE_BUFF_EMPTY, MAZE_BUFF_EQUIPPED, MAZE_BUFF_EQUIP_FRAME, MAZE_BUFF_FIRST_CHECK, MAZE_BUFF_FIRST_CORNER,
    PRESET_SELECTED, PRESET_TAB,
)
from tasks.abyss.assets.assets_abyss_stage import STAGE_ENTRY_FRAME
from tasks.abyss.presets import PresetScroll, after_scroll, preset_rows, shared_member
from tasks.abyss.team import team_matches
from tasks.abyss.ui import click_matched
from tasks.base.assets.assets_base_page import BACK, CLOSE
from tasks.base.assets.assets_base_popup import POPUP_CANCEL, POPUP_CONFIRM


class PresetError(ValueError):
    """A saved lineup cannot be applied safely."""


PRESET_MISSING_FRAMES = 3
EQUIPPED_WHITE = (245, 245, 245)
EQUIPPED_WHITE_THRESHOLD = 40
EQUIPPED_WHITE_RATIO = 0.5
# A selected corner has 168 white pixels in both effect drawers. Its background animates.
FIRST_BORDER_PIXELS = 100


def socket_empty(image, socket):
    """Recognize the plus on a vacant socket within this team's frame.

    Args:
        image: Current editor screenshot.
        socket: Socket asset positioned from the node anchor.

    Returns:
        bool: True when the socket displays an empty plus icon.
    """
    return MAZE_BUFF_EMPTY.match_template_luma(crop(image, socket.area, copy=False), direct_match=True)


def socket_equipped(image, socket):
    """Recognize the circular rim or white medal face of an equipped MazeBuff.

    Args:
        image: Current editor screenshot.
        socket: Socket asset positioned from the node anchor.

    Returns:
        bool: True when a MazeBuff is already equipped in this socket.
    """
    patch = crop(image, socket.area, copy=False)
    if MAZE_BUFF_EQUIPPED.match_template_luma(patch, direct_match=True):
        return True
    white = color_mask(patch, EQUIPPED_WHITE, threshold=EQUIPPED_WHITE_THRESHOLD)
    return cv2.countNonZero(white) > white.size * EQUIPPED_WHITE_RATIO


@dataclass(eq=False)
class Assignment:
    preset: tuple
    seats: tuple


@dataclass
class PresetSearch:
    """Consecutive observations for one preset selection or assignment."""

    lost_overlap: Timer = field(default_factory=lambda: Timer(2, count=4))
    missing: int = 0


class AbyssPreparation:
    """Shared two- and three-node editor for the three activities."""

    drawer_open_on_entry = False

    def __init__(self, scene, budget):
        self.ui = scene
        self.budget = budget
        self.scroll = PresetScroll(budget)

    def editor_rows(self):
        """Read the current rows before focusing or applying a preset.

        Returns:
            list: Available teams.
        """
        return self.ui.team_rows()

    def focus(self, node):
        """Open the requested node's preset tab using its own focus outline.

        Pages:
            in: team editor
            out: preset list with this node focused

        Args:
            node: One-based node number to focus.
        """
        logger.info(f'Focus team node {node}')
        self.ui.interval_clear(PRESET_TAB)
        opened_tab = False
        for _ in self.budget.frames(self.ui, 20):
            rows = self.editor_rows()
            if len(rows) < node:
                continue
            row = rows[node - 1]
            if row.focused:
                if self.ui.appear(PRESET_SELECTED):
                    return
                if self.ui.appear(PRESET_TAB):
                    if self.ui.appear_then_click(PRESET_TAB, interval=2):
                        opened_tab = True
                    continue
                # Neither tab may be visible during the drawer animation.
                if opened_tab or self.drawer_open_on_entry:
                    continue
            if self.ui.appear(PRESET_TAB) or self.ui.appear(PRESET_SELECTED):
                if click_matched(self.ui, row.badge):
                    continue
            elif click_matched(self.ui, row.badge if row.portraits(self.ui.device.image) else row.members[0]):
                continue

    def preset_page(self, image, previous):
        """Recognize the visible cards and report the drawer state.

        Args:
            image: Current editor screenshot in RGB order.
            previous: Cards from the preceding page, used to number overlaps.

        Returns:
            tuple: Known ordinal cards, scroll availability, and top position.
        """
        if self.ui.appear(PRESET_SELECTED):
            visible = preset_rows(image)
            # Reject the whole frame so a loading card cannot shift ordinals.
            if visible and all(row.has_vacancy or row.loaded for row in visible):
                draggable = self.scroll.appear(self.ui) and self.scroll.is_draggable(self.ui)
                at_top = draggable and self.scroll.at_top(self.ui)
                if at_top:
                    return dict(enumerate(visible, 1)), True, True
                if previous:
                    return after_scroll(previous, visible), draggable, False
                if draggable:
                    return {}, True, False
                return dict(enumerate(visible, 1)), False, True
        return {}, False, False

    def _find_preset(self, image, ordinal, previous, search):
        """Advance the drawer by at most one page, retaining its overlapping cards.

        Args:
            image: Current editor screenshot in RGB order.
            ordinal: One-based preset index to locate.
            previous: Cards from the preceding page.
            search: Overlap timer and consecutive misses for this request.

        Returns:
            tuple[PresetRow | None, dict]: Target row if visible, and updated overlap cache.
        """
        page, draggable, top = self.preset_page(image, previous)
        lost_overlap = search.lost_overlap
        if page:
            lost_overlap.clear()
        elif previous and draggable:
            if not lost_overlap.started():
                lost_overlap.start()
            elif lost_overlap.reached():
                logger.warning('Preset scroll lost overlap, rewinding to top')
                lost_overlap.clear()
                previous = {}
        # A click highlight can hide a card for one frame at the end of the list.
        if page and ordinal > max(page) and (not draggable or self.scroll.at_bottom(self.ui)):
            search.missing += 1
            if search.missing >= PRESET_MISSING_FRAMES:
                raise PresetError(f'Preset {ordinal} is not available')
            return None, previous
        search.missing = 0
        if draggable and not top and not previous:
            self.scroll.set_top(self.ui)
            return None, previous
        if ordinal in page:
            if page[ordinal].has_vacancy:
                raise PresetError(f'Preset {ordinal} has an empty slot, keeping the current lineup')
            return page[ordinal], previous
        if page and ordinal > max(page):
            self.scroll.next_page(self.ui, page=0.5)
            return None, page
        if page and ordinal < min(page) and draggable:
            self.scroll.set_top(self.ui)
            return None, {}
        return None, previous

    def select_preset(self, ordinal):
        """Choose one team without changing any other row.

        Args:
            ordinal: One-based index in the player's list of saved presets.

        Returns:
            bool: True when the requested preset is active.

        Pages:
            in: character selection or preset drawer
            out: preset drawer with the requested preset active
        """
        logger.info(f'Select preset {ordinal}')
        self.ui.interval_clear([PRESET_TAB, PRESET_MEMBER_1])
        previous = {}
        search = PresetSearch()
        for image in self.budget.frames(self.ui, 35):
            if self.ui.appear(PRESET_SELECTED):
                target, previous = self._find_preset(image, ordinal, previous, search)
                if target:
                    if target.active:
                        return True
                    click_matched(self.ui, target.button)
                continue
            search.missing = 0
            if self.ui.appear_then_click(PRESET_TAB, interval=2):
                continue

    def assign(self, node, ordinal, assigned, protected=()):
        """Select a preset and verify the focused team and previously assigned seats.

        Args:
            node: One-based node number currently focused.
            ordinal: One-based preset number to apply.
            assigned: Previously verified node assignments.
            protected: Other teams already occupying editor seats.

        Returns:
            Assignment: Verified preset portraits and assigned team seats.

        Pages:
            in: focused preset drawer
            out: assigned team in the drawer
        """
        logger.info(f'Assign preset {ordinal} to node {node}')
        self.ui.interval_clear(PRESET_MEMBER_1)
        previous = {}
        search = PresetSearch()
        for image in self.budget.frames(self.ui, 40):
            teams = self.editor_rows()
            if len(teams) < node or not teams[node - 1].focused:
                search.missing = 0
                continue
            choice, previous = self._find_preset(image, ordinal, previous, search)
            if choice is None:
                continue
            if (any(shared_member(choice.members, old.preset) for old in assigned)
                    or any(shared_member(choice.members, faces) for faces in protected)):
                raise PresetError(f'Preset {ordinal} repeats a character at node {node}')
            if choice.active:
                seats = teams[node - 1].portraits(self.ui.device.image)
                if seats and self.verified(assigned, teams):
                    return Assignment(choice.members, seats)
                continue
            if click_matched(self.ui, choice.button):
                continue

    def verified(self, assigned, teams):
        """Compare every previously assigned node to its saved portraits.

        Args:
            assigned: Saved assignments from earlier nodes.
            teams: Current positively recognized team rows.

        Returns:
            bool: True when all previously assigned nodes remain intact.
        """
        return all(team_matches(old.seats, row, self.ui.device.image) for old, row in zip(assigned, teams))

    def first_effect_selected(self):
        """Check the bright outline independently of the animated effect background.

        Returns:
            bool: True when the first effect slot is highlighted.
        """
        return (self.ui.match_template_luma(MAZE_BUFF_FIRST_CHECK)
                and self.ui.image_color_count(MAZE_BUFF_FIRST_CHECK.button, color=EQUIPPED_WHITE,
                                              threshold=EQUIPPED_WHITE_THRESHOLD, count=FIRST_BORDER_PIXELS))

    def on_effect_page(self):
        """Distinguish the effect drawer from a team editor with the same button edge.

        Returns:
            bool: True when the MazeBuff selection drawer is open.
        """
        return (self.ui.appear(MAZE_BUFF_EQUIP_FRAME)
                and (self.first_effect_selected() or self.ui.appear(MAZE_BUFF_FIRST_CORNER)))

    def effect(self, node):
        """Fill the first option only for a positively empty effect socket.

        Pages:
            in: team editor
            out: team editor with an equipped effect

        Args:
            node: One-based node whose socket may be filled.
        """
        logger.info(f'Check MazeBuff socket for node {node}')
        self.ui.interval_clear([MAZE_BUFF_EQUIP_FRAME, MAZE_BUFF_FIRST_CORNER])
        for image in self.budget.frames(self.ui, 23):
            rows = self.ui.team_rows()
            if len(rows) >= node:
                socket = rows[node - 1].maze_buff
                if socket is None or socket_equipped(image, socket):
                    return
                if socket_empty(image, socket) and click_matched(self.ui, socket):
                    continue
            if self.ui.appear(MAZE_BUFF_EQUIP_FRAME):
                if self.first_effect_selected():
                    click_matched(self.ui, MAZE_BUFF_EQUIP_FRAME)
                    continue
                if self.ui.appear_then_click(MAZE_BUFF_FIRST_CORNER, interval=2):
                    continue

    def prepare(self, presets):
        """Assign and verify all requested teams before permitting entry.

        Pages:
            in: team editor with all node rows visible
            out: verified team editor

        Args:
            presets: One-based preset numbers for the requested node rows.

        Returns:
            bool: True when all teams and effects are verified.
        """
        if len(presets) not in (2, 3) or any(not 1 <= n <= 12 for n in presets):
            raise ValueError('Invalid team preset')
        assigned = []
        for node, ordinal in enumerate(presets, 1):
            self.focus(node)
            assigned.append(self.assign(node, ordinal, assigned))
            logger.info(f'Node {node} verified with preset {ordinal}')
        for node in range(1, len(presets) + 1):
            self.effect(node)
        for _ in self.budget.frames(self.ui, 12):
            rows = self.ui.team_rows()
            if len(rows) == len(assigned) and self.verified(assigned, rows):
                return True

    def leave(self):
        """Return to the normal world through the recognized editor and activity home.

        Pages:
            in: editor or selected stage
            out: page_main

        Returns:
            bool: True when back on page_main.
        """
        logger.info('Leave team preparation')
        self.ui.interval_clear([BACK, CLOSE, POPUP_CANCEL])
        closing_effect = False
        for _ in self.budget.frames(self.ui, 30):
            if self.ui.in_world():
                return True
            if closing_effect and self.ui.appear(POPUP_CONFIRM) and self.ui.appear(POPUP_CANCEL):
                click_matched(self.ui, POPUP_CANCEL)
                continue
            if self.on_effect_page():
                if self.ui.appear_then_click(CLOSE, interval=2):
                    closing_effect = True
                continue
            if self.ui.team_rows() or self.ui.appear(STAGE_ENTRY_FRAME):
                closing_effect = False
                self.ui.handle_back()
                continue
            if self.ui.handle_leave():
                continue
            if self.ui.on_home() and self.ui.appear_then_click(CLOSE, interval=2):
                continue
