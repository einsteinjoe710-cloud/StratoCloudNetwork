from fastapi import FastAPI
from fastapi.responses import HTMLResponse, RedirectResponse
import random
import time
import threading

app = FastAPI()

# ========== CONFIG ==========
NUM_NODES = 5  # you can increase this number in future (e.g., 1000)
CPU_OVERLOAD_THRESHOLD = 0.80   # 80% CPU load = overloaded
TEMP_THRESHOLD = -48.0          # °C for thermal alert
BASE_ALTITUDE = 20000.0         # meters (stratosphere)
BASE_TEMP = -55.0               # °C
TEMP_VARIATION = 10.0           # range: -55 to -45

BASE_COMPUTE_POWER = 500.0
GROUND_PUE = 1.6
STRATO_PUE = 1.05

GROUND_TOTAL_POWER = GROUND_PUE * BASE_COMPUTE_POWER
STRATO_TOTAL_POWER = STRATO_PUE * BASE_COMPUTE_POWER
POWER_SAVINGS = GROUND_TOTAL_POWER - STRATO_TOTAL_POWER
POWER_SAVINGS_PERCENT = POWER_SAVINGS / GROUND_TOTAL_POWER * 100.0

FAIL_PROBABILITY = 0.01         # 1% chance per step that a node fails
REBOOT_TIME = 10                # seconds to "reboot" a failed node

# --- Edge AI / disaster-response event simulation (from pitch deck slide 3 & 5) ---
AI_EVENT_PROBABILITY = 0.12     # chance per healthy node per step
AI_EVENT_TYPES = [
    "Flood pattern detected",
    "Structural damage detected",
    "Person detected (thermal)",
    "Smoke / fire signature detected",
    "Debris field detected",
    "Road blockage detected",
]

# Scalability path shown on pitch deck slide 7
SCALE_STAGES = [
    ("1 Node", "Prototype", 1),
    ("3 Nodes", "Local Network", 3),
    ("10 Nodes", "Regional Coverage", 10),
    ("100+ Nodes", "Large-Scale Aerial Edge Network", 999),
]
# ============================

# Cluster node definitions
nodes = [
    {
        "name": f"Glider {i}",
        "role": ("AI + Sensor Node" if i == 1 else ("Relay / Processing Node" if i < NUM_NODES else "Relay / Gateway Node")),
        "active": True if i == 1 else False,  # Glider 1 starts as primary
        "failed": False,
        "manual_fail": False,   # operator-triggered failure, for the live demo
        "time_since_fail": 0,
        "cpu_load": 0.0,
        "temperature": BASE_TEMP,
        "alert": 0,
        "overload": 0,
    }
    for i in range(1, NUM_NODES + 1)
]

telemetry_log = []    # cluster-level telemetry history
ai_events = []         # simulated edge-AI / sensor detections
ground_network_online = True   # toggled from the dashboard to demo the disaster scenario
state_lock = threading.Lock()


def simulate_node_step(node):
    """Simulate one telemetry step for a given node dict."""
    temp = BASE_TEMP + random.random() * TEMP_VARIATION
    cpu = round(0.1 + random.random() * 0.8, 2)
    alert = 1 if temp > TEMP_THRESHOLD else 0
    overload = 1 if cpu > CPU_OVERLOAD_THRESHOLD else 0

    node["temperature"] = round(temp, 1)
    node["cpu_load"] = cpu
    node["alert"] = alert
    node["overload"] = overload


def simulate_cluster():
    """Background thread: simulate the entire cluster of gliders."""
    time_seconds = 0

    while True:
        time_seconds += 1

        with state_lock:
            # 1) Update fail/reboot status for each node
            for node in nodes:
                if node["failed"]:
                    if node["manual_fail"]:
                        node["time_since_fail"] += 1
                        continue
                    node["time_since_fail"] += 1
                    if node["time_since_fail"] >= REBOOT_TIME:
                        node["failed"] = False
                        node["time_since_fail"] = 0
                        node["active"] = False
                else:
                    if random.random() < FAIL_PROBABILITY:
                        node["failed"] = True
                        node["active"] = False
                        node["time_since_fail"] = 0
                        print(f"[Cluster] {node['name']} FAILED")

            # 2) Run telemetry simulation for all nodes
            for node in nodes:
                if not node["failed"]:
                    simulate_node_step(node)
                else:
                    node["temperature"] = BASE_TEMP
                    node["cpu_load"] = 0.0
                    node["alert"] = 1
                    node["overload"] = 1

            # 3) Decide which node is serving traffic (primary)
            healthy_nodes = [n for n in nodes if not n["failed"]]
            if healthy_nodes:
                primary = min(healthy_nodes, key=lambda n: n["cpu_load"])
                for n in nodes:
                    n["active"] = (n is primary)
            else:
                primary = None

            # 4) Create telemetry entry for log
            if primary is None:
                entry = {
                    "time": time_seconds,
                    "node": "NONE",
                    "cluster_status": "ALL_NODES_FAILED",
                    "altitude": BASE_ALTITUDE,
                    "temperature": BASE_TEMP,
                    "cpu_load": 0.0,
                    "overload": 1,
                    "alert": 1,
                }
                telemetry_log.append(entry)
                print("[Cluster] ALL NODES FAILED – emergency state")
            else:
                entry = {
                    "time": time_seconds,
                    "node": primary["name"],
                    "cluster_status": "OK",
                    "altitude": BASE_ALTITUDE,
                    "temperature": primary["temperature"],
                    "cpu_load": primary["cpu_load"],
                    "overload": primary["overload"],
                    "alert": primary["alert"],
                }
                telemetry_log.append(entry)
                print("[Cluster]", entry)

            if len(telemetry_log) > 100:
                telemetry_log[:] = telemetry_log[-100:]

            # 5) Simulate edge-AI / sensor detections on healthy nodes
            for node in nodes:
                if not node["failed"] and random.random() < AI_EVENT_PROBABILITY:
                    ai_events.append({
                        "time": time_seconds,
                        "node": node["name"],
                        "event": random.choice(AI_EVENT_TYPES),
                        "confidence": round(80 + random.random() * 19, 1),
                    })
            if len(ai_events) > 8:
                ai_events[:] = ai_events[-8:]

        time.sleep(1)  # 1-second step


