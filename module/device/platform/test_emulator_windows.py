import sys

import pytest


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows emulator discovery')
def test_mumu_instances_without_port_forwarding(tmp_path):
    from module.device.platform.emulator_windows import Emulator

    for name in ['MuMuPlayer-12.0-0', 'MuMuPlayer-12.0-1', 'unknown']:
        folder = tmp_path / 'vms' / name
        folder.mkdir(parents=True)
        (folder / 'instance.nemu').write_text('<Machine/>')

    emulator = Emulator(str(tmp_path / 'shell' / 'MuMuPlayer.exe'))
    assert {instance.name: instance.serial for instance in emulator.iter_instances()} == {
        'MuMuPlayer-12.0-0': '127.0.0.1:16384',
        'MuMuPlayer-12.0-1': '127.0.0.1:16416',
    }
