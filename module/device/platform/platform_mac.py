import os
import subprocess
import time

from module.base.decorator import cached_property, del_cached_property
from module.base.timer import Timer
from module.device.platform.emulator_base import EmulatorInstanceBase
from module.device.platform.platform_base import PlatformBase
from module.exception import EmulatorNotRunningError
from module.logger import logger

# BlueStacks Air, the BlueStacks for macOS
BLUESTACKS_APP = '/Applications/BlueStacks.app'
BLUESTACKS_BUNDLE_ID = 'com.now.gg.BlueStacks'
BLUESTACKS_PROCESS = 'BlueStacks.app/Contents/MacOS/BlueStacks'


class PlatformMac(PlatformBase):
    @cached_property
    def emulator_instance(self) -> "EmulatorInstanceBase | None":
        """
        Only BlueStacks Air at localhost is supported, it has one instance only.
        """
        if not os.path.exists(BLUESTACKS_APP):
            logger.info(f'{BLUESTACKS_APP} not found, emulator start/stop is not supported')
            return None
        if not self.serial.startswith('127.0.0.1:'):
            logger.info(f'Serial {self.serial} is not at localhost, emulator start/stop is not supported')
            return None
        instance = EmulatorInstanceBase(serial=self.serial, name='BlueStacks', path=BLUESTACKS_APP)
        logger.info(f'Emulator instance: {instance}')
        return instance

    @staticmethod
    def _bluestacks_running() -> bool:
        result = subprocess.run(['pgrep', '-f', BLUESTACKS_PROCESS], capture_output=True)
        return result.returncode == 0

    def _adb_run(self, *args, timeout=10) -> str:
        try:
            result = subprocess.run(
                [self.adb_binary, *args], capture_output=True, text=True, timeout=timeout)
            return result.stdout.strip()
        except subprocess.TimeoutExpired:
            return ''

    def _emulator_wait_booted(self, timeout=180) -> bool:
        """
        Wait until adb connected and android finished booting.
        """
        timeout = Timer(timeout).start()
        while 1:
            if timeout.reached():
                logger.warning('Wait emulator boot timeout')
                return False
            self._adb_run('connect', self.serial)
            if self._adb_run('-s', self.serial, 'shell', 'getprop', 'sys.boot_completed') == '1':
                logger.info('Emulator booted')
                return True
            time.sleep(2)

    def emulator_start(self):
        logger.hr('Emulator start', level=1)
        if self.emulator_instance is None:
            return False
        for _ in range(3):
            if not self._bluestacks_running():
                logger.info(f'Start {BLUESTACKS_APP}')
                subprocess.run(['open', '-g', '-b', BLUESTACKS_BUNDLE_ID])
            if self._emulator_wait_booted():
                # Android is booted but services may not be ready yet
                time.sleep(5)
                return True
            logger.warning('Emulator failed to boot, restart it')
            self.emulator_stop()
        logger.error('Failed to start emulator after 3 trials')
        return False

    def emulator_stop(self):
        logger.hr('Emulator stop', level=1)
        if not self._bluestacks_running():
            logger.info('Emulator is not running')
            return True
        self._adb_run('disconnect', self.serial)
        # Quitting from the app menu pops up a confirmation, so terminate it directly
        subprocess.run(['pkill', '-TERM', '-f', BLUESTACKS_PROCESS])
        timeout = Timer(20).start()
        while self._bluestacks_running():
            if timeout.reached():
                logger.warning('Emulator did not quit, kill it')
                subprocess.run(['pkill', '-KILL', '-f', BLUESTACKS_PROCESS])
                time.sleep(3)
                break
            time.sleep(1)
        logger.info('Emulator stopped')
        return True

    def adb_reconnect(self):
        """
        Emulator may be closed while Alas is running, such as waiting for the next task.
        Start it when reconnecting, instead of failing.
        """
        try:
            return super().adb_reconnect()
        except EmulatorNotRunningError:
            if self.emulator_instance is None:
                raise
            logger.warning('Emulator closed while running, start it')
            if not self.emulator_start():
                raise
            # Connections to services inside the old emulator are dead
            del_cached_property(self, 'u2')
            return super().adb_reconnect()

    def emulator_restart(self):
        """
        Restart emulator and reconnect, for emulator in a broken state.

        Returns:
            bool: If success
        """
        logger.hr('Emulator restart', level=1)
        if self.emulator_instance is None:
            return False
        self.emulator_stop()
        if not self.emulator_start():
            return False
        self.adb_reconnect()
        # Connections to services inside the old emulator are dead
        del_cached_property(self, 'u2')
        return True
