"""Every string the UI shows is a translated string, not a key.

Two different failures hide behind "the translations are fine". One is a key
that exists in ``strings.json`` and was never copied to ``translations/en.json``
— the file HA actually loads — so the UI shows ``dsp_active`` where the name
should be. The other is an entity that carries a ``translation_key`` nothing
defines, which fails the same way and only in the frontend, where no unit test
looks.

So this module checks the two files against each other, checks every key the
code declares against the file, and then sets the integration up and reads the
friendly names HA resolved — the last of which is the only check that would
survive someone changing how names are produced.
"""

from __future__ import annotations

import json
import re
import string
from pathlib import Path
from typing import Any

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers.config_validation import string_with_no_html
from homeassistant.helpers.typing import UNDEFINED
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.eversolo import (
    binary_sensor,
    button,
    image,
    number,
    select,
    switch,
)
from custom_components.eversolo.const import REMOTE_KEYS
from custom_components.eversolo.data import EversoloVisualizationMode

from .helpers import prime_device, setup_integration

COMPONENT_DIR = Path(__file__).parents[1] / "custom_components" / "eversolo"
STRINGS = COMPONENT_DIR / "strings.json"
EN = COMPONENT_DIR / "translations" / "en.json"

# The platforms whose entities are built from a description tuple, paired with
# the section of ``strings.json`` that has to name them.
DESCRIBED_PLATFORMS = (
    ("binary_sensor", binary_sensor.ENTITY_DESCRIPTIONS),
    ("button", button.ENTITY_DESCRIPTIONS),
    ("image", image.ENTITY_DESCRIPTIONS),
    ("number", number.ENTITY_DESCRIPTIONS),
    ("select", select.ENTITY_DESCRIPTIONS),
    ("switch", switch.ENTITY_DESCRIPTIONS),
)

# The entities that are their own class rather than a description, so nothing
# iterable declares their key. This list is a convenience, not the net — a new
# standalone class that nobody adds here is caught by
# ``test_every_entity_name_comes_from_the_translations``, which reads the names
# off entities HA has actually set up and does not consult this list at all.
STANDALONE_KEYS = {
    "camera": ("panel_camera",),
    "select": ("visualization",),
    "sensor": ("audio_format", "input"),
    "switch": ("screen",),
}


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def test_strings_and_english_translations_are_the_same_file() -> None:
    """``en.json`` is the copy HA loads; a drift between them is invisible."""
    assert _load(EN) == _load(STRINGS)


def test_every_described_entity_has_a_name() -> None:
    """Each platform's descriptions are named in ``strings.json``."""
    entity = _load(STRINGS)["entity"]

    missing = [
        f"{platform}.{description.translation_key}"
        for platform, descriptions in DESCRIBED_PLATFORMS
        for description in descriptions
        if "name" not in entity.get(platform, {}).get(description.translation_key, {})
    ]

    assert not missing


def test_every_standalone_entity_has_a_name() -> None:
    """The hand-written entity classes are named too."""
    entity = _load(STRINGS)["entity"]

    missing = [
        f"{platform}.{key}"
        for platform, keys in STANDALONE_KEYS.items()
        for key in keys
        if "name" not in entity.get(platform, {}).get(key, {})
    ]

    assert not missing


def test_descriptions_carry_a_translation_key_and_no_hardcoded_name() -> None:
    """A ``name=`` on a description silently wins over the translation.

    An unset name is ``UNDEFINED`` rather than ``None`` — ``None`` is the
    meaningful value that makes an entity take the device's own name, which is
    the media player and nothing on these platforms.
    """
    offenders = [
        f"{platform}.{description.key}"
        for platform, descriptions in DESCRIBED_PLATFORMS
        for description in descriptions
        if description.translation_key is None or description.name is not UNDEFINED
    ]

    assert not offenders


def test_visualization_options_are_translated() -> None:
    """The one option list we own — the device supplies all the others."""
    states = _load(STRINGS)["entity"]["select"]["visualization"]["state"]

    selectable = {
        mode.value
        for mode in EversoloVisualizationMode
        if mode is not EversoloVisualizationMode.HOME
    }
    assert set(states) == selectable


def test_config_flow_strings_cover_every_outcome() -> None:
    """Every reason and error the flow can produce is worded."""
    config = _load(STRINGS)["config"]

    assert set(config["step"]) == {"user", "reconfigure", "ssdp_confirm"}
    assert {"cannot_connect", "unsupported_model"} <= set(config["error"])
    assert {
        "already_configured",
        "wrong_device",
        "reconfigure_successful",
    } <= set(config["abort"])


