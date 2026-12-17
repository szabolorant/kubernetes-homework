# Kubernetes homework: multi-component cloud native application

Neptun code: **R5CZWZ** · Namespace: `r5czwz` · Helm release: `webapp` · Chart: `R5CZWZHW`

## 1. Application overview

| Component | Description |
|---|---|
| **nginx-frontend** | Official Nginx image. Serves the HTML page and forwards `/api/*` and `/health` to the backend. Reachable from outside on NodePort `31978`. |
| **python-backend** | Flask API with 2–5 replicas, scaled by an HPA. Internal ClusterIP Service on port `31853`. |
| **python-load-generator** | Same image as the backend, started with `APP_MODE=load-generator`. Sends parallel requests to `/api/compute` through the backend Service. |

| Endpoint | Description |
|---|---|
| `/api/message` | Simple JSON message |
| `/api/info` | Hostname of the Pod and application version |
| `/api/compute?seconds=N` | Prime number search for N seconds (default 5, maximum 15) |
| `/health` | Used by the readiness and liveness probes |

```text
python-app/    application source and Dockerfile
nginx/         Nginx configuration and HTML page
k8s/           plain Kubernetes manifests
helm/webapp/   Helm chart
experiments/   Helm values for the low, medium and high load experiments
deploy.sh      installs or upgrades the application with Helm
README.txt     explanation of Deployment, ReplicaSet and Service (task 7.3)
```

The assignment mentions both `webapp` and the Neptun code as the namespace. This
solution uses the Neptun code everywhere, as section 10.3 requires, in lowercase
because Kubernetes does not allow uppercase namespace names.

## 2. Architecture

```mermaid
flowchart TD
    client["Browser / HTTP client"]
    subgraph ns["Namespace: r5czwz"]
        nsvc["Service nginx-frontend<br/>NodePort 31978"]
        nginx["Deployment nginx-frontend<br/>1 replica"]
        ncm["ConfigMap nginx-config"]
        psvc["Service python-backend<br/>ClusterIP, port 31853"]
        python["Deployment python-backend<br/>2–5 replicas"]
        hpa["HPA python-hpa<br/>CPU target 50%"]
        lg["Deployment python-load-generator<br/>1 replica"]
        lcm["ConfigMap load-generator-config"]
    end
    client --> nsvc --> nginx --> psvc --> python
    lg --> psvc
    ncm -.-> nginx
    lcm -.-> lg
    hpa -.->|scales| python
```

## 3. Docker image creation

```bash
docker build -t szaboolorant/python-homework:1.0 ./python-app
docker push szaboolorant/python-homework:1.0
```

Local test:

```bash
docker run --rm -p 5000:5000 szaboolorant/python-homework:1.0
curl "http://localhost:5000/api/compute?seconds=2"
```

## 4. Kubernetes deployment

The cluster needs metrics-server for `kubectl top` and the HPA.

```bash
kubectl apply -f k8s/
kubectl get all,hpa,configmap -n r5czwz
```

Frontend: `http://<KUBERNETES-NODE-IP>:31978`

Remove it before installing the Helm chart, because Helm does not take over
resources created with `kubectl`:

```bash
kubectl delete -f k8s/
```

`k8s/nginx-configmap.yaml` is generated from the files in `nginx/`:

```bash
kubectl create configmap nginx-config -n r5czwz --from-file=nginx/ \
  --dry-run=client -o yaml > k8s/nginx-configmap.yaml
```

## 5. Load generation

The load generator sends a batch of parallel requests, waits for all of them, logs
the results, sleeps, and repeats. It reads its settings from the
`load-generator-config` ConfigMap through `envFrom`:

| Parameter | Description | Initial value |
|---|---|---|
| `BACKEND_URL` | Backend Service URL | `http://python-backend:31853` |
| `REQUEST_INTERVAL` | Delay between batches (s) | `1` |
| `COMPUTE_DURATION` | Duration of each calculation (s) | `5` |
| `CONCURRENT_REQUESTS` | Parallel requests per batch | `3` |

