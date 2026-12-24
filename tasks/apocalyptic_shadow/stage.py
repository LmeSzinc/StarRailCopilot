import cv2
import numpy as np

from module.base.button import ClickButton
from module.base.utils import area_size, color_mask, color_similar, crop, get_color
from module.logger import logger
from tasks.abyss.assets import assets_abyss_editor as Editor, assets_abyss_prep as Prep
from tasks.abyss.assets.assets_abyss_arena import APOCALYPTIC_SHADOW_INTRO_DIFFICULTY, CHALLENGE_EXIT_SETTINGS
from tasks.abyss.assets.assets_abyss_guide import APOCALYPTIC_SHADOW_DETAIL
from tasks.abyss.assets.assets_abyss_rewards import APOCALYPTIC_SHADOW_REWARD_GIFT
from tasks.abyss.assets.assets_abyss_stage import APOCALYPTIC_SHADOW_STAR
from tasks.abyss.stages import GOLD_UNDERLINE, Stage, StageNumberOcr, count_stars
from tasks.abyss.team import TeamLayout
from tasks.abyss.ui import AbyssUI, click_matched
from tasks.apocalyptic_shadow.assets.assets_apocalyptic_shadow_entry import (
    BOSS_CARD_ARROW, BOSS_DEFEATED, BOSS_DETAIL_GO, BOSS_UNDEFEATED, LINEUP_WARNING_PANEL,
)
from tasks.apocalyptic_shadow.assets.assets_apocalyptic_shadow_stage import (
    APOCALYPTIC_SHADOW_HOME, DIFFICULTY_LINE_1, DIFFICULTY_LINE_2, DIFFICULTY_LINE_3, DIFFICULTY_LINE_4,
    DIFFICULTY_STARS_1, DIFFICULTY_STARS_2, DIFFICULTY_STARS_3, DIFFICULTY_STARS_4,
    OCR_DIFFICULTY_1, OCR_DIFFICULTY_2, OCR_DIFFICULTY_3, OCR_DIFFICULTY_4,
)
from tasks.base.assets.assets_base_page import BACK
from tasks.base.assets.assets_base_popup import POPUP_CANCEL
from tasks.dungeon.keywords import KEYWORDS_DUNGEON_NAV


TABS = (
    (OCR_DIFFICULTY_1, DIFFICULTY_STARS_1, DIFFICULTY_LINE_1),
    (OCR_DIFFICULTY_2, DIFFICULTY_STARS_2, DIFFICULTY_LINE_2),
    (OCR_DIFFICULTY_3, DIFFICULTY_STARS_3, DIFFICULTY_LINE_3),
    (OCR_DIFFICULTY_4, DIFFICULTY_STARS_4, DIFFICULTY_LINE_4),
)

CARD_SIMILARITY = 0.88
TICK_COLOR_TOLERANCE = 13
# The highlighted score warning wraps differently in the two supported languages.
WARNING_RED = (235, 77, 61)
WARNING_RED_TOLERANCE = 45
WARNING_RED_PIXELS = 150
UNDERLINE_TOLERANCE = 55
# Adjacent stars share the outer column in the difficulty tab.
STAR_OVERLAP = 1


def lineup_warning(ui):
    """Protect saved teams when a notice highlights the loss of node scores.

    Args:
        ui: Current login or stage selection screen.

    Returns:
        bool: True when the lineup reset warning popup is displayed.
    """
    # Both languages highlight lost scores in #eb4d3d. The text can wrap.
    return (ui.appear(POPUP_CANCEL) and ui.match_template_luma(LINEUP_WARNING_PANEL)
            and not ui.match_template_luma(CHALLENGE_EXIT_SETTINGS)
            and ui.image_color_count(LINEUP_WARNING_PANEL.button, color=WARNING_RED,
                                     threshold=WARNING_RED_TOLERANCE, count=WARNING_RED_PIXELS))


def saved_card(image):
    """Find the first unfinished card or replay a retained lineup.

    Args:
        image: Selected difficulty with two regular or three Starward cards.

    Returns:
        ClickButton | None: Target node card button, or None when layout is unclear.
    """
    # A previous appear() may have matched a different card. Multi-match
    # computes its own offsets; start from the regular first card every time.
    BOSS_CARD_ARROW.clear_offset()
    first = BOSS_CARD_ARROW.buttons[0].area
    cards = sorted(BOSS_CARD_ARROW.match_multi_template(image, similarity=CARD_SIMILARITY),
                   key=lambda card: card.area[0])
    if len(cards) not in (2, 3):
        return None
    # Two remaining cards of a partially obscured Starward row sit half a card
    # away from the regular layout. Never reinterpret those as regular nodes.
    if len(cards) == 2 and abs(cards[0].area[0] - first[0]) > area_size(first)[0]:
        return None
    pending = None
    for card in cards:
        BOSS_DEFEATED.load_offset(np.subtract(card.area[:2], first[:2]))
        area = BOSS_DEFEATED.button
        color = get_color(image, area)
        marker = crop(image, area, copy=False)
        if (BOSS_DEFEATED.match_template_luma(marker, direct_match=True)
                and color_similar(color, BOSS_DEFEATED.color, threshold=TICK_COLOR_TOLERANCE)):
            continue
        if (BOSS_UNDEFEATED.match_template_luma(marker, direct_match=True)
                and color_similar(color, BOSS_UNDEFEATED.color, threshold=TICK_COLOR_TOLERANCE)):
            if pending is None:
                pending = card
            continue
        return None
    return pending or cards[0]


