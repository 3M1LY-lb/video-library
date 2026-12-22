"""Hypothesis profiles for the property suite.

Each runner imports this package before any test module, so the profile
loads here. The `HYPOTHESIS_PROFILE` environment variable names the
profile: `dev`, the default, runs 100 examples per test. `ci` runs 1000
on the built-in profile `ci`, which draws the same examples in each run
and keeps no failing example. Neither profile sets a deadline, because
each example writes and reads files, and file work takes a different
time on each machine. Hypothesis reads `HYPOTHESIS_NO_PLUGINS` at its
first import, so this package sets it first, also for a run outside the
task `property`.
"""

from os import environ

environ['HYPOTHESIS_NO_PLUGINS'] = '1'

from hypothesis import settings

settings.register_profile('dev', max_examples=100, deadline=None)
settings.register_profile(
    'ci', settings.get_profile('ci'), max_examples=1000, deadline=None
)
settings.load_profile(environ.get('HYPOTHESIS_PROFILE', 'dev'))
