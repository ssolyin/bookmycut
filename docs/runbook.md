# BookMyCut Runbook

Everything lives in namespace `bookmycut` on kube context `bookmycut`.

```powershell
kubectl config use-context bookmycut
```

## Deploy a new version

1. Merge to `main`. CI runs lint → test → build. When it is green it pushes
   `ghcr.io/ssolyin/bookmycut:<commit-sha>` (and `:latest`).
2. Pin that sha in `k8s/kustomization.yaml` (`newTag:`), commit it ("Deploy <sha>"),
   merge.
3. Apply and watch the rollout. `maxUnavailable: 0` keeps 3 pods serving throughout:

   ```powershell
   kubectl apply -k k8s
   kubectl -n bookmycut rollout status deployment/bookmycut --timeout=120s
   ```

4. Check: `kubectl -n bookmycut get pods -o wide` shows 3/3 Ready, one per node.
   The page footer shows which pod answered.

Infrastructure changes (database, Secret, namespace) go through Terraform instead:
`terraform -chdir=terraform plan`, review it, then `apply`.

## Roll back

The fast way, to the previous ReplicaSet (seconds, no rebuild):

```powershell
kubectl -n bookmycut rollout undo deployment/bookmycut
kubectl -n bookmycut rollout status deployment/bookmycut
kubectl -n bookmycut rollout history deployment/bookmycut   # see what you're on
```

Then make git match the cluster again: `git revert` the "Deploy <sha>" commit, so
the next `kubectl apply -k k8s` doesn't roll the bad version forward again.

A rollout that never becomes Ready leaves the old pods serving (readiness gate plus
`maxUnavailable: 0`), so a broken image does not take the shop down. It just stalls.
Undo it the same way.

## When it stops working: the first three things to check

### 1. Are the pods Ready, and why not?

```powershell
kubectl -n bookmycut get pods -o wide
kubectl -n bookmycut describe pod <pod>      # Events at the bottom
```

| You see | Likely cause |
|---|---|
| `ImagePullBackOff` | Tag does not exist on GHCR, or the package is private |
| `CrashLoopBackOff` | App fails at start. Read the logs (step 2) |
| `Running` but `0/1` Ready | `/readyz` fails, usually the database (step 3) |
| `Pending` | No node fits. Check `describe` for resources or the spread constraint |

### 2. What do the logs say?

```powershell
kubectl -n bookmycut logs deployment/bookmycut --all-containers --prefix --tail=100
kubectl -n bookmycut logs <pod> --previous     # the crashed container
```

Every log line carries `pod=<name>`. Booking and cancellation are logged with the
appointment id.

### 3. Is the database up and reachable?

```powershell
kubectl -n bookmycut get pods -l app.kubernetes.io/name=postgres -o wide
kubectl -n bookmycut logs statefulset/postgres --tail=50
kubectl -n bookmycut exec -it postgres-0 -- psql -U bookmycut -c "select count(*) from appointments;"
kubectl -n bookmycut get endpoints bookmycut postgres
```

PostgreSQL is a single replica pinned to the node labelled `bookmycut/role=database`.
If that node is down, every app pod goes un-Ready **by design** (liveness stays green,
so they are not restarted). Bring the node back with `minikube node start <node> -p bookmycut`.

## Useful one-liners

```powershell
kubectl -n bookmycut top pods                       # actual CPU/memory vs requests
kubectl -n bookmycut get events --sort-by=.lastTimestamp | Select-Object -Last 20
minikube service bookmycut -n bookmycut -p bookmycut --url
```
