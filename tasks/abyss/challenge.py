from module.logger import logger
from tasks.abyss.arena import AbyssArena
from tasks.abyss.assets.assets_abyss_arena import (
    CHALLENGE_EXIT_SETTINGS, DEFEAT_CRESCENT, FINAL_DEFEAT, FINAL_OBJECTIVE_STAR,
    FINAL_RETURN_PAIR, FINAL_RETURN_SINGLE, NODE_RESULT_ACTIONS, QUICK_CLEAR_CONFIRM,
)
from tasks.abyss.assets.assets_abyss_stage import STAGE_ENTRY_FRAME
from tasks.abyss.budget import AbyssBattleTimeout, AbyssBudget, AbyssTimeout
from tasks.abyss.preparation import AbyssPreparation, socket_equipped
from tasks.abyss.ui import click_matched
from tasks.apocalyptic_shadow.stage import lineup_warning
from tasks.base.assets.assets_base_page import BACK, CLOSE, MAIN_GOTO_GUIDE, MAP_EXIT
from tasks.base.assets.assets_base_popup import POPUP_CANCEL, POPUP_CONFIRM
from tasks.base.page import page_guide, page_main


def _scene_list(scene):
    """Normalize a single activity or multi-scene wrapper into a tuple of scenes."""
    if scene is None:
        return ()
    if hasattr(scene, 'scenes'):
        return tuple(scene.scenes)
    return (scene,)


def handle_challenge_exit(ui, confirm=False):
    """Handle the challenge exit dialog, confirming only when requested.

    Args:
        ui: Current challenge or login screen.
        confirm (bool): True if this run opened the dialog from MAP_EXIT.

    Returns:
        bool: True if the exit dialog was recognized.
    """
    if (ui.appear(POPUP_CONFIRM) and ui.appear(POPUP_CANCEL)
            and ui.match_template_luma(CHALLENGE_EXIT_SETTINGS)):
        click_matched(ui, POPUP_CONFIRM if confirm else POPUP_CANCEL)
        return True
    return False


def final_result(ui, scenes=()):
    """Identify the final settlement button across shared and mode layouts.

    Args:
        ui: Current challenge or login screen.
        scenes: Activity scenes that may provide mode-specific settlement actions.

    Returns:
        ButtonWrapper | None: Recognized return action, or None.
    """
    if ui.appear(FINAL_RETURN_SINGLE):
        return FINAL_RETURN_SINGLE
    if ui.appear(FINAL_RETURN_PAIR) and ui.match_template_luma(FINAL_OBJECTIVE_STAR):
        return FINAL_RETURN_PAIR
    for scene in scenes:
        action = scene.match_settlement(ui)
        if action is not None:
            return action
    if (ui.appear(FINAL_DEFEAT) and ui.match_template_color(DEFEAT_CRESCENT)
            and not ui.match_template_luma(FINAL_OBJECTIVE_STAR)
            and not any(scene.defeat_vetoed(ui) for scene in scenes)):
        return FINAL_DEFEAT
    return None


