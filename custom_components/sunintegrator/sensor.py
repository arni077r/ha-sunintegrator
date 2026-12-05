"""Sensory: falowniki, mierniki energii i podsumowania bramki."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from homeassistant.components.sensor import (
    SensorDeviceClass as DC,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass as SC,
)
from homeassistant.const import (
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import SunConfigEntry, SunIntegratorCoordinator

W = UnitOfPower.WATT
KWH = UnitOfEnergy.KILO_WATT_HOUR
V = UnitOfElectricPotential.VOLT
A = UnitOfElectricCurrent.AMPERE
DIAG = EntityCategory.DIAGNOSTIC


@dataclass(frozen=True, kw_only=True)
class SunSensorDescription(SensorEntityDescription):
    value_key: str | None = None  # klucz w JSON, jeśli inny niż `key`
    kind: str = "number"  # number | text | timestamp


def _num(key, name, dc, unit, sc=SC.MEASUREMENT, **kw) -> SunSensorDescription:
    return SunSensorDescription(
        key=key, name=name, device_class=dc,
        native_unit_of_measurement=unit, state_class=sc, **kw,
    )


def _text(key, name, **kw) -> SunSensorDescription:
    return SunSensorDescription(key=key, name=name, kind="text", **kw)


LAST_READ = SunSensorDescription(
    key="emtm", name="Ostatni odczyt", kind="timestamp",
    device_class=DC.TIMESTAMP, entity_category=DIAG,
)

INVERTER_SENSORS: tuple[SunSensorDescription, ...] = (
    _num("em_P gen", "Moc AC", DC.POWER, W),
    _num("em_En day gen", "Energia dzisiaj", DC.ENERGY, KWH, SC.TOTAL_INCREASING,
         suggested_display_precision=2),
    _num("em_En gen", "Energia całkowita", DC.ENERGY, KWH, SC.TOTAL_INCREASING,
         suggested_display_precision=1),
    *(_num(f"em_V L{n}", f"Napięcie L{n}", DC.VOLTAGE, V) for n in (1, 2, 3)),
    *(_num(f"em_I L{n}", f"Prąd L{n}", DC.CURRENT, A) for n in (1, 2, 3)),
    *(
        d
        for n in (1, 2)
        for d in (
            _num(f"em_P DC{n}", f"Moc DC{n}", DC.POWER, W),
            _num(f"em_V DC{n}", f"Napięcie DC{n}", DC.VOLTAGE, V),
            _num(f"em_I DC{n}", f"Prąd DC{n}", DC.CURRENT, A),
        )
    ),
    _num("em_Temp", "Temperatura", DC.TEMPERATURE, UnitOfTemperature.CELSIUS),
    _num("em_PF", "Współczynnik mocy", DC.POWER_FACTOR, None),
    _num("em_Tm [h]", "Czas pracy", DC.DURATION, UnitOfTime.HOURS,
         SC.TOTAL_INCREASING, entity_category=DIAG),
    _text("em_Status", "Status"),
    _text("em_Błędy", "Błędy", entity_category=DIAG),
    _text("em_StatusFW", "Status FW", entity_category=DIAG,
          entity_registry_enabled_default=False),
    LAST_READ,
)

METER_SENSORS: tuple[SunSensorDescription, ...] = (
    _num("em_P", "Moc", DC.POWER, W),  # dodatnia = pobór z sieci
    _num("em_P imp", "Moc pobierana", DC.POWER, W),
    _num("em_P exp", "Moc oddawana", DC.POWER, W),
    *(_num(f"em_P L{n}", f"Moc L{n}", DC.POWER, W) for n in (1, 2, 3)),
    *(_num(f"em_V L{n}", f"Napięcie L{n}", DC.VOLTAGE, V) for n in (1, 2, 3)),
    *(_num(f"em_I L{n}", f"Prąd L{n}", DC.CURRENT, A) for n in (1, 2, 3)),
    *(
        _num(f"em_P-R L{n}", f"Moc bierna L{n}", None, "var",
             entity_registry_enabled_default=False)
        for n in (1, 2, 3)
    ),
    _num("em_Imp kWh", "Energia pobrana", DC.ENERGY, KWH, SC.TOTAL_INCREASING,
         suggested_display_precision=2),
    _num("em_Exp kWh", "Energia oddana", DC.ENERGY, KWH, SC.TOTAL_INCREASING,
         suggested_display_precision=2),
    _num("em_Tot kWh", "Energia suma", DC.ENERGY, KWH, SC.TOTAL_INCREASING,
         entity_registry_enabled_default=False),
    _text("em_Status", "Status"),
    _text("em_Błędy", "Błędy", entity_category=DIAG),
    LAST_READ,
)


SUM_NAMES = {
    "Import": "Import z sieci",
    "Export": "Eksport do sieci",
    "Autokonsumpcja": "Autokonsumpcja z PV",
}


def _sum_descriptions(item: dict) -> tuple[SunSensorDescription, ...]:
    name = " ".join(str(item.get("em_Nazwa", "")).split())
    if "60 min" in name:
        # Okno 60-minutowe: główna wartość to energia z ostatniej godziny (em_kWh/60min).
        base = name.replace("60 min", "").strip()
        base = SUM_NAMES.get(base, base)
        return (
            _num("kwh60", f"{base} – ostatnie 60 min", DC.ENERGY, KWH, None,
                 value_key="em_kWh/60min", suggested_display_precision=3),
            _num("p", f"{base} – moc (okno 60 min)", DC.POWER, W, value_key="em_P",
                 entity_registry_enabled_default=False),
            _num("kwh", f"{base} – licznik (okno 60 min)", DC.ENERGY, KWH,
                 SC.TOTAL_INCREASING, value_key="em_kWh",
                 entity_registry_enabled_default=False),
        )
    return (
        _num("p", f"{name} – moc", DC.POWER, W, value_key="em_P"),
        _num("kwh", f"{name} – energia", DC.ENERGY, KWH, SC.TOTAL_INCREASING,
             value_key="em_kWh", suggested_display_precision=1),
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SunConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    known: set[tuple[str, str]] = set()

    # Usuń encje obliczanej produkcji dla falowników odznaczonych w opcjach.
    registry = er.async_get(hass)
    prefix = f"{coordinator.gateway_id}_"
    for ent in er.async_entries_for_config_entry(registry, entry.entry_id):
        if ent.unique_id.startswith(prefix) and ent.unique_id.endswith("_calc_day"):
            addr = ent.unique_id.removeprefix(prefix).removesuffix("_calc_day")
            if addr not in coordinator.calc_daily:
                registry.async_remove(ent.entity_id)

    @callback
    def _add_new() -> None:
        data = coordinator.data
        new: list[SunSensor] = []

        def add(group: str, item: str, descriptions) -> None:
            if (group, item) in known:
                return
            known.add((group, item))
            new.extend(SunSensor(coordinator, group, item, d) for d in descriptions)

        for addr in data["inverters"]:
            add("inverters", addr, INVERTER_SENSORS)
        for key in data["meters"]:
            add("meters", key, METER_SENSORS)
        for slug, item in data["sums"].items():
            add("sums", slug, _sum_descriptions(item))
        for addr in data["inverters"]:
            if addr in coordinator.calc_daily and ("calc", addr) not in known:
                known.add(("calc", addr))
                new.append(SunCalcDailySensor(coordinator, addr))
        if new:
            async_add_entities(new)

    _add_new()
    # Urządzenia, które pojawią się w pliku później, dostaną encje automatycznie.
    entry.async_on_unload(coordinator.async_add_listener(_add_new))


class SunSensor(CoordinatorEntity[SunIntegratorCoordinator], SensorEntity):
    _attr_has_entity_name = True
    entity_description: SunSensorDescription

    def __init__(
        self,
        coordinator: SunIntegratorCoordinator,
        group: str,
        item: str,
        description: SunSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._group = group
        self._item = item
        gid = coordinator.gateway_id
        prefix = f"sum_{item}" if group == "sums" else item
        self._attr_unique_id = f"{gid}_{prefix}_{description.key}"

        if group == "sums":
            self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, gid)})
            return
        d = coordinator.data[group][item]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{gid}_{item}")},
            name=d.get("em_Nazwa") or f"Urządzenie {item}",
            manufacturer=(d.get("em_Producent") or None) if group == "inverters" else None,
            model=d.get("em_Model") or d.get("em_Typ") or None,
            serial_number=d.get("em_SNO") or None,
            sw_version=d.get("em_Wersja") or None,
            via_device=(DOMAIN, gid),
        )

    @property
    def available(self) -> bool:
        return super().available and self._item in self.coordinator.data[self._group]

    @property
    def native_value(self):
        item = self.coordinator.data[self._group].get(self._item)
        if item is None:
            return None
        desc = self.entity_description
        raw = item.get(desc.value_key or desc.key)
        if raw in (None, ""):
            return None
        if desc.kind == "text":
            return str(raw)
        if desc.kind == "timestamp":
            try:
                return datetime.fromtimestamp(int(raw), tz=UTC)
            except (ValueError, OSError, OverflowError):
                return None
        try:
            return float(str(raw).replace(",", "."))
        except ValueError:
            return None


class SunCalcDailySensor(CoordinatorEntity[SunIntegratorCoordinator], SensorEntity):
    """Produkcja dzienna obliczona z licznika całkowitego (dla falowników z zerowym licznikiem dziennym)."""

    _attr_has_entity_name = True
    _attr_name = "Energia dzisiaj (obliczona)"
    _attr_device_class = DC.ENERGY
    _attr_native_unit_of_measurement = KWH
    _attr_state_class = SC.TOTAL_INCREASING
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: SunIntegratorCoordinator, addr: str) -> None:
        super().__init__(coordinator)
        self._addr = addr
        gid = coordinator.gateway_id
        self._attr_unique_id = f"{gid}_{addr}_calc_day"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, f"{gid}_{addr}")})

    @property
    def available(self) -> bool:
        return super().available and self._addr in self.coordinator.daily

    @property
    def native_value(self) -> float | None:
        st = self.coordinator.daily.get(self._addr)
        if not st:
            return None
        return round(max(st["last_total"] - st["baseline"], 0), 3)

    @property
    def extra_state_attributes(self) -> dict | None:
        st = self.coordinator.daily.get(self._addr)
        if not st:
            return None
        return {
            "stan_licznika_na_start_dnia": st["baseline"],
            "poprzedni_dzien": st.get("prev_date"),
            "poprzedni_dzien_kwh": st.get("prev_kwh"),
        }
