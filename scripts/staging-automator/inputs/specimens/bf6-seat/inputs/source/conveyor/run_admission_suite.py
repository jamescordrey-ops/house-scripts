"""Run the full unmodified offline fixture suite with explicit telemetry wiring."""
import sys
import unittest
from unittest.mock import patch

import conveyor


def synthetic_observation(machine, challenge):
    now = conveyor.time.time()
    stamp = max(0, now - 10)
    used = 25.0
    return {'challenge': challenge,
            'date': conveyor.datetime.fromtimestamp(now, conveyor._ADMISSION_TIMEZONE).date().isoformat(),
            'scan_start': now, 'scan_finish': now, 'sample_mtime': stamp,
            'sample_at': stamp, 'resets_at': int(now + 1800), 'used_percent': used,
            'control_mtime': stamp,
            'day_start_used': 20.0, 'global_daily_cap': 12.0}


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.discover('tests')
    with patch.object(conveyor, '_read_admission_host', side_effect=synthetic_observation):
        outcome = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(not outcome.wasSuccessful())
