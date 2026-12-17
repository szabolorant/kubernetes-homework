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
docs/          screenshots and terminal outputs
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
docker build -t szaboolorant/python-homework:2.0 ./python-app
docker push szaboolorant/python-homework:2.0
```

The images used here were built by the GitHub Actions workflow
[`build.yml`](.github/workflows/build.yml). It runs when `python-app/` changes, and
tags the image with the `VERSION` found in `app.py`. Both versions are on Docker Hub:

| Tag | `/api/message` returns |
|---|---|
| `szaboolorant/python-homework:1.0` | `Hello from Python!` (default in `values.yaml`) |
| `szaboolorant/python-homework:2.0` | `Hello from Python v2!` (current source, used for the rolling update) |

Local test:

```bash
docker run --rm -p 5000:5000 szaboolorant/python-homework:2.0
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

`python.replicas` sets the initial replica count. On later upgrades the template keeps
the live count, because the HPA controls it from then on.

`helm uninstall` removes every resource of the release: the Deployments with their
ReplicaSets and Pods, the Services, the ConfigMaps and the HPA. The namespace stays,
because `--create-namespace` creates it outside the release. It can be deleted with
`kubectl delete namespace r5czwz`. Running `./deploy.sh` again reinstalls the
application.

## 10. Test results

The application was first installed on the shared course cluster (Kubernetes v1.30,
five nodes). The worker nodes there had 99% of their CPU already requested by other
workloads, so a new Pod stayed `Pending` and the HPA had no room to scale. The
load, recovery, update and uninstall tests were therefore run on a separate
single-node minikube cluster (Kubernetes v1.37, 4 CPUs) in GitHub Codespaces, with
the same chart and images.

