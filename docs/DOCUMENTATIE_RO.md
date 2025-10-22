# Documentație tehnică – platforma „Concedii”

Această documentație ghidează un nou membru al echipei prin tot fluxul: de la infrastructură și configurarea secretelor, până la build, deploy, observabilitate și proceduri operaționale. Toate exemplele folosesc valori din repository; înlocuiește-le cu cele specifice mediului tău (de exemplu IP-ul public al biroului).

## 1. Repere rapide
- **Repo aplicație:** `/home/cosmin/web-app`
- **Repo infrastructură:** `/home/cosmin/terrafrom-azu`
- **Stack:** Flask + Gunicorn, MySQL Flexible Server, NGINX static frontend, AKS, Helm, Prometheus/Grafana/Loki, cert-manager cu Let’s Encrypt, Discord webhooks.
- **Obiectiv:** release-uri cu downtime minim (≥2 pod-uri active, strategii de rolling update controlate).

## 2. Prerechizite
1. Acces la abonamentul Azure și permisiuni `Contributor` pe resource group-ul partajat.
2. Tooling local:
   - Terraform ≥ 1.5
   - Azure CLI (autentificat prin `az login`)
   - Docker, kubectl, Helm, kubelogin (pentru AKS auth), `jq`
3. Acces la registrul de containere și la secretele backend (MySQL, Discord webhook).
4. Pentru dashboard-uri: acces la Grafana și la instanțele Prometheus/Loki din cluster.

## 3. Arhitectură generală
1. **IaC (Terraform)** provizionează rețeaua, AKS, ACR și MySQL în resource group-ul existent.
2. **Pipeline CI/CD** construiește imaginile, le împinge în ACR și rulează `helm upgrade --install` pe cluster.
3. **Namespace `concedii`** găzduiește două Deployment-uri (frontend și backend) cu autoscalare pe CPU, plus servicii, ingress și ServiceMonitor.
4. **Observabilitate**: Prometheus scrape-uiește metricile backend, Loki colectează loguri prin Promtail, Grafana agregă totul, iar cert-manager reînnoiește certificatele TLS.
5. **Notificări**: backend-ul trimite evenimente operaționale către un canal Discord.

### Diagramă overview
```mermaid
graph TD
  subgraph Terraform
    tf[Terraform IaC]
    tf --> rg[Resource Group\n(existent)]
    tf --> vnet[VNet + Subnet + NSG]
    tf --> aks[AKS Cluster]
    tf --> acr[Azure Container Registry]
    tf --> mysql[MySQL Flexible Server]
  end

  subgraph CI/CD
    build[Build & Push imagini]
    deploy[Helm upgrade/install]
    build --> acr
    deploy --> aks
  end

  subgraph Namespace concedii
    ingress[Ingress NGINX]
    svcF[Service frontend]
    svcB[Service backend]
    frontend[Deployment NGINX]
    backend[Deployment Flask]
    hpaF[HPA frontend]
    hpaB[HPA backend]
    svcF --> ingress
    frontend --> svcF
    backend --> svcB
    backend --> mysql
    hpaF --> frontend
    hpaB --> backend
  end

  monitoring[Prometheus + Grafana + Loki]
  discord[Discord webhook]

  svcB --> promSM[ServiceMonitor]
  promSM -. scrape .-> monitoring
  backend --> monitoring
  monitoring --> grafana[Dashboard-uri]
  backend --> discord
  ingress --> users[(Utilizatori)]
```

## 4. Infrastructură (Terraform)
### 4.1 Structură foldere
```
terrafrom-azu/
├── providers.tf           # backend remote (Azure Storage) + provider azurerm
├── rg.tf                  # referință la resource group-ul partajat
├── network.tf             # VNet, Subnet, NSG și reguli
├── acr.tf                 # registry + token push
├── aks.tf                 # cluster AKS + API restriction
├── mysql.tf               # MySQL Flexible Server + DB + firewall + TLS
├── dns.tf / ingress-ip.tf # resurse opționale (comentate) pentru IP public & DNS
├── helm.tf                # rezervat pentru integrare Helm (neutilizat încă)
├── outputs.tf             # login server ACR, kubeconfig, MySQL endpoint etc.
├── variables.tf           # variabile sensibile (de ex. parola MySQL)
└── terraform.tfvars       # valori efective (trebuie securizat)
```

