"""Read reward rows on both tabs and leave inventory items untouched."""
from module.base.utils import color_similar, get_color, random_rectangle_point
from module.logger import logger
from module.ui.scroll import Scroll
from tasks.abyss.assets.assets_abyss_rewards import (
    ITEM_LIMIT_CLOSE, ITEM_LIMIT_DISCARD_ICON, REWARD_LINE_CLAIM, REWARD_LINE_CLAIMED,
    REWARD_LINE_IN_PROGRESS, REWARD_LINE_SCROLL,
    REWARD_PANEL_CLOSE, REWARD_TAB_FIRST, REWARD_TAB_SECOND,
)
from tasks.abyss.budget import AbyssBudget, AbyssTimeout
from tasks.base.assets.assets_base_popup import GET_REWARD

# Dark thumb inside REWARD_LINE_SCROLL on the light reward panel.
REWARD_THUMB = (84, 84, 84)


class RewardScroll(Scroll):
    """Scroll by less than a full screen so a clipped last row becomes visible."""

    def __init__(self):
        super().__init__(REWARD_LINE_SCROLL, color=REWARD_THUMB, name='RewardScroll')
        self.previous = None
        self.stalls = 0
        self.started = False

    def rewind(self, ui):
        """Return a reopened tab to the first row before scanning forward.

        Args:
            ui: Activity displaying a confirmed reward tab.

        Returns:
            bool: True when a rewind drag was dispatched.
        """
        if self.started or not self.appear(ui) or self.length >= self.total:
            return False
        current = self.cal_position(ui)
        if current < self.edge_threshold:
            self.started = True
            self.previous = None
            self.stalls = 0
            return False
        self.move_thumb(ui, current, 0)
        return True

    def advance(self, ui):
        """Advance a verified scrollable list until its thumb reaches the end.

        Args:
            ui: Active challenge UI displaying a confirmed reward tab.

        Returns:
            bool: True when the reward list has reached the bottom.
        """
        if not self.appear(ui):
            return False
        if self.length >= self.total:
            return True
        current = self.cal_position(ui)
        if current > 1 - self.edge_threshold:
            return True
        target = min(1, current + 0.85 * self.length / (self.total - self.length))
        self.move_thumb(ui, current, target)
        return False

    def move_thumb(self, ui, current, target):
        """Move a recognized thumb once and stop after repeated stalled drags.

        Args:
            ui: Activity displaying this tab.
            current: Observed scroll position.
            target: Requested position between zero and one.
        """
        if ui.interval_is_reached(REWARD_LINE_SCROLL, interval=1.5):
            moved = self.previous is None or abs(current - self.previous) > self.drag_threshold
            self.stalls = 0 if moved else self.stalls + 1
            if self.stalls >= 2:
                raise AbyssTimeout('Reward list did not scroll')
            self.previous = current
            end_range = (-0.01, 0.01)
            if target == 0:
                end_range = (-self.edge_add[1], -self.edge_add[0])
            elif target == 1:
                end_range = self.edge_add
            start = random_rectangle_point(self.position_to_screen(current, (-0.01, 0.01)))
            end = random_rectangle_point(self.position_to_screen(target, end_range))
            ui.device.swipe(start, end, name=self.name, distance_check=False)
            ui.interval_reset(REWARD_LINE_SCROLL, interval=1.5)


