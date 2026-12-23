from module.base.button import ClickButton
from module.base.timer import Timer
from module.base.utils import area_pad
from module.exception import GameStuckError
from module.logger import logger
from tasks.divergent.assets.assets_divergent_ui import *
from tasks.divergent.ui import DivergentUI, OcrDivergent, TEXT_CONFIRM, TEXT_STATION, TEXT_STATION_PILE

# Area types on station cards, the former the better.
# Combat is the most reliable to automate, then domains that the door can be entered directly.
# Event domains need to interact with all events first, adventure is avoided.
STATION_PRIORITY = [
    '战斗', '商店', '财富', '休整', '空白', '精英',
    '奖励', '事件', '异常', '遭遇', '铸造', '转化', '首领', '冒险',
]
# Masks at run start, the former the better. Others are chosen by order.
MASK_PRIORITY = ['战车面具', '斗士面具', '囧面具']
# Default card to click if no text detected, first card of 3-card choices
DEFAULT_CARD = ClickButton((250, 270, 350, 330), name='DU_CARD_1')
# Current mask card at bottom-left of the mask page that has "选择一张面具" at right, below OCR_DU_CHOICE
MASK_CARD = ClickButton((110, 590, 390, 640), name='DU_MASK_CARD')
# Area that names of cards are in
CARD_NAME_AREA = (100, 280, 1280, 460)


class DivergentChoice(DivergentUI):
    _du_choice_selected = False
    _du_choice_timer = Timer(1, count=2)
    # Consecutive choices confirmed, blessings can be chosen many times in a row
    _du_choice_count = 0
    # Clicks on the mask page that has "选择一张面具" at right
    _du_mask_prompt = 0

    def du_choice_reset(self):
        self._du_choice_selected = False
        self._du_choice_count = 0
        self._du_mask_prompt = 0

    def _du_choice_target(self, title: str):
        """
        Decide which card to choose in current page.

        Returns:
            ClickButton: Or None if cards are not loaded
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

        if any(text in title for text in TEXT_STATION):
            # Station cards are still flying in
            logger.info('DU choice station cards not loaded')
            return None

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

        # Mask page with the current mask at bottom-left and "选择一张面具" at right.
        # Not yet known which one responds, so click them in turn.
        prompt = [r for r in results if '选择' in r.ocr_text and '面具' in r.ocr_text]
        if prompt:
            self._du_mask_prompt += 1
            if self._du_mask_prompt % 2:
                logger.info('DU choice mask prompt')
                return ClickButton(area_pad(prompt[0].box, pad=-2), name='DU_MASK_PROMPT')
            logger.info('DU choice mask card')
            return MASK_CARD

        # First card, the leftmost text among card names.
        # Number of cards varies from 2 to 3, so cards are not at fixed positions.
        cards = [r for r in results if CARD_NAME_AREA[1] <= (r.box[1] + r.box[3]) / 2 <= CARD_NAME_AREA[3]
                 and r.box[0] >= CARD_NAME_AREA[0] and r.ocr_text not in TEXT_STATION_PILE]
        if cards:
            result = min(cards, key=lambda r: r.box[0])
            logger.info(f'DU choice first card: {result.ocr_text}')
            return ClickButton(area_pad(result.box, pad=-2), name='DU_CARD_1')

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
        if target is None:
            return False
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
