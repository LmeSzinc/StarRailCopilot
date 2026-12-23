from module.base.button import Button, ButtonWrapper, ClickButton
from module.base.timer import Timer
from module.base.utils import area_pad
from module.logger import logger
from module.ocr.ocr import Ocr
from tasks.base.assets.assets_base_page import CLOSE, MAIN_GOTO_EVENT
from tasks.base.ui import UI

TEXT_EVENT_PAGE = '活动札记'
TEXT_CHECKIN = '巡星之礼'
TEXT_CLAIMED = '已领取'
TEXT_LOCKED = '待签到'


def _ocr_button(name, area):
    return ButtonWrapper(name=name, share=Button(file='', area=area, search=area, color=(0, 0, 0), button=area))


OCR_EVENT_HEADER = _ocr_button('OCR_EVENT_HEADER', (80, 34, 240, 64))
OCR_EVENT_TITLE = _ocr_button('OCR_EVENT_TITLE', (880, 112, 1240, 178))
OCR_EVENT_LIST = _ocr_button('OCR_EVENT_LIST', (40, 140, 220, 690))
# Labels under cards of day 1 to 7
OCR_CHECKIN_LABELS = [
    _ocr_button(f'OCR_CHECKIN_DAY{day}', area)
    for day, area in enumerate([
        (622, 392, 747, 426), (760, 392, 885, 426), (898, 392, 1023, 426),
        (622, 593, 747, 627), (760, 593, 885, 627), (898, 593, 1023, 627),
        (1035, 593, 1226, 627),
    ], start=1)
]


class EventCheckin(UI):
    """
    Claim daily check-in event "巡星之礼" (Gift of Odyssey).
    Rewards are unlocked by cumulative login days, so missing a day loses nothing.
    """

    def _is_in_event_page(self) -> bool:
        # EVENT_CHECK does not match if the event in front has a bright background
        return TEXT_EVENT_PAGE in Ocr(OCR_EVENT_HEADER).ocr_single_line(self.device.image)

    def _is_in_checkin(self) -> bool:
        return TEXT_CHECKIN in Ocr(OCR_EVENT_TITLE).ocr_single_line(self.device.image)

    def _checkin_enter(self) -> bool:
        """
        Returns:
            bool: False if there is no check-in event at present

        Pages:
            in: page_main
            out: check-in page, or event page if returned False
        """
        logger.info('Checkin enter')
        click = Timer(3)
        # Events shown before the list is loaded
        missing = Timer(5, count=5)
        for _ in self.loop(timeout=30):
            if self.is_in_main():
                missing.clear()
                if click.reached():
                    self.device.click(MAIN_GOTO_EVENT)
                    click.reset()
                continue
            if self.handle_reward():
                continue
            if not self._is_in_event_page():
                continue
            if self._is_in_checkin():
                return True
            for result in Ocr(OCR_EVENT_LIST).detect_and_ocr(self.device.image):
                if TEXT_CHECKIN in result.ocr_text:
                    missing.clear()
                    if click.reached():
                        self.device.click(ClickButton(area_pad(result.box, pad=-2), name='EVENT_CHECKIN'))
                        click.reset()
                    break
            else:
                missing.start()
                if missing.reached():
                    logger.info('No check-in event')
                    return False
        logger.warning('Checkin enter timeout')
        return False

    def _checkin_claimable(self):
        """
        Returns:
            ButtonWrapper: Label of the first card that can be claimed, or None
        """
        labels = [Ocr(button).ocr_single_line(self.device.image) for button in OCR_CHECKIN_LABELS]
        logger.attr('Checkin', labels)
        for button, label in zip(OCR_CHECKIN_LABELS, labels):
            if label and TEXT_CLAIMED not in label and TEXT_LOCKED not in label:
                return button
        return None

    def _checkin_claim(self) -> int:
        """
        Returns:
            int: Amount of clicks on claimable cards

        Pages:
            in: check-in page
            out: check-in page
        """
        count = 0
        click = Timer(3)
        # Cards may still be fading in
        confirm = Timer(2, count=3).start()
        for _ in self.loop(timeout=45):
            if self.handle_reward():
                confirm.reset()
                continue
            if not self._is_in_checkin():
                confirm.reset()
                continue
            button = self._checkin_claimable()
            if button is None:
                if confirm.reached():
                    break
                continue
            confirm.reset()
            if click.reached():
                if count >= 10:
                    logger.warning('Too many check-in clicks, stop')
                    break
                self.device.click(button)
                click.reset()
                count += 1
        logger.attr('CheckinClicked', count)
        return count

    def _checkin_exit(self):
        """
        Pages:
            in: event page
            out: page_main
        """
        logger.info('Checkin exit')
        click = Timer(3)
        for _ in self.loop(timeout=30):
            if self.is_in_main():
                break
            if self.handle_reward():
                continue
            if click.reached() and self._is_in_event_page():
                self.device.click(CLOSE)
                click.reset()

    def run(self):
        """
        Pages:
            in: Any
            out: page_main
        """
        if self.config.LANG != 'cn':
            logger.info('Check-in event is supported in Simplified Chinese only, skip')
            return
        self.ui_goto_main()
        if self._checkin_enter():
            self._checkin_claim()
        self._checkin_exit()
