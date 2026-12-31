# homelab

[English](README.md) | **繁體中文**

這是我的家用實驗環境：幾個小服務整天跑在一台電腦的 Kubernetes 上（Kubernetes 是用容器執行 app、停了會自動重啟的系統）。它會追蹤機票價格、每天整理 GitHub 上的新專案、監控自己，還有一個連到所有東西的入口網頁。通知會送到我的手機。

![首頁入口](docs/images/portal.png)

這個 repo 以前叫 AIOps，裡面還有一支會自己修壞掉的 app 的程式。那支程式後來改版成 [AIOps-v2](https://github.com/KJLavender/AIOps-v2)，放在自己的 repo，照顧這裡的服務。舊的單一 agent 版本還留在 tag [`agent-v1`](https://github.com/KJLavender/homelab/tree/agent-v1)。

## repo 裡有什麼

- `services/flight-watcher/`：每 3 小時查一次 Google Flights，票價創新低就推播到手機。用打字控制，例如「台北到東京 2027/3月 5000以下」。
- `services/github-digest/`：每天 09:00 列出星數最高的 10 個新 repo，09:05 依你用聊天設定的主題推薦研究相關的 repo。
- `monitoring/`：Prometheus（指標）、Grafana（儀表板）、Loki（log）和 Grafana Alloy（收集 log），用 k3s 內建的 helm controller 安裝。
- `portal/`：一個連到所有東西的 Homepage 入口網頁。
- `cluster/`：資源上限、優先順序，以及 Ollama 的位址（Ollama 是在本機執行語言模型的程式）。

## 架構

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

每個服務各自跑在自己的 pod 裡，都有設定 CPU 和記憶體的 request 與 limit。`aiops-demo`、`travel` 和 `monitoring` 這三個 namespace 有 `LimitRange`，忘了設定的 pod 會套用預設上限。`PriorityClass` 讓平台排在服務前面，所以某個服務出問題時，不會把監控的資源吃光。

`ollama` 的位址放在叫 `aiops-demo` 的 namespace 裡，這是舊 agent 留下來的名字。AIOps-v2 也在用，所以沒有改。

## 服務

### 機票追蹤

![機票追蹤](docs/images/flights.png)

它透過 [`fli`](https://github.com/punitarani/fli) 取得 Google Flights 的資料，不需要 API key。每次檢查先找出該航線日期範圍內最便宜的那一天，再找那天最便宜的航班。每 3 小時檢查一次，只有在出現新低價（比前一次的低點再低至少 3%）或跌破你設的目標價時才推播。

你可以在它的網頁或 ntfy 的 `flights` topic 裡打字操作。本機 LLM 負責讀懂自由文字，另外有一個固定的解析器當備援，日期和價格以它為準。

| 你輸入 | 結果 |
| --- | --- |
| `台北到東京` 或 `Taipei to Tokyo` | 開始追蹤一條航線（滾動區間 7 到 90 天） |
| `高雄飛大阪 12月 來回5天 5000以下 直飛` | 12 月、來回 5 天、目標 NT$5,000、直飛 |
| `2027/3月`（接在航線之後） | 同一條航線，改成 2027 年 3 月 |
| `只追蹤台北到首爾` | 取代所有航線。這會刪資料，所以一定要寫「只」 |
| `列表`、`立即查詢`、`刪除 #2`、`#1 目標 4000` | 列出、立刻查、停止追蹤、設定目標價 |

### GitHub 每日精選

![研究精選](docs/images/picks.png)

`github-daily` 在 09:00 執行。它取過去 24 小時內建立的 repo，依星數排序，留下前 10 名，每個附一行摘要。看起來像惡意程式誘餌的 repo（外掛、破解、「免費下載」工具、沒有程式碼的 repo）會被濾掉。

`repo-picks` 在 09:05 執行。它挑 5 個符合你研究主題、而且之前沒推過的 repo，並說明為什麼值得看。主題用聊天管理：`新增主題 eBPF`、`主題`、`刪除主題 #2`。

### 通知

通知走自己架的 [ntfy](https://ntfy.sh)。topic 有 `flights`、`github-daily`、`repo-picks` 和 `aiops`（有跑 AIOps-v2 的話，它的訊息會送到這裡）。在 iOS 上，ntfy 會請 ntfy.sh 發送一個 APNs poll（只含 topic hash 和訊息 id），讓 app 關著也收得到通知。訊息內容不會離開你的網路。

## 監控

- kube-prometheus-stack：Prometheus（保留 7 天）、附標準 Kubernetes 儀表板的 Grafana、node-exporter 和 kube-state-metrics。
- Loki（單一程式模式，檔案放在磁碟區，保留 7 天）和 Grafana Alloy。Alloy 把每個 pod 的 log 和 Kubernetes events 送進 Loki。
- 兩個自訂儀表板，由 `monitoring/dashboards/generate.py` 產生。「Flight Deals」顯示票價和航線。「Logs」讓你選 namespace 和服務，直接搜尋 Loki，不必進 Explore（匿名檢視者不能用 Explore）。
- Grafana 不用登入就能唯讀瀏覽（匿名 Viewer）。

![機票 Grafana 儀表板](docs/images/grafana-flights.png)

每個服務都有 Prometheus 指標和 `ServiceMonitor`。

## 不用叢集也能試

```bash
git clone https://github.com/KJLavender/homelab.git
cd homelab
pip install pytest
pytest -q               # 41 個測試，不需要網路或叢集
```

## 部署到 k3s

k3s 是輕量版的 Kubernetes。這套在 WSL2（Ubuntu）裡的單節點 k3s 上測試過，Ollama 用 8 GB 的 GPU。

1. 安裝 k3s、`kubectl`、Docker（建 image 用）和 [Ollama](https://ollama.com)，再下載模型：`ollama pull qwen3.5:4b`。把 `cluster/ollama-endpoint.yaml` 裡的 IP 改成你節點的 IP，叢集內的名稱 `ollama` 才會指到主機。

2. 把主機名稱指向你的網路。Ingress 會回應 `*.localhost`（本機）和 `<name>.<ip-with-dashes>.sslip.io`。sslip.io 是公開的 DNS 服務，名稱裡有 IP 的網域會直接解析成那個 IP，這裡拿來讓手機透過 Tailscale 連進來。設定檔裡的 IP 都用佔位字串 `USER-TAILSCALE-IP`（`portal/homepage.yaml` 裡還有 `USER.TAILSCALE.IP`），套用之前先換成你的 IP：

   ```bash
   NEW=100-64-0-1   # 你的 Tailscale 或區網 IP，點換成減號
   grep -rl USER-TAILSCALE-IP portal monitoring services | xargs sed -i "s/USER-TAILSCALE-IP/$NEW/g"
   sed -i "s/USER\.TAILSCALE\.IP/${NEW//-/.}/g" portal/homepage.yaml
   ```

3. 建置 image 並匯入。k3s 有自己的 containerd，看不到 Docker 裡的 image。

   ```bash
   docker build -t flight-watcher:local services/flight-watcher
   docker build -t github-digest:local services/github-digest
   for img in flight-watcher github-digest; do
     docker save $img:local | sudo k3s ctr images import -
   done
   ```

4. 套用 manifest：

   ```bash
   kubectl create namespace monitoring
   kubectl apply -f services/flight-watcher/k8s/00-namespace.yaml
   kubectl apply -f cluster/                                    # 優先順序、LimitRange、ollama 位址
   kubectl -n monitoring create secret generic grafana-admin \
     --from-literal=admin-user=admin --from-literal=admin-password="$(openssl rand -base64 18)"
   kubectl apply -f monitoring/ && kubectl apply -f monitoring/dashboards/
   kubectl apply -f services/flight-watcher/k8s/ -f services/github-digest/k8s/
   kubectl apply -f portal/
   ```

打開 http://localhost:8000，入口網頁有其他所有東西的連結。

WSL2 的注意事項。Traefik 跑在 host network 上，因為 WSL2 的 mirrored 網路模式只會把 Windows 的 `localhost` 轉給真的在監聽的 socket。node-exporter 的根目錄掛載是關掉的，因為 WSL2 上 `/` 不是 shared mount。請在 `.wslconfig` 設定 `instanceIdleTimeout=-1`，不然沒開終端機時 WSL 會把 distro（連同 k3s）停掉。

### 用手機存取

1. 在 WSL 裡安裝 [Tailscale](https://tailscale.com)（`tailscale up --accept-dns=false`），手機也裝，登入同一個帳號。
2. 在手機上打開 `http://home.<your-ip-dashed>.sslip.io:8000`，選「加入主畫面」。
3. 在 ntfy app 新增伺服器 `http://ntfy.<your-ip-dashed>.sslip.io:8000`，訂閱 `flights`、`github-daily`、`repo-picks` 和 `aiops`。

沒有任何東西公開到網路上，只有登入你 Tailscale 網路的裝置連得到這些位址。

## 設定

兩個服務各有自己的設定，寫在 [`services/flight-watcher/README.zh-TW.md`](services/flight-watcher/README.zh-TW.md) 和 [`services/github-digest/README.zh-TW.md`](services/github-digest/README.zh-TW.md)。

## 安全

這是家用實驗環境的專案。設計目標是在私有網路上安全運作，沒有針對公開網路做強化。

- repo 裡沒有任何祕密。Grafana 的管理員密碼放在你自己建立的 Kubernetes Secret 裡。GitHub API 不登入就使用，選用的 `GITHUB_TOKEN` 從環境變數讀取。
- 網頁介面（入口網頁、機票追蹤、精選、ntfy、唯讀的 Grafana）本身都沒有登入機制。只有節點本機（`*.localhost`）和你 Tailscale 網路上的裝置連得到。在加上驗證之前，不要用公開的 Ingress、NodePort 或 tunnel 把它們暴露出去。
- 第三方的 chart 和 image 都鎖定明確的版本。

發現安全問題的話，請開私人的 security advisory，不要開公開的 issue。

## 專案結構

```
cluster/                  namespace、PriorityClass、LimitRange、ollama 位址
monitoring/               Prometheus、Grafana、Loki、Alloy（k3s HelmChart）和儀表板
portal/                   Homepage
services/flight-watcher/  機票追蹤（程式碼、Dockerfile、k8s、測試）
services/github-digest/   GitHub 每日精選（程式碼、Dockerfile、k8s、測試）
docs/images/              截圖
WORKSPACE.md              這套環境的詳細筆記（繁體中文）
```

## 限制

- 只有一個節點，電腦關了就全部停擺。
- 機票資料來自非官方的 Google API，檢查間隔請放寬一點。

## 致謝

[k3s](https://k3s.io)、[Ollama](https://ollama.com) 和 Qwen、[fli](https://github.com/punitarani/fli)、[ntfy](https://ntfy.sh)、[Homepage](https://gethomepage.dev)、[Grafana](https://grafana.com)、[Loki](https://grafana.com/oss/loki/)、[Alloy](https://grafana.com/oss/alloy/)、[Prometheus](https://prometheus.io)、[Tailscale](https://tailscale.com)、[sslip.io](https://sslip.io)。

## 授權

[MIT](LICENSE)
