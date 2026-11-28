"""Pure mapping from vida gateway Z-Wave values to HA entity descriptors.

Self-contained (no Home Assistant imports) so it can be unit-tested standalone
and reused by the HA entity platforms. Each gateway value carries HA-ready
metadata (device_class / unit / state_class / writeable / min / max / step);
this module turns a node's ``values[]`` into a list of :class:`EntityDescriptor`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List, Optional

# Z-Wave command classes we understand.
CC_BINARY_SENSOR = 48
CC_MULTILEVEL_SENSOR = 49
CC_BINARY_SWITCH = 37
CC_MULTILEVEL_SWITCH = 38
CC_CONFIGURATION = 112
CC_BATTERY = 128

# The gateway reports numeric values as either "number" or "integer".
_NUMERIC = {"number", "integer"}

# Valid units per device_class (HA rejects mismatched combos). If a value's
# unit isn't valid for its device_class we drop the device_class rather than
# emit an entity HA will reject/log about (e.g. illuminance reported in "%").
_VALID_UNITS = {
    "temperature": {"°C", "°F", "K"},
    "humidity": {"%"},
    "illuminance": {"lx"},
    "battery": {"%"},
    "power": {"W", "kW"},
    "energy": {"Wh", "kWh", "MWh"},
    "voltage": {"V", "mV"},
    "current": {"A", "mA"},
}


@dataclass(frozen=True)
class EntityDescriptor:
    """A single HA entity derived from one gateway value."""

    platform: str  # sensor | binary_sensor | number | switch
    key: str  # unique suffix within a node
    name: Optional[str]  # None -> entity takes the device name (primary feature)
    cc: int
    endpoint: int
    property: str
    property_key: Optional[str]
    value_type: str
    writeable: bool
    device_class: Optional[str] = None
    unit: Optional[str] = None
    state_class: Optional[str] = None
    entity_category: Optional[str] = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    step: Optional[float] = None


def make_key(cc: int, endpoint: int, property: str, property_key: Optional[str]) -> str:
    """Stable per-node key for a value; used by descriptors and WS updates alike."""
    base = f"{cc}_{endpoint}_{property}"
    return f"{base}_{property_key}" if property_key not in (None, "") else base


def _value_key(value: dict) -> str:
    return make_key(
        value["ccId"], value.get("endpoint", 0), value["property"], value.get("propertyKey")
    )


def _sanitize_device_class(device_class: Optional[str], unit: Optional[str]) -> Optional[str]:
    if device_class is None:
        return None
    valid = _VALID_UNITS.get(device_class)
    if valid is not None and unit is not None and unit not in valid:
        return None  # invalid class/unit combo -> drop the class, keep the unit
    return device_class


def _infer_binary_device_class(label: str, property_key: str) -> Optional[str]:
    text = f"{label} {property_key}".lower()
    if "motion" in text:
        return "motion"
    if "tamper" in text:
        return "tamper"
    if "door" in text or "contact" in text or "window" in text:
        return "door"
    if "smoke" in text:
        return "smoke"
    if "leak" in text or "water" in text:
        return "moisture"
    return None


def map_value(value: dict) -> Optional[EntityDescriptor]:
    """Map one gateway value entry to an EntityDescriptor, or None to skip."""
    cc = value.get("ccId")
    meta = value.get("metadata") or {}
    vtype = meta.get("type")
    writeable = bool(meta.get("writeable"))
    endpoint = value.get("endpoint", 0)
    prop = value.get("property")
    pkey = value.get("propertyKey")
    label = meta.get("label") or str(pkey or prop)
    unit = meta.get("unit")

    common = dict(
        key=_value_key(value),
        name=label,
        cc=cc,
        endpoint=endpoint,
        property=prop,
        property_key=pkey if pkey not in (None, "") else None,
        value_type=vtype,
        writeable=writeable,
        device_class=_sanitize_device_class(meta.get("device_class"), unit),
        unit=unit,
        state_class=meta.get("state_class"),
        entity_category=meta.get("entity_category"),
        min_value=meta.get("min"),
        max_value=meta.get("max"),
        step=meta.get("step"),
    )

    # Read-only binary sensor (motion, contact, tamper, battery-low, ...).
    if cc == CC_BINARY_SENSOR and vtype == "boolean" and not writeable:
        dc = common["device_class"] or _infer_binary_device_class(label, str(pkey or ""))
        return EntityDescriptor(platform="binary_sensor", **{**common, "device_class": dc})

    # Battery: numeric level -> sensor; isLow boolean -> binary_sensor(battery).
    if cc == CC_BATTERY:
        if vtype == "boolean":
            return EntityDescriptor(platform="binary_sensor", **{**common, "device_class": "battery"})
        return EntityDescriptor(platform="sensor", **{**common, "device_class": common["device_class"] or "battery"})

    # Multilevel sensors (temperature, humidity, illuminance, ...).
    if cc == CC_MULTILEVEL_SENSOR and vtype in _NUMERIC and not writeable:
        return EntityDescriptor(platform="sensor", **common)

    # Configuration parameters -> writable number entities (config category).
    # Write format (verified against the gateway web UI):
    #   POST .../command {cc:112,command:"set",args:{parameterNumber:N,value:V}}
    if cc == CC_CONFIGURATION and writeable and vtype in _NUMERIC:
        cat = common["entity_category"] or "config"
        return EntityDescriptor(platform="number", **{**common, "entity_category": cat})

    # Multilevel Switch (dimmer) -> a single `light`. State comes from the
    # read-only currentValue; the light writes targetValue to control. The
    # targetValue entry itself is not exposed as a separate entity.
    if cc == CC_MULTILEVEL_SWITCH:
        if prop == "currentValue":
            return EntityDescriptor(platform="light", **{**common, "name": None, "writeable": True})
        return None

    # Binary Switch -> `switch`. Same pattern as the dimmer: state from the
    # read-only currentValue, control writes targetValue (skipped as an entity).
    if cc == CC_BINARY_SWITCH:
        if prop == "currentValue" and vtype == "boolean":
            return EntityDescriptor(platform="switch", **{**common, "name": None, "writeable": True})
        if prop == "targetValue":
            return None
        if writeable and vtype in _NUMERIC:
            return EntityDescriptor(platform="number", **common)
        return None

    return None


def level_to_brightness(level: int, max_level: int = 99) -> int:
    """Z-Wave dimmer level (0..max) -> HA brightness (0..255)."""
    if not level:
        return 0
    return min(255, round(level * 255 / max_level))


def brightness_to_level(brightness: int, max_level: int = 99) -> int:
    """HA brightness (0..255) -> Z-Wave dimmer level (1..max); never 0 when on."""
    return max(1, min(max_level, round(brightness * max_level / 255)))


def config_param_number(property: str) -> int:
    """Parameter number from a config value's property, e.g. "param_15" -> 15."""
    return int(str(property).split("_")[-1])


