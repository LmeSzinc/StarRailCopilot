from module.base.button import ClickButton
from module.base.timer import Timer
from module.base.utils import area_pad
from module.exception import GameStuckError
from module.logger import logger
from tasks.divergent.assets.assets_divergent_ui import *
from tasks.divergent.ui import DivergentUI, OcrDivergent, TEXT_CONFIRM

# Area types on station cards, the former the better.
# Combat is the most reliable to automate, then domains that the door can be entered directly.
# Event domains need to interact with all events first, adventure is avoided.
STATION_PRIORITY = [
    '战斗', '商店', '财富', '休整', '空白', '精英',
    '奖励', '事件', '异常', '遭遇', '铸造', '转化', '首领', '冒险',
]
# Masks at run start, the former the better. Others are chosen by order.
MASK_PRIORITY = ['战车面具', '斗士面具', '囧面具']
# Options that require choosing an additional target, which is not handled
TEXT_AVOID = ['指定']
# Default card to click if no rule matched, first card of 3-card choices
DEFAULT_CARD = ClickButton((250, 270, 350, 330), name='DU_CARD_1')
# x of each card in 3-card choices
CARD_COLUMNS = [(0, 427), (427, 853), (853, 1280)]


class DivergentChoice(DivergentUI):
    _du_choice_selected = False
    _du_choice_timer = Timer(1, count=2)
    # Consecutive choices confirmed, blessings can be chosen many times in a row
    _du_choice_count = 0

    def du_choice_reset(self):
        self._du_choice_selected = False
        self._du_choice_count = 0

    def _du_choice_target(self, title: str):
        """
        Decide which card to choose in current page.

        Returns:
            ClickButton:
        """
        ocr = OcrDivergent(OCR_DU_CHOICE)
        results = ocr.detect_and_ocr(self.device.image)

        # Area types, "选择下一站" and choices that pick an area
        stations = [r for r in results if r.ocr_text in STATION_PRIORITY]
        if stations:
            stations.sort(key=lambda r: STATION_PRIORITY.index(r.ocr_text))
            result = stations[0]
            logger.info(f'DU choice station: {result.ocr_text} from {[r.ocr_text for r in stations]}')
            return ClickButton(area_pad(result.box, pad=-2), name=f'STATION_{result.ocr_text}')

        # Masks
        masks = [r for r in results if r.ocr_text.endswith('面具') and r.box[2] < 640]
        if masks:
            def mask_key(r):
                try:
                    return MASK_PRIORITY.index(r.ocr_text), r.box[1]
                except ValueError:
                    return len(MASK_PRIORITY), r.box[1]

            masks.sort(key=mask_key)
            result = masks[0]
            logger.info(f'DU choice mask: {result.ocr_text} from {[r.ocr_text for r in masks]}')
            return ClickButton(area_pad(result.box, pad=-2), name=f'MASK_{result.ocr_text}')

        # Avoid options that need additional target
        avoid = set()
        for result in results:
            if any(text in result.ocr_text for text in TEXT_AVOID):
                x = (result.box[0] + result.box[2]) / 2
                for index, (left, right) in enumerate(CARD_COLUMNS):
                    if left <= x < right:
                        avoid.add(index)
        if avoid and len(avoid) < len(CARD_COLUMNS):
            for index, (left, right) in enumerate(CARD_COLUMNS):
                if index not in avoid:
                    x = (left + right) // 2
                    logger.info(f'DU choice card {index + 1}, avoid={sorted(avoid)}')
                    return ClickButton((x - 50, 270, x + 50, 330), name=f'DU_CARD_{index + 1}')

        logger.info('DU choice default card')
        return DEFAULT_CARD

    def handle_du_choice(self, title: str, bottom) -> bool:
        """
        Handle pages that choose one from several cards then confirm.
        Blessings, equations, curios, masks, miracles, station cards, etc.

        Args:
            title: Page title
            bottom (list[BoxedResult]): Texts at bottom

        Returns:
            bool: If clicked
        """
        if not self._du_choice_timer.reached():
            return False

        confirm = self.du_find_text(bottom, TEXT_CONFIRM)
        if self._du_choice_selected and confirm is not None:
            logger.info(f'DU choice confirm at {title}')
            self.device.click(confirm)
            self._du_choice_selected = False
            self._du_choice_timer.reset()
            # Choosing the first card then confirm repeatedly is expected
            self.device.click_record_clear()
            self._du_choice_count += 1
            if self._du_choice_count > 30:
                raise GameStuckError(f'Too many choices at {title}')
            return True

        target = self._du_choice_target(title)
        self.device.click(target)
        self._du_choice_selected = True
        self._du_choice_timer.reset()
        return True

    def handle_du_event(self) -> bool:
        """
        Handle event pages.
        Continue the dialog, confirm the option if selected, otherwise select the last option.
        The last option is usually to leave.

        Returns:
            bool: If clicked
        """
        if not self._du_choice_timer.reached():
            return False

        # Dialog not finished
        if self.match_template_luma(DU_EVENT_CONTINUE):
            self.device.click(DU_EVENT_CONTINUE)
            self.device.click_record_clear()
            self._du_choice_timer.reset()
            return True

        ocr = OcrDivergent(OCR_DU_EVENT)
        results = ocr.detect_and_ocr(self.device.image)
        if not results:
            return False
        confirm = self.du_find_text(results, TEXT_CONFIRM)
        if confirm is not None:
            logger.info('DU event confirm')
            self.device.click(confirm)
            self.device.click_record_clear()
        else:
            result = max(results, key=lambda r: r.box[3])
            logger.info(f'DU event click: {result.ocr_text}')
            self.device.click(ClickButton(area_pad(result.box, pad=-2), name='DU_EVENT_OPTION'))
        self._du_choice_timer.reset()
        self._du_choice_count += 1
        if self._du_choice_count > 30:
            raise GameStuckError('Too many clicks at event')
        return True
