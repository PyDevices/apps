# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Read and toggle Home Assistant entities over its REST API.

Every call blocks on the network, so run it on ``scope.worker``. Each call
makes one request and closes it.

`states` asks Home Assistant to render a template that lists only the four
fields the panel shows, so a board never parses the whole ``/api/states``
answer, which runs to tens of kilobytes on a busy house.
"""

import json

from applibs.app import net

TIMEOUT = 8  # seconds for one request

#: What a tap does, by domain: the service it calls on the entity.
ACTIONS = {
    "light": "toggle",
    "switch": "toggle",
    "fan": "toggle",
    "input_boolean": "toggle",
    "cover": "toggle",
    "media_player": "media_play_pause",
    "scene": "turn_on",
    "script": "turn_on",
    "button": "press",
    "input_button": "press",
}

# Every entity in a domain above, and every sensor with a unit (a
# temperature, say, but not the time of the next sunrise).
_ALL = "s.domain in %s or (s.domain == 'sensor' and s.attributes.unit_of_measurement is defined)"
_ROWS = (
    "[{%%- for s in states if %s -%%}"
    "{{- ',' if not loop.first -}}"
    "[{{ s.entity_id|tojson }},{{ s.name|tojson }},{{ s.state|tojson }},"
    "{{ s.attributes.unit_of_measurement|default('')|tojson }}]"
    "{%%- endfor %%}]"
)


def _post(conf, path, body):
    """The body of one POST to *path*, as bytes; raises ``OSError`` on any answer but 2xx."""
    r = net.requests().post(
        conf["url"].rstrip("/") + path,
        data=json.dumps(body),
        headers={
            "Authorization": "Bearer " + conf["token"],
            "Content-Type": "application/json",
        },
        timeout=TIMEOUT,
    )
    try:
        code = r.status_code
        if code == 401:
            raise OSError("Home Assistant refused the token")
        if not 200 <= code < 300:
            raise OSError("Home Assistant answered %d" % code)
        return r.content
    finally:
        r.close()


def states(conf):
    """The entities to show, as ``[entity_id, name, state, unit]`` lists.

    With ``conf["entities"]``, a list of entity ids, those in that order;
    one Home Assistant doesn't know is left out. Without it, every entity
    a tap can act on (`ACTIONS`) and every sensor with a unit, by name.

    Args:
        conf (dict): ``url`` and ``token``, and ``entities`` if set.
    """
    want = conf.get("entities")
    if want:
        cond = "s.entity_id in %s" % json.dumps(list(want))
    else:
        cond = _ALL % json.dumps(sorted(ACTIONS))
    rows = json.loads(_post(conf, "/api/template", {"template": _ROWS % cond}))
    if want:
        order = {e: i for i, e in enumerate(want)}
        rows.sort(key=lambda r: order[r[0]])
    else:
        rows.sort(key=lambda r: r[1].lower())
    return rows


def action(entity_id):
    """The service a tap on *entity_id* calls, or None when a tap does nothing (a sensor)."""
    return ACTIONS.get(entity_id.split(".", 1)[0])


def tap(conf, entity_id):
    """Call `action`'s service on *entity_id*. Returns the service's name, or None for a sensor."""
    service = action(entity_id)
    if service is None:
        return None
    domain = entity_id.split(".", 1)[0]
    _post(conf, "/api/services/%s/%s" % (domain, service), {"entity_id": entity_id})
    return service
