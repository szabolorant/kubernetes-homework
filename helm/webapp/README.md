# R5CZWZHW Helm chart

Deploys the Python backend (Deployment, ClusterIP Service, HPA), the Nginx
frontend (Deployment, NodePort Service, ConfigMap) and the load generator
(Deployment, ConfigMap).

```bash
helm lint ./helm/webapp
helm template webapp ./helm/webapp --namespace r5czwz
./deploy.sh
helm uninstall webapp -n r5czwz
```

| Value | Default |
|---|---|
| `python.image.repository` / `.tag` | `szaboolorant/python-homework` / `1.0` |
| `python.replicas` | `2` |
| `python.service.port` | `31853` |
| `python.resources` | requests 100m / 128Mi, limits 500m / 256Mi |
| `hpa.minReplicas` / `hpa.maxReplicas` | `2` / `5` |
| `hpa.targetCPUUtilizationPercentage` | `50` |
| `nginx.image.repository` / `.tag` | `nginx` / `1.28-alpine` |
| `nginx.replicas` | `1` |
| `nginx.service.nodePort` | `31978` |
| `nginx.resources` | requests 50m / 64Mi, limits 250m / 128Mi |
| `loadGenerator.replicas` | `1` |
| `loadGenerator.config.requestInterval` | `1` |
| `loadGenerator.config.computeDuration` | `5` |
| `loadGenerator.config.concurrentRequests` | `3` |
| `loadGenerator.resources` | requests 50m / 64Mi, limits 200m / 128Mi |

`files/` holds copies of `nginx/nginx.conf` and `nginx/index.html`, because Helm
can only read files inside the chart. `deploy.sh` refreshes them on every run, so
edit the originals in `nginx/`.