def stale_node_device_ids(devices, domain: str, entry_id: str, node_ids) -> List[str]:
    """HA device ids whose vida node is no longer present (for auto-removal).

    ``devices`` is an iterable of ``(device_id, identifiers)`` where identifiers
    is a set of ``(domain, identifier)`` tuples. A device is stale when its
    identifier ``"<entry_id>:<n>"`` has an integer node id not in ``node_ids``.
    The gateway hub (``"<entry_id>:gateway"``) and other entries/domains are
    never selected.
    """
    prefix = f"{entry_id}:"
    stale: List[str] = []
    wanted = {int(n) for n in node_ids}
    for device_id, identifiers in devices:
        for dom, ident in identifiers:
            if dom != domain or not ident.startswith(prefix):
                continue
            suffix = ident[len(prefix):]
            if suffix.isdigit() and int(suffix) not in wanted:
                stale.append(device_id)
            break
    return stale


INTERVIEW_KEY = "interview"

# One per node, independent of its values: a config-category "Re-interview" button.
_INTERVIEW_BUTTON = EntityDescriptor(
    platform="button",
    key=INTERVIEW_KEY,
    name="Re-interview",
    cc=0,
    endpoint=0,
    property=INTERVIEW_KEY,
    property_key=None,
    value_type="action",
    writeable=True,
    entity_category="config",
)


def map_node(node: dict) -> List[EntityDescriptor]:
    """Map a node to descriptors: one per supported value, plus node actions."""
    out: List[EntityDescriptor] = []
    for value in node.get("values", []) or []:
        desc = map_value(value)
        if desc is not None:
            out.append(desc)
    out.append(_INTERVIEW_BUTTON)
    return out
