import re

from module.base.button import ClickButton
from module.base.timer import Timer
from module.exception import RequestHumanTakeover
from module.logger import logger
from module.ocr.ocr import DigitCounter
from tasks.dungeon.assets.assets_dungeon_nav import DIVERGENT_UNIVERSE_CLICK
from tasks.dungeon.assets.assets_dungeon_ui_rogue import DIVERGENT_UNIVERSE_LOADED
from tasks.dungeon.keywords import KEYWORDS_DUNGEON_TAB
from tasks.dungeon.ui.ui import DungeonUI
from tasks.divergent.assets.assets_divergent_entry import *
from tasks.divergent.assets.assets_divergent_ui import DU_HUB_INTERACT
from tasks.divergent.ui import (
    DivergentUI, OcrDivergent, TEXT_CONTINUE, TEXT_PERIODIC_OPERATION, TEXT_STANDARD_OPERATION, TEXT_UNFINISHED)
from tasks.rogue.assets.assets_rogue_weekly import REWARD_CLOSE

TEXT_TEAM = '队伍'
REGEX_TEAM = re.compile(r'队伍(\d+)$')
TEXT_TEAM_ENABLED = '已启用'


class DivergentEntry(DungeonUI, DivergentUI):
    # Whether difficulty and team are set at current launch page
    _du_prepared = False
    # Texts in mode select page at the last screenshot
    _du_mode_texts = None

    def du_goto_main(self):
        """
        Pages:
            in: Any
            out: DU_START, main page of Divergent Universe
        """
        logger.hr('DU goto main', level=1)
        self.device.screenshot()
        if self.match_template_luma(DU_START):
            return
        if not self.match_template_luma(DU_HUB_INTERACT):
            self.dungeon_tab_goto(KEYWORDS_DUNGEON_TAB.Simulated_Universe)
        for _ in self.loop():
            if self.match_template_luma(DU_START):
                logger.info('At DU main')
                break
            if self.match_template_luma(DU_HUB_INTERACT, interval=3):
                self.device.click(DU_HUB_INTERACT)
                continue
            if self.match_template_luma(DIVERGENT_UNIVERSE_LOADED, interval=3):
                self.device.click(DU_PARTICIPATE)
                continue
            if self.appear_then_click(DIVERGENT_UNIVERSE_CLICK, interval=2):
                continue
            if self.appear_then_click(REWARD_CLOSE, interval=2):
                continue
            if self.handle_popup_confirm():
                continue
            if self.handle_du_blank_close(self.du_bottom()):
                continue

    def du_exit_main(self):
        """
        Pages:
            in: DU_START
            out: page_main, at the hub outside Divergent Universe
        """
        logger.info('DU exit main')
        self.interval_clear(DU_START)
        for _ in self.loop(timeout=30):
            if self.is_in_main():
                logger.info('DU exited')
                break
            if self.match_template_luma(DU_START, interval=3):
                self.device.click(DU_MAIN_CLOSE)
                continue
            if self.handle_popup_confirm():
                continue
        else:
            logger.warning('DU exit main timeout')

    def du_get_weekly_point(self):
        """
        Returns:
            int: Weekly point, or -1 if failed to OCR

        Pages:
            in: DU_START
        """
        ocr = DigitCounter(OCR_DU_WEEKLY_POINT)
        current, _, total = ocr.ocr_single_line(self.device.image)
        if total <= 0:
            logger.warning('Failed to OCR DU weekly point')
            return -1
        logger.attr('DivergentWeeklyPoint', f'{current}/{total}')
        self.config.stored.DivergentUniverse.set(current, total)
        return current

    def handle_du_mode_select(self):
        """
        Mode select page, continue progress or start a new run.
        Periodic Operation can be cleared once a week, it starts with equations so it's faster.

        Returns:
            bool: If clicked
        """
        if not self.interval_is_reached(DU_MODE_STANDARD, interval=3):
            return False
        ocr = OcrDivergent(OCR_DU_MODE)
        results = ocr.detect_and_ocr(self.device.image)
        # Texts slide in when entering this page, wait until they are stable
        texts = [r.ocr_text for r in results]
        if texts != self._du_mode_texts or self.du_find_text(results, TEXT_PERIODIC_OPERATION) is None:
            self._du_mode_texts = texts
            return False

        button = self.du_find_text(results, TEXT_CONTINUE)
        if button is not None:
            logger.info('DU continue progress')
        else:
            mode = TEXT_STANDARD_OPERATION
            if self.config.DivergentUniverse_Mode == 'periodic':
                if self.du_find_text(results, TEXT_UNFINISHED) is not None:
                    mode = TEXT_PERIODIC_OPERATION
                else:
                    logger.info('Periodic Operation is finished this week')
            # Name of the mode, not "周期演算未完成"
            results = [r for r in results if mode in r.ocr_text and TEXT_UNFINISHED not in r.ocr_text]
            if not results:
                return False
            button = self.du_find_text(results, mode)
            logger.info(f'DU start {mode}')
            self._du_prepared = False

        self.device.click(button)
        self.interval_reset(DU_MODE_STANDARD, interval=3)
        self._du_mode_texts = None
        return True

    def _du_team_set(self, index: int):
        """
        Args:
            index: 1 to 12, index of preset team

        Returns:
            bool: If success

        Pages:
            in: DU_LAUNCH
            out: DU_LAUNCH, with team panel opened
        """
        logger.info(f'DU team set: {index}')
        ocr = OcrDivergent(OCR_DU_TEAM)
        name = f'{TEXT_TEAM}{index}'
        swipe = 0
        interval = Timer(2, count=4)
        for _ in self.loop(timeout=40):
            results = ocr.detect_and_ocr(self.device.image)
            # Favourite team has a star before its name, "★队伍1"
            rows = [r for r in results if REGEX_TEAM.search(r.ocr_text)]
            if not rows:
                # Team panel not opened or at character list
                if not interval.reached():
                    continue
                if any(r.ocr_text.endswith('编队') for r in results):
                    self.device.click(DU_TEAM_PRESET_TAB)
                else:
                    self.device.click(DU_SLOT_1)
                interval.reset()
                continue
            row = None
            for r in rows:
                if int(REGEX_TEAM.search(r.ocr_text).group(1)) == index:
                    row = r
            if row is None:
                if swipe >= 6:
                    logger.error(f'Preset team {index} not found')
                    return False
                if interval.reached():
                    if min(int(REGEX_TEAM.search(r.ocr_text).group(1)) for r in rows) > index:
                        self.device.swipe((245, 260), (245, 560), duration=(0.3, 0.4))
                    else:
                        self.device.swipe((245, 560), (245, 260), duration=(0.3, 0.4))
                    swipe += 1
                    interval.reset()
                continue
            y = (row.box[1] + row.box[3]) / 2
            enabled = [r for r in results if TEXT_TEAM_ENABLED in r.ocr_text
                       and abs((r.box[1] + r.box[3]) / 2 - y) < 30]
            if enabled:
                logger.info(f'Team {index} enabled')
                return True
            if interval.reached():
                # Click characters below team name
                x1, y1, x2, y2 = row.box
                self.device.click(ClickButton((x1 + 60, y2 + 30, x1 + 300, y2 + 90), name=name))
                interval.reset()
        logger.warning('DU team set timeout')
        return False

    def handle_du_launch(self):
        """
        Difficulty select page, set difficulty, team, and launch

        Returns:
            bool: If clicked
        """
        if not self._du_prepared:
            difficulty = self.config.DivergentUniverse_Difficulty
            logger.info(f'DU set difficulty {difficulty}')
            button = globals()[f'DU_DIFFICULTY_{difficulty}']
            self.device.click(button)
            self.device.sleep(1)
            self.device.screenshot()
            team = self.config.DivergentUniverse_Team
            if team > 0:
                if not self._du_team_set(team):
                    logger.critical(f'Failed to set preset team {team} in Divergent Universe, '
                                    f'please check if the team exists')
                    raise RequestHumanTakeover
            self._du_prepared = True
            self.interval_clear(DU_LAUNCH)
            return True

        if self.match_template_luma(DU_LAUNCH, interval=3):
            self.device.click(DU_LAUNCH)
            return True
        return False
