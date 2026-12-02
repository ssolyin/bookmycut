variable "kubeconfig_path" {
  description = "Path to the kubeconfig that holds the cluster context."
  type        = string
  default     = "~/.kube/config"
}

variable "kube_context" {
  description = "kubectl context of the target cluster (minikube profile name)."
  type        = string
  default     = "bookmycut"
}

variable "namespace" {
  description = "Namespace that holds every BookMyCut resource."
  type        = string
  default     = "bookmycut"
}

variable "environment" {
  description = "Environment label put on every resource (local, staging, prod...)."
  type        = string
  default     = "local"
}

variable "database_node" {
  description = "Node that runs PostgreSQL. Pinned so its hostPath volume and data stay on one node."
  type        = string
  default     = "bookmycut-m03"
}

variable "db_name" {
  type    = string
  default = "bookmycut"
}

variable "db_user" {
  type    = string
  default = "bookmycut"
}

variable "postgres_image" {
  type    = string
  default = "postgres:16-alpine"
}

variable "db_storage_size" {
  description = "Size of the PostgreSQL volume. 1 GiB holds millions of appointment rows."
  type        = string
  default     = "1Gi"
}
