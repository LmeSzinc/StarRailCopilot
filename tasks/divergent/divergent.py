import module.config.server as server
from module.config.utils import get_server_next_monday_update
from module.logger import logger
from tasks.divergent.assets.assets_divergent_entry import DU_START
from tasks.divergent.assets.assets_divergent_ui import *
from tasks.divergent.choice import DivergentChoice
from tasks.divergent.domain import DivergentDomain
from tasks.divergent.entry import DivergentEntry
from tasks.divergent.ui import TEXT_CONTINUE, TEXT_EVENT, TEXT_VIEW, TEXT_LAUNCH, TEXT_MODE_SELECT, TEXT_RETURN_MAIN, TEXT_STANDARD_OPERATION
from tasks.rogue.assets.assets_rogue_weekly import REWARD_CLOSE


class DivergentUniverse(DivergentDomain, DivergentChoice, DivergentEntry):
    # Whether current run has entered a domain
    _du_run_started = False
    # Whether current run is finished
    _du_run_finished = False

    def _du_combat_end(self):
        """
        Combat in Divergent Universe ends at blessing selection instead of page_main
        """
        if self.is_combat_executing():
            return False
        if self.is_in_du_page():
            return True
        return False

    def du_run(self):
        """
        Do a complete run of Divergent Universe, or continue the existing progress.

        Pages:
            in: DU_START
            out: DU_START
        """
        logger.hr('DU run', level=1)
        self.du_floor_reset()
        self.du_choice_reset()
        self._du_run_started = False
        self._du_run_finished = False
        self._du_prepared = False
        self.interval_clear([DU_START, DU_HUB_INTERACT])

        for _ in self.loop():
            # Combat
            if self.is_combat_executing():
                self.du_choice_reset()
                self.combat_execute(expected_end=self._du_combat_end)
                self.du_cleared = True
                self.du_need_reset = True
                continue
            # Map
            if self.is_in_main():
                if self.match_template_luma(DU_MAP_EXIT):
                    self.du_choice_reset()
                    self._du_run_started = True
                    self.handle_du_domain()
                    continue
                # Hub after leaving for now
                if self.match_template_luma(DU_HUB_INTERACT, interval=3):
                    self.device.click(DU_HUB_INTERACT)
                    continue
                continue
            # DU main page
            if self.match_template_luma(DU_START):
                if self._du_run_finished:
                    logger.info('DU run finished')
                    break
                if self.interval_is_reached(DU_START, interval=3):
                    self.device.click(DU_START)
                    self.interval_reset(DU_START, interval=3)
                continue
            # Popups
            if self.handle_popup_confirm():
                continue
            if self.appear_then_click(REWARD_CLOSE, interval=2):
                continue
            bottom = self.du_bottom()
            if self.handle_du_blank_close(bottom):
                self.du_choice_reset()
                continue
            # Run end
            button = self.du_find_text(bottom, TEXT_RETURN_MAIN)
            if button is not None:
                if self.interval_is_reached(DU_BLANK_CLOSE, interval=2):
                    logger.info('DU run end, return to main')
                    self._du_run_finished = True
                    self.device.click(button)
                    self.interval_reset(DU_BLANK_CLOSE, interval=2)
                continue
            # Launch page, having a run in progress
            button = self.du_find_text(bottom, TEXT_CONTINUE)
            if button is not None:
                if self.interval_is_reached(DU_START, interval=3):
                    logger.info('DU continue progress')
                    self.device.click(button)
                    self.interval_reset(DU_START, interval=3)
                continue
            # Launch page, header is covered if team list is opened
            if self.du_find_text(bottom, TEXT_LAUNCH) is not None:
                self.handle_du_launch()
                continue
            if not self.is_in_du_page():
                continue
            title = self.du_title()
            if not title:
                continue
            if TEXT_MODE_SELECT in title:
                self.handle_du_mode_select()
                continue
            if TEXT_STANDARD_OPERATION in title:
                continue
            # Pages that view cards or blessings, entered by accident
            if TEXT_VIEW in title:
                if self.interval_is_reached(DU_BACK, interval=2):
                    logger.info(f'DU back from {title}')
                    self.device.click(DU_BACK)
                    self.interval_reset(DU_BACK, interval=2)
                continue
            # Events
            if title.startswith(TEXT_EVENT):
                self.handle_du_event()
                continue
            # Choices
            self.handle_du_choice(title, bottom)

    def run(self):
        if server.lang != 'cn':
            logger.error('Divergent Universe currently supports Simplified Chinese only')
            self.config.task_delay(server_update=True)
            return

        self.device.screenshot()
        if self.is_in_du_map() or self.is_in_du_page():
            logger.info('DU run in progress')
            self.du_run()
        self.du_goto_main()
        point = self.du_get_weekly_point()
        total = self.config.stored.DivergentUniverse.total
        if total > 0 and point >= total:
            logger.info('Divergent Universe weekly point reached limit')
            self.du_exit_main()
            self.config.task_delay(target=get_server_next_monday_update(self.config.Scheduler_ServerUpdate))
            return

        self.du_run()

        self.device.screenshot()
        point = self.du_get_weekly_point()
        total = self.config.stored.DivergentUniverse.total
        self.du_exit_main()
        with self.config.multi_set():
            if total > 0 and point >= total:
                logger.info('Divergent Universe weekly point reached limit')
                self.config.task_delay(target=get_server_next_monday_update(self.config.Scheduler_ServerUpdate))
            else:
                # Call itself, so multiple runs are considered as separated tasks
                self.config.task_call('DivergentUniverse')


if __name__ == '__main__':
    self = DivergentUniverse('src', task='DivergentUniverse')
    self.device.screenshot()
    self.du_run()
