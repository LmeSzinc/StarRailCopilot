from dataclasses import dataclass
from datetime import date

from module.config.utils import get_server_next_monday_update
from module.logger import logger
from module.ocr.ocr import DigitCounter
from tasks.abyss.assets.assets_abyss_guide import (
    GUIDE_PRISMATIC_STAR_EMPTY, GUIDE_PRISMATIC_STAR_LIT, OCR_GUIDE_STARS,
)
from tasks.base.page import page_guide
from tasks.dungeon.keywords import KEYWORDS_DUNGEON_TAB
from tasks.dungeon.ui.nav import DungeonUINav
from tasks.forgotten_hall.assets.assets_forgotten_hall_ui import TELEPORT


@dataclass(frozen=True)
class AbyssProgress:
    week_end: date
    stars: int
    total: int
    prismatic_star: bool

    def should_skip(self, team3):
        """Only pursue a missing Prismatic Star with a third team.

        Args:
            team3 (int): Third preset number, or zero to disable Starward Mode.
        """
        return self.stars == self.total and (self.prismatic_star or not team3)

    def record(self):
        """Expire the retry limit on Monday or as soon as either score changes."""
        return dict(period=self.week_end.isoformat(), stars=self.stars, total=self.total,
                    prismatic_star=self.prismatic_star)

    def display(self):
        """Format regular and Prismatic Stars for the dashboard."""
        return f'{self.stars}/{self.total}, {int(self.prismatic_star)}/1'


class AbyssGuide(DungeonUINav):
    def select_entry(self, switch, state):
        """Select a guide tab or nav row, returning False if locked or absent.

        Args:
            switch (Switch): Guide tab or nav switch.
            state: Target keyword state.

        Returns:
            bool: If the target state appeared.

        Pages:
            in: page_guide
            out: page_guide with the requested entry selected on success
        """
        row = switch.get_data(state)
        self.interval_clear(row['click_button'])
        for _ in self.loop(timeout=10):
            if self.appear(row['check_button']):
                return True
            self.appear_then_click(row['click_button'], interval=2)
        logger.warning(f'Guide entry unavailable: {state}')
        return False

    def open_guide(self):
        """Open the tab without entering a challenge.

        Returns:
            bool: If the Treasures Lightward tab is open.

        Pages:
            in: Any
            out: page_guide, Treasures_Lightward
        """
        logger.info('Open Treasures Lightward guide')
        self.ui_ensure(page_guide)
        return self.select_entry(self.dungeon_tab, KEYWORDS_DUNGEON_TAB.Treasures_Lightward)

    def read_mode(self):
        """Read both scores only after the selected activity's panel has loaded.

        Returns:
            AbyssProgress | None: Confirmed scores, or None if unreadable.

        Pages:
            in: page_guide, Treasures_Lightward
            out: page_guide, Treasures_Lightward
        """
        if not self.select_entry(self.dungeon_nav, self.nav):
            return None
        ocr = DigitCounter(OCR_GUIDE_STARS)
        for image in self.loop(timeout=5):
            if not self.appear(self.detail) or not self.appear(TELEPORT):
                continue
            if self.appear(GUIDE_PRISMATIC_STAR_LIT):
                prismatic = True
            elif self.appear(GUIDE_PRISMATIC_STAR_EMPTY):
                prismatic = False
            else:
                continue
            stars, _, total = ocr.ocr_single_line(image)
            if total == self.total and stars <= total:
                monday = get_server_next_monday_update(self.config.Scheduler_ServerUpdate)
                progress = AbyssProgress(monday.date(), stars, total, prismatic)
                logger.attr(self.storage, progress.display())
                return progress

        logger.warning(f'Failed to read progress of {self.nav}')
        return None
