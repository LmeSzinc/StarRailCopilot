from unittest.mock import MagicMock

import pytest

from tasks.planner.keywords.item_ascension import Broken_Teeth_of_Iron_Wolf
from tasks.planner.keywords.item_exp import Sparse_Aether, Travel_Encounters
from tasks.planner.keywords.item_trace import Arrow_of_the_Beast_Hunter, Shattered_Blade
from tasks.planner.keywords.item_weekly import Destroyer_Final_Road
from tasks.planner.model import PlannerMixin, PlannerProgressParser, PlannerResultRow


@pytest.mark.parametrize('items, expected', [
    ([(Destroyer_Final_Road, 1)], ''),
    ([(Shattered_Blade, 1)], '<0.1d'),
    ([(Shattered_Blade, 1), (Arrow_of_the_Beast_Hunter, 1), (Destroyer_Final_Road, 1)], '<0.1d'),
    ([(Broken_Teeth_of_Iron_Wolf, 1)], '0.1d'),
    # Four pairs of Calyx runs cost 80 stamina in total.
    ([(Shattered_Blade, 7), (Arrow_of_the_Beast_Hunter, 7), (Travel_Encounters, 70), (Sparse_Aether, 21)], '0.3d'),
])
def test_overall_eta_rounds_after_adding_daily_stamina(items, expected):
    results = [PlannerResultRow(item=item, total=n, synthesize=0, demand=n) for item, n in items]
    planner = PlannerProgressParser().from_planner_results(results)
    ui = MagicMock()
    ui.config.cross_get.return_value = {}

    PlannerMixin.planner_write(ui, planner)

    assert ui.config.stored.PlannerOverall.comment == expected