def _pct(value, lo, hi):
    """Clamp+normalize a value into 0-100 for bar widths."""
    if hi == lo:
        return 0
    v = (value - lo) / (hi - lo) * 100
    return max(0, min(100, v))


def build_mesh_svg(node_list):
    """Draw the mesh chain Ground -> Node1 -> Node2 -> ... with automatic
    route bypass around any failed node (pitch deck slide 4 & 6)."""
    n = len(node_list)
    width = 1040
    height = 170
    ground_x, ground_y = 55, height / 2
    step = (width - 190) / max(n, 1)
    positions = [(150 + i * step, height / 2) for i in range(n)]

    svg_parts = [f'<svg viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg">']

    svg_parts.append(f'<circle cx="{ground_x}" cy="{ground_y}" r="16" fill="#121A2B" stroke="#5ED0C4" stroke-width="1.5" />')
    svg_parts.append(f'<text x="{ground_x}" y="{ground_y+34}" text-anchor="middle" class="mesh-label">GROUND</text>')

    last_x, last_y = ground_x, ground_y
    edges_svg = []
    node_svg = []

    for idx, node in enumerate(node_list):
        x, y = positions[idx]
        healthy = not node["failed"]

        if healthy:
            edge_color = "#E5586B" if (node["overload"] or node["alert"]) else "#5ED0C4"
            edges_svg.append(
                f'<line x1="{last_x}" y1="{last_y}" x2="{x}" y2="{y}" '
                f'stroke="{edge_color}" stroke-width="2.5" stroke-linecap="round" opacity="0.85"/>'
            )
            last_x, last_y = x, y
            fill = "#5ED0C4" if node["active"] else "#1A2438"
            dot = f'<circle cx="{x}" cy="{y}" r="18" fill="{fill}" stroke="#5ED0C4" stroke-width="2"/>'
            label_color = "#0A0E17" if node["active"] else "#E7ECF5"
            role_tag = "PRIMARY" if node["active"] else "STANDBY"
        else:
            edges_svg.append(
                f'<line x1="{x}" y1="{y-30}" x2="{x}" y2="{y}" stroke="#E5586B" stroke-width="2" '
                f'stroke-dasharray="4,4" opacity="0.6"/>'
            )
            dot = f'<circle cx="{x}" cy="{y}" r="18" fill="#1A1420" stroke="#E5586B" stroke-width="2" stroke-dasharray="3,3"/>'
            label_color = "#E5586B"
            role_tag = "FAILED"

        node_svg.append(dot)
        node_svg.append(
            f'<text x="{x}" y="{y+5}" text-anchor="middle" font-size="11" fill="{label_color}" '
            f'font-family="IBM Plex Mono, monospace" font-weight="600">{idx+1}</text>'
        )
        node_svg.append(f'<text x="{x}" y="{y+34}" text-anchor="middle" class="mesh-label">{node["name"]}</text>')
        badge_color = "#4FC98B" if role_tag == "PRIMARY" else ("#E5586B" if role_tag == "FAILED" else "#5B6580")
        node_svg.append(
            f'<text x="{x}" y="{y-28}" text-anchor="middle" font-size="9.5" letter-spacing="0.05em" '
            f'font-family="IBM Plex Mono, monospace" fill="{badge_color}">{role_tag}</text>'
        )

    svg_parts.extend(edges_svg)
    svg_parts.extend(node_svg)
    svg_parts.append("</svg>")
    return "".join(svg_parts)


@app.get("/action/fail")
async def action_fail(node: str):
    with state_lock:
        for n in nodes:
            if n["name"] == node:
                n["failed"] = True
                n["manual_fail"] = True
                n["active"] = False
                n["time_since_fail"] = 0
    return RedirectResponse(url="/", status_code=303)


@app.get("/action/recover")
async def action_recover(node: str):
    with state_lock:
        for n in nodes:
            if n["name"] == node:
                n["failed"] = False
                n["manual_fail"] = False
                n["time_since_fail"] = 0
    return RedirectResponse(url="/", status_code=303)


