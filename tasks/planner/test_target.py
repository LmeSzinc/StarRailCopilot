from unittest.mock import Mock

from tasks.planner.assets.assets_planner_select import CHARACTER_LEVEL
from tasks.planner.target import PlannerTarget


def test_cone_only_uses_cone_level_in_character_slot():
    planner = Mock()
    planner.config.PlannerTarget_Character = '_none_'
    planner.config.PlannerTarget_Cone = 'Arrows'
    planner.config.PlannerTarget_CharacterLevel = 80
    planner.config.PlannerTarget_ConeLevel = 60

    assert PlannerTarget.planner_calculate_run(planner)
    planner.character_set_level.assert_called_once_with(level=60, level_button=CHARACTER_LEVEL)