### 4.2 Pași de rulare
1. Autentificare Azure: `az login` și selectează subscription-ul potrivit (`az account set --subscription <id>`).
2. În directorul `terrafrom-azu/` rulează:
   ```sh
   terraform init
   terraform plan -out plan.tfplan
   terraform apply plan.tfplan
   ```
3. Preia outputs sensibile (login server ACR, token, `mysql_host`, `mysql_admin_user`) prin `terraform output`. Nu comite aceste valori.
4. Actualizează secretul Kubernetes (`concedii-secrets`) și variabilele de pipeline cu credențialele returnate.

### 4.3 Detalii resurse
- **Rețea:** VNet dedicată clusterului cu subnet izolată pentru noduri AKS; NSG restricționează traficul inbound (actualizează `source_address_prefix` cu IP-ul organizației înainte de apply).
- **AKS:** cluster cu identitate `SystemAssigned`, RBAC activ, API server accesibil doar din IP-ul biroului și asociat VNet-ului.
- **ACR:** registry Basic cu token `pushimage`; parolele sunt generate de Terraform (nu le publica, integrează-le în Key Vault).
- **MySQL Flexible Server:** SKU `B_Standard_B1ms`, DB `concedii`, TLS obligatoriu (`require_secure_transport=ON`). Firewall-ul permite doar IP-ul organizației.
- **DNS/IP public:** comentate pentru moment; deblochează resursele când ai nevoie de o adresă statică pentru ingress.

### 4.4 Recomandări
- Mută parolele în Azure Key Vault și importă-le cu `azurerm_key_vault_secret`.
- Activează log analytics și diagnostice pentru AKS și MySQL.
- Setează `backup_retention_days` și `geo_redundant_backup` după necesități.

## 5. Structura aplicației
```
web-app/
├── backend/               # Flask API + business logic
│   ├── app.py             # endpoints REST + notificări
│   ├── database.py        # conexiuni MySQL + init schema
│   ├── monitoring.py      # metrici Prometheus
│   ├── notificare.py      # webhook Discord
│   ├── leave_allowances.py/leave_catalog.py
│   ├── gunicorn_conf.py   # config server + filtru access log health/metrics
│   └── Dockerfile         # imagine Gunicorn
├── frontend/              # HTML/CSS/JS + Dockerfile NGINX custom
│   ├── index.html, admin.html, script.js, style.css
│   └── nginx/nginx.conf   # proxy către backend pe /api
├── concedii-chart/        # chart Helm complet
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
- **Backup MySQL:** configurează din portal sau CLI; Terraform poate fi extins pentru backup automation.
- **Onboarding coleg:** partajează acest document, secretele și accesul Grafana; verifică că `az login` și `kubectl get nodes` funcționează.

## 12. Glosar fișiere utile
- `concedii-chart/values.yaml` – valori implicite pentru toate resursele chart-ului.
- `concedii-chart/templates/*.yaml` – manifestele generate (Deployment, Service, HPA, Ingress, ServiceMonitor).
- `backend/app.py` – logică API + metrici + notificări.
- `backend/gunicorn_conf.py` – parametri server + filtru loguri health/metrics.
- `frontend/nginx/nginx.conf` – reverse proxy `/api/*` → backend.
- `terrafrom-azu/*.tf` – definirea infrastructurii Azure.

---
**Checklist lansare rapidă:**
1. `az login` și `kubelogin` pentru AKS.
2. Terraform `plan/apply` dacă infrastructura s-a schimbat.
3. Build + push imagini cu noul tag.
4. Pregătește `values-release.yaml` și rulează `helm upgrade --wait --atomic`.
5. Monitorizează rollout-ul, metricele și logurile în Grafana. Confirmă că HPA păstrează ≥2 pod-uri.
6. Notifică echipa după ce validezi UI-ul și dashboard-ul.