| No. | Test | Result | Evidence |
|---|---|---|---|
| 1 | Access the frontend | Nginx returns the HTML page | [Frontend and backend](#frontend-and-backend) |
| 2 | `/api/message` | JSON from Python | [Frontend and backend](#frontend-and-backend) |
| 3 | `/api/info` repeatedly | Two different hostnames | [Different backend hostnames](#different-backend-hostnames) |
| 4 | `/api/compute` | Calculation ran for 2.0 s | [Frontend and backend](#frontend-and-backend) |
| 5 | Backend replicas | Two Pods running | [Helm installation and upgrade](#helm-installation-and-upgrade) |
| 6 | Resource consumption | CPU and memory metrics available | [Resource consumption](#resource-consumption) |
| 7 | Increase the load | CPU utilization 9% → 423% | [HPA scaling](#hpa-scaling) |
| 8 | HPA scale-up | 2 → 3 → 5 replicas | [HPA scaling](#hpa-scaling) |
| 9 | HPA scale-down | 5 → 2 replicas | [HPA scaling](#hpa-scaling) |
| 10 | Delete a Python Pod | Replaced, no failed request | [Pod recovery](#pod-recovery) |
| 11 | Delete the Nginx Pod | Replaced, available again after about 2 s | [Pod recovery](#pod-recovery) |
| 12 | Change a ConfigMap | New page and new load settings in use | [Updates](#configuration-and-application-updates) |
| 13 | Upgrade the Python image | Rolling update, every response HTTP 200 | [Updates](#configuration-and-application-updates) |
| 14 | Deploy with Helm | All resources installed | [Helm installation and upgrade](#helm-installation-and-upgrade) |
| 15 | Upgrade with Helm | Revisions 2–6 applied | [Helm installation and upgrade](#helm-installation-and-upgrade) |
| 16 | Uninstall with Helm | Release removed, namespace kept | [Helm uninstall](#helm-uninstall) |

Complete terminal outputs: [shared cluster](docs/logs/shared-cluster.log) ·
[HPA experiments](docs/logs/hpa-experiments.log) · [other tests](docs/logs/tests.log).
In the last one, the output of `deploy.sh` is shortened to its status lines.

### Helm installation and upgrade

Installation on the shared cluster:

```text
$ helm list -n r5czwz
NAME    NAMESPACE       REVISION        UPDATED                                 STATUS          CHART           APP VERSION
webapp  r5czwz          1               2026-12-17 19:38:14.846070291 +0000 UTC deployed        R5CZWZHW-1.0.0  1.0
$ kubectl get all,hpa,configmap -n r5czwz
NAME                                         READY   STATUS    RESTARTS   AGE
pod/nginx-frontend-588ddd4f8b-jc8zw          1/1     Running   0          3m57s
pod/python-backend-655b9f5596-7m6xk          1/1     Running   0          3m57s
pod/python-backend-655b9f5596-rz25c          1/1     Running   0          3m57s
pod/python-load-generator-7b46bdf864-ghrdc   1/1     Running   0          3m57s

NAME                     TYPE        CLUSTER-IP     EXTERNAL-IP   PORT(S)        AGE
service/nginx-frontend   NodePort    10.99.109.35   <none>        80:31978/TCP   3m58s
service/python-backend   ClusterIP   10.100.0.244   <none>        31853/TCP      3m58s

NAME                                    READY   UP-TO-DATE   AVAILABLE   AGE
deployment.apps/nginx-frontend          1/1     1            1           3m57s
deployment.apps/python-backend          2/2     2            2           3m57s
deployment.apps/python-load-generator   1/1     1            1           3m57s

NAME                                               DESIRED   CURRENT   READY   AGE
replicaset.apps/nginx-frontend-588ddd4f8b          1         1         1       3m57s
replicaset.apps/python-backend-655b9f5596          2         2         2       3m57s
replicaset.apps/python-load-generator-7b46bdf864   1         1         1       3m57s

NAME                                             REFERENCE                   TARGETS       MINPODS   MAXPODS   REPLICAS   AGE
horizontalpodautoscaler.autoscaling/python-hpa   Deployment/python-backend   cpu: 1%/50%   2         5         2          3m57s

NAME                              DATA   AGE
configmap/kube-root-ca.crt        1      3m58s
configmap/load-generator-config   4      3m58s
configmap/nginx-config            2      3m58s
```

Upgrades on minikube. Revisions 2–4 changed the load, revision 5 the HTML page and
revision 6 the Python image:

```text
$ helm list -n r5czwz
NAME    NAMESPACE       REVISION        UPDATED                                 STATUS          CHART            APP VERSION
webapp  r5czwz          6               2026-12-17 20:46:01.928036361 +0000 UTC deployed        R5CZWZHW-1.0.0   1.0

$ helm get values webapp -n r5czwz
USER-SUPPLIED VALUES:
loadGenerator:
  config:
    computeDuration: 1
    concurrentRequests: 1
    requestInterval: 30
python:
  image:
    tag: "2.0"

$ helm history webapp -n r5czwz
REVISION        UPDATED                         STATUS          CHART           APP VERSION     DESCRIPTION
1               Thu Dec 17 20:02:18 2026        superseded      R5CZWZHW-1.0.0  1.0             Install complete
2               Thu Dec 17 20:05:39 2026        superseded      R5CZWZHW-1.0.0  1.0             Upgrade complete
3               Thu Dec 17 20:09:41 2026        superseded      R5CZWZHW-1.0.0  1.0             Upgrade complete
4               Thu Dec 17 20:12:53 2026        superseded      R5CZWZHW-1.0.0  1.0             Upgrade complete
5               Thu Dec 17 20:45:59 2026        superseded      R5CZWZHW-1.0.0  1.0             Upgrade complete
6               Thu Dec 17 20:46:01 2026        deployed        R5CZWZHW-1.0.0  1.0             Upgrade complete
```

### Frontend and backend

![Backend message in the browser](docs/frontend-message.png)

![Backend information in the browser](docs/frontend-info.png)

```text
$ curl -s $URL/api/message
{"application":"Kubernetes homework","message":"Hello from Python!"}
```

```text
$ curl -s "$URL/api/compute?seconds=2"
{"calculation":"prime numbers","execution_time":2.0,"hostname":"python-backend-655b9f5596-rz25c","result":219677}
$ curl -s -o /dev/null -w "health: %{http_code}\n" $URL/health
health: 200
$ kubectl logs deployment/python-load-generator -n r5czwz --tail=5
2026-12-17 19:41:03,778 INFO OK status=200 backend=python-backend-655b9f5596-7m6xk execution_time=1.02 total=1.16s
2026-12-17 19:41:34,818 INFO OK status=200 backend=python-backend-655b9f5596-7m6xk execution_time=1.01 total=1.03s
2026-12-17 19:42:05,829 INFO OK status=200 backend=python-backend-655b9f5596-7m6xk execution_time=1.0 total=1.00s
2026-12-17 19:42:36,854 INFO OK status=200 backend=python-backend-655b9f5596-rz25c execution_time=1.0 total=1.02s
2026-12-17 19:43:07,866 INFO OK status=200 backend=python-backend-655b9f5596-7m6xk execution_time=1.0 total=1.01s
```

### Different backend hostnames

```text
$ for i in $(seq 1 10); do curl -s $URL/api/info; done
{"hostname":"python-backend-655b9f5596-rz25c","version":"1.0"}
{"hostname":"python-backend-655b9f5596-7m6xk","version":"1.0"}
{"hostname":"python-backend-655b9f5596-7m6xk","version":"1.0"}
{"hostname":"python-backend-655b9f5596-rz25c","version":"1.0"}
{"hostname":"python-backend-655b9f5596-7m6xk","version":"1.0"}
{"hostname":"python-backend-655b9f5596-rz25c","version":"1.0"}
{"hostname":"python-backend-655b9f5596-7m6xk","version":"1.0"}
{"hostname":"python-backend-655b9f5596-7m6xk","version":"1.0"}
{"hostname":"python-backend-655b9f5596-rz25c","version":"1.0"}
{"hostname":"python-backend-655b9f5596-7m6xk","version":"1.0"}
```

### Resource consumption

Low load (`kubectl top pods -n r5czwz`):

```text
NAME                                     CPU(cores)   MEMORY(bytes)
nginx-frontend-79bcbb84d4-zm4hf          1m           4Mi
python-backend-84f468fc85-mbq4z          9m           29Mi
python-backend-84f468fc85-nlqfs          10m          29Mi
python-load-generator-686989c8cd-fzh6z   1m           27Mi
```

High load. The backend Pods use 326–457m each, with a limit of 500m. The other
components use almost no CPU:

```text
NAME                                    CPU(cores)   MEMORY(bytes)
nginx-frontend-79bcbb84d4-zm4hf         1m           4Mi
python-backend-84f468fc85-5brcj         456m         29Mi
python-backend-84f468fc85-hbcpf         450m         29Mi
python-backend-84f468fc85-mbq4z         326m         29Mi
python-backend-84f468fc85-nlqfs         364m         29Mi
python-backend-84f468fc85-t5jx6         457m         29Mi
python-load-generator-6bb846d5f-pgq6l   2m           28Mi
```

### HPA scaling

| Phase (UTC) | Load | CPU utilization | Replicas |
|---|---|---|---|
| until 20:05:39 | low | 9% | 2 |
| from 20:05:39 | medium | 57%, then 36% with three Pods | 2 → 3 |
| from 20:09:40 | high | 423%, then 379–410% with five Pods | 3 → 5 |
| from 20:12:53 | low | 3–5% once the high load has left the metrics | 5 → 2 |

`kubectl get hpa -n r5czwz` at the turning points:

```text
TIME      NAME         REFERENCE                   TARGETS       MINPODS   MAXPODS   REPLICAS   AGE
20:05:30  python-hpa   Deployment/python-backend   cpu: 9%/50%   2         5         2          3m12s
20:06:50  python-hpa   Deployment/python-backend   cpu: 57%/50%   2         5         2          4m32s
20:07:10  python-hpa   Deployment/python-backend   cpu: 57%/50%   2         5         3          4m52s
20:10:52  python-hpa   Deployment/python-backend   cpu: 423%/50%   2         5         3          8m34s
20:11:12  python-hpa   Deployment/python-backend   cpu: 423%/50%   2         5         5          8m54s
20:12:53  python-hpa   Deployment/python-backend   cpu: 410%/50%   2         5         5          10m
20:14:54  python-hpa   Deployment/python-backend   cpu: 4%/50%   2         5         5          12m
20:19:35  python-hpa   Deployment/python-backend   cpu: 4%/50%   2         5         5          17m
20:19:55  python-hpa   Deployment/python-backend   cpu: 4%/50%   2         5         2          17m
```

Scaling events from `kubectl describe hpa python-hpa -n r5czwz`:

```text
  Normal   SuccessfulRescale             13m                horizontal-pod-autoscaler  New size: 3; reason: cpu resource utilization (percentage of request) above target
  Normal   SuccessfulRescale             9m48s              horizontal-pod-autoscaler  New size: 5; reason: cpu resource utilization (percentage of request) above target
  Normal   SuccessfulRescale             63s                horizontal-pod-autoscaler  New size: 2; reason: All metrics below target
```

Under high load the utilization stays far above the target, but the replica count
does not exceed the maximum of five. The return to two replicas came about seven
minutes after the load was reduced: the metrics first had to drop, then the
300-second stabilization window had to pass.

### Pod recovery

Python backend. The second replica served all requests while the Pod was replaced:

```text
$ kubectl get pods -n r5czwz -l app=python-backend
NAME                              READY   STATUS    RESTARTS   AGE
python-backend-84f468fc85-hbcpf   1/1     Running   0          38m
python-backend-84f468fc85-nlqfs   1/1     Running   0          43m

$ kubectl delete pod python-backend-84f468fc85-hbcpf -n r5czwz --wait=false
pod "python-backend-84f468fc85-hbcpf" deleted from r5czwz namespace

20:45:28 frontend /api/info: 200
20:45:29 frontend /api/info: 200
20:45:31 frontend /api/info: 200
20:45:32 frontend /api/info: 200
20:45:33 frontend /api/info: 200
20:45:34 frontend /api/info: 200
20:45:35 frontend /api/info: 200
20:45:36 frontend /api/info: 200
20:45:37 frontend /api/info: 200
20:45:38 frontend /api/info: 200
20:45:39 frontend /api/info: 200
20:45:40 frontend /api/info: 200
20:45:41 frontend /api/info: 200
20:45:42 frontend /api/info: 200
20:45:43 frontend /api/info: 200

$ kubectl get pods -n r5czwz -l app=python-backend
NAME                              READY   STATUS    RESTARTS   AGE
python-backend-84f468fc85-9drhm   1/1     Running   0          16s
python-backend-84f468fc85-nlqfs   1/1     Running   0          43m

$ kubectl get hpa -n r5czwz
NAME         REFERENCE                   TARGETS        MINPODS   MAXPODS   REPLICAS   AGE
python-hpa   Deployment/python-backend   cpu: 11%/50%   2         5         2          43m
```

Nginx frontend. `000` means no connection: the single replica was missing for about
two seconds:

```text
$ kubectl get pods -n r5czwz -l app=nginx-frontend
NAME                              READY   STATUS    RESTARTS   AGE
nginx-frontend-79bcbb84d4-zm4hf   1/1     Running   0          43m

$ kubectl delete pod -l app=nginx-frontend -n r5czwz --wait=false
pod "nginx-frontend-79bcbb84d4-zm4hf" deleted from r5czwz namespace

20:45:44 frontend /: 000
20:45:45 frontend /: 000
20:45:46 frontend /: 200
20:45:47 frontend /: 200
20:45:48 frontend /: 200
20:45:49 frontend /: 200
20:45:50 frontend /: 200
20:45:51 frontend /: 200
20:45:52 frontend /: 200
20:45:53 frontend /: 200
20:45:54 frontend /: 200
20:45:55 frontend /: 200
20:45:56 frontend /: 200
20:45:57 frontend /: 200
20:45:58 frontend /: 200

$ kubectl get pods -n r5czwz -l app=nginx-frontend
NAME                              READY   STATUS    RESTARTS   AGE
nginx-frontend-79bcbb84d4-zfzcs   1/1     Running   0          15s
```

### Configuration and application updates

Changing the HTML page in the Nginx ConfigMap:

```text
before:   <p>Page version: 1</p>
$ ./deploy.sh -f experiments/low.yaml
REVISION: 5
Release "webapp" has been upgraded. Happy Helming!
STATUS: deployed

after:    <p>Page version: 2</p>
```

Rolling update from image 1.0 to 2.0, with continuous requests through Nginx:

```text
before: {"application":"Kubernetes homework","message":"Hello from Python!"} {"hostname":"python-backend-84f468fc85-nlqfs","version":"1.0"}
$ ./deploy.sh -f experiments/low.yaml --set python.image.tag=2.0
REVISION: 6
Release "webapp" has been upgraded. Happy Helming!
STATUS: deployed

$ kubectl rollout status deployment/python-backend -n r5czwz
deployment "python-backend" successfully rolled out

after:  {"application":"Kubernetes homework","message":"Hello from Python v2!"} {"hostname":"python-backend-7b5d59f674-7r2sr","version":"2.0"}

responses during the update:
     40 {"application":"Kubernetes homework","message":"Hello from Python v2!"} HTTP 200
     27 {"application":"Kubernetes homework","message":"Hello from Python!"} HTTP 200

$ kubectl get replicaset -n r5czwz -l app=python-backend
NAME                        DESIRED   CURRENT   READY   AGE
python-backend-7b5d59f674   2         2         2       20s
python-backend-84f468fc85   0         0         0       44m

Events:
  Type    Reason             Age   From                   Message
  ----    ------             ----  ----                   -------
  Normal  ScalingReplicaSet  44m   deployment-controller  Scaled up replica set python-backend-84f468fc85 from 0 to 2
  Normal  ScalingReplicaSet  39m   deployment-controller  Scaled up replica set python-backend-84f468fc85 from 2 to 3
  Normal  ScalingReplicaSet  35m   deployment-controller  Scaled up replica set python-backend-84f468fc85 from 3 to 5
  Normal  ScalingReplicaSet  26m   deployment-controller  Scaled down replica set python-backend-84f468fc85 from 5 to 2
  Normal  ScalingReplicaSet  20s   deployment-controller  Scaled up replica set python-backend-7b5d59f674 from 0 to 1
  Normal  ScalingReplicaSet  16s   deployment-controller  Scaled down replica set python-backend-84f468fc85 from 2 to 1
  Normal  ScalingReplicaSet  16s   deployment-controller  Scaled up replica set python-backend-7b5d59f674 from 1 to 2
  Normal  ScalingReplicaSet  10s   deployment-controller  Scaled down replica set python-backend-84f468fc85 from 1 to 0
```

Load-generator configuration from the ConfigMap, as seen by the restarted Pod:

```text
$ kubectl get configmap load-generator-config -n r5czwz -o jsonpath={.data}
{"BACKEND_URL":"http://python-backend:31853","COMPUTE_DURATION":"1","CONCURRENT_REQUESTS":"1","REQUEST_INTERVAL":"30"}
$ kubectl logs deployment/python-load-generator -n r5czwz --tail=3
2026-12-17 20:46:06,656 INFO starting load generator url=http://python-backend:31853/api/compute interval=30.0s duration=1.0s concurrency=1
2026-12-17 20:46:07,675 INFO OK status=200 backend=python-backend-84f468fc85-9drhm execution_time=1.01 total=1.02s
```

Its effect on CPU consumption and on the HPA is shown in [HPA scaling](#hpa-scaling).

### Helm uninstall

All resources of the release are gone. The namespace remains, with only the
`kube-root-ca.crt` ConfigMap that Kubernetes creates in every namespace:

```text
$ helm uninstall webapp -n r5czwz
release "webapp" uninstalled

$ kubectl get all,hpa,configmap -n r5czwz
NAME                         DATA   AGE
configmap/kube-root-ca.crt   1      44m

$ kubectl get namespace r5czwz
NAME     STATUS   AGE
r5czwz   Active   44m
```

Installing again with the same script:

```text
$ ./deploy.sh -f experiments/low.yaml
REVISION: 1
Release "webapp" does not exist. Installing it now.
STATUS: deployed

$ kubectl get pods -n r5czwz
NAME                                     READY   STATUS    RESTARTS   AGE
nginx-frontend-6d679c98f5-hp6f2          1/1     Running   0          6s
python-backend-84f468fc85-2lcst          1/1     Running   0          6s
python-backend-84f468fc85-rhd8m          1/1     Running   0          6s
python-load-generator-686989c8cd-5np9q   1/1     Running   0          6s

message: {"application":"Kubernetes homework","message":"Hello from Python!"}
```
