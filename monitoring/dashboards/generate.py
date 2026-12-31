"""Generate the Grafana dashboard ConfigMaps in this folder.

    python monitoring/dashboards/generate.py && kubectl apply -f monitoring/dashboards/
"""
import json
import os

PROM = {"type": "prometheus", "uid": "prometheus"}
LOKI = {"type": "loki", "uid": "loki"}

# Categorical slots 1-4 of the reference palette (dark-surface steps; Grafana
# defaults to its dark theme). Status colors stay reserved for state tiles.
SERIES = ["#3987e5", "#d95926", "#199e70", "#c98500"]
GOOD, CRITICAL, WARNING = "#0ca30c", "#d03b3b", "#fab219"


def grid(x, y, w, h):
    return {"x": x, "y": y, "w": w, "h": h}


def stat(pid, title, expr, pos, unit="none", steps=None, desc="", decimals=0, legend="",
         instant=True, text_mode="value"):
    return {
        "id": pid, "type": "stat", "title": title, "description": desc, "datasource": PROM,
        "gridPos": pos,
        "targets": [{"refId": "A", "datasource": PROM, "expr": expr, "instant": instant,
                     "legendFormat": legend}],
        "fieldConfig": {"defaults": {
            "unit": unit, "decimals": decimals,
            "color": {"mode": "thresholds"},
            "thresholds": {"mode": "absolute", "steps": steps or [{"color": "text", "value": None}]},
        }, "overrides": []},
        "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                    "colorMode": "value", "graphMode": "none", "textMode": text_mode,
                    "justifyMode": "center", "orientation": "auto"},
    }


def timeseries(pid, title, targets, pos, unit="none", draw="line", overrides=None, desc="",
               points="auto", legend_calcs=None, min0=True, interval=None):
    return {
        "id": pid, "type": "timeseries", "title": title, "description": desc, "datasource": PROM,
        # Bars over increase(x[w]) need step == w, or the windows overlap into a solid wall.
        **({"interval": interval} if interval else {}),
        "gridPos": pos, "targets": targets,
        "fieldConfig": {"defaults": {
            "unit": unit, "min": 0 if min0 else None,
            "color": {"mode": "palette-classic"},
            "custom": {"drawStyle": draw, "lineWidth": 2, "fillOpacity": 0 if draw == "line" else 80,
                       "pointSize": 8, "showPoints": points, "spanNulls": True,
                       "barAlignment": 0, "axisSoftMin": 0 if min0 else None,
                       "gradientMode": "none", "stacking": {"mode": "none"}},
        }, "overrides": overrides or []},
        "options": {"legend": {"displayMode": "table" if legend_calcs else "list",
                               "placement": "bottom", "showLegend": True,
                               "calcs": legend_calcs or []},
                    "tooltip": {"mode": "multi", "sort": "desc"}},
    }


def fixed_color(name, color):
    return {"matcher": {"id": "byName", "options": name},
            "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": color}}]}


def logs(pid, title, expr, pos):
    return {"id": pid, "type": "logs", "title": title, "datasource": LOKI, "gridPos": pos,
            "targets": [{"refId": "A", "datasource": LOKI, "expr": expr}],
            "options": {"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending",
                        "enableLogDetails": True, "dedupStrategy": "none"}}


def row(pid, title, y):
    return {"id": pid, "type": "row", "title": title, "collapsed": False, "gridPos": grid(0, y, 24, 1),
            "panels": []}


def dashboard(uid, title, panels, tags, refresh="30s", time_from="now-24h"):
    return {"uid": uid, "title": title, "tags": tags, "timezone": "browser", "editable": True,
            "schemaVersion": 39, "refresh": refresh, "time": {"from": time_from, "to": "now"},
            "panels": panels, "templating": {"list": []}, "annotations": {"list": []}}


