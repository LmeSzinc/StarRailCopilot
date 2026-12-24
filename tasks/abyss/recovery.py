from time import monotonic

from module.base.decorator import cached_property
from tasks.abyss.abyss import Abyss
from tasks.abyss.assets.assets_abyss_arena import CHALLENGE_DETAILS, FINAL_DEFEAT
from tasks.abyss.challenge import final_result, handle_challenge_exit
from tasks.abyss.ui import click_matched
from tasks.base.assets.assets_base_page import BACK, CLOSE, MAIN_GOTO_GUIDE, MAP_EXIT
from tasks.base.ui import UI


class AbyssRecoveryHandler(UI):
    """Leave an interrupted Treasures Lightward battle or mode screen on login."""

    _intro_until = 0
    _exit_until = 0

    def abyss_enabled(self):
        """Check whether the weekly Treasures Lightward task is enabled.

        Returns:
            bool: True when Abyss recovery hooks are allowed to act.
        """
        return bool(self.config.cross_get('Abyss.Scheduler.Enable', default=False))

    @cached_property
    def abyss_scenes(self):
        """Return activity UIs whose home, intro or editor may appear after a restart."""
        return [cls(self.config, device=self.device) for cls in Abyss.activities]

    def handle_popup_confirm(self, interval=2):
        """Block Retry even before the login startup timer enables recovery.

        Args:
            interval: Minimum seconds between normal popup confirmations.

        Returns:
            bool: True if login should wait for a fresh screenshot.
        """
        if self.abyss_enabled() and self.appear(FINAL_DEFEAT):
            return True
        return super().handle_popup_confirm(interval=interval)

    def _handle_resume_dialogs(self, scenes, now):
        """Handle mode recovery warnings and arena exit confirmations."""
        for scene in scenes:
            if scene.handle_recovery(self):
                self._exit_until = 0
                return True
        if handle_challenge_exit(self, now < self._exit_until):
            return True
        # The exit icon can fade in before View Details.
        if self.is_in_map_exit() and (self.appear(CHALLENGE_DETAILS) or now < self._intro_until):
            if click_matched(self, MAP_EXIT):
                self._exit_until = now + 5
            return True
        return False

    def _handle_resume_scenes(self, scenes, now):
        """Exit recognized settlement, intro, home or team editor screens."""
        button = final_result(self, scenes)
        if button:
            click_matched(self, button, interval=3)
            return True
        # The buttons can already match POPUP_CONFIRM during the title fade.
        if self.appear(FINAL_DEFEAT):
            return True
        for scene in scenes:
            if scene.intro_appear():
                self._intro_until = now + 10
                scene.handle_intro()
                return True
            if scene.on_home():
                self.appear_then_click(CLOSE, interval=2)
                return True
            if scene.team_rows():
                self.appear_then_click(BACK, interval=2)
                return True
        return False

    def handle_abyss_resume(self):
        """Handle one login frame before the arena can be mistaken for the world.

        Returns:
            bool: True if login must take a fresh screenshot.

        Pages:
            in: login or interrupted challenge
            out: page_main once recovery completes
        """
        if not self.abyss_enabled():
            return False
        if self.appear(MAIN_GOTO_GUIDE):
            self._intro_until = self._exit_until = 0
            return False
        now = monotonic()
        scenes = self.abyss_scenes
        return self._handle_resume_dialogs(scenes, now) or self._handle_resume_scenes(scenes, now)
