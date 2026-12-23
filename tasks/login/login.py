import re

from module.base.button import Button, ButtonWrapper, ClickButton
from module.base.timer import Timer
from module.base.utils import area_pad
from module.exception import GameNotRunningError
from module.logger import logger
from module.ocr.ocr import Ocr
from tasks.base.assets.assets_base_page import CHARACTER_CHECK, CLOSE
from tasks.base.page import page_main
from tasks.combat.assets.assets_combat_interact import MAP_LOADING
from tasks.login.agreement import AgreementHandler
from tasks.login.assets.assets_login import *
from tasks.login.assets.assets_login_popup import *
from tasks.login.cloud import LoginAndroidCloud
from tasks.login.uid import UIDHandler
from tasks.rogue.blessing.ui import RogueUI

STORE_PACKAGE = 'com.android.vending'
# Google Play button that updates the app, in different system languages
STORE_UPDATE = ['Update', '更新', 'アップデート', 'Actualizar']
OCR_STORE = ButtonWrapper(
    name='OCR_STORE',
    share=Button(file='', area=(0, 0, 1280, 720), search=(0, 0, 1280, 720), color=(0, 0, 0), button=(0, 0, 1280, 720)),
)


class Login(LoginAndroidCloud, RogueUI, AgreementHandler, UIDHandler):
    _login_du_run = False

    def _handle_app_login(self):
        """
        Pages:
            in: Any page
            out: page_main

        Raises:
            GameStuckError:
            GameTooManyClickError:
            GameNotRunningError:
        """
        logger.hr('App login')
        orientation_timer = Timer(5)
        startup_timer = Timer(5).start()
        app_timer = Timer(5).start()
        start_success = False
        start_timeout = Timer(30).start()
        login_success = False
        first_map_loading = True
        du_timer = Timer(3).start()
        self._login_du_run = False
        self.device.stuck_record_clear()

        while 1:
            # Watch if game alive
            if app_timer.reached():
                if self.device.app_is_running():
                    start_success = True
                elif self.handle_store_update():
                    start_timeout.reset()
                    startup_timer.reset()
                else:
                    if start_success:
                        logger.error('Game died during launch')
                        raise GameNotRunningError('Game not running')
                    else:
                        if start_timeout.reached():
                            logger.error('Game not started after 30s')
                            raise GameNotRunningError('Game not running')
                app_timer.reset()
            # Watch device rotation
            if not login_success and orientation_timer.reached():
                # Screen may rotate after starting an app
                self.device.get_orientation()
                orientation_timer.reset()

            self.device.screenshot()

            # End
            # Game client requires at least 5s to start
            # The first few frames might be captured before app_stop(), ignore them
            if startup_timer.reached():
                if self.ui_page_appear(page_main):
                    logger.info('Login to main confirm')
                    self._login_du_run = self.is_in_du_run()
                    break
                # Game resumes a Divergent Universe run in progress
                if du_timer.reached():
                    du_timer.reset()
                    if self.is_in_du_run():
                        self._login_du_run = True
                        break

            # Watch resource downloading and loading
            if self.appear(LOGIN_LOADING, interval=5):
                logger.info('Game resources downloading or loading')
                self.device.stuck_record_clear()
                app_timer.reset()
                orientation_timer.reset()
            # Watch map loading
            if first_map_loading and self.appear(MAP_LOADING, similarity=0.75):
                logger.info('Map loading')
                # Reset stuck record after map loading to extend wait time on slow devices
                self.device.stuck_record_clear()
                first_map_loading = False
                continue

            # Error
            # Unable to initialize Unity Engine
            if self.match_template_luma(UNITY_ENGINE_ERROR):
                logger.error('Unable to initialize Unity Engine')
                self.device.app_stop()
                raise GameNotRunningError('Unable to initialize Unity Engine')
            # Login
            if self.is_in_login_confirm(interval=5):
                self.device.click(LOGIN_CONFIRM)
                # Reset stuck record to extend wait time on slow devices
                self.device.stuck_record_clear()
                login_success = True
                continue
            if self.handle_user_agreement():
                continue
            if self.handle_account_confirm():
                continue
            # Additional
            if self.handle_popup_single():
                continue
            if self.handle_popup_confirm():
                continue
            if self.ui_additional():
                continue
            if self.handle_login_popup():
                continue
            if self.handle_blessing():
                continue

        return True

    def is_in_du_run(self) -> bool:
        """
        Returns:
            bool: If in a page or map of a Divergent Universe run in progress
        """
        from tasks.divergent.ui import DivergentUI
        from tasks.divergent.assets.assets_divergent_ui import DU_MAP_EXIT
        if self.match_template_luma(DU_MAP_EXIT) or DivergentUI.is_in_du_page(self):
            logger.info('Login to Divergent Universe run in progress')
            return True
        return False

    def finish_du_run(self):
        """
        Pages:
            in: Divergent Universe run in progress
            out: page_main
        """
        from tasks.divergent.divergent import DivergentUniverse
        du = DivergentUniverse(config=self.config, device=self.device)
        du.du_run()
        du.du_exit_main()

    def _game_version(self) -> str:
        output = self.device.adb_shell(['dumpsys', 'package', self.device.package])
        res = re.search(r'versionName=(\S+)', output)
        return res.group(1) if res else ''

    def handle_store_update(self) -> bool:
        """
        Game popup "游戏已有新版本" redirects to Google Play when game client is outdated.
        Click update in Google Play, wait until installed, then start game again.

        Returns:
            bool: If game client updated
        """
        if self.device.app_current() != STORE_PACKAGE:
            return False
        logger.hr('Game client update')
        version = self._game_version()
        logger.info(f'Game client version: {version}')
        timeout = Timer(900).start()
        click_timer = Timer(10)
        while 1:
            if timeout.reached():
                logger.error('Game client update timeout')
                raise GameNotRunningError('Game client update timeout')
            current = self._game_version()
            if current != version:
                logger.info(f'Game client updated: {version} -> {current}')
                break
            # Waiting in store is expected
            self.device.stuck_record_clear()
            if click_timer.reached():
                # UI hierarchy dump crashes BlueStacks Air on mac, find the button by OCR
                self.device.screenshot()
                for result in Ocr(OCR_STORE).detect_and_ocr(self.device.image):
                    if result.ocr_text.strip() in STORE_UPDATE:
                        logger.info(f'Store update: {result.ocr_text}')
                        self.device.click(ClickButton(area_pad(result.box, pad=-2), name='STORE_UPDATE'))
                        click_timer.reset()
                        break
            self.device.sleep(5)

        self.device.stuck_record_clear()
        self.device.click_record_clear()
        self.device.app_start()
        return True

    def handle_account_confirm(self):
        """
        ACCOUNT_CONFIRM is not a multi-server assets as text language is not detected before log in.
        It just detects all languages.

        ACCOUNT_CONFIRM doesn't appear in most times, sometimes game client won't auto login but requiring you to
        click login even if there is only one account.

        Returns:
            bool: If clicked
        """
        if self.appear_then_click(ACCOUNT_CONFIRM):
            return True
        return False

    def handle_login_popup(self):
        """
        Returns:
            bool: If clicked
        """
        # 4.7 AeonAha popup
        if self.match_template_luma(ADVERTISE_AeonAha, interval=2):
            logger.info(f'{ADVERTISE_AeonAha} -> {CLOSE}')
            self.device.click(CLOSE)
            return True
        # 4.4 HimekoNova popup
        # if self.match_template_luma(ADVERTISE_HimekoNova, interval=2):
        #     logger.info(f'{ADVERTISE_HimekoNova} -> {CLOSE}')
        #     self.device.click(CLOSE)
        #     return True
        # 4.2 SilverWolfLV999 popup
        # if self.match_template_luma(ADVERTISE_SilverWolfLV999, interval=2):
        #     logger.info(f'{ADVERTISE_SilverWolfLV999} -> {CLOSE}')
        #     self.device.click(CLOSE)
        #     return True
        # 4.0 ADVERTISE for new world
        # if self.match_template_luma(ADVERTISE_Planarcadia, interval=2):
        #     self.device.click(ADVERTISE_Planarcadia)
        #     return True
        # 3.7 ADVERTISE_Cyrene popup
        # if self.match_template_luma(ADVERTISE_Cyrene, interval=2):
        #     logger.info(f'{ADVERTISE_Cyrene} -> {CLOSE}')
        #     self.device.click(CLOSE)
        #     return True
        # if self.match_template_luma(MAIL_Cyrene, interval=2):
        #     self.device.click(MAIL_Cyrene)
        #     return True
        # 3.2 Castorice popup that advertise you go gacha, but no, close it
        # if self.handle_ui_close(ADVERTISE_Castorice, interval=2):
        #     return True
        # homecoming popup
        if self.handle_ui_close(HOMECOMING_TITLE, interval=2):
            return True
        # Might enter page_character while clicking CLOSE
        if self.handle_ui_close(CHARACTER_CHECK, interval=2):
            return True
        return False

    def handle_app_login(self):
        logger.info('handle_app_login')
        self.device.screenshot_interval_set(1.0)
        self.device.stuck_timer = Timer(300, count=300).start()
        try:
            self._handle_app_login()
        finally:
            self.device.screenshot_interval_set()
            self.device.stuck_timer = Timer(60, count=60).start()
        if self._login_du_run:
            self._login_du_run = False
            self.finish_du_run()

    def app_stop(self):
        logger.hr('App stop')
        if self.config.is_cloud_game:
            self.cloud_exit()
        self.device.app_stop()

    def app_start(self):
        logger.hr('App start')
        self.device.app_start()

        if self.config.is_cloud_game:
            self.device.dump_hierarchy()
            self.cloud_enter_game()
        else:
            self.handle_app_login()

    def app_restart(self):
        logger.hr('App restart')
        self.device.app_stop()
        self.device.app_start()

        if self.config.is_cloud_game:
            self.device.dump_hierarchy()
            self.cloud_enter_game()
        else:
            self.handle_app_login()

        self.config.task_delay(server_update=True)
