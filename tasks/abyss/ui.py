from module.logger import logger
from tasks.abyss.assets.assets_abyss_arena import QUICK_CLEAR_CONFIRM
from tasks.abyss.assets.assets_abyss_rewards import STAR_REWARD_GIFT
from tasks.abyss.assets.assets_abyss_stage import REGULAR_MODE, STAGE_ENTRY_FRAME, STARWARD_MODE
from tasks.abyss.budget import AbyssTimeout
from tasks.abyss.guide import AbyssGuide
from tasks.abyss.rewards import AbyssRewards
from tasks.base.assets.assets_base_page import BACK, CLOSE, MAIN_GOTO_GUIDE
from tasks.base.page import page_main
from tasks.forgotten_hall.assets.assets_forgotten_hall_ui import TELEPORT


def click_matched(ui, button, interval=2):
    """Click a button already located on the current frame.

    Args:
        ui: Owner of the matching screenshot and click interval.
        button: Matched button or anchor-relative click target.
        interval (float): Minimum seconds between attempts.

    Returns:
        bool: Whether the click was dispatched.
    """
    if not ui.interval_is_reached(button, interval=interval):
        return False
    ui.device.click(button)
    ui.interval_reset(button, interval=interval)
    return True


class AbyssUI(AbyssGuide):
    reward_gift = STAR_REWARD_GIFT
    home = None
    stage_reader = None
    intro = None
    regular_editor = None
    starward_editor = None
    final_actions = ()

    @property
    def reward_stage_count(self):
        """The second reward tab lists one entry per regular floor."""
        return self.total // 3

    def in_world(self):
        """Recognize the ordinary overworld using its positive chrome.

        Returns:
            bool:
        """
        return self.ui_page_appear(page_main) and self.appear(MAIN_GOTO_GUIDE)

    def intro_appear(self):
        """Recognize the mechanic card for this activity.

        Returns:
            bool:
        """
        return self.appear(self.intro)

    def handle_intro(self):
        """Dismiss the mechanic card for this activity.

        Returns:
            bool: If clicked.
        """
        return self.appear_then_click(self.intro, interval=2)

    def handle_back(self):
        """Prefer Back over Close even during the click cooldown."""
        if self.appear(BACK):
            click_matched(self, BACK)
            return True
        return self.appear_then_click(CLOSE, interval=2)

    def handle_leave(self):
        """Handle mode-specific subscreens when leaving an interrupted run.

        Returns:
            bool: If handled.
        """
        return False

    def match_settlement(self, ui):
        """Match any mode-specific settlement action on the current screen.

        Args:
            ui: Active screen controller.

        Returns:
            ButtonWrapper | None: Recognized settlement action, or None.
        """
        return None

    def defeat_vetoed(self, ui):
        """Return True when a mode-specific victory marker vetoes defeat.

        Args:
            ui: Active screen controller.

        Returns:
            bool: True when defeat must be ignored.
        """
        return False

    def handle_recovery(self, ui):
        """Handle mode-specific warning or transition dialogs during login recovery.

        Args:
            ui: Login recovery controller.

        Returns:
            bool: True when a mode-specific screen was handled.
        """
        return False

    def entrance_bearing(self, radar):
        """Activities without an entrance landmark wait for a visible enemy.

        Args:
            radar: Current minimap recognizer.

        Returns:
            float | None: Bearing in degrees, or None if not applicable.
        """
        return None

    def claim_rewards(self, budget):
        """Collect the reward tabs of this activity.

        Args:
            budget (AbyssBudget): Shared operation deadline.

        Returns:
            bool: Whether both tabs were checked successfully.
        """
        return AbyssRewards(self, budget).collect()

    def team_rows(self):
        """Find nodes from the one editor layout positively present on screen.

        Returns:
            list[TeamRow]:
        """
        matches = []
        for layout in (self.regular_editor, self.starward_editor):
            rows = layout.rows(self.device.image) if layout else []
            if rows:
                matches.append(rows)
        return matches[0] if len(matches) == 1 else []

    def start_selected(self, budget, entered):
        """Most modes open the editor directly. A saved lineup may bypass it.

        Args:
            budget: Remaining time for entering the stage.
            entered: Check for an active challenge.
        """

    def on_home(self):
        """Recognize the activity header and its close control.

        Returns:
            bool:
        """
        return self.appear(self.home) and self.appear(CLOSE)

    def goto_home(self):
        """Open the current period from its verified Guide panel.

        Returns:
            bool: If activity home was reached.

        Pages:
            in: page_main, page_guide or mode home
            out: mode home
        """
        if self.on_home():
            return True
        logger.info(f'Goto {self.storage} home')
        if not self.open_guide() or not self.select_entry(self.dungeon_nav, self.nav):
            return False
        self.interval_clear([TELEPORT, QUICK_CLEAR_CONFIRM])
        for _ in self.loop(timeout=40):
            if self.on_home():
                return True
            if self.handle_forgotten_hall_buff():
                continue
            if self.handle_reward(interval=2):
                continue
            if self.appear_then_click(QUICK_CLEAR_CONFIRM, interval=2):
                continue
            if self.appear(self.detail):
                self.appear_then_click(TELEPORT, interval=3)
        return False

    def set_starward(self, enabled):
        """Switch the last stage between regular and Starward mode.

        Args:
            enabled (bool): Whether to select Starward mode.

        Returns:
            bool: If the requested mode is active.

        Pages:
            in: mode home
            out: mode home with requested mode
        """
        logger.info(f'Set Starward mode: {enabled}')
        target, source = (STARWARD_MODE, REGULAR_MODE) if enabled else (REGULAR_MODE, STARWARD_MODE)
        self.interval_clear([REGULAR_MODE, STARWARD_MODE])
        for _ in self.loop(timeout=18):
            if self.on_home():
                if self.appear(target):
                    return True
                if self.appear_then_click(source, interval=2):
                    continue
        return False

    def read_stages(self):
        """Read stage records from the current home screenshot.

        Returns:
            list[Stage]:
        """
        if self.on_home():
            return self.stage_reader(self.device.image)
        return []

    def highest_unfinished(self, exclude=()):
        """Read every higher floor before selecting a lower one.

        Args:
            exclude: Regular floors already exhausted in this run.

        Returns:
            int | None: Highest accessible unfinished floor, or None after a complete scan.

        Raises:
            AbyssTimeout: A required floor could not be read.

        Pages:
            in: activity home
            out: regular mode home
        """
        logger.info(f'Scan unfinished stages in {self.storage}')
        found = {}
        for _ in self.loop(timeout=40):
            # The mode switch may fade in after the home header.
            if self.appear(STARWARD_MODE):
                found.clear()
                if not self.set_starward(False):
                    raise AbyssTimeout('Cannot switch to Regular Mode')
                continue
            visible = self.read_stages()
            for row in visible:
                found[row.number.id] = row
            for number in range(self.total // 3, 0, -1):
                if number in exclude:
                    continue
                if number not in found:
                    break
                row = found[number]
                if row.enterable and row.stars < 3:
                    return number
            else:
                return None
            if visible:
                self.page_towards(number, visible)
        raise AbyssTimeout(f'Incomplete stage scan in {self.storage}')

    def page_towards(self, number, stages):
        """Handle horizontal paging in activities with a scrolling map.

        Args:
            number (int): Requested stage number.
            stages (list[Stage]): Currently visible stage records.

        Returns:
            bool: If the map was dragged.
        """
        return False

    def select_stage(self, number):
        """Select a recognized, accessible stage by number.

        Args:
            number (int): Recognized stage number to select.

        Returns:
            bool: If the stage was entered or selected.

        Pages:
            in: mode home
            out: stage detail or selected stage on the home screen
        """
        logger.info(f'Select stage {number} in {self.storage}')
        clicked = False
        previous = None
        for _ in self.loop(timeout=28):
            if clicked and self.appear(STAGE_ENTRY_FRAME):
                return True
            stages = self.read_stages()
            target = next((stage for stage in stages if stage.number.id == number), None)
            if target:
                if target.selected:
                    return True
                # A floor may be visible while the map is still sliding underneath it.
                area = target.button.area
                if previous is None or any(abs(a - b) > 2 for a, b in zip(area, previous)):
                    previous = area
                    continue
                if target.enterable and click_matched(self, target.button):
                    clicked = True
                    continue
            if stages and self.page_towards(number, stages):
                previous = None
                continue
        return False

    def leave_mode(self):
        """Return from the activity to the world.

        Returns:
            bool: If returned to page_main.

        Pages:
            in: mode home
            out: page_main
        """
        logger.info(f'Leave {self.storage} mode')
        self.interval_clear([CLOSE, QUICK_CLEAR_CONFIRM])
        for _ in self.loop(timeout=35):
            if self.in_world():
                return True
            if self.handle_reward(interval=2):
                continue
            if self.handle_monthly_card_reward():
                continue
            if self.appear_then_click(QUICK_CLEAR_CONFIRM, interval=2):
                continue
            if self.on_home() and self.appear_then_click(CLOSE, interval=2):
                continue
        return False