class AbyssRewards:
    def __init__(self, scene, budget):
        self.scene = scene
        self.budget = budget

    def selected(self, tab):
        """Require the reward panel frame and the white rule under this tab.

        Args:
            tab: Tab marker to verify.

        Returns:
            bool: True when the reward panel is open on ``tab``.
        """
        return self.scene.appear(REWARD_PANEL_CLOSE) and self.scene.match_template_color(tab)

    def goto_tab(self, tab):
        """Open the gift and select the requested tab.

        Pages:
            in: mode home or reward panel
            out: selected reward tab

        Args:
            tab: Tab marker to select.
        """
        logger.info(f'Select reward tab {tab}')
        other = REWARD_TAB_SECOND if tab == REWARD_TAB_FIRST else REWARD_TAB_FIRST
        self.scene.interval_clear([tab, self.scene.reward_gift])
        for _ in self.budget.frames(self.scene, 20):
            if self.scene.appear(REWARD_PANEL_CLOSE):
                if self.scene.match_template_color(tab):
                    return
                if self.scene.interval_is_reached(tab, interval=2) and self.scene.match_template_color(other):
                    tab.clear_offset()
                    self.scene.device.click(tab)
                    self.scene.interval_reset(tab, interval=2)
                    continue
            if self.scene.on_home() and self.scene.appear_then_click(self.scene.reward_gift, interval=2):
                continue

    @staticmethod
    def claimable(image, known):
        """Find an enabled gold claim arrow on a row with no other status.

        Args:
            image: Screenshot of the selected reward tab.
            known: Claimed and in-progress markers visible on that tab.

        Returns:
            ClickButton | None: First claimable button, or None when none is ready.
        """
        REWARD_LINE_CLAIM.clear_offset()
        matches = REWARD_LINE_CLAIM.match_multi_template(image)
        for button in sorted(matches, key=lambda item: item.area[1]):
            center = (button.area[1] + button.area[3]) // 2
            if any(row.area[1] <= center <= row.area[3] for row in known):
                continue
            if color_similar(get_color(image, button.area), REWARD_LINE_CLAIM.color, threshold=30):
                return button
        return None

    @staticmethod
    def known_rows(image):
        """Merge claimed and in-progress status markers across reward themes.

        Args:
            image: Confirmed reward panel.

        Returns:
            list: One marker per claimed or pending row.
        """
        known = REWARD_LINE_CLAIMED.match_multi_template(image)
        for marker in REWARD_LINE_IN_PROGRESS.match_multi_template(image):
            center = (marker.area[1] + marker.area[3]) // 2
            if not any(row.area[1] <= center <= row.area[3] for row in known):
                known.append(marker)
        return known

    def scan(self, tab):
        """Claim eligible rows and advance only on a verified reward list.

        Pages:
            in: selected reward tab
            out: selected reward tab with a known row state

        Args:
            tab: Tab marker whose row state is checked.

        Returns:
            bool: True when all rows on the tab were scanned, False if stopped early.
        """
        self.goto_tab(tab)
        self.scene.interval_clear([GET_REWARD, REWARD_LINE_CLAIM, REWARD_LINE_SCROLL])
        scroll = RewardScroll()
        pending = None
        retries = 0
        for image in self.budget.frames(self.scene, 60):
            if self.item_limit_appear():
                logger.warning('Inventory limit reached, stopping reward collection')
                return False
            if self.scene.handle_reward(interval=2):
                pending = None
                continue
            if not self.selected(tab):
                continue
            if scroll.rewind(self.scene):
                continue
            known = self.known_rows(image)
            button = self.claimable(image, known)
            if button:
                if self.scene.interval_is_reached(REWARD_LINE_CLAIM, interval=2):
                    center = (button.area[1] + button.area[3]) // 2
                    retries = retries + 1 if pending == center else 0
                    if retries >= 2:
                        logger.warning('Reward row did not change after claiming')
                        return False
                    self.scene.device.click(button)
                    self.scene.interval_reset(REWARD_LINE_CLAIM, interval=2)
                    pending = center
                continue
            if pending is not None and not any(row.area[1] <= pending <= row.area[3] for row in known):
                continue
            pending = None
            if tab == REWARD_TAB_SECOND and len(known) == self.scene.reward_stage_count:
                return True
            if known and scroll.advance(self.scene):
                return True

    def collect(self):
        """Visit both gift tabs and return to the mode home.

        Returns:
            bool: Whether both tabs were fully scanned and closed.

        Pages:
            in: activity home
            out: activity home
        """
        logger.info(f'Collect rewards for {self.scene.__class__.__name__}')
        try:
            try:
                return all(self.scan(tab) for tab in (REWARD_TAB_FIRST, REWARD_TAB_SECOND))
            finally:
                self.close()
        except AbyssTimeout as error:
            logger.warning(str(error))
            return False

    def item_limit_appear(self):
        """Recognize the inventory-limit dialog without taking any action.

        Returns:
            bool: True when the inventory-limit dialog is visible.
        """
        return self.scene.appear(ITEM_LIMIT_DISCARD_ICON) and self.scene.appear(ITEM_LIMIT_CLOSE)

    def close_item_limit(self):
        """Dismiss an inventory-limit dialog without spending or clearing items.

        Pages:
            in: reward panel or inventory-limit dialog
            out: reward panel

        Returns:
            bool: True when the dialog was recognized.
        """
        if self.item_limit_appear():
            if self.scene.interval_is_reached(ITEM_LIMIT_CLOSE, interval=2):
                self.scene.device.click(ITEM_LIMIT_CLOSE)
                self.scene.interval_reset(ITEM_LIMIT_CLOSE, interval=2)
            return True
        return False

    def close(self):
        """Close the recognized reward sheet and verify its parent activity.

        Pages:
            in: reward sheet or recognized popup
            out: activity home
        """
        logger.info('Close reward panel')
        self.scene.interval_clear([GET_REWARD, ITEM_LIMIT_CLOSE, REWARD_PANEL_CLOSE])
        for _ in AbyssBudget.seconds(15).frames(self.scene, 15):
            if self.scene.on_home():
                return
            if self.close_item_limit():
                continue
            if self.scene.handle_reward(interval=2):
                continue
            if self.scene.appear_then_click(REWARD_PANEL_CLOSE, interval=2):
                continue