async def test_every_entity_name_comes_from_the_translations(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Every entity HA set up resolved a name, and it came from the file.

    A missing translation does **not** leave the raw key showing — Home
    Assistant falls back to the description's ``name``, which is now unset on
    every one of them, so the entity ends up with no name of its own and its
    friendly name collapses to the bare device name. Eighteen entities called
    "Eversolo DMP-A8 Gen 2" with colliding ids is the failure to catch, and a
    check for key-shaped text would sail past it.

    So the assertion is positive: each entity's friendly name is the device's
    name plus one of the names in ``strings.json``, and only the media player —
    which *is* the device — carries the device name alone.
    """
    prime_device(aioclient_mock)
    entry = await setup_integration(hass)
    device_name = entry.title

    all_names = {
        strings["name"]
        for platform in _load(STRINGS)["entity"].values()
        for strings in platform.values()
    }
    # Most names are literal. A few — the per-option image entities — carry a
    # ``{option}`` placeholder filled in per instance with the device's own
    # option title, so those are matched as a pattern instead of a literal.
    known_exact = {name for name in all_names if "{" not in name}
    known_patterns = [
        re.compile("^" + re.escape(name).replace(r"\{option\}", ".+") + "$")
        for name in all_names
        if "{" in name
    ]

    resolved = {
        state.entity_id: state.attributes.get("friendly_name")
        for state in hass.states.async_all()
    }
    assert resolved, "the integration set up no entities"

    media_players = [
        entity_id for entity_id in resolved if entity_id.startswith("media_player.")
    ]
    assert len(media_players) == 1
    assert resolved[media_players[0]] == device_name

    prefix = f"{device_name} "

    def _known(rest: str) -> bool:
        return rest in known_exact or any(p.match(rest) for p in known_patterns)

    unresolved = {
        entity_id: name
        for entity_id, name in resolved.items()
        if entity_id not in media_players
        and (
            name is None
            or not name.startswith(prefix)
            or not _known(name.removeprefix(prefix))
        )
    }
    assert not unresolved


@pytest.mark.parametrize("path", [STRINGS, EN])
def test_translation_files_are_utf8_json(path: Path) -> None:
    """Both files parse, so a broken one fails here and not at runtime."""
    assert isinstance(_load(path), dict)


def test_services_yaml_matches_remote_keys_and_translations() -> None:
    """Every service and field in services.yaml is translated, and send_key matches REMOTE_KEYS."""
    services_yaml = yaml.safe_load(
        (COMPONENT_DIR / "services.yaml").read_text(encoding="utf-8")
    )
    translated_services = _load(STRINGS)["services"]

    assert set(services_yaml) == set(translated_services)
    for service_name, definition in services_yaml.items():
        translated = translated_services[service_name]
        assert translated.get("name")
        assert translated.get("description")
        for field_name in definition.get("fields", {}):
            field_strings = translated.get("fields", {}).get(field_name, {})
            assert field_strings.get("name")
            assert field_strings.get("description")

    dropdown_keys = set(
        services_yaml["send_key"]["fields"]["key"]["selector"]["select"]["options"]
    )
    assert dropdown_keys == REMOTE_KEYS


# ------------------------------------------------------------------
# hassfest's own translation-value rules (home-assistant/core,
# ``script/hassfest/translations.py``), replicated so the class of failure
# that shipped in round #41 fails in pytest first instead of in CI.
#
# hassfest validates a custom integration's ``strings.json`` AND
# ``translations/en.json`` against its strings schema. Both files are already
# asserted identical here, but the *value* rules are what CI caught that
# pytest did not: on every translation value hassfest forbids
#   * HTML (``cv.string_with_no_html``),
#   * a placeholder inside single quotes (``'{x}'``),
#   * a placeholder that is not a valid Python identifier — round #41's
#     "{x, y, delay_ms}" in a service field description parses as a field
#     named ``x, y, delay_ms``, which is not one,
#   * leading/trailing whitespace, URLs, and combined ``[%key:`` references.
# And placeholders are forbidden *outright* in entity state values, state
# attribute names/values and units, because nothing ever fills them there.
# ------------------------------------------------------------------

# Verbatim from hassfest (RE_PLACEHOLDER_IN_SINGLE_QUOTES, RE_COMBINED_REFERENCE,
# RE_URL, RE_TRANSLATION_KEY).
RE_SINGLE_QUOTED_PLACEHOLDER = re.compile(r"'{\w+}'")
RE_COMBINED_REFERENCE = re.compile(r"(.+\[%)|(%\].+)")
RE_URL = re.compile(
    r"(((ftp|ftps|scp|http|https|mqtt|mqtts|socket|socks5):\/\/|www\.)"
    r"[a-z0-9]+([\-\.]{1}[a-z0-9]+)*\.[a-z]{2,5}(:[0-9]{1,5})?(\/.*)?)",
    re.IGNORECASE,
)
RE_TRANSLATION_KEY = re.compile(r"^(?!.+[_-]{2})(?![_-])[a-z0-9-_]+(?<![_-])$")


def _leaf_strings(
    node: Any, path: tuple[str, ...] = ()
) -> list[tuple[tuple[str, ...], str]]:
    """Every string leaf of a strings tree, with the key path that reached it."""
    if isinstance(node, str):
        return [(path, node)]
    if isinstance(node, dict):
        leaves: list[tuple[tuple[str, ...], str]] = []
        for key, value in node.items():
            leaves.extend(_leaf_strings(value, (*path, key)))
        return leaves
    # hassfest's schema would reject a non-string leaf; the tests above cover
    # the structure, so here anything un-string-shaped is simply skipped.
    return []


def _placeholders_forbidden(path: tuple[str, ...]) -> bool:
    """Whether hassfest bans placeholders at this key path outright.

    Entity *state values*, state attribute names/values and units are filled
    by the integration's own code, not the frontend, so a ``{placeholder}``
    there would be shown verbatim. Entity names are exempt — the per-option
    image names legitimately use ``{option}``.
    """
    if path[0] != "entity" or len(path) < 4:
        return False
    if path[-1] == "unit_of_measurement":
        return True
    if "state_attributes" in path and path[-1] in ("name", "state"):
        return True
    # entity.<platform>.<key>.state.<option>
    return path[3] == "state"


def _assert_hassfest_value_rules(path: tuple[str, ...], value: str) -> None:
    """One translation value under hassfest's ``validate_translation_value``."""
    where = " → ".join(path)
    # cv.string_with_no_html raises vol.Invalid on HTML; let it.
    string_with_no_html(value)
    assert RE_SINGLE_QUOTED_PLACEHOLDER.search(value) is None, (
        f"{where}: placeholder inside single quotes"
    )
    assert value == value.strip(), f"{where}: leading or trailing whitespace"
    assert RE_COMBINED_REFERENCE.search(value) is None, (
        f"{where}: combined translation reference"
    )
    assert RE_URL.search(value) is None, f"{where}: URL in a translation value"

    formatter = string.Formatter()
    for _, field_name, _, _ in formatter.parse(value):
        if not field_name:
            continue
        assert not _placeholders_forbidden(path), (
            f"{where}: {{placeholder}} is not supported in this value"
        )
        assert field_name.isidentifier(), (
            f"{where}: placeholder {field_name!r} is not a valid identifier "
            "(hassfest rejects it — round #41's failure class)"
        )


@pytest.mark.parametrize("path", [STRINGS, EN])
def test_translation_values_pass_hassfest_value_rules(path: Path) -> None:
    """Every string in both files obeys hassfest's value rules."""
    for leaf_path, value in _leaf_strings(_load(path)):
        _assert_hassfest_value_rules(leaf_path, value)


def test_the_round_41_placeholder_failure_fails_the_rules() -> None:
    """The exact string that failed hassfest in round #41 fails here too.

    A literal brace example in a services field description is a placeholder
    to Python's formatter, and ``x, y, delay_ms`` is not a valid identifier.
    """
    offender = (
        "The tap sequence, in order. Each entry is {x, y, delay_ms}: delay_ms "
        "is how long to wait before that tap (0 to tap immediately), so a "
        "recipe can absorb the page transition its later taps assume."
    )
    with pytest.raises(AssertionError, match="not a valid identifier"):
        _assert_hassfest_value_rules(
            ("services", "panel_macro", "fields", "taps", "description"), offender
        )


def test_translation_keys_match_hassfest_key_rules() -> None:
    """The keys hassfest validates as translation keys are valid slugs.

    Service names, field names, entity platforms and entity keys all go
    through ``translation_key_validator`` in hassfest's strings schema:
    lowercase alphanumerics with single ``-``/``_`` separators.
    """
    strings = _load(STRINGS)

    authored_keys = [
        (platform, key)
        for platform, entities in strings["entity"].items()
        for key in entities
    ] + [
        (service, field)
        for service, definition in strings["services"].items()
        for field in definition.get("fields", {})
    ]

    offenders = [
        f"{outer}.{inner}"
        for outer, inner in authored_keys
        if not RE_TRANSLATION_KEY.match(inner)
    ] + [outer for outer, _ in authored_keys if not RE_TRANSLATION_KEY.match(outer)]
    assert not offenders
