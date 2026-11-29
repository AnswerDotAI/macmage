r"""Small polling utilities shared across `macmage`.

Use `wait_until` when waiting for an external macOS state transition (such as a LaunchAgent stopping or a keyboard layout query succeeding) without blocking indefinitely.
"""
# - order: 9
# - title: Utilities

from fastcore.utils import *
import time

__all__ = ['wait_until']


def wait_until(
    f:callable, # Called repeatedly until it returns a truthy value
    secs:float=5, # Maximum seconds to wait before giving up
    pause:float=0.05, # Seconds to sleep between polls
): # First truthy result returned by `f`, or `None` once `secs` elapses
    r"""Poll `f` until it returns a truthy value, or `None` after `secs` seconds.

    ```{python}
    it = iter([None, False, 'ready'])
    assert wait_until(lambda: next(it), secs=1, pause=0.001) == 'ready'
    ```
    """
    end = time.time()+secs
    while True:
        res = f()
        if res: return res
        if time.time()>=end: return None
        time.sleep(pause)