| Experiment | Interval | Duration | Concurrency | Command |
|---|---|---|---|---|
| Low | 30 | 1 | 1 | `./deploy.sh -f experiments/low.yaml` |
| Medium | 15 | 2 | 2 | `./deploy.sh -f experiments/medium.yaml` |
| High | 1 | 10 | 10 | `./deploy.sh -f experiments/high.yaml` |

A running container does not see ConfigMap changes in its environment variables. In
the Helm chart a checksum annotation on the Pod template restarts the Pod when the
ConfigMap changes. With the plain manifests a manual restart is needed:

```bash
kubectl rollout restart deployment/python-load-generator -n r5czwz
```

## 6. Resource management

| Component | CPU request | CPU limit | Memory request | Memory limit |
|---|---|---|---|---|
| Python backend | 100m | 500m | 128Mi | 256Mi |
| Nginx frontend | 50m | 250m | 64Mi | 128Mi |
| Load generator | 50m | 200m | 64Mi | 128Mi |

1. **CPU request and CPU limit:** the request is the amount reserved for the
   container; the scheduler uses it to choose a node. The limit is the most the
   container may use at run time.
2. **Exceeding the CPU limit:** the container is throttled. It runs slower but is
   not stopped.
3. **Exceeding the memory limit:** the kernel kills the container (`OOMKilled`) and
   the kubelet restarts it.
4. **CPU requests and HPA:** the HPA calculates utilization as a percentage of the
   request. Without a request there is no percentage, so it cannot scale on CPU
   utilization.
5. **Largest CPU consumer under high load:** the Python backend, because it runs the
   calculations. The load generator mostly waits for responses and Nginx is not on
   the path of the generated requests.

## 7. HPA

`python-hpa` (`autoscaling/v2`) keeps `python-backend` between 2 and 5 replicas with
a 50% CPU utilization target.

```text
utilization     = measured CPU / CPU request
desiredReplicas = ceil(currentReplicas * currentUtilization / 50)
```

With a 100m request the target is an average of 50m per Pod. A Pod running at its
500m limit shows 500%, so the HPA quickly reaches the maximum of 5 replicas. After
the load drops, the default 300-second stabilization window delays the scale-down.

Results: [HPA scaling](#hpa-scaling)

## 8. Fault tolerance

```bash
kubectl delete pod <PYTHON-POD-NAME> -n r5czwz
kubectl delete pod -l app=nginx-frontend -n r5czwz
kubectl get pods -n r5czwz -w
```

The explanation is in [README.txt](README.txt). Results: [Pod recovery](#pod-recovery)

## 9. Helm

```bash
helm lint ./helm/webapp
helm template webapp ./helm/webapp --namespace r5czwz

./deploy.sh                                # install or upgrade
./deploy.sh -f experiments/high.yaml       # upgrade with other values
./deploy.sh --set python.image.tag=2.0     # rolling update to a new image

helm list -n r5czwz
helm status webapp -n r5czwz
helm get values webapp -n r5czwz

helm uninstall webapp -n r5czwz
```

All settings are in [`values.yaml`](helm/webapp/values.yaml) and described in the
[chart README](helm/webapp/README.md).

`helm uninstall` removes every resource of the release: the Deployments with their
ReplicaSets and Pods, the Services, the ConfigMaps and the HPA. The namespace stays,
because `--create-namespace` creates it outside the release. It can be deleted with
`kubectl delete namespace r5czwz`. Running `./deploy.sh` again reinstalls the
application.

## 10. Test results

### Helm installation and upgrade

TODO

### Frontend and backend

TODO

### Different backend hostnames

TODO

### Resource consumption

TODO

### HPA scaling

TODO

### Pod recovery

TODO

### Configuration and application updates

TODO

### Helm uninstall

TODO