@app.get("/action/toggle-ground")
async def action_toggle_ground():
    global ground_network_online
    with state_lock:
        ground_network_online = not ground_network_online
    return RedirectResponse(url="/", status_code=303)


@app.get("/")
async def dashboard():
    with state_lock:
        latest = telemetry_log[-1] if telemetry_log else None
        elapsed = latest["time"] if latest else 0
        cluster_ok = latest is not None and latest["cluster_status"] == "OK"
        cluster_status_text = latest["cluster_status"] if latest else "INITIALIZING"
        primary_name = latest["node"] if latest else "—"

        failed_count = sum(1 for n in nodes if n["failed"])
        if failed_count == 0:
            mesh_status, mesh_class = "FULL MESH", "ok"
        elif failed_count == len(nodes):
            mesh_status, mesh_class = "MESH DOWN", "fail"
        else:
            mesh_status, mesh_class = "REROUTED", "warn"

        mesh_svg = build_mesh_svg(nodes)
        node_snapshot = [dict(n) for n in nodes]
        history_snapshot = list(reversed(telemetry_log))
        events_snapshot = list(reversed(ai_events))
        ground_online = ground_network_online

    hh = elapsed // 3600
    mm = (elapsed % 3600) // 60
    ss = elapsed % 60
    elapsed_str = f"{hh:02d}:{mm:02d}:{ss:02d}"
    altitude_pct = _pct(BASE_ALTITUDE, 0, BASE_ALTITUDE) if latest else 4

    if ground_online:
        ground_banner = f"""
        <div class="box ground-banner ok">
          <div class="ground-banner-text">
            <span class="status-dot green"></span>
            <b>GROUND NETWORK ONLINE</b> &nbsp;— terrestrial infrastructure is nominal.
          </div>
          <a class="ghost-btn" href="/action/toggle-ground">Simulate Ground Outage</a>
        </div>
        """
    else:
        ground_banner = f"""
        <div class="box ground-banner fail">
          <div class="ground-banner-text">
            <span class="status-dot red"></span>
            <b>GROUND INFRASTRUCTURE OFFLINE</b> &nbsp;— power, telecom and terrestrial internet are down.
            The aerial mesh is continuing to serve compute and connectivity independently.
          </div>
          <a class="ghost-btn" href="/action/toggle-ground">Restore Ground Network</a>
        </div>
        """

    html = f"""
    <!DOCTYPE html>
    <html lang="en">
      <head>
        <meta charset="utf-8" />
        <title>StratoCloud Edge &middot; Cluster Telemetry</title>
        <meta http-equiv="refresh" content="3">
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <link rel="preconnect" href="https://fonts.googleapis.com">
        <link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500;600&display=swap" rel="stylesheet">
        <style>
          :root {{
            --bg: #0A0E17;
            --panel: #0F1523;
            --panel-2: #121A2B;
            --border: #212C42;
            --text: #E7ECF5;
            --text-dim: #8A96AC;
            --text-faint: #5B6580;
            --accent: #5ED0C4;
            --accent-dim: rgba(94, 208, 196, 0.14);
            --amber: #F0A83C;
            --amber-dim: rgba(240, 168, 60, 0.14);
            --red: #E5586B;
            --red-dim: rgba(229, 88, 107, 0.14);
            --green: #4FC98B;
            --green-dim: rgba(79, 201, 139, 0.14);
            --font-display: 'Space Grotesk', 'Segoe UI', sans-serif;
            --font-mono: 'IBM Plex Mono', 'Consolas', monospace;
          }}
          * {{ box-sizing: border-box; }}
          body {{
            margin: 0; padding: 0;
            background:
              radial-gradient(ellipse 900px 500px at 15% -10%, rgba(94,208,196,0.08), transparent 60%),
              radial-gradient(ellipse 700px 500px at 100% 0%, rgba(240,168,60,0.05), transparent 55%),
              var(--bg);
            background-attachment: fixed;
            color: var(--text);
            font-family: var(--font-display);
            -webkit-font-smoothing: antialiased;
          }}
          .topbar {{
            display: flex; align-items: center; justify-content: space-between;
            padding: 18px 32px; border-bottom: 1px solid var(--border);
            background: rgba(10, 14, 23, 0.85); backdrop-filter: blur(6px);
            position: sticky; top: 0; z-index: 10;
          }}
          .brand {{ display: flex; align-items: center; gap: 14px; }}
          .brand-mark {{ width: 38px; height: 38px; flex-shrink: 0; }}
          .brand h1 {{ margin: 0; font-size: 19px; font-weight: 700; letter-spacing: 0.01em; }}
          .brand p {{ margin: 2px 0 0 0; font-size: 12.5px; color: var(--text-dim); font-family: var(--font-mono); letter-spacing: 0.02em; }}
          .live-pill {{
            display: flex; align-items: center; gap: 8px; font-family: var(--font-mono);
            font-size: 12px; color: var(--text-dim); border: 1px solid var(--border);
            padding: 7px 14px; border-radius: 999px; background: var(--panel);
          }}
          .live-dot {{ width: 7px; height: 7px; border-radius: 50%; background: var(--green); animation: pulse 1.8s infinite; }}
          @keyframes pulse {{
            0% {{ box-shadow: 0 0 0 0 rgba(79,201,139,0.55); }}
            70% {{ box-shadow: 0 0 0 7px rgba(79,201,139,0); }}
            100% {{ box-shadow: 0 0 0 0 rgba(79,201,139,0); }}
          }}
          .container {{ max-width: 1180px; margin: 0 auto; padding: 28px 32px 56px 32px; }}

          .ground-banner {{ display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 14px 22px; flex-wrap: wrap; }}
          .ground-banner.ok {{ border-color: rgba(79,201,139,0.35); }}
          .ground-banner.fail {{ border-color: rgba(229,88,107,0.45); background: linear-gradient(90deg, rgba(229,88,107,0.06), transparent); }}
          .ground-banner-text {{ font-size: 13.5px; color: var(--text-dim); }}
          .ground-banner-text b {{ color: var(--text); }}
          .ghost-btn {{ font-family: var(--font-mono); font-size: 11.5px; color: var(--accent); border: 1px solid rgba(94,208,196,0.4); padding: 7px 14px; border-radius: 6px; text-decoration: none; white-space: nowrap; flex-shrink: 0; }}
          .ghost-btn:hover {{ background: var(--accent-dim); }}
          .ghost-btn.danger {{ color: var(--red); border-color: rgba(229,88,107,0.4); }}
          .ghost-btn.danger:hover {{ background: var(--red-dim); }}

          .altitude-strip {{ display: grid; grid-template-columns: 78px 1fr 120px; align-items: center; gap: 16px; padding: 16px 22px; }}
          .altitude-endpoint {{ font-family: var(--font-mono); font-size: 11px; letter-spacing: 0.08em; color: var(--text-faint); }}
          .altitude-endpoint.right {{ text-align: right; }}
          .altitude-track {{ position: relative; height: 8px; border-radius: 999px; background: linear-gradient(90deg, #1a2438 0%, #1c3348 35%, #204a5c 65%, #2f7a86 100%); border: 1px solid var(--border); }}
          .altitude-marker {{ position: absolute; top: 50%; left: {altitude_pct:.1f}%; transform: translate(-50%, -50%); width: 14px; height: 14px; border-radius: 50%; background: var(--accent); box-shadow: 0 0 0 4px var(--accent-dim), 0 0 14px rgba(94,208,196,0.7); }}
          .altitude-marker span {{ position: absolute; top: -28px; left: 50%; transform: translateX(-50%); font-family: var(--font-mono); font-size: 11.5px; color: var(--accent); white-space: nowrap; }}

          .box {{ background: var(--panel); border: 1px solid var(--border); border-radius: 10px; margin-bottom: 18px; }}
          .box-header {{ display: flex; align-items: baseline; justify-content: space-between; padding: 18px 22px 0 22px; flex-wrap: wrap; gap: 6px; }}
          .box-header h2 {{ margin: 0 0 4px 0; font-size: 15px; font-weight: 600; letter-spacing: 0.01em; }}
          .box-meta {{ font-family: var(--font-mono); font-size: 11.5px; color: var(--text-faint); }}
          .box-desc {{ margin: 8px 22px 20px 22px; font-size: 13.5px; line-height: 1.6; color: var(--text-dim); }}
          .thresholds {{ margin: 0 22px 20px 22px; display: flex; flex-wrap: wrap; gap: 8px; }}
          .threshold-chip {{ font-family: var(--font-mono); font-size: 11.5px; color: var(--text-dim); background: var(--panel-2); border: 1px solid var(--border); border-radius: 6px; padding: 5px 10px; }}
          .threshold-chip b {{ color: var(--text); font-weight: 500; }}

          .instrument-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-bottom: 18px; }}
          .instrument {{ padding: 16px 18px; }}
          .instrument-label {{ font-family: var(--font-mono); font-size: 10.5px; letter-spacing: 0.09em; color: var(--text-faint); margin-bottom: 10px; }}
          .instrument-value {{ font-size: 21px; font-weight: 600; font-family: var(--font-mono); }}
          .instrument-value.ok {{ color: var(--green); }}
          .instrument-value.fail {{ color: var(--red); }}
          .instrument-value.warn {{ color: var(--amber); }}
          .instrument-value.neutral {{ color: var(--text); }}

          .mesh-wrap {{ padding: 6px 22px 8px 22px; }}
          .mesh-label {{ font-family: 'IBM Plex Mono', monospace; font-size: 10px; fill: #8A96AC; }}
          .mesh-controls {{ display: flex; flex-wrap: wrap; gap: 8px; padding: 4px 22px 22px 22px; }}
          .node-ctrl {{ display: flex; align-items: center; gap: 8px; font-family: var(--font-mono); font-size: 11px; background: var(--panel-2); border: 1px solid var(--border); border-radius: 7px; padding: 6px 10px; }}
          .node-ctrl span {{ color: var(--text-dim); }}

          .node-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 14px; padding: 0 22px 22px 22px; }}
          .node-card {{ background: var(--panel-2); border: 1px solid var(--border); border-radius: 9px; padding: 15px 16px; }}
          .node-card.is-primary {{ border-color: rgba(94,208,196,0.45); }}
          .node-card.is-failed {{ border-color: rgba(229,88,107,0.4); }}
          .node-card-top {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 4px; }}
          .node-name {{ font-weight: 600; font-size: 14px; }}
          .node-role {{ font-family: var(--font-mono); font-size: 10.5px; color: var(--text-faint); margin-bottom: 11px; }}
          .status-dot {{ width: 8px; height: 8px; border-radius: 50%; display: inline-block; margin-right: 6px; }}
          .status-dot.green {{ background: var(--green); box-shadow: 0 0 8px rgba(79,201,139,0.7); }}
          .status-dot.red {{ background: var(--red); box-shadow: 0 0 8px rgba(229,88,107,0.7); }}
          .status-dot.grey {{ background: var(--text-faint); }}
          .pill {{ font-family: var(--font-mono); font-size: 10px; letter-spacing: 0.06em; padding: 3px 8px; border-radius: 999px; }}
          .pill.primary {{ background: var(--accent-dim); color: var(--accent); }}
          .pill.backup {{ background: var(--panel); color: var(--text-faint); border: 1px solid var(--border); }}
          .pill.failed {{ background: var(--red-dim); color: var(--red); }}

          .metric-row {{ margin-bottom: 9px; }}
          .metric-row:last-child {{ margin-bottom: 0; }}
          .metric-label-line {{ display: flex; justify-content: space-between; font-family: var(--font-mono); font-size: 11px; color: var(--text-dim); margin-bottom: 4px; }}
          .metric-label-line b {{ color: var(--text); font-weight: 500; }}
          .bar-track {{ height: 5px; border-radius: 999px; background: rgba(255,255,255,0.06); overflow: hidden; }}
          .bar-fill {{ height: 100%; border-radius: 999px; }}
          .bar-fill.ok {{ background: var(--green); }}
          .bar-fill.warn {{ background: var(--amber); }}
          .bar-fill.bad {{ background: var(--red); }}

          .node-flags {{ display: flex; gap: 6px; margin-top: 11px; flex-wrap: wrap; }}
          .flag {{ font-family: var(--font-mono); font-size: 10px; padding: 3px 7px; border-radius: 5px; background: var(--panel); border: 1px solid var(--border); color: var(--text-faint); }}
          .flag.on.overload {{ background: var(--amber-dim); color: var(--amber); border-color: transparent; }}
          .flag.on.alert {{ background: var(--red-dim); color: var(--red); border-color: transparent; }}
          .flag-link {{ text-decoration: none; cursor: pointer; }}
          .flag-link.fail {{ color: var(--red); border-color: rgba(229,88,107,0.3); }}
          .flag-link.recover {{ color: var(--accent); border-color: rgba(94,208,196,0.3); }}

          .link-list {{ padding: 0 22px 22px 22px; display: flex; flex-direction: column; gap: 8px; }}
          .link-row {{ display: grid; grid-template-columns: 1fr 110px 90px; align-items: center; gap: 10px; font-family: var(--font-mono); font-size: 12px; background: var(--panel-2); border: 1px solid var(--border); border-radius: 7px; padding: 9px 14px; }}
          .link-path {{ color: var(--text-dim); }}
          .link-path b {{ color: var(--text); }}
          .link-status {{ text-align: center; font-size: 10.5px; letter-spacing: 0.05em; padding: 3px 8px; border-radius: 999px; }}
          .link-status.connected {{ background: var(--green-dim); color: var(--green); }}
          .link-status.degraded {{ background: var(--amber-dim); color: var(--amber); }}
          .link-status.lost {{ background: var(--red-dim); color: var(--red); }}
          .link-latency {{ text-align: right; color: var(--text-faint); }}

          .event-list {{ padding: 0 22px 22px 22px; display: flex; flex-direction: column; gap: 8px; }}
          .event-row {{ display: flex; align-items: baseline; gap: 12px; font-family: var(--font-mono); font-size: 12px; padding: 9px 14px; background: var(--panel-2); border: 1px solid var(--border); border-radius: 7px; }}
          .event-time {{ color: var(--text-faint); flex-shrink: 0; }}
          .event-node {{ color: var(--accent); flex-shrink: 0; }}
          .event-text {{ color: var(--text); flex-grow: 1; }}
          .event-conf {{ color: var(--text-faint); flex-shrink: 0; }}
          .empty-note {{ padding: 0 22px 22px 22px; font-size: 12.5px; color: var(--text-faint); font-family: var(--font-mono); }}

          .scale-path {{ display: flex; align-items: stretch; gap: 0; padding: 4px 22px 22px 22px; flex-wrap: wrap; }}
          .scale-stage {{ flex: 1; min-width: 150px; padding: 14px 16px; border: 1px solid var(--border); border-radius: 9px; background: var(--panel-2); margin-right: 10px; position: relative; }}
          .scale-stage:last-child {{ margin-right: 0; }}
          .scale-stage.active {{ border-color: rgba(94,208,196,0.5); background: linear-gradient(160deg, rgba(94,208,196,0.08), transparent); }}
          .scale-count {{ font-family: var(--font-mono); font-size: 18px; font-weight: 600; color: var(--text); }}
          .scale-stage.active .scale-count {{ color: var(--accent); }}
          .scale-label {{ font-size: 12px; color: var(--text-dim); margin-top: 4px; }}
          .scale-tag {{ font-family: var(--font-mono); font-size: 9.5px; letter-spacing: 0.06em; color: var(--accent); margin-top: 8px; }}

          .table-scroll {{ max-height: 320px; overflow-y: auto; margin: 0 22px 22px 22px; border: 1px solid var(--border); border-radius: 8px; }}
          table {{ border-collapse: collapse; width: 100%; font-family: var(--font-mono); font-size: 12px; }}
          thead th {{ position: sticky; top: 0; background: var(--panel-2); text-align: left; padding: 9px 12px; font-weight: 500; color: var(--text-faint); letter-spacing: 0.04em; font-size: 10.5px; border-bottom: 1px solid var(--border); z-index: 1; }}
          tbody td {{ padding: 8px 12px; border-bottom: 1px solid rgba(255,255,255,0.04); color: var(--text-dim); }}
          tbody tr:last-child td {{ border-bottom: none; }}
          tbody tr:hover {{ background: rgba(255,255,255,0.02); }}
          tbody tr.row-alert td {{ background: rgba(229,88,107,0.06); color: var(--text); }}
          td.mono-strong {{ color: var(--text); font-weight: 500; }}
          .status-text.ok {{ color: var(--green); }}
          .status-text.fail {{ color: var(--red); }}

          .energy-body {{ padding: 4px 22px 22px 22px; display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }}
          @media (max-width: 720px) {{
            .energy-body {{ grid-template-columns: 1fr; }}
            .instrument-grid {{ grid-template-columns: repeat(2, 1fr); }}
            .link-row {{ grid-template-columns: 1fr; }}
          }}
          .energy-headline {{ display: flex; flex-direction: column; justify-content: center; }}
          .energy-headline .big-num {{ font-family: var(--font-mono); font-size: 44px; font-weight: 600; color: var(--accent); line-height: 1; }}
          .energy-headline .big-label {{ margin-top: 8px; font-size: 13px; color: var(--text-dim); max-width: 320px; line-height: 1.5; }}
          .power-compare {{ display: flex; flex-direction: column; gap: 14px; justify-content: center; }}
          .power-row-top {{ display: flex; justify-content: space-between; font-family: var(--font-mono); font-size: 11.5px; color: var(--text-dim); margin-bottom: 5px; }}
          .power-row-top b {{ color: var(--text); }}
          .power-bar-track {{ height: 10px; border-radius: 999px; background: rgba(255,255,255,0.06); }}
          .power-bar-fill {{ height: 100%; border-radius: 999px; }}
          .power-bar-fill.ground {{ background: var(--text-faint); }}
          .power-bar-fill.strato {{ background: var(--accent); }}

          footer {{ text-align: center; font-family: var(--font-mono); font-size: 11px; color: var(--text-faint); padding: 20px 0 10px 0; }}
        </style>
      </head>
      <body>
        <div class="topbar">
          <div class="brand">
            <svg class="brand-mark" viewBox="0 0 40 40" fill="none" xmlns="http://www.w3.org/2000/svg">
              <circle cx="20" cy="20" r="19" stroke="#5ED0C4" stroke-width="1" opacity="0.35"/>
              <path d="M20 7 L31 25 L20 21 L9 25 Z" fill="#5ED0C4" opacity="0.9"/>
              <circle cx="20" cy="20" r="2" fill="#0A0E17"/>
            </svg>
            <div>
              <h1>StratoCloud Edge</h1>
              <p>AERIAL EDGE COMPUTE &middot; DISASTER-RESILIENT MESH NETWORK</p>
            </div>
          </div>
          <div class="live-pill"><span class="live-dot"></span> LIVE &middot; T+{elapsed_str}</div>
        </div>

        <div class="container">

          {ground_banner}

          <div class="box altitude-strip">
            <div class="altitude-endpoint">GROUND · 0 m</div>
            <div class="altitude-track"><div class="altitude-marker"><span>{BASE_ALTITUDE:,.0f} m</span></div></div>
            <div class="altitude-endpoint right">STRATOSPHERE</div>
          </div>

          <div class="instrument-grid">
            <div class="box instrument">
              <div class="instrument-label">CLUSTER STATUS</div>
              <div class="instrument-value {'ok' if cluster_ok else 'fail'}">{cluster_status_text}</div>
            </div>
            <div class="box instrument">
              <div class="instrument-label">MESH INTEGRITY</div>
              <div class="instrument-value {mesh_class}">{mesh_status}</div>
            </div>
            <div class="box instrument">
              <div class="instrument-label">PRIMARY NODE</div>
              <div class="instrument-value neutral">{primary_name}</div>
            </div>
            <div class="box instrument">
              <div class="instrument-label">MISSION ELAPSED</div>
              <div class="instrument-value neutral">{elapsed_str}</div>
            </div>
          </div>

          <div class="box">
            <div class="box-header">
              <h2>Cluster Concept</h2>
            </div>
            <p class="box-desc">
              StratoCloud Edge is a solar-powered, autonomous aerial edge-computing mesh that keeps AI
              processing and connectivity running when ground infrastructure is damaged or overloaded.
              This console models a {NUM_NODES}-node mesh: each glider senses, processes locally, and
              relays toward the ground station. If a node overloads or fails, traffic is automatically
              rerouted through the next healthy node — the mesh, not any single glider, is the resilient unit.
            </p>
            <div class="thresholds">
              <span class="threshold-chip">CPU overload &gt; <b>{CPU_OVERLOAD_THRESHOLD:.0%}</b></span>
              <span class="threshold-chip">Thermal alert &gt; <b>{TEMP_THRESHOLD:.1f}&deg;C</b></span>
              <span class="threshold-chip">Failure probability <b>{FAIL_PROBABILITY*100:.1f}%/s</b></span>
              <span class="threshold-chip">Reboot time <b>{REBOOT_TIME}s</b></span>
            </div>
          </div>

          <div class="box">
            <div class="box-header">
              <h2>Mesh Network &amp; Route Recovery</h2>
              <span class="box-meta">automatic bypass around failed nodes</span>
            </div>
            <div class="mesh-wrap">{mesh_svg}</div>
            <div class="mesh-controls">
    """

    for node in node_snapshot:
        node_url_name = node["name"].replace(" ", "%20")
        if node["failed"]:
            html += f"""
              <div class="node-ctrl"><span>{node['name']}</span>
                <a class="ghost-btn" href="/action/recover?node={node_url_name}">Recover</a>
              </div>
            """
        else:
            html += f"""
              <div class="node-ctrl"><span>{node['name']}</span>
                <a class="ghost-btn danger" href="/action/fail?node={node_url_name}">Simulate Failure</a>
              </div>
            """

    html += """
            </div>
          </div>

          <div class="box">
            <div class="box-header">
              <h2>Communication Links</h2>
              <span class="box-meta">Wi-Fi mesh / LoRa &middot; MQTT &middot; WebSockets</span>
            </div>
            <div class="link-list">
    """

    chain = [{"name": "Ground Station", "failed": not ground_online, "overload": 0, "alert": 0}] + node_snapshot
    for i in range(len(chain) - 1):
        a, b = chain[i], chain[i + 1]
        if a["failed"] or b["failed"]:
            status, cls, latency = "LOST", "lost", "--"
        elif a.get("overload") or b.get("overload") or a.get("alert") or b.get("alert"):
            status, cls, latency = "DEGRADED", "degraded", f"{random.randint(150, 400)} ms"
        else:
            status, cls, latency = "CONNECTED", "connected", f"{random.randint(10, 60)} ms"
        html += f"""
              <div class="link-row">
                <div class="link-path">{a['name']} <span style="color:#5B6580">&rarr;</span> <b>{b['name']}</b></div>
                <div class="link-status {cls}">{status}</div>
                <div class="link-latency">{latency}</div>
              </div>
        """

    html += """
            </div>
          </div>

          <div class="box">
            <div class="box-header">
              <h2>Edge AI &amp; Sensor Feed</h2>
              <span class="box-meta">local inference &middot; no raw data leaves the node</span>
            </div>
    """

    if events_snapshot:
        html += '<div class="event-list">'
        for ev in events_snapshot:
            html += f"""
              <div class="event-row">
                <span class="event-time">T+{ev['time']}s</span>
                <span class="event-node">{ev['node']}</span>
                <span class="event-text">{ev['event']}</span>
                <span class="event-conf">{ev['confidence']:.1f}% conf.</span>
              </div>
            """
        html += "</div>"
    else:
        html += '<p class="empty-note">No detections yet — the edge-AI models are watching each node\'s sensor feed locally.</p>'

    html += f"""
          </div>

          <div class="box">
            <div class="box-header">
              <h2>Node Fleet</h2>
              <span class="box-meta">{NUM_NODES} gliders &middot; lowest-load healthy node serves as primary</span>
            </div>
            <div class="node-grid">
    """

    for node in node_snapshot:
        node_url_name = node["name"].replace(" ", "%20")
        if node["failed"]:
            card_class, dot, pill_html = "is-failed", "red", '<span class="pill failed">FAILED</span>'
        elif node["active"]:
            card_class, dot, pill_html = "is-primary", "green", '<span class="pill primary">PRIMARY</span>'
        else:
            card_class, dot, pill_html = "", "grey", '<span class="pill backup">BACKUP</span>'

        cpu_bar_class = "bad" if node["overload"] else ("warn" if node["cpu_load"] > 0.6 else "ok")
        temp_bar_class = "bad" if node["alert"] else "ok"
        temp_pct = _pct(node["temperature"], BASE_TEMP, -40.0)
        overload_flag_class = "on overload" if node["overload"] else ""
        alert_flag_class = "on alert" if node["alert"] else ""
        ctrl_html = (
            f'<a class="flag flag-link recover" href="/action/recover?node={node_url_name}">RECOVER</a>'
            if node["failed"] else
            f'<a class="flag flag-link fail" href="/action/fail?node={node_url_name}">FAIL</a>'
        )

        html += f"""
              <div class="node-card {card_class}">
                <div class="node-card-top">
                  <div class="node-name"><span class="status-dot {dot}"></span>{node['name']}</div>
                  {pill_html}
                </div>
                <div class="node-role">{node['role']}</div>
                <div class="metric-row">
                  <div class="metric-label-line"><span>CPU</span><b>{node['cpu_load']:.2f}</b></div>
                  <div class="bar-track"><div class="bar-fill {cpu_bar_class}" style="width:{node['cpu_load']*100:.0f}%"></div></div>
                </div>
                <div class="metric-row">
                  <div class="metric-label-line"><span>TEMP</span><b>{node['temperature']:.1f}&deg;C</b></div>
                  <div class="bar-track"><div class="bar-fill {temp_bar_class}" style="width:{temp_pct:.0f}%"></div></div>
                </div>
                <div class="node-flags">
                  <span class="flag {overload_flag_class}">OVERLOAD</span>
                  <span class="flag {alert_flag_class}">ALERT</span>
                  {ctrl_html}
                </div>
              </div>
        """

    html += """
            </div>
          </div>

          <div class="box">
            <div class="box-header">
              <h2>Scalability Path</h2>
              <span class="box-meta">from prototype to regional aerial edge network</span>
            </div>
            <div class="scale-path">
    """

    current_stage_idx = len(SCALE_STAGES) - 1
    for i, (_, _, threshold) in enumerate(SCALE_STAGES):
        if NUM_NODES <= threshold:
            current_stage_idx = i
            break

    for i, (count_label, stage_label, _) in enumerate(SCALE_STAGES):
        active_class = "active" if i == current_stage_idx else ""
        tag = '<div class="scale-tag">&#9679; CURRENT STAGE</div>' if i == current_stage_idx else ""
        html += f"""
              <div class="scale-stage {active_class}">
                <div class="scale-count">{count_label}</div>
                <div class="scale-label">{stage_label}</div>
                {tag}
              </div>
        """

    html += f"""
            </div>
          </div>

          <div class="box">
            <div class="box-header">
              <h2>Recent Cluster History</h2>
              <span class="box-meta">last {len(history_snapshot)} update{'s' if len(history_snapshot) != 1 else ''}</span>
            </div>
            <div class="table-scroll">
              <table>
                <thead>
                  <tr><th>#</th><th>Time</th><th>Node</th><th>Status</th><th>Altitude</th><th>Temp</th><th>CPU</th><th>Overload</th><th>Alert</th></tr>
                </thead>
                <tbody>
    """

    for idx, rec in enumerate(history_snapshot):
        row_num = len(history_snapshot) - idx
        is_alert_row = (rec["cluster_status"] != "OK" or rec["overload"] == 1 or rec["alert"] == 1)
        row_class = "row-alert" if is_alert_row else ""
        status_class = "ok" if rec["cluster_status"] == "OK" else "fail"
        html += f"""
                  <tr class="{row_class}">
                    <td>{row_num}</td>
                    <td>{rec['time']}s</td>
                    <td class="mono-strong">{rec['node']}</td>
                    <td class="status-text {status_class}">{rec['cluster_status']}</td>
                    <td>{rec['altitude']:.0f} m</td>
                    <td>{rec['temperature']:.1f}&deg;C</td>
                    <td>{rec['cpu_load']:.2f}</td>
                    <td>{rec['overload']}</td>
                    <td>{rec['alert']}</td>
                  </tr>
        """

    html += f"""
                </tbody>
              </table>
            </div>
          </div>

          <div class="box energy-box">
            <div class="box-header">
              <h2>Energy Comparison</h2>
              <span class="box-meta">free-air cooling vs. ground data center</span>
            </div>
            <div class="energy-body">
              <div class="energy-headline">
                <div class="big-num">{POWER_SAVINGS_PERCENT:.1f}%</div>
                <div class="big-label">
                  lower total power draw per node versus a ground data center, thanks to passive
                  ram-air cooling at {BASE_ALTITUDE:,.0f}&nbsp;m — {POWER_SAVINGS:.1f}&nbsp;W saved per {BASE_COMPUTE_POWER:.0f}&nbsp;W of compute.
                </div>
              </div>
              <div class="power-compare">
                <div class="power-row">
                  <div class="power-row-top"><span>Ground DC &middot; PUE {GROUND_PUE}</span><b>{GROUND_TOTAL_POWER:.1f} W</b></div>
                  <div class="power-bar-track"><div class="power-bar-fill ground" style="width:100%"></div></div>
                </div>
                <div class="power-row">
                  <div class="power-row-top"><span>StratoCloud Node &middot; PUE {STRATO_PUE}</span><b>{STRATO_TOTAL_POWER:.1f} W</b></div>
                  <div class="power-bar-track"><div class="power-bar-fill strato" style="width:{STRATO_TOTAL_POWER/GROUND_TOTAL_POWER*100:.1f}%"></div></div>
                </div>
              </div>
            </div>
          </div>

          <footer>StratoCloud Edge &mdash; simulated telemetry, refreshes every 3s. Use the FAIL / RECOVER controls to demo mesh route recovery live.</footer>
        </div>
      </body>
    </html>
    """
    return HTMLResponse(html)


if __name__ == "__main__":
    threading.Thread(target=simulate_cluster, daemon=True).start()

    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)