class AbyssChallenge(AbyssArena):
    BATTLE_SECONDS = 60 * 60
    final_actions = (FINAL_RETURN_SINGLE, FINAL_RETURN_PAIR, FINAL_DEFEAT)

    def _final_actions(self, scene=None):
        """Combine shared and mode-specific final settlement actions."""
        extra = tuple(action for item in _scene_list(scene) for action in item.final_actions)
        return self.final_actions + extra

    def in_world(self):
        """Recognize the ordinary world using its positive chrome.

        Returns:
            bool: True when on page_main with the guide icon visible.
        """
        return (self.ui_page_appear(page_main)
                and self.appear(MAIN_GOTO_GUIDE))

    def settlement(self, scene=None):
        """Identify the node or final action from the settlement panel and control layout.

        Args:
            scene: Active activity or multi-scene wrapper, if known.

        Returns:
            ButtonWrapper | None: Recognized settlement action button, or None.
        """
        action = final_result(self, _scene_list(scene))
        if action:
            return action
        if self.appear(NODE_RESULT_ACTIONS):
            return NODE_RESULT_ACTIONS
        return None

    def handle_start(self, rows):
        """Only start after verifying all portraits and equipped effects.

        Args:
            rows: Positively recognized team rows.

        Returns:
            bool: True when the stage entry button was clicked.
        """
        if not self.interval_is_reached(STAGE_ENTRY_FRAME, interval=3):
            return False
        for row in rows:
            if not row.portraits(self.device.image):
                return False
            if row.maze_buff and not socket_equipped(self.device.image, row.maze_buff):
                return False
        return self.appear_then_click(STAGE_ENTRY_FRAME, interval=3)

    def run_stage(self, scene, presets, budget):
        """Complete a challenge beginning on prep, arena, combat or settlement.

        Args:
            scene: Activity selected by the weekly task.
            presets: Saved team numbers in node order.
            budget: Remaining weekly time.

        Pages:
            in: team editor, arena, combat or settlement
            out: mode home or world
        """
        scene.start_selected(budget, lambda: scene.intro_appear()
                             or self.is_in_map_exit() or self.is_combat_executing())
        self.run_challenge(scene, budget, presets)

    def run_challenge(self, scene, budget, presets=()):
        """Fight the current stage. An in-progress challenge keeps its teams.

        Args:
            scene: Activity handling its own introductions and return screen.
            budget: Shared deadline across all nodes.
            presets: Empty for a manual run with the player's existing lineup.

        Pages:
            in: editor, arena, combat or settlement
            out: page_main
        """
        logger.hr(f'Abyss challenge ({scene.__class__.__name__})', level=2)
        actions = self._final_actions(scene)
        self.interval_clear([STAGE_ENTRY_FRAME, NODE_RESULT_ACTIONS, POPUP_CONFIRM, *actions])
        prepared = started = returning = False
        battle = None
        for _ in self.loop():
            if self.is_combat_executing():
                started = False
                battle = battle or budget.limited(self.BATTLE_SECONDS)
                self.auto_battle(battle, lambda: self.settlement(scene))
                continue
            budget.check()
            if returning and self.in_world():
                return
            if returning and scene.on_home():
                break
            action = self.settlement(scene)
            if action:
                if click_matched(self, action, interval=3):
                    battle = None
                    returning = action in actions
                continue
            if scene.handle_intro():
                started = False
                continue
            if self.is_in_map_exit():
                started = False
                battle = None
                self.approach(scene, budget)
                continue
            if started and lineup_warning(self) and self.appear(POPUP_CONFIRM):
                click_matched(self, POPUP_CONFIRM)
                continue
            if presets:
                rows = scene.team_rows()
                if len(rows) == len(presets):
                    if not prepared:
                        AbyssPreparation(scene, budget).prepare(presets)
                        prepared = True
                    elif self.handle_start(rows):
                        started = True
        if not scene.leave_mode():
            raise AbyssTimeout(f'Timed out leaving {scene.__class__.__name__}')

    def leave_stage(self, scene):
        """Leave an interrupted arena using its exit and the resulting confirmation.

        Args:
            scene: Activity whose editor or arena was interrupted.

        Pages:
            in: arena, intro or settlement
            out: world
        """
        logger.info(f'Leave interrupted stage: {scene.__class__.__name__}')
        actions = self._final_actions(scene)
        self.interval_clear([CLOSE, MAP_EXIT, POPUP_CANCEL, POPUP_CONFIRM, QUICK_CLEAR_CONFIRM, *actions])
        scene.interval_clear([BACK, CLOSE, POPUP_CANCEL])
        cleanup = AbyssBudget.seconds(50)
        prep = AbyssPreparation(scene, cleanup)
        requested = False
        for _ in cleanup.frames(self, 50):
            if self.in_world():
                return
            if self.is_combat_executing():
                raise AbyssBattleTimeout('Cannot leave the arena during combat')
            if self.ui_page_appear(page_guide):
                return self.ui_ensure(page_main)
            if self.handle_reward(interval=2):
                continue
            result = self.settlement(scene)
            if result in actions:
                click_matched(self, result)
                continue
            if self.appear_then_click(QUICK_CLEAR_CONFIRM, interval=2):
                continue
            if self.appear(FINAL_DEFEAT):
                continue
            if handle_challenge_exit(self, requested) or scene.handle_leave():
                continue
            if lineup_warning(self):
                click_matched(self, POPUP_CANCEL)
                continue
            if self.appear(STAGE_ENTRY_FRAME) or scene.team_rows() or prep.on_effect_page():
                return prep.leave()
            if scene.on_home() and self.appear_then_click(CLOSE, interval=2):
                continue
            if scene.handle_intro():
                continue
            if self.is_in_map_exit(interval=2):
                self.device.click(MAP_EXIT)
                requested = True
                continue
