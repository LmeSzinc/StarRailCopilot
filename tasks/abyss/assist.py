from module.base.decorator import cached_property
from module.logger import logger
from tasks.abyss.abyss import Abyss
from tasks.abyss.assets.assets_abyss_arena import CHALLENGE_DETAILS
from tasks.abyss.budget import AbyssBudget, AbyssTimeout
from tasks.abyss.challenge import AbyssChallenge


class AbyssAssist(AbyssChallenge):
    """Finish the current challenge without entering another stage or changing teams."""

    @cached_property
    def scenes(self):
        """Instantiate all supported Treasures Lightward activity UIs."""
        return [cls(self.config, device=self.device) for cls in Abyss.activities]

    def in_challenge(self):
        """Check for an active stage without acting on an ordinary map or editor.

        Returns:
            bool: True when currently in a Treasures Lightward stage.
        """
        if self.is_combat_executing() or self.settlement(self):
            return True
        if self.is_in_map_exit() and self.appear(CHALLENGE_DETAILS):
            return True
        return any(scene.intro_appear() for scene in self.scenes)

    def handle_intro(self):
        """Dismiss only a known activity introduction.

        Returns:
            bool: True when an intro overlay was clicked.
        """
        return any(scene.handle_intro() for scene in self.scenes)

    def entrance_bearing(self, radar):
        """Use the visible entrance if the target is obscured.

        Args:
            radar: Current minimap geometry.

        Returns:
            float | None: Entrance bearing in degrees, or None if not visible.
        """
        for scene in self.scenes:
            direction = scene.entrance_bearing(radar)
            if direction is not None:
                return direction
        return None

    def on_home(self):
        """Check the destination of the final return action.

        Returns:
            bool: True when on any activity home screen.
        """
        return any(scene.on_home() for scene in self.scenes)

    def leave_mode(self):
        """Leave the activity reached after the last node.

        Returns:
            bool: True when returned to page_main.

        Pages:
            in: activity home
            out: page_main
        """
        return any(scene.on_home() and scene.leave_mode() for scene in self.scenes)

    def run(self):
        """Continue from the user's current stage until settlement or timeout.

        Returns:
            bool: True when the challenge finished cleanly.

        Pages:
            in: challenge intro, arena, combat or settlement
            out: page_main after the final settlement
        """
        logger.hr('Abyss assist', level=1)
        for _ in self.loop(timeout=10):
            if self.in_challenge():
                break
        else:
            logger.warning('Enter a Treasures Lightward challenge first')
            return False
        try:
            self.run_challenge(self, AbyssBudget.seconds(self.BATTLE_SECONDS))
            logger.info('Current challenge finished')
            return True
        except AbyssTimeout as error:
            logger.warning(f'Stopped current challenge: {error}')
            return False
