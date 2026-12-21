"""The default set of voice actions."""
from __future__ import annotations

from collections.abc import Callable

import config
from actions.spotify_api import SpotifyAPI
from actions import runner, alarms, diagnose, apps, lock, spotify, spotify_search, status, timers, volume
from actions.router import ActionRouter
from actions.timers import TimerService


def build_router(service: TimerService,
                 on_action: Callable[[str], None] | None = None) -> ActionRouter:
    discovered = apps.discover() if config.APP_DISCOVERY else None
    actions = [
        *alarms.make_actions(),             # before timers: "cancel my alarms" is ours
        *timers.make_actions(service),
        volume.ACTION,
        spotify.make_action(
            (lambda: SpotifyAPI(config.SPOTIFY_CLIENT_ID)) if config.SPOTIFY_CLIENT_ID else None),
        (spotify_search.make_action(config.SPOTIFY_CLIENT_ID) if config.SPOTIFY_CLIENT_ID
         else spotify_search.make_fallback()),
        status.ACTION,
        apps.make_action(discovered=discovered, extra=apps.parse_extra(config.EXTRA_APPS),
                         verify=apps.wait_for_app, last_error=runner.last_launch_error),
        lock.ACTION,
    ]
    router = ActionRouter(actions, on_action=on_action)
    router.register(diagnose.make_action(lambda: router.history))
    return router
