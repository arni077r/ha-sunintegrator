"""Coordinator: odczyt public.json z tolerancją na chwilowe awarie."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import json
import logging
import re
from pathlib import Path
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CALC_DAILY,
    CONF_MAX_FAILURES,
    CONF_SCAN_INTERVAL,
    CONF_SOURCE,
    DEFAULT_MAX_FAILURES,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    REQUEST_TIMEOUT,
)

_LOGGER = logging.getLogger(__name__)

FETCH_ERRORS = (aiohttp.ClientError, TimeoutError, OSError, ValueError)


def _read_file(path: str) -> str:
    return Path(path).read_bytes().decode("utf-8", errors="replace")


async def async_fetch(hass: HomeAssistant, source: str) -> dict[str, Any]:
    """Pobierz i zdekoduj JSON z URL-a albo z pliku lokalnego."""
    if source.startswith(("http://", "https://")):
        session = async_get_clientsession(hass)
        async with asyncio.timeout(REQUEST_TIMEOUT):
            async with session.get(source) as resp:
                resp.raise_for_status()
                text = (await resp.read()).decode("utf-8", errors="replace")
    else:
        text = await hass.async_add_executor_job(_read_file, source)
    return json.loads(text)


def to_float(value: Any) -> float | None:
    try:
        return float(str(value).replace(",", "."))
    except ValueError:
        return None


def _slug(text: str) -> str:
    return re.sub(r"\W+", "_", " ".join(text.split()).lower()).strip("_")


def parse(raw: dict[str, Any]) -> dict[str, Any]:
    """Rozdziel dane na: bramkę, falowniki, mierniki i podsumowania (sum)."""
    if not isinstance(raw, dict):
        raise ValueError("Nieprawidłowy format pliku")
    info = raw.get("info") or {}
    inverters: dict[str, dict[str, Any]] = {}
    meters: dict[str, dict[str, Any]] = {}
    for item in (raw.get("rs485") or {}).get("emetersread") or []:
        addr = str(item.get("em_Adres") or item.get("em_#"))
        # Falownik i miernik mogą mieć ten sam adres RS485, więc klucze są rozdzielone.
        if item.get("emtbl") == "#emtbme" or "em_Imp kWh" in item:
            meters[f"m{addr}"] = item
        elif "em_P gen" in item:
            inverters[addr] = item
    sums: dict[str, dict[str, Any]] = {}
    for item in (raw.get("sum") or {}).get("emsumread") or []:
        slug = _slug(str(item.get("em_Nazwa", "")))
        if slug:
            sums[slug] = item
    if not inverters and not meters:
        raise ValueError("Brak falowników i mierników w pliku (rs485.emetersread)")
    return {"info": info, "inverters": inverters, "meters": meters, "sums": sums}


class SunIntegratorCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Odpytuje plik cyklicznie; przy awarii zachowuje ostatnie dane."""

    config_entry: "SunConfigEntry"

    def __init__(self, hass: HomeAssistant, entry: "SunConfigEntry") -> None:
        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(seconds=interval),
        )
        self.source: str = entry.options.get(CONF_SOURCE, entry.data[CONF_SOURCE])
        self.max_failures: int = entry.options.get(
            CONF_MAX_FAILURES, DEFAULT_MAX_FAILURES
        )
        self.gateway_id: str = entry.unique_id or entry.entry_id
        self._failures = 0
        # Obliczana produkcja dzienna: {adres: {date, baseline, last_total, prev_date, prev_kwh}}
        self.calc_daily: set[str] = {str(a) for a in entry.options.get(CONF_CALC_DAILY, [])}
        self.daily: dict[str, dict[str, Any]] = {}
        self._store: Store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.daily")

    async def _async_setup(self) -> None:
        self.daily = await self._store.async_load() or {}

    @callback
    def _update_daily(self, data: dict[str, Any]) -> None:
        """Licz produkcję dzienną z licznika całkowitego (em_En gen).

        Po zmianie daty stan licznika z końca poprzedniego dnia staje się bazą nowego dnia.
        """
        today = dt_util.now().date().isoformat()
        changed = False
        for addr in self.calc_daily:
            inv = data["inverters"].get(addr)
            total = to_float(inv.get("em_En gen")) if inv else None
            if total is not None and total <= 0:
                total = None  # pusty/zerowy odczyt traktujemy jak brak danych
            st = self.daily.get(addr)
            if st is None:
                if total is not None:
                    self.daily[addr] = {
                        "date": today, "baseline": total, "last_total": total,
                        "prev_date": None, "prev_kwh": None,
                    }
                    changed = True
                continue
            if st["date"] != today:
                st["prev_date"] = st["date"]
                st["prev_kwh"] = round(st["last_total"] - st["baseline"], 3)
                st["baseline"] = st["last_total"]
                st["date"] = today
                changed = True
            if total is not None and total != st["last_total"]:
                if total < st["baseline"]:
                    st["baseline"] = total  # licznik wyzerowany lub falownik wymieniony
                st["last_total"] = total
                changed = True
        if changed:
            self._store.async_delay_save(lambda: self.daily, 10)

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            data = parse(await async_fetch(self.hass, self.source))
        except FETCH_ERRORS as err:
            self._failures += 1
            if self.data is not None and self._failures < self.max_failures:
                # Cicha tolerancja: zostają ostatnie znane wartości, bez błędu w logu.
                _LOGGER.debug(
                    "Odczyt %s nieudany (%s/%s): %r",
                    self.source,
                    self._failures,
                    self.max_failures,
                    err,
                )
                self._update_daily(self.data)
                return self.data
            raise UpdateFailed(
                f"Nie można odczytać {self.source} ({self._failures} prób z rzędu): {err}"
            ) from err
        self._failures = 0
        self._update_daily(data)
        return data


type SunConfigEntry = ConfigEntry[SunIntegratorCoordinator]
