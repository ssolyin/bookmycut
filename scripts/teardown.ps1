# Tears BookMyCut down completely and saves the destroy output as evidence.
#
# Why more than `terraform destroy`: minikube's hostPath provisioner leaves the
# PostgreSQL files on the node, keeps the old PersistentVolume as "Released", and
# reuses the same directory (namespace/claim-name) for the next volume. A later
# apply then starts PostgreSQL on the OLD data with the OLD password while the
# Secret holds a newly generated one, and every app pod stays un-Ready.
param(
    [string]$Cluster = "bookmycut",
    [string]$Namespace = "bookmycut",
    [switch]$DeleteCluster
)
$ErrorActionPreference = "Stop"
$root = Join-Path $PSScriptRoot ".."
$env:TF_CLI_ARGS = "-no-color"

kubectl delete -k (Join-Path $root "k8s") --ignore-not-found
terraform -chdir=(Join-Path $root "terraform") destroy -auto-approve -input=false 2>&1 |
    Tee-Object (Join-Path $root "docs\evidence\terraform-destroy.txt")

# Released volumes that belonged to this namespace
kubectl get pv -o json | ConvertFrom-Json | Select-Object -ExpandProperty items |
    Where-Object { $_.spec.claimRef.namespace -eq $Namespace } |
    ForEach-Object { kubectl delete pv $_.metadata.name }

# Leftover files on every node
foreach ($node in (kubectl get nodes -o jsonpath="{.items[*].metadata.name}") -split " ") {
    minikube ssh -p $Cluster -n $node -- "sudo rm -rf /tmp/hostpath-provisioner/$Namespace"
}

if ($DeleteCluster) { minikube delete -p $Cluster }
Write-Host "Teardown complete." -ForegroundColor Green
