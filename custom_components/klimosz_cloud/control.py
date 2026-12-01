"""Shared write path for controllable parameters; never optimistically changes state."""
import asyncio

from homeassistant.exceptions import HomeAssistantError

from .api import ApiError

# One lock for all controls: the gateway handles a single command at a time.
_COMMAND_LOCK = asyncio.Lock()


async def async_write(entity, func, *args):
    if _COMMAND_LOCK.locked():
        raise HomeAssistantError("A Klimosz command is already in progress")
    async with _COMMAND_LOCK:
        try:
            data = await entity.hass.async_add_executor_job(func, *args)
        except ApiError as exc:
            await entity.coordinator.async_request_refresh()
            raise HomeAssistantError(str(exc)) from exc
        entity.coordinator.async_set_updated_data(data)
