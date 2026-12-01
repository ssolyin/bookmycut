# Creates the local 3-node minikube cluster BookMyCut runs on.
# Terraform then manages everything inside it (see terraform/).
# The cluster itself is not created by Terraform: there is no official minikube
# provider, and a community one would add risk without adding anything to learn.
param(
    [string]$Cluster = "bookmycut",
    [int]$Nodes = 3,
    [int]$CpusPerNode = 2,
    [string]$MemoryPerNode = "2048"
)
$ErrorActionPreference = "Stop"

minikube start -p $Cluster --driver=docker --nodes=$Nodes `
    --cpus=$CpusPerNode --memory=$MemoryPerNode --kubernetes-version=stable
minikube addons enable metrics-server -p $Cluster

kubectl config use-context $Cluster
kubectl get nodes -o wide
