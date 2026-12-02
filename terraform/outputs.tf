output "namespace" {
  description = "Namespace to apply the app manifests (k8s/) into."
  value       = kubernetes_namespace.bookmycut.metadata[0].name
}

output "db_host" {
  description = "In-cluster DNS name of PostgreSQL; goes into the app ConfigMap as DB_HOST."
  value       = "${kubernetes_service.postgres.metadata[0].name}.${kubernetes_namespace.bookmycut.metadata[0].name}.svc.cluster.local"
}

output "db_secret_name" {
  description = "Secret the app Deployment reads DB_USER and DB_PASSWORD from."
  value       = kubernetes_secret.db.metadata[0].name
}

output "db_password" {
  description = "Database password, for psql access when debugging (terraform output -raw db_password)."
  value       = random_password.db.result
  sensitive   = true
}
