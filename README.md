# Documentație tehnică – platforma „Concedii”

Această documentație ghidează un nou membru al echipei prin tot fluxul: de la infrastructură și configurarea secretelor, până la build, deploy, observabilitate și proceduri operaționale. Toate exemplele folosesc valori din repository; înlocuiește-le cu cele specifice mediului tău (de exemplu IP-ul public al biroului).

## 1. Repere rapide
- `web-app` (acest repo) – aplicație și chart Helm
- Stack: Flask + Gunicorn, NGINX static frontend, Kubernetes (Helm), Prometheus/Grafana/Loki, Discord webhooks
- Obiectiv: release-uri cu downtime minim (≥2 pod-uri active, rolling update controlat)

## 2. Prerechizite
1. Tooling local:
   - Docker, kubectl, Helm, `jq`
2. Acces la registrul de containere și la secretele backend (credențiale DB, Discord webhook).
3. Acces la Grafana și la instanțele Prometheus/Loki din cluster.

## 3. Arhitectură generală

### 3.1 Diagramă (Mermaid)
```mermaid
flowchart LR
  %% --- Client ---
  subgraph Client
    Browser[Browser]
  end

  %% --- Frontend ---
  subgraph Frontend
    Nginx["NGINX (serveste static content)"]
  end

  %% --- Backend ---
  subgraph Backend
    API["Python API (/api)"]
    DB["(MySQL Database)"]
  end

  %% --- Observability ---
  subgraph Observability
    Prom[Prometheus]
    Graf[Grafana]
  end

  %% --- CI/CD ---
  subgraph CI_CD["CI/CD Pipeline"]
    GHA["GitHub Actions"]
    Helm["Helm Chart\nconcedii-chart"]
  end

  %% --- Security / Network ---
  subgraph Security["Security / Network"]
    Calico["Calico Network Policies"]
    Cron["Cleanup DDoS IPs\n(CronJob)"]
  end

  %% --- Flow ---
  Browser -->|HTTPS| Ingress["Ingress Controller (nginx)"]
  Ingress -->|path: /| Nginx
  Ingress -->|path: /api| API

  %% --- Frontend/Backend ---
  API --> DB

  %% --- Observability flow ---
  API -->|/metrics| Prom
  Prom --> Graf

  %% --- CI/CD flow ---
  GHA -->|Build & Push Images| Registry["Container Registry"]
  Registry -.-> Helm
  Helm -->|Install/Upgrade| Nginx
  Helm -->|Install/Upgrade| API

  %% --- Security flow ---
  Calico -->|Network Policies| Nginx
  Calico -->|Network Policies| API
  Cron -->|Cleanup IPs| Calico

```


Diagrama de mai sus este disponibilă și ca fișier separat: `docs/architecture/architecture.mmd`.
1. CI/CD construiește imaginile, le împinge în registry și rulează `helm upgrade --install` pe cluster.
2. Namespace `concedii` găzduiește două Deployment-uri (frontend și backend) cu HPA, plus Service/Ingress/ServiceMonitor.
3. Observabilitate: Prometheus scrape-uiește metricile backend, Loki colectează loguri, Grafana agregă dashboard-uri.
4. Notificări: backend-ul trimite evenimente către un canal Discord.


## 4. Infrastructură (overview)
Infrastructura este gestionată în afara acestui repo. Această documentație acoperă doar componentele din `web-app` (Helm/Kubernetes, observabilitate, securitate). Dacă există un repo separat pentru Terraform sau o VM de DB separată, menține acolo documentația sursă și adaugă aici doar linkul.
#
## 5. Structura aplicației
```
web-app/
├── backend/               # Flask API + business logic
│   ├── app.py             # endpoints REST + notificări
│   ├── database.py        # conexiuni MySQL + init schema
│   ├── monitoring.py      # metrici Prometheus
│   ├── notificare.py      # webhook Discord
│   ├── (reset parola)     # endpoint-uri: /api/password/reset/request, /api/password/reset/confirm
│   ├── leave_allowances.py/leave_catalog.py
│   ├── gunicorn_conf.py   # config server + filtru access log health/metrics
│   └── Dockerfile         # imagine Gunicorn
├── frontend/              # HTML/CSS/JS + Dockerfile NGINX custom
│   ├── index.html, admin.html, script.js, style.css
│   └── nginx/nginx.conf   # proxy către backend pe /api
├── concedii-chart/        # Helm chart (Deployment/Service/Ingress/HPA/ServiceMonitor)
├── docs/                  # documentația curentă
└── tests/                 # suite pytest (mod UNIT_TESTING)
```