class ApocalypticShadow(AbyssUI):
    reward_gift = APOCALYPTIC_SHADOW_REWARD_GIFT
    nav = KEYWORDS_DUNGEON_NAV.Apocalyptic_Shadow
    detail = APOCALYPTIC_SHADOW_DETAIL
    storage = 'ApocalypticShadow'
    total = 12
    intro = APOCALYPTIC_SHADOW_INTRO_DIFFICULTY
    regular_editor = TeamLayout(
        Editor.REGULAR_MODE_APOCALYPTIC_SHADOW_NODE, (Prep.APOCALYPTIC_SHADOW_BOSS_PREVIEW,),
        (Editor.REGULAR_MODE_APOCALYPTIC_SHADOW_MEMBER_1, Editor.REGULAR_MODE_APOCALYPTIC_SHADOW_MEMBER_2,
         Editor.REGULAR_MODE_APOCALYPTIC_SHADOW_MEMBER_3, Editor.REGULAR_MODE_APOCALYPTIC_SHADOW_MEMBER_4),
        Editor.REGULAR_MODE_APOCALYPTIC_SHADOW_FOCUS, Editor.REGULAR_MODE_APOCALYPTIC_SHADOW_MAZE_BUFF, repeated=True,
    )
    starward_editor = TeamLayout(
        Editor.STARWARD_MODE_NODE, (Prep.STARWARD_ROW_1, Prep.STARWARD_ROW_2, Prep.STARWARD_ROW_3),
        (Editor.STARWARD_MODE_MEMBER_1, Editor.STARWARD_MODE_MEMBER_2,
         Editor.STARWARD_MODE_MEMBER_3, Editor.STARWARD_MODE_MEMBER_4),
        Editor.STARWARD_MODE_FOCUS, Editor.STARWARD_MODE_MAZE_BUFF,
    )

    home = APOCALYPTIC_SHADOW_HOME

    def handle_recovery(self, ui):
        """Cancel an Apocalyptic Shadow lineup-reset warning during login recovery.

        Args:
            ui: Login recovery controller.

        Returns:
            bool: True when the lineup-reset warning was recognized.
        """
        if lineup_warning(ui):
            click_matched(ui, POPUP_CANCEL)
            return True
        return False

    def handle_leave(self):
        """Cancel a score reset or close a saved lineup's details.

        Pages:
            in: lineup warning or node details
            out: current panel or its parent
        """
        if lineup_warning(self):
            click_matched(self, POPUP_CANCEL)
            return True
        if self.appear(BOSS_DETAIL_GO):
            self.appear_then_click(BACK, interval=2)
            return True
        return False

    def start_selected(self, budget, entered):
        """Use the retained lineup for a scored node and refuse a lineup reset.

        Args:
            budget: Shared task deadline.
            entered: Check for the introduction, arena or combat.

        Pages:
            in: selected difficulty
            out: team editor or active challenge
        """
        logger.info('Start selected Apocalyptic Shadow stage')
        self.interval_clear([
            POPUP_CANCEL, Prep.APOCALYPTIC_SHADOW_EDIT_TEAM, Prep.APOCALYPTIC_SHADOW_CHALLENGE,
        ])
        cancelled = False
        for _ in budget.frames(self, 30):
            if lineup_warning(self):
                if click_matched(self, POPUP_CANCEL):
                    logger.info('Kept the recorded lineup and node scores. Configured presets were skipped.')
                    cancelled = True
                continue
            if entered() or self.team_rows():
                return
            if self.on_home():
                if cancelled or self.appear(BOSS_CARD_ARROW):
                    break
                if self.appear_then_click(Prep.APOCALYPTIC_SHADOW_EDIT_TEAM, interval=2):
                    continue
                self.appear_then_click(Prep.APOCALYPTIC_SHADOW_CHALLENGE, interval=2)
        self.enter_saved_node(budget, entered)

    def enter_saved_node(self, budget, entered):
        """Open an existing node with the lineup saved on its challenge card.

        Args:
            budget: Remaining entry time.
            entered: Positive destination check.

        Pages:
            in: selected difficulty with node cards
            out: recognized arena intro, arena or combat
        """
        logger.info('Enter saved Apocalyptic Shadow node')
        self.interval_clear([BOSS_DETAIL_GO, BOSS_CARD_ARROW])
        for _ in budget.frames(self, 30):
            if entered():
                return
            if self.appear_then_click(BOSS_DETAIL_GO, interval=3):
                continue
            if self.interval_is_reached(BOSS_CARD_ARROW, interval=3) and self.on_home():
                card = saved_card(self.device.image)
                if card:
                    self.device.click(card)
                    self.interval_reset(BOSS_CARD_ARROW, interval=3)

    @staticmethod
    def stage_reader(image):
        """Read all four difficulty tabs and identify the gold selected underline.

        Args:
            image: Challenge overview with a selected difficulty.

        Returns:
            list[Stage]: Recognized difficulty tabs, or empty list when ambiguous.
        """
        reader = StageNumberOcr(OCR_DIFFICULTY_1)
        boxes = [button.area for button, _, _ in TABS]
        stages = []
        for number, box in reader.read_numbers(image, boxes, len(TABS)):
            button, star_row, line = TABS[number.id - 1]
            if box != button.area:
                continue
            spacing = APOCALYPTIC_SHADOW_STAR.width - STAR_OVERLAP
            stars = count_stars(image, star_row.area, APOCALYPTIC_SHADOW_STAR, spacing)
            patch = crop(image, line.area, copy=False)
            selected = cv2.countNonZero(color_mask(patch, GOLD_UNDERLINE, threshold=UNDERLINE_TOLERANCE))
            if stars is not None:
                stages.append(Stage(number, stars, True, selected >= line.width, ClickButton(box, name=number.name)))
        return stages if sum(stage.selected for stage in stages) == 1 else []
