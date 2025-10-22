# Scaling & High Availability

## Configurare curentă
- `backend.autoscaling.enabled`: `true`
- `backend.autoscaling.minReplicas`: `1`
- `backend.autoscaling.maxReplicas`: `5`
- `backend.autoscaling.targetCPUUtilizationPercentage`: `70`

Aceste valori sunt definite în `concedii-chart/values.yaml` și sunt folosite de `templates/backend-hpa.yaml` pentru a crea un `HorizontalPodAutoscaler` în cluster. Dacă vrei HA permanent, setează `minReplicas` la `2` și actualizează `backend.replicaCount` la `2` pentru primul rollout.

## Verificări în cluster
Pentru a vedea HPA-ul în Kubernetes, rulează:

```sh
kubectl get hpa -n concedii
```

Output-ul îți arată câte poduri sunt active (`CURRENT`) și câte sunt dorite (`DESIRED`).

Pentru a vedea podurile și pe ce noduri rulează:

```sh
kubectl get pods -n concedii -o wide
```

## Ajustări recomandate
1. **Min replici:** `values.yaml` → `backend.autoscaling.minReplicas: 2` pentru redundanță.
2. **Antiaffinity:** adaugă `podAntiAffinity` în Deployment ca replicile să fie răspândite pe noduri diferite.
3. **Alarme:** configurează alerte Prometheus pe metrica `http_requests_total` și `http_request_duration_seconds` pentru a detecta supraîncărcări.
