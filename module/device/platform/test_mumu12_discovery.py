import json
import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != 'win32', reason='Windows MuMu12 platform only')


def write_vm_config(folder, adb_port):
    """Write a MuMu 6 style configs/vm_config.json"""
    configs = folder / 'configs'
    configs.mkdir(parents=True, exist_ok=True)
    data = {'vm': {'nat': {'port_forward': {'adb': {'host_port': str(adb_port)}}}}}
    (configs / 'vm_config.json').write_text(json.dumps(data), encoding='utf-8')


def write_nemu(folder, name, hostport=None):
    """Write a VirtualBox style .nemu, hostport=None writes no port forward record"""
    folder.mkdir(parents=True, exist_ok=True)
    forward = ''
    if hostport:
        forward = (
            f'<Forwarding name="VBOX_PORT_FORWARDING_1" proto="1" '
            f'hostip="127.0.0.1" hostport="{hostport}" guestport="5555"/>'
        )
    xml = (
        f'<VirtualBox><Machine name="{name}" uuid="{{00000000-0000-0000-0000-000000000000}}">'
        f'<Network><Adapter slot="0"><NAT>{forward}</NAT></Adapter></Network>'
        f'</Machine></VirtualBox>'
    )
    (folder / f'{name}.nemu').write_text(xml, encoding='utf-8')


def mumu_instances(tmp_path):
    from module.device.platform.emulator_windows import Emulator

    emulator = Emulator(str(tmp_path / 'shell' / 'MuMuPlayer.exe'))
    return {instance.name: instance.serial for instance in emulator.iter_instances()}


def test_mumu6_instance_without_nemu(tmp_path):
    # MuMu 6 removes .nemu on reset or upgrade, only vm_config.json remains
    write_vm_config(tmp_path / 'vms' / 'MuMuPlayer-12.0-0', 16384)
    write_vm_config(tmp_path / 'vms' / 'MuMuPlayer-12.0-1', 16416)

    assert mumu_instances(tmp_path) == {
        'MuMuPlayer-12.0-0': '127.0.0.1:16384',
        'MuMuPlayer-12.0-1': '127.0.0.1:16416',
    }


def test_default_instance_id_zero_is_not_skipped(tmp_path):
    # .nemu without port forward record, and a folder without .nemu at all
    write_nemu(tmp_path / 'vms' / 'MuMuPlayer-12.0-0', 'MuMuPlayer-12.0-0')
    (tmp_path / 'vms' / 'MuMuPlayer-12.0-1').mkdir(parents=True)
    (tmp_path / 'vms' / 'unknown').mkdir(parents=True)

    assert mumu_instances(tmp_path) == {
        'MuMuPlayer-12.0-0': '127.0.0.1:16384',
        'MuMuPlayer-12.0-1': '127.0.0.1:16416',
    }


def test_nemu_forward_record_and_vm_config_priority(tmp_path):
    write_nemu(tmp_path / 'vms' / 'MuMuPlayer-12.0-0', 'MuMuPlayer-12.0-0', hostport=16500)
    assert mumu_instances(tmp_path)['MuMuPlayer-12.0-0'] == '127.0.0.1:16500'

    # vm_config.json is rewritten on every launch, .nemu may be stale
    write_vm_config(tmp_path / 'vms' / 'MuMuPlayer-12.0-0', 16385)
    assert mumu_instances(tmp_path)['MuMuPlayer-12.0-0'] == '127.0.0.1:16385'


def test_find_emulator_instance_by_instance_id():
    from module.device.platform.emulator_windows import EmulatorInstance
    from module.device.platform.platform_windows import PlatformWindows

    class Platform(PlatformWindows):
        def __init__(self):
            self.serial = '127.0.0.1:16384'

    path = 'C:/Program Files/Netease/MuMu Player 12/shell/MuMuPlayer.exe'
    platform = Platform()
    platform.all_emulator_instances = [
        EmulatorInstance(serial='127.0.0.1:16385', name='MuMuPlayer-12.0-0', path=path),
        EmulatorInstance(serial='127.0.0.1:16416', name='MuMuPlayer-12.0-1', path=path),
    ]

    # Configured serial is 16384 while the instance listens on 16385
    instance = platform.find_emulator_instance(serial='127.0.0.1:16384')
    assert instance is not None
    assert instance.name == 'MuMuPlayer-12.0-0'
    # A serial that belongs to no instance is still rejected
    assert platform.find_emulator_instance(serial='127.0.0.1:19999') is None


def test_emulator_start_watch_syncs_online_serial(monkeypatch):
    from module.device.platform import platform_windows
    from module.device.platform.platform_windows import PlatformWindows

    class FakeTimer:
        def __init__(self, limit=0, count=3):
            self.count = count
            self.ticks = 0

        def start(self):
            return self

        def reset(self):
            return self

        def wait(self):
            self.ticks += 1
            return True

        def reached(self):
            self.ticks += 1
            return self.ticks >= self.count

    class FakeDevices:
        def __init__(self, device):
            self.device = device

        def __bool__(self):
            return self.device is not None

        def select(self, **kwargs):
            return self

        def first_or_none(self):
            return self.device

    class Platform(PlatformWindows):
        def __init__(self):
            self.serial = '127.0.0.1:16384'
            self.emulator_instance = SimpleNamespace(serial='127.0.0.1:16385')

        def list_device(self):
            return FakeDevices(SimpleNamespace(status='device', serial='127.0.0.1:16385'))

        def adb_shell(self, cmd, **kwargs):
            return 'pong'

        def list_known_packages(self, show_log=True):
            return ['com.miHoYo.hkrpg']

    monkeypatch.setattr(platform_windows, 'get_focused_window', lambda: 0)
    monkeypatch.setattr(platform_windows, 'Timer', FakeTimer)

    platform = Platform()
    assert platform.emulator_start_watch() is True
    assert platform.serial == '127.0.0.1:16385'
