import re

from module.base.button import ClickButton
from module.base.utils import area_pad
from module.logger import logger
from module.ocr.ocr import Ocr
from tasks.base.assets.assets_base_main_page import OCR_MAP_NAME
from tasks.base.ui import UI
from tasks.divergent.assets.assets_divergent_ui import *

# In-game texts, Divergent Universe is currently handled in Simplified Chinese only
TEXT_HEADER = '差分宇宙'
TEXT_BLANK_CLOSE = '空白'
TEXT_CONFIRM = ['确认', '确定']
TEXT_LAUNCH = '启动'
TEXT_CONTINUE = '继续进度'
TEXT_MODE_SELECT = '模式选择'
TEXT_STANDARD_OPERATION = '常规演算'
TEXT_PERIODIC_OPERATION = '周期演算'
TEXT_UNFINISHED = '未完成'
TEXT_RETURN_MAIN = '返回主界面'
TEXT_EVENT = '事件'
# Pages that view something, entered by accident
TEXT_VIEW = '查看'
# Choosing a station card
TEXT_STATION = ['下一站', '站点卡']
# Piles of station cards, not cards
TEXT_STATION_PILE = ['待抽区', '弃牌区']
# Interactions in map
TEXT_INTERACT_DOOR = '随意门'
TEXT_INTERACT_OTHERS = ['事件', '战利品']

DOMAIN_COMBAT = ['战斗', '精英', '首领', '转化']
# Domains having event objects at both sides of the door,
# the door stays inactive until all of them are interacted
DOMAIN_EVENT = ['事件', '奖励', '异常', '遭遇']
REGEX_FLOOR = re.compile(r'(\d+)\s*[/／]\s*13')


class OcrDivergent(Ocr):
    def after_process(self, result):
        result = super().after_process(result)
        result = result.replace('　', '').replace(' ', '')
        return result


class DivergentUI(UI):
    def is_in_du_page(self) -> bool:
        """
        Returns:
            bool: If in a page with "差分宇宙" header at top-left,
                which are pages of choices, mode select, difficulty select.
        """
        ocr = OcrDivergent(OCR_DU_HEADER)
        return TEXT_HEADER in ocr.ocr_single_line(self.device.image)

    def du_title(self) -> str:
        """
        Returns:
            str: Page title under "差分宇宙" header, such as "选择祝福", "模式选择".
                Empty string if not in such pages.
        """
        ocr = OcrDivergent(OCR_DU_TITLE)
        return ocr.ocr_single_line(self.device.image)

    def du_bottom(self):
        """
        Returns:
            list[BoxedResult]: Texts at bottom, such as "确认", "点击空白处关闭", "启动「差分宇宙」"
        """
        ocr = OcrDivergent(OCR_DU_CONFIRM)
        return ocr.detect_and_ocr(self.device.image)

    @staticmethod
    def du_find_text(results, keywords):
        """
        Args:
            results (list[BoxedResult]):
            keywords (str, list[str]):

        Returns:
            ClickButton: Or None if not found
        """
        if isinstance(keywords, str):
            keywords = [keywords]
        for result in results:
            for keyword in keywords:
                if keyword in result.ocr_text:
                    return ClickButton(area_pad(result.box, pad=-2), name=result.ocr_text)
        return None

    def is_in_du_map(self) -> bool:
        return self.match_template_luma(DU_MAP_EXIT) and self.is_in_main()

    def du_domain(self):
        """
        Returns:
            tuple[int, str]: (floor, domain_type), such as (2, '战斗')
                floor is 0 if failed to parse

        Pages:
            in: is_in_du_map
        """
        ocr = OcrDivergent(OCR_MAP_NAME)
        text = ocr.ocr_single_line(self.device.image)
        floor = 0
        res = REGEX_FLOOR.search(text)
        if res:
            floor = int(res.group(1))
        domain = ''
        if '-' in text:
            domain = text.rsplit('-', 1)[-1]
            # Remove the arrow after domain name
            domain = re.sub(r'[^一-鿿]', '', domain)
            # Domain names have 2 characters, OCR may add a stray "一" from the arrow
            domain = domain[:2]
        return floor, domain

    def du_interact(self) -> str:
        """
        Returns:
            str: Text of interaction in map, such as "随意门", "事件".
                Empty string if no known interaction appeared.

        Pages:
            in: is_in_du_map
        """
        ocr = OcrDivergent(OCR_DU_INTERACT)
        text = ocr.ocr_single_line(self.device.image)
        if TEXT_INTERACT_DOOR in text:
            return TEXT_INTERACT_DOOR
        for keyword in TEXT_INTERACT_OTHERS:
            if keyword in text:
                return keyword
        return ''

    def handle_du_blank_close(self, results, interval=1.5):
        """
        Popups with "点击空白处关闭"
        """
        button = self.du_find_text(results, TEXT_BLANK_CLOSE)
        if button is None:
            return False
        if not self.interval_is_reached(DU_BLANK_CLOSE, interval=interval):
            return False
        logger.info(f'DU blank close: {button}')
        self.device.click(DU_BLANK_CLOSE)
        self.interval_reset(DU_BLANK_CLOSE, interval=interval)
        return True
