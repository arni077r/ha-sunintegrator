"""Config flow SunIntegrator."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
)

from .const import (
    CONF_CALC_DAILY,
    CONF_MAX_FAILURES,
    CONF_SCAN_INTERVAL,
    CONF_SOURCE,
    DEFAULT_MAX_FAILURES,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .coordinator import FETCH_ERRORS, SunConfigEntry, async_fetch, parse


async def _validate(
    hass: HomeAssistant, source: str
) -> tuple[dict[str, Any] | None, str | None]:
    if not source.startswith(("http://", "https://")) and not hass.config.is_allowed_path(
        source
    ):
        return None, "path_not_allowed"
    try:
        return parse(await async_fetch(hass, source)), None
    except ValueError:
        return None, "invalid_data"
    except FETCH_ERRORS:
        return None, "cannot_connect"


def _schema(
    source: str,
    interval: int,
    max_fail: int,
    calc_options: dict[str, str] | None = None,
    calc_selected: list[str] | None = None,
) -> vol.Schema:
    fields: dict[Any, Any] = {
        vol.Required(CONF_SOURCE, default=source): str,
        vol.Required(CONF_SCAN_INTERVAL, default=interval): vol.All(
            vol.Coerce(int), vol.Range(min=5, max=3600)
        ),
        vol.Required(CONF_MAX_FAILURES, default=max_fail): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=1000)
        ),
    }
    if calc_options:
        fields[vol.Optional(CONF_CALC_DAILY, default=calc_selected or [])] = (
            SelectSelector(
                SelectSelectorConfig(
                    options=[
                        SelectOptionDict(value=k, label=v)
                        for k, v in calc_options.items()
                    ],
                    multiple=True,
                )
            )
        )
    return vol.Schema(fields)


class SunIntegratorConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            source = user_input[CONF_SOURCE].strip()
            data, err = await _validate(self.hass, source)
            if err:
                errors["base"] = err
            else:
                pvsno = data["info"].get("pvsno") or source
                await self.async_set_unique_id(pvsno)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"SunIntegrator {pvsno}",
                    data={CONF_SOURCE: source},
                    options={
                        CONF_SCAN_INTERVAL: user_input[CONF_SCAN_INTERVAL],
                        CONF_MAX_FAILURES: user_input[CONF_MAX_FAILURES],
                    },
                )
        return self.async_show_form(
            step_id="user",
            data_schema=_schema(
                (user_input or {}).get(CONF_SOURCE, "http://192.168.*.*/public"),
                DEFAULT_SCAN_INTERVAL,
                DEFAULT_MAX_FAILURES,
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: SunConfigEntry) -> OptionsFlow:
        return SunIntegratorOptionsFlow()


class SunIntegratorOptionsFlow(OptionsFlow):
    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self.config_entry
        if user_input is not None:
            user_input[CONF_SOURCE] = user_input[CONF_SOURCE].strip()
            _, err = await _validate(self.hass, user_input[CONF_SOURCE])
            if err:
                errors["base"] = err
            else:
                user_input.setdefault(CONF_CALC_DAILY, [])
                return self.async_create_entry(data=user_input)

        selected = [str(a) for a in entry.options.get(CONF_CALC_DAILY, [])]
        inv_opts: dict[str, str] = {}
        coordinator = getattr(entry, "runtime_data", None)
        if coordinator is not None and coordinator.data:
            for addr, inv in coordinator.data["inverters"].items():
                inv_opts[addr] = f"{inv.get('em_Nazwa') or 'Falownik'} (adres {addr})"
        for addr in selected:
            inv_opts.setdefault(addr, f"Adres {addr}")

        return self.async_show_form(
            step_id="init",
            data_schema=_schema(
                entry.options.get(CONF_SOURCE, entry.data[CONF_SOURCE]),
                entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                entry.options.get(CONF_MAX_FAILURES, DEFAULT_MAX_FAILURES),
                inv_opts,
                selected,
            ),
            errors=errors,
        )
