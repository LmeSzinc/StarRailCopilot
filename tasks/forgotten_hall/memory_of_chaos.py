from tasks.abyss.assets import (
    assets_abyss_editor as Editor, assets_abyss_prep as Prep, assets_abyss_stage_layout as Floor,
)
from tasks.abyss.assets.assets_abyss_arena import MEMORY_OF_CHAOS_INTRO_EMBLEM
from tasks.abyss.assets.assets_abyss_guide import MEMORY_OF_CHAOS_DETAIL
from tasks.abyss.assets.assets_abyss_stage import MEMORY_OF_CHAOS_STAR
from tasks.abyss.stages import FloatingLayout, floating_stages
from tasks.abyss.team import TeamLayout
from tasks.abyss.ui import AbyssUI
from tasks.base.assets.assets_base_page import FORGOTTEN_HALL_CHECK
from tasks.dungeon.keywords import KEYWORDS_DUNGEON_LIST, KEYWORDS_DUNGEON_NAV
from tasks.forgotten_hall.assets.assets_forgotten_hall_ui import OCR_STAGE
from tasks.forgotten_hall.ui import STAGE_LIST, ForgottenHallUI


FLOOR_LAYOUT = FloatingLayout(
    Floor.MEMORY_OF_CHAOS_FLOOR_NUMBER, Floor.MEMORY_OF_CHAOS_STAR_BAND,
    MEMORY_OF_CHAOS_STAR, Floor.MEMORY_OF_CHAOS_SECOND_STAR,
    Floor.MEMORY_OF_CHAOS_LOCKED_FLOOR_NUMBER, Floor.MEMORY_OF_CHAOS_LOCK_FIELD, Floor.MEMORY_OF_CHAOS_LOCK,
)


class MemoryOfChaos(AbyssUI, ForgottenHallUI):
    nav = KEYWORDS_DUNGEON_NAV.Forgotten_Hall
    detail = MEMORY_OF_CHAOS_DETAIL
    storage = 'MemoryOfChaos'
    total = 36
    intro = MEMORY_OF_CHAOS_INTRO_EMBLEM
    regular_editor = TeamLayout(
        Editor.REGULAR_MODE_MEMORY_OF_CHAOS_NODE, (Prep.REGULAR_ROW_1, Prep.REGULAR_ROW_2),
        (Editor.REGULAR_MODE_MEMORY_OF_CHAOS_MEMBER_1, Editor.REGULAR_MODE_MEMORY_OF_CHAOS_MEMBER_2,
         Editor.REGULAR_MODE_MEMORY_OF_CHAOS_MEMBER_3, Editor.REGULAR_MODE_MEMORY_OF_CHAOS_MEMBER_4),
        Editor.REGULAR_MODE_MEMORY_OF_CHAOS_FOCUS,
    )
    starward_editor = TeamLayout(
        Editor.STARWARD_MODE_MEMORY_OF_CHAOS_NODE, (Prep.STARWARD_ROW_1, Prep.STARWARD_ROW_2, Prep.STARWARD_ROW_3),
        (Editor.STARWARD_MODE_MEMORY_OF_CHAOS_MEMBER_1, Editor.STARWARD_MODE_MEMORY_OF_CHAOS_MEMBER_2,
         Editor.STARWARD_MODE_MEMORY_OF_CHAOS_MEMBER_3, Editor.STARWARD_MODE_MEMORY_OF_CHAOS_MEMBER_4),
        Editor.STARWARD_MODE_MEMORY_OF_CHAOS_FOCUS,
    )

    home = FORGOTTEN_HALL_CHECK

    def goto_home(self):
        """Open the Memory of Chaos tab, including from another Forgotten Hall tab.

        Returns:
            bool: True when Memory of Chaos is open.

        Pages:
            in: page_main, page_guide or page_forgotten_hall
            out: page_forgotten_hall with Memory of Chaos selected
        """
        if super().goto_home():
            self.stage_choose(KEYWORDS_DUNGEON_LIST.Memory_of_Chaos)
            return True
        return False

    @staticmethod
    def stage_reader(image):
        """Read the visible Memory of Chaos stage numbers and stars.

        Args:
            image: Current page of the stage map.

        Returns:
            list[Stage]: Recognized stage records.
        """
        return floating_stages(image, OCR_STAGE, 12, FLOOR_LAYOUT)

    def page_towards(self, number, stages):
        """Move the map toward a stage outside the recognized range.

        Args:
            number: Target floor.
            stages: Confirmed floors on the current page.

        Returns:
            bool: True when a page swipe was dispatched.
        """
        ids = [stage.number.id for stage in stages]
        if min(ids) <= number <= max(ids):
            return False
        if self.interval_is_reached(OCR_STAGE, interval=1.5):
            STAGE_LIST.drag_page('right' if number > max(ids) else 'left', self)
            self.interval_reset(OCR_STAGE, interval=1.5)
            return True
        return False
