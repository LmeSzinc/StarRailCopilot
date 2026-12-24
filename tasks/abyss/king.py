"""King stage recognition, preparation and settlement for Anomaly Arbitration."""
import cv2

from module.base.utils import area_offset, color_similar, crop, get_color, rgb2luma
from module.logger import logger
from tasks.abyss.assets import assets_abyss_arbitration as Board
from tasks.abyss.assets.assets_abyss_arena import FINAL_DEFEAT
from tasks.abyss.assets.assets_abyss_prep import PRESET_SELECTED, PRESET_TAB
from tasks.abyss.knight import MIN_FACE_CONTRAST
from tasks.abyss.preparation import AbyssPreparation, PresetError
from tasks.abyss.team import region, seat_loaded
from tasks.abyss.ui import click_matched
from tasks.base.assets.assets_base_page import BACK, CLOSE
from tasks.base.assets.assets_base_popup import POPUP_CANCEL, POPUP_CONFIRM

KING_DIFFICULTY_TOLERANCE = 20
KING_MEMBERS = (
    Board.KING_MEMBER_1, Board.KING_MEMBER_2, Board.KING_MEMBER_3, Board.KING_MEMBER_4,
)
KING_WHITE = (245, 245, 245)
KING_EFFECT_PIXELS = 500
KING_FIRST_EQUIPPED_TOLERANCE = 35
KING_FIRST_EQUIPPED_PIXELS = 300
# Empty edges have no white pixels. Highlighted edges have over 300 each.
KING_EDGE_PIXELS = 180
KING_EDGE_TOLERANCE = 40
KING_PICK_EDGES = (Board.KING_FIRST_TOP_EDGE, Board.KING_FIRST_LEFT_EDGE)
# The return label leaves more than half of the capsule target light.
KING_CAPSULE_WHITE = (230, 230, 230)
KING_CAPSULE_TOLERANCE = 40
KING_CAPSULE_PIXELS = 1800
KING_STAR_SIMILARITY = 0.85
KING_OBJECTIVE_ROWS = 3
KING_OBJECTIVE_PITCH = Board.KING_OBJECTIVE_SECOND_STAR.area[1] - Board.KING_OBJECTIVE_STAR.area[1]
KING_NOTICE_COMPETING = (
    FINAL_DEFEAT, Board.KING_RETURN, POPUP_CANCEL, POPUP_CONFIRM, CLOSE, BACK, Board.ARBITRATION_TEAM,
)


def handle_king_warning(ui):
    """Keep the direct challenge dialog away from generic confirmation handlers.

    Args:
        ui: Current login or activity screen.

    Returns:
        bool: True throughout the cancel cooldown.

    Pages:
        in: King warning
        out: board or closing warning
    """
    if ui.appear(Board.KING_WARNING):
        click_matched(ui, Board.KING_WARNING)
        return True
    return False


def king_notice(ui):
    """Recognize the single-layer King result by its three objective icons.

    Args:
        ui: Current challenge or login screen.

    Returns:
        ButtonWrapper | None: Notice close target, or None when absent.
    """
    image = ui.device.image
    search = Board.KING_NOTICE_STAR.search
    origin = None
    for row in range(KING_OBJECTIVE_ROWS):
        box = area_offset(search, (0, row * KING_OBJECTIVE_PITCH))
        patch = rgb2luma(crop(image, box, copy=False))
        peaks = (cv2.minMaxLoc(cv2.matchTemplate(patch, star.image_luma, cv2.TM_CCOEFF_NORMED))
                 for star in Board.KING_OBJECTIVE_STAR.buttons)
        _, score, _, point = max(peaks, key=lambda peak: peak[1])
        if score < KING_STAR_SIMILARITY or (origin is not None and point != origin):
            return None
        origin = point

    Board.KING_RETURN.clear_offset()
    if any(ui.appear(button) for button in KING_NOTICE_COMPETING):
        return None
    if any(ui.image_color_count(area, KING_CAPSULE_WHITE, threshold=KING_CAPSULE_TOLERANCE,
                                count=KING_CAPSULE_PIXELS)
           for area in (Board.KING_LEFT_CAPSULE.area, Board.KING_RETURN.button)):
        return None
    Board.KING_NOTICE_STAR.clear_offset()
    return Board.KING_NOTICE_STAR


