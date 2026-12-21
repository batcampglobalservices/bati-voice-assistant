"""The default set of voice actions."""
from __future__ import annotations

from collections.abc import Callable

import config
from actions import alarms, apps, lock, spotify, status, timers, volume
from actions.router import ActionRouter
from actions.timers import TimerService


def build_router(service: TimerService,
                 on_action: Callable[[str], None] | None = None) -> ActionRouter:
    discovered = apps.discover() if config.APP_DISCOVERY else None
    actions = [
        *alarms.make_actions(),             # before timers: "cancel my alarms" is ours
        *timers.make_actions(service),
        volume.ACTION,
        spotify.ACTION,
        status.ACTION,
        apps.make_action(discovered=discovered, extra=apps.parse_extra(config.EXTRA_APPS)),
        lock.ACTION,
    ]
    return ActionRouter(actions, on_action=on_action)
