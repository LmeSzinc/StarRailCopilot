from module.base.timer import Timer
from module.exception import GameStuckError
from module.logger import logger
from tasks.divergent.assets.assets_divergent_entry import DU_START
from tasks.divergent.assets.assets_divergent_ui import *
from tasks.divergent.door import find_door
from tasks.divergent.ui import DOMAIN_COMBAT, DOMAIN_EVENT, DivergentUI, TEXT_INTERACT_DOOR
from tasks.map.control.control import MapControl
from tasks.map.control.joystick import JoystickContact

# Where to walk, (offset, direction)
# offset: Walk to door_x + offset * door_width if door is on screen.
#   Character faces the door after re-entering, so offset 0 walks to the door.
#   Event objects are at both sides of the way to the door, the right one is at about +2 and the left one at -3.5,
#   because camera is not exactly on the axis of the door.
# direction: Joystick direction if door is not on screen
DOOR_FRONT = (0, 0)
# Sides to visit in each round, [right, left]
DOOR_SIDES = [
    [(2, 8), (-3.5, -16)],
    [(3.5, 16), (-2, -8)],
]
# Joystick direction in the first seconds of walking to the door, to walk around obstacles on the way.
# Use the next one if character got blocked.
DOOR_DETOURS = [0, 25, -25]
# Max trials of walking in one floor
DOOR_TRIAL_MAX = 14


