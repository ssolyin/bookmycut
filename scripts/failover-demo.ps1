# Failover demonstration for BookMyCut.
#
# 1. Starts a "probe" pod on the database node that calls the bookmycut Service
#    every 100 ms and logs timestamp, status and which pod answered.
# 2. Drains (default) or stops a node that runs an app replica.
# 3. Reads the probe log and reports failed requests and the longest gap
#    between two successful responses.
#
# The probe runs inside the cluster on purpose: `kubectl port-forward` pins to
# one pod and would not show the Service failing over at all.
param(
    [ValidateSet("drain", "stop", "delete-pod")]
    [string]$Mode = "drain",
    [string]$Cluster = "bookmycut",
    [string]$Namespace = "bookmycut",
    [int]$BaselineSeconds = 10,
    [int]$AfterSeconds = 30,
    [switch]$Restore
)
$ErrorActionPreference = "Stop"
$ns = @("-n", $Namespace)

function Stamp($text) { Write-Host ("[{0}] {1}" -f (Get-Date -Format "HH:mm:ss.fff"), $text) -ForegroundColor Cyan }

$image = kubectl get deployment bookmycut @ns -o jsonpath="{.spec.template.spec.containers[0].image}"
$dbNode = kubectl get nodes -l bookmycut/role=database -o jsonpath="{.items[0].metadata.name}"

# The probe is a plain Pod manifest piped to kubectl: passing JSON/multi-line
# arguments to native programs from Windows PowerShell 5.1 mangles the quotes.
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
      image: $image
      imagePullPolicy: IfNotPresent
      command: ["python", "-u", "-c"]
      args:
        - |
          import time, urllib.request, datetime
          URL = "http://bookmycut.$Namespace.svc.cluster.local/healthz"
          while True:
              t = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")
              start = time.monotonic()
              try:
                  with urllib.request.urlopen(URL, timeout=1) as r:
                      print(t, r.status, r.headers.get("X-Served-By"), f"{(time.monotonic()-start)*1000:.0f}ms")
              except Exception as e:
                  print(t, "ERR", type(e).__name__, f"{(time.monotonic()-start)*1000:.0f}ms")
              time.sleep(0.1)
"@

kubectl delete pod probe @ns --ignore-not-found --wait=true | Out-Null
Stamp "Starting probe pod on $dbNode (image $image)"
$probeManifest | kubectl apply -f - | Out-Null
kubectl wait pod/probe @ns --for=condition=Ready --timeout=60s | Out-Null
if ($LASTEXITCODE -ne 0) { throw "probe pod did not become Ready" }

Write-Host "`nReplicas before:"
kubectl get pods @ns -l app.kubernetes.io/name=bookmycut -o wide
Stamp "Baseline traffic for $BaselineSeconds s"
Start-Sleep $BaselineSeconds

# Victim: a node running an app replica, but not the database node.
$victimPod = kubectl get pods @ns -l app.kubernetes.io/name=bookmycut -o json | ConvertFrom-Json |
    Select-Object -ExpandProperty items | Where-Object { $_.spec.nodeName -ne $dbNode } |
    Sort-Object { $_.spec.nodeName } -Descending | Select-Object -First 1
$victimNode = $victimPod.spec.nodeName

$failStart = Get-Date
switch ($Mode) {
    "drain" {
        Stamp "DRAINING node $victimNode"
        kubectl drain $victimNode --ignore-daemonsets --delete-emptydir-data --timeout=120s
    }
    "stop" {
        Stamp "STOPPING node $victimNode (simulated machine failure)"
        minikube node stop ($victimNode -replace "^$Cluster-", "") -p $Cluster
    }
    "delete-pod" {
        Stamp "DELETING pod $($victimPod.metadata.name)"
        kubectl delete pod $victimPod.metadata.name @ns --wait=false
    }
}
Stamp "Disruption issued; watching for $AfterSeconds s"
Start-Sleep $AfterSeconds

Write-Host "`nReplicas after:"
kubectl get pods @ns -l app.kubernetes.io/name=bookmycut -o wide

# ---- analyse the probe log
$lines = kubectl logs probe @ns
$rows = foreach ($l in $lines) {
    $p = $l -split " "
    [pscustomobject]@{ Time = [datetime]$p[0]; Ok = ($p[1] -eq "200"); By = $p[2] }
}
$after = $rows | Where-Object { $_.Time -ge $failStart.AddSeconds(-1) }
$ok = @($rows | Where-Object Ok)
$maxGap = 0; $gapAt = $null
for ($i = 1; $i -lt $ok.Count; $i++) {
    $g = ($ok[$i].Time - $ok[$i - 1].Time).TotalMilliseconds
    if ($g -gt $maxGap) { $maxGap = $g; $gapAt = $ok[$i - 1].Time }
}
$failed = @($rows | Where-Object { -not $_.Ok })

$summary = @"

===== Failover result ($Mode $victimNode) =====
Requests sent           : $($rows.Count)  (every ~100 ms)
Failed requests         : $($failed.Count)
Longest gap between OKs : $([math]::Round($maxGap)) ms  (starting $($gapAt.ToString('HH:mm:ss.fff')))
Normal interval is ~100-120 ms, so the outage seen by users is about the
longest gap minus 100 ms.
Answered by, after the disruption:
"@
Write-Host $summary -ForegroundColor Green
$after | Where-Object Ok | Group-Object By | Select-Object Name, Count | Format-Table -AutoSize

$outDir = Join-Path $PSScriptRoot "..\docs\evidence"
New-Item -ItemType Directory -Force $outDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$lines | Set-Content -Encoding utf8 (Join-Path $outDir "failover-$Mode-$stamp-probe.log")
$summary | Set-Content -Encoding utf8 (Join-Path $outDir "failover-$Mode-$stamp-summary.txt")
Stamp "Probe log saved to docs/evidence/failover-$Mode-$stamp-probe.log"

kubectl delete pod probe @ns --wait=false | Out-Null

if ($Restore) {
    if ($Mode -eq "stop") { minikube node start ($victimNode -replace "^$Cluster-", "") -p $Cluster }
    if ($Mode -ne "delete-pod") { kubectl uncordon $victimNode }
    Stamp "Restored $victimNode"
}
