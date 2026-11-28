import mapper


def _by_key(descs):
    return {d.key: d for d in descs}


def test_motion_is_binary_sensor(node3):
    d = _by_key(mapper.map_node(node3))["48_0_state_Motion"]
    assert d.platform == "binary_sensor"
    assert d.device_class == "motion"
    assert d.writeable is False


def test_temperature_sensor(node3):
    d = _by_key(mapper.map_node(node3))["49_0_value_1_0"]
    assert d.platform == "sensor"
    assert d.device_class == "temperature"
    assert d.unit == "°C"
    assert d.state_class == "measurement"


def test_humidity_sensor(node3):
    d = _by_key(mapper.map_node(node3))["49_0_value_5_0"]
    assert d.device_class == "humidity"
    assert d.unit == "%"


def test_battery_level_sensor(node3):
    d = _by_key(mapper.map_node(node3))["128_0_level"]
    assert d.platform == "sensor"
    assert d.device_class == "battery"


def test_config_param_is_writable_number(node3):
    # config writes work with object args {parameterNumber, value} (verified)
    d = _by_key(mapper.map_node(node3))["112_0_param_1"]
    assert d.platform == "number"
    assert d.writeable is True
    assert d.entity_category == "config"


def test_config_param_number_parsed_from_property():
    assert mapper.config_param_number("param_15") == 15
    assert mapper.config_param_number("param_1") == 1


def test_unknown_cc_skipped():
    v = {"ccId": 999, "endpoint": 0, "property": "x",
         "metadata": {"type": "number", "readable": True, "writeable": False}}
    assert mapper.map_value(v) is None


def test_binary_switch_keys_on_currentvalue_and_is_writable():
    # mirrors the dimmer/light: state from read-only currentValue, control writes targetValue
    cur = {"ccId": 37, "endpoint": 0, "property": "currentValue",
           "metadata": {"type": "boolean", "readable": True, "writeable": False, "label": "Current value"}}
    d = mapper.map_value(cur)
    assert d.platform == "switch" and d.writeable is True and d.key == "37_0_currentValue"
    assert d.name is None  # primary feature -> entity takes the device name


def test_binary_switch_targetvalue_is_not_a_separate_entity():
    tgt = {"ccId": 37, "endpoint": 0, "property": "targetValue",
           "metadata": {"type": "boolean", "readable": True, "writeable": True}}
    assert mapper.map_value(tgt) is None



def test_make_key_matches_descriptor_key(node3):
    # The key the coordinator computes from a WS update must equal the
    # descriptor key built from the REST value, or live updates won't land.
    for value in node3["values"]:
        desc = mapper.map_value(value)
        if desc is None:
            continue
        k = mapper.make_key(value["ccId"], value.get("endpoint", 0),
                            value["property"], value.get("propertyKey"))
        assert k == desc.key


def test_make_key_without_property_key():
    assert mapper.make_key(128, 0, "level", None) == "128_0_level"
    assert mapper.make_key(49, 0, "value", "1_0") == "49_0_value_1_0"


def test_illuminance_percent_drops_invalid_device_class(node3):
    # gateway reports illuminance in %, which HA rejects (needs lx) -> drop dc
    d = _by_key(mapper.map_node(node3))["49_0_value_3_1"]
    assert d.platform == "sensor"
    assert d.unit == "%"
    assert d.device_class is None


def test_battery_percent_keeps_device_class(node3):
    d = _by_key(mapper.map_node(node3))["128_0_level"]
    assert d.device_class == "battery"  # % is valid for battery


def test_battery_entities_are_diagnostic(node3):
    d = _by_key(mapper.map_node(node3))["128_0_level"]
    assert d.entity_category == "diagnostic"


def test_config_param_carries_bounds(node3):
    d = _by_key(mapper.map_node(node3))["112_0_param_6"]
    assert d.min_value == 10
    assert d.max_value == 3600


def test_integer_multilevel_sensor_is_mapped():
    v = {"ccId": 49, "endpoint": 0, "property": "value", "propertyKey": "4_0",
         "metadata": {"type": "integer", "readable": True, "writeable": False,
                      "device_class": "power", "unit": "W", "state_class": "measurement"}}
    d = mapper.map_value(v)
    assert d is not None and d.platform == "sensor"


def test_every_node_gets_reinterview_button(node3):
    d = _by_key(mapper.map_node(node3))["interview"]
    assert d.platform == "button"
    assert d.entity_category == "config"
    assert d.name == "Re-interview"


def test_node_without_values_still_gets_button():
    descs = mapper.map_node({"id": 9, "values": []})
    assert [d.key for d in descs] == ["interview"]


def test_dimmer_cc38_is_a_light(dimmer):
    descs = {d.key: d for d in mapper.map_node(dimmer)}
    assert "38_0_currentValue" in descs
    light = descs["38_0_currentValue"]
    assert light.platform == "light"
    assert light.cc == 38 and light.endpoint == 0
    assert light.max_value in (99, 100)


def test_dimmer_targetvalue_is_not_a_separate_entity(dimmer):
    keys = {d.key for d in mapper.map_node(dimmer)}
    assert "38_0_targetValue" not in keys  # the light owns control


def test_brightness_level_round_trip():
    assert mapper.level_to_brightness(0, 99) == 0
    assert mapper.level_to_brightness(99, 99) == 255
    assert mapper.brightness_to_level(255, 99) == 99
    assert mapper.brightness_to_level(0, 99) == 1          # on at lowest, never 0
    # a mid value round-trips to within one level
    assert abs(mapper.brightness_to_level(mapper.level_to_brightness(50, 99), 99) - 50) <= 1


def test_stale_node_device_ids_selects_only_removed_nodes():
    E = "entry123"
    devices = [
        ("dev_gw", {("vida", f"{E}:gateway")}),   # hub — never remove
        ("dev2", {("vida", f"{E}:2")}),            # present
        ("dev3", {("vida", f"{E}:3")}),            # removed from network
        ("dev_other", {("other_domain", "x")}),    # not ours
    ]
    assert mapper.stale_node_device_ids(devices, "vida", E, {2}) == ["dev3"]


def test_stale_node_device_ids_empty_when_all_present():
    E = "e"
    devices = [("d2", {("vida", f"{E}:2")}), ("d3", {("vida", f"{E}:3")})]
    assert mapper.stale_node_device_ids(devices, "vida", E, {2, 3}) == []


def test_stale_node_device_ids_ignores_other_entry_prefix():
    # a device from a different config entry must not be touched
    devices = [("dOther", {("vida", "OTHERENTRY:3")})]
    assert mapper.stale_node_device_ids(devices, "vida", "thisentry", set()) == []
