"""The default set of voice actions."""
from __future__ import annotations

from collections.abc import Callable

import config
from actions import apps, lock, status, timers, volume
from actions.router import ActionRouter
from actions.timers import TimerService


def build_router(service: TimerService,
                 on_action: Callable[[str], None] | None = None) -> ActionRouter:
    aliases = dict(apps.DEFAULT_ALIASES)
    aliases.update(apps.parse_extra(config.EXTRA_APPS))
    actions = [
        *timers.make_actions(service),
        volume.ACTION,
        status.ACTION,
        apps.make_action(aliases),
        lock.ACTION,
    ]
    return ActionRouter(actions, on_action=on_action)
