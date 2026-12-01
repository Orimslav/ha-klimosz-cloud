"""Fetch all entities in one request, outside the HA event loop."""
import logging
from datetime import timedelta

from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import ApiError, AuthenticationError
from .const import DEFAULT_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)


class KlimoszCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, client):
        self.client = client
        interval = entry.options.get(CONF_SCAN_INTERVAL, entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_INTERVAL))
        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry,
                         update_interval=timedelta(seconds=interval))

    async def _async_update_data(self):
        try:
            return await self.hass.async_add_executor_job(self.client.fetch)
        except AuthenticationError as exc:
            raise ConfigEntryAuthFailed("Klimosz login requires attention") from exc
        except ApiError as exc:
            raise UpdateFailed(f"Klimosz status unavailable: {exc}") from exc