### 5.1 Backend – configurări cheie
- Rulează în Gunicorn (`gunicorn_conf.py`) cu loguri filtrate pentru `/healthz` și `/metrics`. Dezactivezi filtrul setând `GUNICORN_ACCESSLOG_EXCLUDE=""`.
- Variabile esențiale (populate din secretul `concedii-secrets`):
  | Variabilă | Rol |
  | --- | --- |
  | `MYSQL_HOST`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE` | conexiune MySQL |
  | `DISCORD_WEBHOOK` | canal pentru notificări |
  | `PORT`, `GUNICORN_*` | override pentru Gunicorn |
- Endpoint-uri principale: `/register`, `/login`, `/leave`, `/balance/<id>`, `/admin/leaves`, `/admin/leaves/<id>/<action>`, `/healthz`.
- Metrici expuse la `/metrics` (via `prometheus-flask-exporter`).

### 5.2 Frontend
- HTML Bootstrap + JS pentru fluxuri user/admin.
- `script.js` sincronizează motivele de concediu cu catalogul backend, validează zilele rămase și consumă API-ul.
- NGINX servește static și proxiază `GET/POST /api/*` către backend (`http://concedii-backend:5000`).

## 6. Helm chart și configurare Kubernetes
### 6.1 Valori principale (`concedii-chart/values.yaml`)
- `namespace: concedii`
- Backend & frontend rulează cu minimum **2 pod-uri** (`replicaCount: 2`, `autoscaling.minReplicas: 2`, `maxReplicas: 5`).
- HPA target CPU 70%. Memory target a fost eliminat pentru a evita scale-out inutil.
- Probele HTTP pe `/healthz` (backend) și `/` (frontend).
- Backend Service include adnotări Prometheus (`scrape: true`, port/path).
- Ingress folosește clasa `nginx` și secretul `concedii-tls`, emis de issuer-ul `letsencrypt-prod` (cert-manager).

### 6.2 Deployment backend (`templates/backend-deployment.yaml`)
- Strategy RollingUpdate `maxUnavailable: 0`, `maxSurge: 1` (zero downtime).
- `envFrom` din secretul `concedii-secrets`.
- Probes liveness/readiness configurate conform valorilor din `values.yaml`.

### 6.3 Deployment frontend (`templates/frontend-deployment.yaml`)
- Aceeași strategie de rolling update.
- `replicas` setate doar dacă autoscaling este dezactivat (fallback 2).

### 6.4 Autoscaling
- Backend HPA (`templates/backend-hpa.yaml`) și frontend HPA (`templates/frontend-hpa.yaml`): CPU 70%, `scaleDown` stabilization 60s, policy Percent 100 – reduce rapid duplicările după vârfuri.

### 6.5 Observabilitate integrată
- ServiceMonitor opțional (activ implicit) pentru backend.
- Cert-manager menționat în secțiunea Observabilitate (reînnoiește TLS automat).

## 7. Pipeline de build & release
### 7.1 Build imagini
```sh
export IMAGE_TAG=$(git rev-parse --short HEAD)
docker build -t cosminregistrydev.azurecr.io/concedii-backend:${IMAGE_TAG} backend
docker push cosminregistrydev.azurecr.io/concedii-backend:${IMAGE_TAG}

docker build -t cosminregistrydev.azurecr.io/concedii-frontend:${IMAGE_TAG} frontend
docker push cosminregistrydev.azurecr.io/concedii-frontend:${IMAGE_TAG}
```

### 7.2 Pregătire valori Helm
Creează un fișier override (`values-release.yaml`) cu tag-ul și orice override secret:
```yaml
backend:
  tag: "$IMAGE_TAG"
frontend:
  tag: "$IMAGE_TAG"
```

### 7.3 Deploy / upgrade
```sh
kubectl create namespace concedii --dry-run=client -o yaml | kubectl apply -f -
helm upgrade --install concedii concedii-chart \
  -n concedii \
  -f concedii-chart/values.yaml \
  -f values-release.yaml \
  --wait --timeout 5m --atomic
```
`--wait` asigură că rollout-ul se finalizează cu cel puțin două pod-uri Ready. Dacă upgrade-ul eșuează, `--atomic` revine automat.

### 7.4 Migrații
Dacă schema MySQL se schimbă, rulează migrațiile înainte de `helm upgrade` (ex. container job sau script manual). Evită upgrade-ul fără DB pregătită.

## 8. Zero downtime & operare
1. **Număr minim de pod-uri:** HPA + `replicaCount` 2 garantează că controller-ul păstrează cel puțin două instanțe.
2. **Strategie RollingUpdate:** `maxUnavailable: 0` + `maxSurge: 1` => un pod nou devine Ready înainte de a fi oprit unul vechi.
3. **Probe corecte:** `/healthz` trebuie să verifice conexiunea la DB pentru a evita trafic premature (verifică la nevoie logică suplimentară).
4. **Filtru access log:** reduce zgomotul logurilor (`/healthz`, `/metrics`). Ajustează env-var `GUNICORN_ACCESSLOG_EXCLUDE` dacă vrei să vezi request-urile.
5. **Loguri aplicație:** acces via `kubectl logs -n concedii deploy/concedii-backend`. Pentru filtrare avansată folosește Grafana → Loki (`{kubernetes_namespace="concedii"}`).
6. **Scaling manual:** poți seta `backend.autoscaling.enabled=false` și `replicaCount` manual dacă HPA e necorespunzător (de ex. în scenarii de debugging).
7. **Rotire secrete:** actualizează secretul `concedii-secrets` și redeployează (podurile se vor recicla automat).

## 9. Observabilitate
### 9.1 Prometheus & Grafana
- Prometheus scrape-uiește `/metrics` (countere: `http_requests_total`, `leaves_*`, `users_total`, `active_leaves`, histograme de latență).
- Grafana consolidează metrice + loguri (via Loki). Dashboard-ul actual include: cereri per endpoint, IP-uri unice, solduri utilizator, status certificat TLS.
- Recomandare: exportă dashboard-ul în repo (JSON) sau folosește provisioning.

### 9.1.1 Scraping Prometheus (detalii)
- Backend expune metrice pe `GET /metrics` (portul aplicației backend).
- ServiceMonitor dedicat: `concedii-chart/templates/backend-servicemonitor.yaml` (selector `app: concedii-backend`). Necesită Prometheus Operator (CRD ServiceMonitor instalat).
- Scrape extern suplimentar:
  - Ghid: `docs/monitoring/additional-scrape-configs.yaml`
  - Template integrare: `concedii-chart/templates/prometheus-external-scrape-config.yaml`
- Verificare:
  - `kubectl get servicemonitors -A | grep concedii-backend`
  - În Prometheus UI: targetul jobului `concedii-backend` este `UP`.

### 9.2 Loki / Promtail
- Promtail colectează loguri din namespace și le trimite în Loki. În Grafana, folosește query-uri `{app="concedii-backend"}` și transformări pentru a extrage `client_ip`, `status` etc.

### 9.3 Cert-manager
- Issuer `letsencrypt-prod` generează și reînnoiește secretul `concedii-tls`. Monitorizează starea certificatelor cu:
  ```sh
  kubectl describe certificate -n concedii
  kubectl get certificaterequests -A
  ```
- Grafana include un panou „SSL certificate” care urmărește timpul rămas.

### 9.4 Alerte recomandate
- Latență: `histogram_quantile(0.95, rate(http_request_duration_seconds_bucket{endpoint!="/healthz"}[5m]))`.
- Rate erori: `sum(rate(http_requests_total{status=~"5.."}[5m])) by (endpoint)`.
- Disponibilitate DB: `increase(db_query_errors_total[5m])`.
- Discord webhook: `increase(discord_webhook_failures_total[15m])`.

## 9.5 Persistență (PV/PVC)
- Status curent: chart-ul nu declară PVC pentru frontend sau backend.
- Frontend: servește fișiere statice din imagine; fără state persistente.
- Backend: state-ul este în baza de date externă; nu scrie pe disc.
- Dacă va fi necesară stocare (uploaduri/cache), adăugăm `PersistentVolumeClaim` în chart cu `storageClassName` și `accessModes` potrivite.

## 10. Local dev & test
1. **Backend:**
   ```sh
   cd backend
   python -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   export MYSQL_HOST=127.0.0.1 MYSQL_USER=root MYSQL_PASSWORD=root MYSQL_DATABASE=concedii \
          DISCORD_WEBHOOK="https://discord.example/webhook"
   flask --app app run --debug
   ```
2. **Frontend:**
   ```sh
   cd frontend
   python -m http.server 8080
   ```
   Accesează `http://localhost:8080` (API-ul local rulează pe `http://localhost:5000`).
3. **Testare automată:** din rădăcina repo-ului rulează `pytest`. Fixture-ul setează `UNIT_TESTING=1` și „mock-uiește” MySQL/Discord.

## 11. Proceduri operaționale
- **Deployment nou:** build imagini → actualizează tag-uri → `helm upgrade --wait --atomic`.
- **Rollback:** `helm rollback concedii <revizie> -n concedii` (revizia curentă se vede cu `helm history`).
- **Verificare rollout:** `kubectl rollout status deploy/concedii-backend -n concedii` și `kubectl get pods -n concedii`.
- **Sănătate cluster:** folosește Grafana (panoul „Activitate vizitatori”, „Status Codes”) și `kubectl top pods -n concedii`.
- **Backup DB:** configurați la nivelul platformei folosite (în afara repo-ului curent).
- **Onboarding coleg:** partajează acest document, secretele și accesul Grafana; verifică că `az login` și `kubectl get nodes` funcționează.

## 12. Glosar fișiere utile
- `concedii-chart/values.yaml` – valori implicite pentru toate resursele chart-ului.
- `concedii-chart/templates/*.yaml` – manifestele generate (Deployment, Service, HPA, Ingress, ServiceMonitor).
- `backend/app.py` – logică API + metrici + notificări.
- `backend/gunicorn_conf.py` – parametri server + filtru loguri health/metrics.
- `frontend/nginx/nginx.conf` – reverse proxy `/api/*` → backend.


---
**Checklist lansare rapidă:**
1. `az login` și `kubelogin` pentru AKS.
2. Terraform `plan/apply` dacă infrastructura s-a schimbat.
3. Build + push imagini cu noul tag.
4. Pregătește `values-release.yaml` și rulează `helm upgrade --wait --atomic`.
5. Monitorizează rollout-ul, metricele și logurile în Grafana. Confirmă că HPA păstrează ≥2 pod-uri.
6. Notifică echipa după ce validezi UI-ul și dashboard-ul.
 
## 13. Testare și rapoarte CI
- Workflow: `.github/workflows/deploy.yml` (job `tests`). Artefacte generate și încărcate:
  - Teste unitare: `reports/unit-tests.xml` (JUnit), `reports/unit-tests.html` (HTML)
  - Coverage: `reports/coverage/coverage.xml` (XML), `reports/coverage/index.html` (HTML)
  - Flake8: `reports/flake8-report/`
  - Mypy: `reports/mypy-report/`
  - Bandit: `reports/bandit-report.html`
  - Safety: `reports/safety-report.html`
- Artefactele sunt vizibile în GitHub Actions → run → „Artifacts”.

## 14. Monitoring workflow (Prometheus/Grafana/Loki)
- Workflow: `.github/workflows/monitoring.yml`
- Ce face:
  - Creează/actualizează secretul `additional-scrape-configs` din `docs/monitoring/additional-scrape-configs.yaml`.
  - Instalează/upgrade `kube-prometheus-stack` cu PVC 20Gi (`managed-csi`) și retenție 15d.
  - Patches Prometheus CRD să folosească `additional-scrape-configs`.
  - Creează `ServiceMonitor` pentru backend (namespace `concedii`, `path: /metrics`).
  - Instalează Loki (fără Grafana/Prometheus) și Grafana persistent (10Gi, `managed-csi`) cu ingress TLS.
  - Instalează Blackbox Exporter cu ingress și ServiceMonitor activ.
- Output la final: URL Grafana `https://${DOMAIN_NAME}`, Blackbox `https://blackbox.${DOMAIN_NAME}`.

## 15. Securitate Kubernetes (kube-security)
- Resurse:
  - `kube-security/calico-admin-sa.yaml` – ServiceAccount/role-binding pentru administrare Calico.
  - `kube-security/pods-network/backend-allow-only-needed.yaml` – permite backend-ului doar traficul necesar.
  - `kube-security/pods-network/frontend-restrict-basic.yaml` – restricții de rețea pentru frontend.
  - `kube-security/pods-network/allow-discord.yaml` – permite traficul către Discord Webhook.
  - DDoS:
    - `kube-security/ddos/detect_ddos_loki_notificare.py`, `kube-security/ddos/Dockerfile`
    - `kube-security/clean-ip/ddos-cleanup-cronjob.yaml`, `kube-security/clean-ip/cleanup_blocked_ips_notify.py`, `kube-security/clean-ip/Dockerfile`
- Aplicare exemplu:
  - `kubectl apply -f kube-security/calico-admin-sa.yaml`
  - `kubectl apply -f kube-security/pods-network/backend-allow-only-needed.yaml`
  - `kubectl apply -f kube-security/pods-network/frontend-restrict-basic.yaml`
  - `kubectl apply -f kube-security/pods-network/allow-discord.yaml`
