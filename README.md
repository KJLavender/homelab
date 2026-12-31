# homelab

**English** | [繁體中文](README.zh-TW.md)

This is my home lab: a few small services that run all day on one PC, on Kubernetes (the system that runs apps as containers and restarts them when they stop). It tracks flight prices, sends a daily list of new GitHub projects, monitors itself, and has one web page that links to everything. My phone gets the notifications.

![Homepage portal](docs/images/portal.png)

This repo used to be called AIOps and also held a program that repairs broken apps by itself. That program has moved on to [AIOps-v2](https://github.com/KJLavender/AIOps-v2), which looks after these services from its own repo. The old single-agent version is still here under the tag [`agent-v1`](https://github.com/KJLavender/homelab/tree/agent-v1).

## What is in the repo

- `services/flight-watcher/`: checks Google Flights every 3 hours and sends a phone notification when a fare hits a new low. You control it by typing sentences like "Taipei to Tokyo, March 2027, under 5,000".
- `services/github-digest/`: every day at 09:00 it lists the top 10 new repos by stars. At 09:05 it posts research picks that match topics you set by chat.
- `monitoring/`: Prometheus (metrics), Grafana (dashboards), Loki (logs) and Grafana Alloy (collects the logs), installed through k3s's built-in helm controller.
- `portal/`: one Homepage dashboard that links to everything.
- `cluster/`: resource limits, priority classes, and the address of Ollama, the program that runs the local language model.

## Architecture

```mermaid
flowchart LR
    subgraph k3s["k3s cluster (single node, WSL2)"]
        direction TB
        subgraph travel["travel"]
            fw["flight-watcher"]
            ntfy["ntfy"]
        end
        subgraph github["github"]
            daily["github-daily"]
            picks["repo-picks"]
        end
        subgraph mon["monitoring"]
            prom["Prometheus"]
            loki["Loki"]
            alloy["Alloy"]
            graf["Grafana"]
            home["Homepage portal"]
        end
        v2["AIOps-v2 agents<br/>(separate repo)"]
        traefik["Traefik (host network)"]
    end
    ollama[("Ollama<br/>qwen3.5:4b on the GPU")]
    gflights[("Google Flights")]
    ghapi[("GitHub API")]
    phone["phone via Tailscale"]

    fw --> gflights
    fw --> ollama
    daily & picks --> ghapi
    daily & picks --> ollama
    fw & daily & picks --> ntfy
    alloy -- pod logs + k8s events --> loki
    prom -- scrapes /metrics --> fw & daily & picks & ntfy
    graf --> prom & loki
    v2 -. watches and repairs .-> fw & ntfy & daily & picks
    phone --> traefik --> home & graf & fw & ntfy
```

Every service runs in its own pod with CPU and memory requests and limits. A `LimitRange` gives default limits to anything in the `aiops-demo`, `travel` and `monitoring` namespaces that forgets them, and a `PriorityClass` ranks the platform above the services. A misbehaving service therefore cannot starve monitoring.

The `ollama` address lives in a namespace called `aiops-demo`. The name is left over from the old agent. AIOps-v2 uses it too, so it stayed.

## The services

### Flight watcher

![Flight watcher](docs/images/flights.png)

It reads Google Flights data through [`fli`](https://github.com/punitarani/fli), which needs no API key. Each check finds the cheapest day in the route's date window, then the cheapest flight on that day. It checks every 3 hours and sends a notification only when the price is a new low (at least 3% below the previous low) or drops under your target price.

You control it by typing in its web page or in the ntfy topic `flights`. The local LLM reads the free text, and a fixed parser backs it up and has the final say on dates and prices.

| You type | What happens |
| --- | --- |
| `台北到東京` or `Taipei to Tokyo` | Starts watching a route (rolling window of 7 to 90 days) |
| `高雄飛大阪 12月 來回5天 5000以下 直飛` | December, 5-day round trip, target NT$5,000, non-stop |
| `2027/3月` (after a route) | Same route, March 2027 |
| `只追蹤台北到首爾` | Replaces all routes. This deletes data, so you must write 只 ("only") |
| `列表`, `立即查詢`, `刪除 #2`, `#1 目標 4000` | List, check now, stop watching, set target price |

### GitHub digests

![Research picks](docs/images/picks.png)

`github-daily` runs at 09:00. It takes repos created in the last 24 hours, ranks them by stars, keeps the top 10 and adds a one-line summary. Repos that look like malware bait (cheats, cracks, "free download" tools, repos with no code) are filtered out.

`repo-picks` runs at 09:05. It picks 5 repos that match your research topics and have not been shown before, and says why each is worth a look. You manage topics by chat: `新增主題 eBPF`, `主題`, `刪除主題 #2`.

### Notifications

Notifications go through [ntfy](https://ntfy.sh), which you host yourself. The topics are `flights`, `github-daily`, `repo-picks` and `aiops` (messages from AIOps-v2, if you run it). On iOS, ntfy asks ntfy.sh to send an APNs poll (only a topic hash and a message id), so notifications arrive while the app is closed. The message text stays on your network.

## Monitoring

- kube-prometheus-stack: Prometheus (7 days of data), Grafana with the standard Kubernetes dashboards, node-exporter and kube-state-metrics.
- Loki (single binary, files on a volume, 7 days of data) and Grafana Alloy, which ships every pod's logs and the Kubernetes events to Loki.
- Two custom dashboards, generated by `monitoring/dashboards/generate.py`. "Flight Deals" shows prices and routes. "Logs" lets you pick a namespace and service and search Loki without opening Explore, which anonymous viewers cannot use.
- Grafana is read-only for anyone, with no login (anonymous Viewer).

![Flight deals Grafana dashboard](docs/images/grafana-flights.png)

Every service exposes Prometheus metrics and has a `ServiceMonitor`.

## Try the services without a cluster

```bash
git clone https://github.com/KJLavender/homelab.git
cd homelab
pip install pytest
pytest -q               # 41 tests, no network or cluster needed
```

## Deploy on k3s

k3s is a small Kubernetes. This was tested on a single-node k3s inside WSL2 (Ubuntu), with an 8 GB GPU for Ollama.

1. Install k3s, `kubectl`, Docker (to build images) and [Ollama](https://ollama.com), then pull the model: `ollama pull qwen3.5:4b`. In `cluster/ollama-endpoint.yaml`, set the IP to your node's IP. This makes the in-cluster name `ollama` point at the host.

2. Point the hostnames at your network. Ingresses answer on `*.localhost` (this machine) and on `<name>.<ip-with-dashes>.sslip.io`. sslip.io is a public DNS service that resolves a name containing an IP to that IP. It is used for phone access over Tailscale. The files use the placeholder `USER-TAILSCALE-IP` (and `USER.TAILSCALE.IP` in `portal/homepage.yaml`); replace it with your IP before applying:

   ```bash
   NEW=100-64-0-1   # your Tailscale or LAN IP, dots replaced by dashes
   grep -rl USER-TAILSCALE-IP portal monitoring services | xargs sed -i "s/USER-TAILSCALE-IP/$NEW/g"
   sed -i "s/USER\.TAILSCALE\.IP/${NEW//-/.}/g" portal/homepage.yaml
   ```

3. Build the images and import them. k3s has its own containerd, so Docker's images are not visible to it.

   ```bash
   docker build -t flight-watcher:local services/flight-watcher
   docker build -t github-digest:local services/github-digest
   for img in flight-watcher github-digest; do
     docker save $img:local | sudo k3s ctr images import -
   done
   ```

4. Apply the manifests:

   ```bash
   kubectl create namespace monitoring
   kubectl apply -f services/flight-watcher/k8s/00-namespace.yaml
   kubectl apply -f cluster/                                    # priority classes, LimitRanges, the ollama address
   kubectl -n monitoring create secret generic grafana-admin \
     --from-literal=admin-user=admin --from-literal=admin-password="$(openssl rand -base64 18)"
   kubectl apply -f monitoring/ && kubectl apply -f monitoring/dashboards/
   kubectl apply -f services/flight-watcher/k8s/ -f services/github-digest/k8s/
   kubectl apply -f portal/
   ```

Open http://localhost:8000. The portal links to everything else.

Notes for WSL2. Traefik runs on the host network, because WSL2 "mirrored" networking only forwards Windows `localhost` to sockets that are really listening. node-exporter's root filesystem mount is turned off, because `/` is not a shared mount on WSL2. Set `instanceIdleTimeout=-1` in `.wslconfig`, or WSL stops the distro (and k3s) when no terminal is open.

### Use it from your phone

1. Install [Tailscale](https://tailscale.com) inside WSL (`tailscale up --accept-dns=false`) and on your phone, signed in to the same account.
2. On the phone, open `http://home.<your-ip-dashed>.sslip.io:8000` and choose "Add to Home Screen".
3. In the ntfy app, add the server `http://ntfy.<your-ip-dashed>.sslip.io:8000` and subscribe to `flights`, `github-daily`, `repo-picks` and `aiops`.

Nothing is published to the internet. Only devices signed in to your Tailscale network can reach these addresses.

## Settings

Each service has its own settings, described in [`services/flight-watcher/README.md`](services/flight-watcher/README.md) and [`services/github-digest/README.md`](services/github-digest/README.md).

## Security

This is a home lab project. It is built to be safe on a private network, not hardened for the public internet.

- No secrets are in the repo. Grafana's admin password lives in a Kubernetes Secret you create. The GitHub API is used without login, and an optional `GITHUB_TOKEN` is read from the environment.
- The web pages (portal, flight watcher, digests, ntfy, read-only Grafana) have no login. They are reachable only from the node itself (`*.localhost`) and from devices on your Tailscale network. Do not expose them through a public Ingress, NodePort or tunnel without adding authentication first.
- Third-party charts and images are pinned to explicit versions.

If you find a security problem, please open a private security advisory instead of a public issue.

## Project layout

```
cluster/                  namespace, PriorityClasses, LimitRanges, the ollama address
monitoring/               Prometheus, Grafana, Loki, Alloy (k3s HelmChart) and dashboards
portal/                   Homepage
services/flight-watcher/  fare tracker (code, Dockerfile, k8s, tests)
services/github-digest/   daily GitHub digests (code, Dockerfile, k8s, tests)
docs/images/              screenshots
WORKSPACE.md              detailed notes on this setup (Traditional Chinese)
```

## Limitations

- One node. If the PC is off, everything is off.
- The flight data comes from an unofficial Google API. Keep the check interval generous.

## Thanks

[k3s](https://k3s.io), [Ollama](https://ollama.com) and Qwen, [fli](https://github.com/punitarani/fli), [ntfy](https://ntfy.sh), [Homepage](https://gethomepage.dev), [Grafana](https://grafana.com), [Loki](https://grafana.com/oss/loki/), [Alloy](https://grafana.com/oss/alloy/), [Prometheus](https://prometheus.io), [Tailscale](https://tailscale.com), [sslip.io](https://sslip.io).

## License

[MIT](LICENSE)
