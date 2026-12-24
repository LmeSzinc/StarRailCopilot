from module.base.decorator import cached_property
from module.logger import logger
from tasks.abyss.assets.assets_abyss_arena import ENEMY_PLATE_ARROW
from tasks.abyss.budget import AbyssBattleTimeout
from tasks.abyss.radar import AbyssRadar
from tasks.map.control.control import MapControl
from tasks.map.control.joystick import JoystickContact
from tasks.map.resource.const import diff_to_180_180


class AbyssArena(MapControl):
    # Measured on ARENA_SPAWN_FRAME.png from the recorded spawn frame.  The close-range
    # marker is at most 38 px from the minimap centre before the plate appears.
    ENEMY_NEAR_DISTANCE = 38
    ROTATION_CONFIDENCE_MINIMUM = 0.12

    @cached_property
    def enemy_radar(self):
        """Use the calibrated arena minimap without a plane or waypoints."""
        return AbyssRadar()

    def steer(self, contact, bearing):
        """Move relative to the current camera only when its rotation is reliable.

        Args:
            contact: Held joystick contact.
            bearing: Absolute bearing of a visible minimap target.

        Returns:
            bool: True when steering was updated.
        """
        self.minimap.update_rotation(self.device.image)
        if self.minimap.rotation_confidence < self.ROTATION_CONFIDENCE_MINIMUM:
            return False
        contact.set(diff_to_180_180(bearing - self.minimap.rotation))
        return True

    def attack_in_range(self, marker):
        """Attack a visible enemy while preserving movement toward its marker.

        Args:
            marker: Currently visible enemy dot, or None when obscured.

        Returns:
            bool: True when an attack input was dispatched.
        """
        image = self.device.image
        if marker:
            self.aim.predict(image, enemy=True, item=False, show_log=False)
            aimed_enemy = bool(self.aim.aimed_enemy)
        else:
            aimed_enemy = False
        near = marker and marker.distance <= self.ENEMY_NEAR_DISTANCE
        if aimed_enemy or self.enemy_radar.overlaps_player(image) or (near and self.appear(ENEMY_PLATE_ARROW)):
            self.handle_map_A()
            return True
        return False

    def approach(self, scene, budget):
        """Approach the currently visible enemy marker or entrance cue.

        Args:
            scene: Activity supplying the intro and any entrance landmark.
            budget: Remaining time across nodes.

        Pages:
            in: arena HUD
            out: combat
        """
        logger.info('Approach arena enemy')
        self.device.stuck_record_clear()
        with JoystickContact(self) as contact:
            for image in budget.frames(self, 40):
                if self.is_combat_executing():
                    contact.up()
                    return
                if self.is_in_map_exit():
                    marker = self.enemy_radar.enemy(image)
                    moving = marker is not None and self.steer(contact, marker.bearing)
                    if self.attack_in_range(marker) or moving:
                        continue
                    # A mode may expose a temporary entrance landmark.  It is
                    # valid only while its own asset is recognized in this frame.
                    bearing = scene.entrance_bearing(self.enemy_radar)
                    if bearing is not None and self.steer(contact, bearing):
                        continue
                # Release only when no recognized target or entrance cue can guide us.
                contact.up()
                scene.handle_intro()

    def auto_battle(self, budget, settlement):
        """Run stock auto combat until settlement or the first deadline.

        Args:
            budget: Earlier of the active battle and task deadlines.
            settlement: Recognizer returning the current result action or None.

        Raises:
            AbyssBattleTimeout: If combat stopped solely because the deadline expired.

        Pages:
            in: combat
            out: settlement or arena HUD
        """
        logger.info('Start auto battle')
        timed_out = False

        def expected_end():
            """Stop stock combat on a proven result or timeout."""
            nonlocal timed_out
            if settlement() is not None:
                return True
            if budget.expired():
                timed_out = True
                return True
            return False

        self.combat_execute(expected_end=expected_end)
        if timed_out:
            raise AbyssBattleTimeout('Abyss battle reached its deadline')
