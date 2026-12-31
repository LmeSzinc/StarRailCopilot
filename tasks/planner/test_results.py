from tasks.planner.keywords.item_ascension import Broken_Teeth_of_Iron_Wolf
from tasks.planner.model import PlannerProgressParser, PlannerResultRow


def test_adding_targets_counts_inventory_once():
    def scan(owned):
        row = PlannerResultRow(item=Broken_Teeth_of_Iron_Wolf, total=65, synthesize=0, demand=65 - owned)
        return PlannerProgressParser().from_planner_results([row])

    planner = scan(25)
    planner.add_planner_result(scan(20))
    row = planner.rows[Broken_Teeth_of_Iron_Wolf.name]
    assert row.total == 130
    assert row.value == 25
    assert row.progress_remain == 105