def king_result(ui):
    """Recognize either the double-button or single-layer King settlement.

    Args:
        ui: Current challenge or login screen.

    Returns:
        ButtonWrapper | None: Recognized King return action, or None.
    """
    if (ui.appear(Board.KING_RETURN) and ui.match_template_luma(Board.KING_OBJECTIVE_STAR)
            and all(ui.image_color_count(area, KING_CAPSULE_WHITE, threshold=KING_CAPSULE_TOLERANCE,
                                         count=KING_CAPSULE_PIXELS)
                    for area in (region(Board.KING_LEFT_CAPSULE, Board.KING_RETURN).area,
                                 Board.KING_RETURN.button))
            and not ui.appear(POPUP_CANCEL) and not ui.appear(POPUP_CONFIRM)):
        return Board.KING_RETURN
    return king_notice(ui)


class KingMixin:
    """Normal-difficulty King stage checks and preparation."""

    def _king_detail(self, emblem, core):
        """Both emblems remain visible behind the team drawer."""
        if not (self.appear(Board.ARBITRATION_TEAM) and self.appear(CLOSE)
                and not self.appear(BACK) and not self.appear(PRESET_TAB) and not self.appear(PRESET_SELECTED)
                and self.match_template_luma(emblem)):
            return False
        area = region(core, emblem).area
        return color_similar(get_color(self.device.image, area), core.color, threshold=KING_DIFFICULTY_TOLERANCE)

    def king_normal(self):
        """Recognize a normal King with the drawer closed."""
        return self._king_detail(Board.KING_NORMAL, Board.KING_NORMAL_CORE)

    def king_extreme(self):
        """Recognize an extreme King with the drawer closed."""
        return self._king_detail(Board.KING_EXTREME, Board.KING_EXTREME_CORE)

    def king_team_ready(self):
        """Check all four seats relative to the matched normal emblem."""
        if not self.king_normal():
            return False
        return all(seat_loaded(self.image_crop(region(seat, Board.KING_NORMAL).area), MIN_FACE_CONTRAST)
                   for seat in KING_MEMBERS)

    def king_effect_ready(self):
        """Require the equipped icon and reject a visible empty slot."""
        if not self.king_normal():
            return False
        effect = region(Board.KING_EFFECT, Board.KING_NORMAL).area
        return (self.image_color_count(effect, KING_WHITE, count=KING_EFFECT_PIXELS)
                and not self.appear(Board.KING_QUADRANT_EMPTY))

    def king_quadrant(self):
        """The Equip capsule alone also matches Start on King detail."""
        return (self.match_template_luma(Board.KING_QUADRANT)
                and self.appear(Board.ARBITRATION_TEAM) and self.appear(Board.KING_EQUIP))

    def king_first_selected(self):
        """Both edges turn white only after selecting the first card."""
        return all(self.image_color_count(edge.area, KING_WHITE, threshold=KING_EDGE_TOLERANCE,
                                          count=KING_EDGE_PIXELS)
                   for edge in KING_PICK_EDGES)

    def king_first_equipped(self):
        """The filled wheel and gold ribbon distinguish equipped from highlighted."""
        return (self.king_first_selected()
                and self.image_color_count(Board.KING_QUADRANT_WHEEL.area, KING_WHITE, count=KING_EFFECT_PIXELS)
                and self.image_color_count(Board.KING_FIRST_EQUIPPED.area, Board.KING_FIRST_EQUIPPED.color,
                                           threshold=KING_FIRST_EQUIPPED_TOLERANCE,
                                           count=KING_FIRST_EQUIPPED_PIXELS))

    def open_king(self, budget):
        """Open normal-difficulty King without switching away from extreme difficulty.

        Args:
            budget: Remaining weekly task time.

        Returns:
            bool: True when normal King is open.

        Pages:
            in: board
            out: normal King
        """
        self.interval_clear(Board.KING_CARD)
        for _ in budget.frames(self, 30):
            if handle_king_warning(self):
                return False
            if self.king_extreme() or self.appear(POPUP_CANCEL) or self.appear(POPUP_CONFIRM):
                return False
            if self.king_normal():
                return True
            if self.on_home() and self.appear_then_click(Board.KING_CARD, interval=2):
                continue

    def select_king_team(self, preset, budget):
        """Select a King preset without imposing the Knight overlap restriction.

        Args:
            preset: Independent King lineup number.
            budget: Remaining weekly task time.

        Returns:
            bool: True when the King preset is applied and returned to King detail.

        Pages:
            in: normal King
            out: King after closing the preset drawer
        """
        logger.info(f'Select King preset {preset}')
        self.interval_clear([Board.KING_MEMBER_1, BACK])
        prep = AbyssPreparation(self, budget)
        for _ in budget.frames(self, 20):
            if handle_king_warning(self):
                return False
            if self.appear(POPUP_CANCEL) or self.appear(POPUP_CONFIRM):
                logger.warning('Unexpected confirmation popup while opening King team')
                return False
            if self.appear(PRESET_SELECTED) or self.appear(PRESET_TAB):
                break
            if self.king_normal():
                click_matched(self, region(Board.KING_MEMBER_1, Board.KING_NORMAL))
        try:
            prep.select_preset(preset)
        except PresetError as error:
            logger.warning(str(error))
            return False
        for _ in budget.frames(self, 20):
            if handle_king_warning(self):
                return False
            if self.appear(POPUP_CANCEL) or self.appear(POPUP_CONFIRM):
                logger.warning('Unexpected confirmation popup while saving King team')
                return False
            if self.appear(PRESET_SELECTED) or self.appear(PRESET_TAB):
                self.appear_then_click(BACK, interval=2)
                continue
            if self.king_normal() and self.king_team_ready():
                return True

    def equip_king_effect(self, budget):
        """Fill an empty King quadrant socket with the first available effect.

        Args:
            budget: Remaining weekly task time.

        Returns:
            bool: True when normal King has both team and effect ready.

        Pages:
            in: normal King
            out: normal King with an equipped effect
        """
        self.interval_clear([Board.KING_QUADRANT_EMPTY, Board.KING_FIRST_PICK, Board.KING_EQUIP])
        for _ in budget.frames(self, 30):
            if handle_king_warning(self) or self.appear(POPUP_CANCEL) or self.appear(POPUP_CONFIRM):
                return False
            if self.king_normal():
                if not self.king_team_ready():
                    continue
                if self.king_effect_ready():
                    return True
                self.appear_then_click(Board.KING_QUADRANT_EMPTY, interval=2)
                continue
            if not self.king_quadrant():
                continue
            if self.king_first_equipped():
                self.handle_back()
            elif self.king_first_selected():
                click_matched(self, Board.KING_EQUIP)
            else:
                self.appear_then_click(Board.KING_FIRST_PICK, interval=2)

    def prepare_king(self, preset, budget):
        """Choose a King team on normal difficulty and retain the equipped effect.

        Args:
            preset: Saved King lineup, independent of the Knights.
            budget: Remaining weekly task time.

        Returns:
            bool: True when normal King has the requested team and an equipped effect.

        Pages:
            in: board
            out: normal King with team and effect
        """
        logger.info(f'Prepare King with preset {preset}')
        if not self.open_king(budget):
            return False
        if not self.select_king_team(preset, budget):
            return False
        return self.equip_king_effect(budget)
