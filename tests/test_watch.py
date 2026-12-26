"A saved configuration wakes the agent after config loading has returned and its local objects have been collected."
import os, subprocess, sys


def test_config_reload(tmp_path):
    config = tmp_path/'macmage'
    config.mkdir()
    (config/'config.py').write_text('''import asyncio, gc
from pathlib import Path

def edit():
    gc.collect()
    Path(__file__).write_text('# saved configuration\\n')

asyncio.get_running_loop().call_soon(edit)
''')
    run = 'from macmage import _load_config, run_loop, _st_config; assert not _st_config()[0]; run_loop(_load_config); assert _st_config()[0]'
    log = config/'stderr.log'
    with log.open('w') as err:
        r = subprocess.run([sys.executable, '-c', run], stderr=err, timeout=5,
            env=dict(os.environ, XDG_CONFIG_HOME=str(tmp_path), XDG_STATE_HOME=str(tmp_path)))
    assert r.returncode == 0, log.read_text()