class DivergentDomain(MapControl, DivergentUI):
    # Current floor, 1 to 13
    du_floor = 0
    # Whether enemies in current floor are cleared
    du_cleared = False
    # Whether to leave and re-enter to reset character position
    du_need_reset = False
    # Trials of walking in current floor
    du_door_trial = 0
    # Round of visiting sides, a new round starts if the door is found inactive
    du_side_round = 0
    # Sides to visit before walking to the door in current round, 0 for right, 1 for left
    du_side_todo = []
    # Index of DOOR_DETOURS
    du_detour = 0

    def du_floor_reset(self):
        self.du_floor = 0
        self.du_cleared = False
        self.du_need_reset = False
        self.du_door_trial = 0
        self.du_side_round = 0
        self.du_side_todo = []
        self.du_detour = 0

    def du_leave(self):
        """
        Leave for now (暂离). Run progress is kept,
        character will be at spawn point and facing the door after re-entering.

        Pages:
            in: is_in_du_map
            out: DU_HUB_INTERACT or DU_START
        """
        logger.hr('DU leave', level=2)
        self.interval_clear([DU_MAP_EXIT, DU_LEAVE])
        for _ in self.loop(timeout=60):
            if self.match_template_luma(DU_HUB_INTERACT):
                logger.info('DU left, at hub')
                return True
            if self.match_template_luma(DU_START):
                logger.info('DU left, at DU main')
                return True
            if self.match_template_luma(DU_LEAVE, interval=2):
                self.device.click(DU_LEAVE)
                continue
            if self.match_template_luma(DU_MAP_EXIT, interval=3):
                self.device.click(DU_MAP_EXIT)
                continue
            if self.handle_popup_confirm():
                continue
        else:
            logger.warning('DU leave timeout')
            return False

    def du_clear_enemy(self):
        """
        Walk towards enemy and attack.
        Enemies are in front of the spawn point with the door behind them.

        Returns:
            str: 'combat' if combat started
                'door' if door interaction appeared, which means enemies were already cleared
                'timeout'

        Pages:
            in: is_in_du_map
            out: is_combat_executing, or is_in_du_map
        """
        logger.hr('DU clear enemy', level=2)
        timeout = Timer(12, count=20).start()
        with JoystickContact(self) as contact:
            for _ in self.loop():
                if timeout.reached():
                    logger.warning('DU clear enemy timeout')
                    return 'timeout'
                if self.is_combat_executing():
                    logger.info('DU combat started')
                    return 'combat'
                if not self.is_in_main():
                    # Combat loading
                    contact.up()
                    continue
                if self.du_interact() == TEXT_INTERACT_DOOR:
                    logger.info('DU door appeared, enemy already cleared')
                    return 'door'
                self.aim.predict(self.device.image, item=False)
                enemy = self.aim.aimed_enemy
                if enemy:
                    direction = (enemy[0] - 640) / 640 * 70
                    direction = min(max(direction, -60), 60)
                else:
                    direction = 0
                contact.set(direction, run=True)
                self.handle_map_A()

    def du_goto_door(self, offset=0, direction=0, detour=0):
        """
        Walk to the door and enter it, or interact with an event object on the way.

        Args:
            offset: Walk to door_x + offset * door_width
            direction: Joystick direction if door is not on screen
            detour: Joystick direction in the first 2 seconds, to walk around obstacles

        Returns:
            str: 'door' if entered the door
                'event' if interacted with something else
                'combat' if combat started
                'inactive' if reached the door but no interaction, there are events not done
                'blocked' if door is on screen but character is not getting closer
                'leave' if no longer in map
                'timeout'

        Pages:
            in: is_in_du_map, character at spawn point
            out: Any page after interaction
        """
        logger.hr('DU goto door', level=2)
        logger.attr('DoorTrial', f'{self.du_door_trial}, offset={offset}, direction={direction}')
        timeout = Timer(12, count=24).start()
        detour_timer = Timer(2, count=4).start()
        # Door fills the screen but no interaction, door is inactive
        close = Timer(2, count=6)
        # Door is not getting bigger, character is blocked
        blocked = Timer(3, count=9)
        max_height = 0
        # No longer in map, page switched
        leave = Timer(1.5, count=4)
        interact = ''
        with JoystickContact(self) as contact:
            for _ in self.loop():
                if timeout.reached():
                    logger.warning('DU goto door timeout')
                    return 'timeout'
                if self.is_combat_executing():
                    logger.info('DU combat started on the way to door')
                    return 'combat'
                if not self.is_in_main():
                    contact.up()
                    if not leave.started():
                        leave.start()
                    if leave.reached():
                        logger.info('DU map left')
                        return 'leave'
                    continue
                leave.clear()
                interact = self.du_interact()
                if interact:
                    break
                if detour and not detour_timer.reached():
                    contact.set(detour, run=True)
                    continue
                door = find_door(self.device.image)
                if door is None:
                    contact.set(direction, run=True)
                    continue
                x, width, height = door
                if height >= 330:
                    if not close.started():
                        close.start()
                    if close.reached():
                        logger.warning('DU door reached but no interaction, door is inactive')
                        return 'inactive'
                else:
                    close.clear()
                    if offset != 0:
                        # Walking to a side, door won't get much bigger
                        pass
                    elif height > max_height * 1.05:
                        max_height = height
                        blocked.reset()
                    elif not blocked.started():
                        blocked.start()
                    elif blocked.reached():
                        logger.warning('DU door is not getting closer, character is blocked')
                        return 'blocked'
                steer = (x + offset * width - 640) / 640 * 45
                steer = min(max(steer, -50), 50)
                contact.set(steer, run=True)

        logger.info(f'DU interact found: {interact}')
        click = Timer(1.5, count=3)
        clicked = False
        for _ in self.loop(timeout=15):
            if not self.is_in_main():
                logger.info(f'DU interacted: {interact}')
                break
            # Some interactions are done in map without switching page, like opening loots
            if clicked and interact != TEXT_INTERACT_DOOR and self.du_interact() != interact:
                logger.info(f'DU interacted in map: {interact}')
                break
            if click.reached():
                self.device.click(DU_DOOR_INTERACT)
                click.reset()
                clicked = True
        else:
            logger.warning('DU interact timeout')
            return 'timeout'
        if interact == TEXT_INTERACT_DOOR:
            return 'door'
        else:
            return 'event'

    def handle_du_domain(self):
        """
        Handle a domain in Divergent Universe, called each time character is in map.

        Returns:
            bool: If handled

        Pages:
            in: is_in_du_map
        """
        floor, domain = self.du_domain()
        if not floor:
            return False
        if floor != self.du_floor:
            logger.hr(f'DU floor {floor}: {domain}', level=1)
            self.du_floor = floor
            self.du_cleared = domain not in DOMAIN_COMBAT
            self.du_need_reset = False
            self.du_door_trial = 0
            self.du_side_round = 0
            self.du_detour = 0
            # In event domains the door stays inactive until all events are done, so visit both sides first
            self.du_side_todo = [0, 1] if domain in DOMAIN_EVENT else []

        if not self.du_cleared:
            result = self.du_clear_enemy()
            self.du_cleared = True
            if result != 'door':
                self.du_need_reset = True
                return True

        if self.du_need_reset:
            self.du_leave()
            self.du_need_reset = False
            return True

        self.du_door_trial += 1
        if self.du_door_trial > DOOR_TRIAL_MAX:
            logger.error(f'Failed to find the door at floor {floor} after {DOOR_TRIAL_MAX} trials')
            raise GameStuckError('Divergent Universe door not found')

        # Visit sides
        if self.du_side_todo:
            side = self.du_side_todo.pop(0)
            sides = DOOR_SIDES[min(self.du_side_round, len(DOOR_SIDES) - 1)]
            result = self.du_goto_door(*sides[side])
            if result in ['door', 'leave']:
                return True
            if result == 'event' and self.du_side_round > 0:
                # Which event was done is unknown, the one in front might be triggered when walking to a side.
                # After the first round, check the door right after an event instead of visiting the other side.
                self.du_side_todo = []
            self.du_need_reset = True
            return True

        # Walk to the door
        detour = DOOR_DETOURS[self.du_detour % len(DOOR_DETOURS)]
        result = self.du_goto_door(*DOOR_FRONT, detour=detour)
        if result in ['door', 'leave']:
            return True
        if result == 'inactive':
            # There are events not done, visit sides again
            self.du_side_round += 1
            self.du_side_todo = [0, 1]
        if result in ['blocked', 'timeout']:
            # Something on the way, walk around it next time
            self.du_detour += 1
        # result == 'event', event object right in front, the door is behind it, walk forward again
        self.du_need_reset = True
        return True
