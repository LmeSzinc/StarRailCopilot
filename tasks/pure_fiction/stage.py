from module.base.utils import area_center
from tasks.abyss.assets import (
    assets_abyss_editor as Editor, assets_abyss_prep as Prep, assets_abyss_stage_layout as Floor,
)
from tasks.abyss.assets.assets_abyss_arena import PURE_FICTION_ENTRY_GATE, PURE_FICTION_INTRO_MAZE_BUFF
from tasks.abyss.assets.assets_abyss_guide import PURE_FICTION_DETAIL
from tasks.abyss.assets.assets_abyss_stage import PURE_FICTION_STAR
from tasks.abyss.stages import FloatingLayout, floating_stages
from tasks.abyss.team import TeamLayout
from tasks.abyss.ui import AbyssUI
from tasks.dungeon.keywords import KEYWORDS_DUNGEON_NAV
from tasks.pure_fiction.assets.assets_pure_fiction_stage import (
    PURE_FICTION_HOME, PURE_FICTION_STAGE_FLAG, STAGE_LOCK,
)


FLOOR_LAYOUT = FloatingLayout(
    Floor.PURE_FICTION_FLOOR_NUMBER, Floor.PURE_FICTION_STAR_BAND,
    PURE_FICTION_STAR, Floor.PURE_FICTION_SECOND_STAR,
    Floor.PURE_FICTION_LOCKED_FLOOR_NUMBER, Floor.PURE_FICTION_LOCK_FIELD, STAGE_LOCK,
)


class PureFiction(AbyssUI):
    nav = KEYWORDS_DUNGEON_NAV.Pure_Fiction
    detail = PURE_FICTION_DETAIL
    storage = 'PureFiction'
    total = 12
    intro = PURE_FICTION_INTRO_MAZE_BUFF
    regular_editor = TeamLayout(
        Editor.REGULAR_MODE_PURE_FICTION_NODE, (Prep.REGULAR_ROW_1, Prep.REGULAR_ROW_2),
        (Editor.REGULAR_MODE_PURE_FICTION_MEMBER_1, Editor.REGULAR_MODE_PURE_FICTION_MEMBER_2,
         Editor.REGULAR_MODE_PURE_FICTION_MEMBER_3, Editor.REGULAR_MODE_PURE_FICTION_MEMBER_4),
        Editor.REGULAR_MODE_PURE_FICTION_FOCUS, Editor.REGULAR_MODE_PURE_FICTION_MAZE_BUFF,
    )
    starward_editor = TeamLayout(
        Editor.STARWARD_MODE_NODE, (Prep.STARWARD_ROW_1, Prep.STARWARD_ROW_2, Prep.STARWARD_ROW_3),
        (Editor.STARWARD_MODE_MEMBER_1, Editor.STARWARD_MODE_MEMBER_2,
         Editor.STARWARD_MODE_MEMBER_3, Editor.STARWARD_MODE_MEMBER_4),
        Editor.STARWARD_MODE_FOCUS, Editor.STARWARD_MODE_MAZE_BUFF,
    )

    home = PURE_FICTION_HOME

    def entrance_bearing(self, radar):
        """Move away from the striped gate only while it is visible on the minimap.

        Args:
            radar: Minimap center and heading conversion for this frame.

        Returns:
            float | None: Bearing away from the gate, or None when not visible.
        """
        if self.appear(PURE_FICTION_ENTRY_GATE):
            gate_x, gate_y = area_center(PURE_FICTION_ENTRY_GATE.button)
            x, y = radar.MINIMAP_CENTER
            return radar.position2direction((x - gate_x, y - gate_y))
        return None

    @staticmethod
    def stage_reader(image):
        """Read the four stage pennants on the current page.

        Args:
            image: Pure Fiction stage map.

        Returns:
            list[Stage]: Recognized stage records.
        """
        return floating_stages(image, PURE_FICTION_STAGE_FLAG, 4, FLOOR_LAYOUT)