# --- Flight Deals ----------------------------------------------------------
flights = dashboard("flight-deals", "Flight Deals", [
    row(1, "Current fares", 0),
    stat(2, "Cheapest fare per route (TWD)", "max by (watch_id, route) (flightwatch_price)", grid(0, 1, 16, 5), unit="none",
         legend="#{{watch_id}} {{route}}", text_mode="value_and_name",
         desc="Latest cheapest fare found in each route's date window"),
    stat(3, "Routes watched", "flightwatch_watches_active", grid(16, 1, 4, 5)),
    stat(4, "Stalest route check", "time() - min(flightwatch_last_check_timestamp_seconds)", grid(20, 1, 4, 5),
         unit="s", steps=[{"color": GOOD, "value": None}, {"color": CRITICAL, "value": 4 * 3600}],
         desc="Age of the least recently checked route. Checks run every 3h; red after 4h = scheduler stuck"),
    row(5, "History", 6),
    timeseries(6, "Cheapest fare over time (TWD)",
               [{"refId": "A", "datasource": PROM, "expr": "max by (watch_id, route) (flightwatch_price)",
                 "legendFormat": "#{{watch_id}} {{route}}"}],
               grid(0, 7, 16, 10), unit="none", points="always", legend_calcs=["lastNotNull", "min"],
               min0=False, desc="One line per watched route; points = checks (every 3h)"),
    {
        "id": 7, "type": "table", "title": "Routes", "datasource": PROM, "gridPos": grid(16, 7, 8, 10),
        "targets": [
            {"refId": "A", "datasource": PROM, "expr": "sum by (watch_id, route) (flightwatch_price)", "instant": True, "format": "table"},
            {"refId": "B", "datasource": PROM, "expr": "sum by (watch_id, route) (flightwatch_lowest_price)", "instant": True, "format": "table"},
            {"refId": "C", "datasource": PROM, "expr": "sum by (watch_id, route) (flightwatch_target_price)", "instant": True, "format": "table"},
        ],
        "transformations": [
            {"id": "merge", "options": {}},
            {"id": "organize", "options": {
                "excludeByName": {"Time": True, "__name__": True, "container": True, "endpoint": True,
                                  "instance": True, "job": True, "namespace": True, "pod": True,
                                  "service": True, "currency": True, "codes": True},
                "renameByName": {"watch_id": "#", "route": "Route", "Value #A": "Now",
                                 "Value #B": "Lowest", "Value #C": "Target"},
                "indexByName": {"watch_id": 0, "route": 1, "Value #A": 2, "Value #B": 3, "Value #C": 4}}},
        ],
        "fieldConfig": {"defaults": {"decimals": 0, "custom": {"align": "auto"}}, "overrides": []},
        "options": {"showHeader": True, "sortBy": [{"displayName": "#", "desc": False}]},
    },
    row(8, "Service", 17),
    timeseries(9, "Price checks (per 3h)",
               [{"refId": "A", "datasource": PROM, "legendFormat": "{{result}}",
                 "expr": "sum by (result) (increase(flightwatch_checks_total[3h]))"}],
               grid(0, 18, 8, 8), draw="bars", interval="3h",
               overrides=[fixed_color("ok", SERIES[0]), fixed_color("empty", SERIES[3]),
                          fixed_color("error", SERIES[1])]),
    timeseries(10, "Chat commands (per 1h)",
               [{"refId": "A", "datasource": PROM, "legendFormat": "{{action}}",
                 "expr": "sum by (action) (increase(flightwatch_commands_total[1h]))"}],
               grid(8, 18, 8, 8), draw="bars", interval="1h"),
    logs(11, "flight-watcher log", '{namespace="travel", container="app"}', grid(16, 18, 8, 8)),
], ["travel", "flights"], refresh="1m", time_from="now-7d")


def configmap(name, folder, dash):
    body = json.dumps(dash, ensure_ascii=False, indent=1)
    indented = "\n".join("    " + line for line in body.splitlines())
    return f"""# Generated dashboard; Grafana's sidecar loads every ConfigMap labelled grafana_dashboard.
apiVersion: v1
kind: ConfigMap
metadata:
  name: {name}
  namespace: monitoring
  labels:
    grafana_dashboard: "1"
  annotations:
    grafana_folder: {folder}
data:
  {name}.json: |-
{indented}
"""


# --- Logs: browse Loki without Explore (anonymous viewers can't use Explore) ---
def loki_var(name, label, query):
    return {"name": name, "label": label, "type": "query", "datasource": LOKI, "query": query,
            "refresh": 2, "includeAll": name == "app", "allValue": ".+", "multi": False, "sort": 1,
            "current": {}}


LOG_SELECTOR = '{namespace="$namespace", app=~"$app"} |~ "(?i)$search"'
logs_dash = dashboard("logs", "Logs", [
    {"id": 1, "type": "timeseries", "title": "Log lines per service", "datasource": LOKI,
     "gridPos": grid(0, 0, 24, 6), "interval": "1m",
     "targets": [{"refId": "A", "datasource": LOKI, "legendFormat": "{{app}}",
                  "expr": f"sum by (app) (count_over_time({LOG_SELECTOR} [$__auto]))"}],
     "fieldConfig": {"defaults": {"min": 0, "decimals": 0, "color": {"mode": "palette-classic"},
                                  "custom": {"drawStyle": "bars", "fillOpacity": 80, "stacking": {"mode": "normal"}}},
                     "overrides": []},
     "options": {"legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
                 "tooltip": {"mode": "multi", "sort": "desc"}}},
    logs(2, "Logs", LOG_SELECTOR, grid(0, 6, 24, 22)),
], ["logs", "loki"], refresh="30s", time_from="now-1h")
logs_dash["templating"]["list"] = [
    loki_var("namespace", "Namespace", "label_values(namespace)"),
    loki_var("app", "Service", 'label_values({namespace="$namespace"}, app)'),
    {"name": "search", "label": "Search", "type": "textbox", "query": "", "current": {"value": ""}},
]

out = os.path.dirname(os.path.abspath(__file__))
for name, folder, dash in (("flight-deals", "Travel", flights), ("logs", "Logs", logs_dash)):
    with open(os.path.join(out, name + ".yaml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(configmap("dashboard-" + name, folder, dash))
print("written")
