# Rolling update (and optional rollback) under live traffic.
#
# Starts the same in-cluster probe as failover-demo.ps1 (a request every 100 ms),
# then either applies k8s/ (deploy whatever newTag pins) or runs `rollout undo`,
# and reports failed requests and the longest gap. Evidence goes to docs/evidence/.
param(
    [ValidateSet("apply", "undo")]
    [string]$Action = "apply",
    [string]$Namespace = "bookmycut"
)
$ErrorActionPreference = "Stop"
$ns = @("-n", $Namespace)
function Stamp($text) { Write-Host ("[{0}] {1}" -f (Get-Date -Format "HH:mm:ss.fff"), $text) -ForegroundColor Cyan }

$before = kubectl get deployment bookmycut @ns -o jsonpath="{.spec.template.spec.containers[0].image}"
$probeManifest = @"
apiVersion: v1
kind: Pod
metadata:
  name: probe
  namespace: $Namespace
spec:
  restartPolicy: Never
  nodeSelector:
    bookmycut/role: database
  containers:
    - name: probe
      image: $before
      command: ["python", "-u", "-c"]
      args:
        - |
          import time, urllib.request, datetime
          URL = "http://bookmycut.$Namespace.svc.cluster.local/healthz"
          while True:
              t = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")
              try:
                  with urllib.request.urlopen(URL, timeout=1) as r:
                      print(t, r.status, r.headers.get("X-Served-By"))
              except Exception as e:
                  print(t, "ERR", type(e).__name__)
              time.sleep(0.1)
"@
kubectl delete pod probe @ns --ignore-not-found --wait=true | Out-Null
$probeManifest | kubectl apply -f - | Out-Null
kubectl wait pod/probe @ns --for=condition=Ready --timeout=60s | Out-Null
Start-Sleep 5

Stamp "Before: $before"
if ($Action -eq "apply") {
    Stamp "kubectl apply -k k8s"
    kubectl apply -k (Join-Path $PSScriptRoot "..\k8s")
} else {
    Stamp "kubectl rollout undo"
    kubectl rollout undo deployment/bookmycut @ns
}
kubectl rollout status deployment/bookmycut @ns --timeout=180s
Start-Sleep 5
$after = kubectl get deployment bookmycut @ns -o jsonpath="{.spec.template.spec.containers[0].image}"
Stamp "After:  $after"
kubectl rollout history deployment/bookmycut @ns

$lines = kubectl logs probe @ns
kubectl delete pod probe @ns --wait=false | Out-Null
$rows = foreach ($l in $lines) { $p = $l -split " "; [pscustomobject]@{ Time = [datetime]$p[0]; Ok = ($p[1] -eq "200"); By = $p[2] } }
$ok = @($rows | Where-Object Ok)
$maxGap = 0
for ($i = 1; $i -lt $ok.Count; $i++) { $maxGap = [math]::Max($maxGap, ($ok[$i].Time - $ok[$i - 1].Time).TotalMilliseconds) }
$failed = @($rows | Where-Object { -not $_.Ok }).Count
$pods = ($ok | Select-Object -ExpandProperty By -Unique) -join ", "

$summary = @"
===== Rollout under traffic ($Action) =====
Image before            : $before
Image after             : $after
Requests sent           : $($rows.Count)  (every ~100 ms)
Failed requests         : $failed
Longest gap between OKs : $([math]::Round($maxGap)) ms
Pods that answered      : $pods
"@
Write-Host $summary -ForegroundColor Green
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$out = Join-Path $PSScriptRoot "..\docs\evidence"
$lines | Set-Content -Encoding utf8 (Join-Path $out "rollout-$Action-$stamp-probe.log")
$summary | Set-Content -Encoding utf8 (Join-Path $out "rollout-$Action-$stamp-summary.txt")
