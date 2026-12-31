# homelab 詳細筆記

> 舊的單一 agent（aiops v1）的筆記在 tag `agent-v1` 的 WORKSPACE.md 裡。

## 網址

從 Windows 開（Chrome / Edge 會自己把 `*.localhost` 解析到本機）：

| 網址 | 內容 |
| --- | --- |
| **http://localhost:8000** | **Homepage 入口網站：下面全部集中在一頁**（各航線現價、AIOps-v2 狀態、每個服務的 Pod 狀態） |
| **http://home.USER-TAILSCALE-IP.sslip.io:8000** | **手機用**（Tailscale 連線後）；也可以 `http://homelab:8000` |
| http://grafana.localhost:8000 | Grafana（帳號 admin，密碼：`kubectl -n monitoring get secret grafana-admin -o jsonpath='{.data.admin-password}'` 再 base64 解碼） |
| http://flights.localhost:8000 | 機票追蹤網頁 |
| http://ntfy.localhost:8000/flights | ntfy 通知 + 聊天頻道 |
| http://trending.localhost:8000 | GitHub 今日新星 Top 10（手機：`trending.USER-TAILSCALE-IP.sslip.io:8000`） |
| http://picks.localhost:8000 | 每日研究推薦（手機：`picks.USER-TAILSCALE-IP.sslip.io:8000`） |

## 監控（`monitoring/`）

全部用 k3s 內建 helm-controller 的 `HelmChart` 物件安裝（不需要 helm CLI）：

| 檔案 | 內容 |
| --- | --- |
| `00-traefik-hostnetwork.yaml` | Traefik 改走 host network（WSL2 mirrored 只轉發真的在 listen 的 socket，NodePort / hostPort 從 Windows 連不到）；所有 Ingress 走 `:8000` |
| `10-kube-prometheus-stack.yaml` | Prometheus（保留 7 天、10Gi PVC）、Grafana（內建 Kubernetes 儀表板、Loki datasource）、node-exporter（關掉 root mount：WSL 的 `/` 不是 shared mount）、kube-state-metrics；k3s 沒有的 etcd/scheduler/controller-manager/proxy 監控關閉 |
| `20-loki.yaml` | Loki 3.7 Monolithic、filesystem 儲存在 local-path PVC（chart 內建 MinIO 將於 2026-10-31 移除）、保留 7 天、memcached 快取關閉 |
| `30-alloy.yaml` | Grafana Alloy（Promtail 已於 2026-03-02 EOL）：透過 API 收所有 Pod log + Kubernetes events 送進 Loki |
| `dashboards/` | `generate.py` 產生的儀表板 ConfigMap：**Flight Deals**（各航線現價、價格走勢、航線表、檢查/指令次數、服務 log）與 **Logs**（選服務查 Loki） |

## 機票追蹤（`services/flight-watcher/`）

- Google Flights 資料來自 `fli`（免 key），每 3 小時檢查一次每條航線；新增指令會立即查詢。
- 只在**新低價（比之前最低再低 3%）**或**跌破目標價**時通知，透過 ntfy 推播。
- 打字控制（網頁或 ntfy `flights` 頻道）：Ollama 解析自由文字，規則解析器當備援；規則抓到的日期/價格/天數優先（LLM 曾把「12月」解成到 2027-01-01）。
- `travel` namespace 也在 AIOps-v2 的監看範圍內。詳見 `services/flight-watcher/README.md`。

## GitHub 每日摘要（`services/github-digest/`）

- 同一個映像跑成兩個 Pod（`github` namespace）：`github-daily` 每天 09:00 抓過去 24 小時新建立、星數前 10 的 repo；`repo-picks` 每天 09:05 依研究主題推薦 5 個沒推薦過的 repo。
- 新 repo 的星數榜常混進買星的惡意誘餌（遊戲外掛、破解、「免費下載」），用關鍵字和「沒有程式語言」過濾。
- 一句話中文介紹由 Ollama 產生；沒有描述的 repo 直接標「作者沒有寫描述」，避免 LLM 從名字亂猜。
- 研究主題可打字管理（網頁或 ntfy `repo-picks` 頻道）：「新增主題 eBPF」「主題」「刪除主題 #2」「立即推薦」。
- 推播到 ntfy 的 `github-daily`、`repo-picks` 頻道；兩份清單都在 Homepage 入口網站上。AIOps-v2 也監看 `github` namespace。

## 入口網站（`portal/homepage.yaml`）

[Homepage](https://gethomepage.dev) v2.4，部署在 `monitoring` namespace（Grafana widget 要讀 `grafana-admin` Secret）。每個磚塊連到一個服務，並顯示該服務 Pod 的狀態（Kubernetes 整合）和即時資料：機票追蹤用 `customapi` 讀 `/api/state` 的 `summary` 欄位、AIOps 用 `prometheusmetric`、Grafana / Prometheus 用內建 widget。Ingress 同時接 `home.localhost` 和沒有 host 的請求，所以 `http://localhost:8000` 直接就是入口。注意 v2.4 啟動時會補齊 skeleton 的每個設定檔（含 `proxmox.yaml`），ConfigMap 必須全部提供，否則在唯讀目錄複製失敗而退回預設頁面。

## 手機存取（Tailscale）

- Tailscale 裝在 WSL 的 Ubuntu 裡（機器名 `homelab`，IP `USER.TAILSCALE.IP`，開機自動啟動，`--accept-dns=false` 避免改到 k3s 的 DNS）。手機裝 Tailscale App、用同一個帳號登入即可。
- 每個 Ingress 都多一個 `<名稱>.USER-TAILSCALE-IP.sslip.io` 主機名（sslip.io 是公開 DNS，會解析成名稱裡的 IP），Homepage 的連結都用這組。
- 電腦連不到 WSL 自己的 Tailscale IP（只有 Linux 那邊有這個介面），所以 Homepage 的 `custom.js` 在用 `*.localhost` 開啟時把連結改回 `*.localhost`；不需要改 hosts 檔、也不需要系統管理員權限。
- ntfy 不設 `NTFY_BASE_URL`，網頁 App 會對「目前開啟的網址」連線，電腦和手機都能用。
- Tailscale 的機器金鑰預設 180 天到期，可在 Tailscale 管理頁對 `homelab` 選「Disable key expiry」。

## 資源隔離（`cluster/resource-policies.yaml`）

- 每個服務各自一個 Pod；多容器的 Pod（Grafana、Loki、Prometheus、Alloy）裡多出來的都是同一個服務的 sidecar。
- 所有容器都有 CPU / 記憶體的 requests 與 limits；`aiops-demo`、`travel`、`monitoring` 各有 LimitRange，新 Pod 忘了設也會套用預設上限。
- PriorityClass：`homelab-platform`（監控 + AIOps-v2）> `homelab-service`（機票、ntfy、入口網站）> 故障案例（0），資源不足時先犧牲故障案例。

## 這個環境的注意事項

- WSL 的 Ubuntu 曾在沒有終端機連著時自行關閉（k3s 跟著重啟）。`.wslconfig` 的 `instanceIdleTimeout=-1` 已在 2026-10-01 09:17 執行 `wsl --shutdown` 後生效，之後閒置也不再重啟。
- Pod 用 Service 名稱連線時，記得 `enableServiceLinks: false`：Kubernetes 會注入 `<SERVICE>_PORT=tcp://…`，曾蓋掉 AIOps 儀表板的 port 設定，ntfy 也會把 `NTFY_*` 當設定讀。
