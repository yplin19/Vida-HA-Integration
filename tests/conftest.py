import json
import pathlib
import sys

# Pure modules (mapper, api) are imported standalone so tests don't need HA.
VIDA = pathlib.Path(__file__).resolve().parent.parent / "custom_components" / "vida"
sys.path.insert(0, str(VIDA))

import pytest


@pytest.fixture
def node3():
    p = pathlib.Path(__file__).resolve().parent / "fixtures" / "node3.json"
    return json.loads(p.read_text())


@pytest.fixture
def dimmer():
    p = pathlib.Path(__file__).resolve().parent / "fixtures" / "dimmer.json"
    return json.loads(p.read_text())
