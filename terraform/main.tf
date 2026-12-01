locals {
  labels = {
    "app.kubernetes.io/part-of"    = "bookmycut"
    "app.kubernetes.io/managed-by" = "terraform"
    "environment"                  = var.environment
  }
  db_labels = merge(local.labels, { "app.kubernetes.io/name" = "postgres" })
}

resource "kubernetes_namespace" "bookmycut" {
  metadata {
    name   = var.namespace
    labels = local.labels
  }
}

# ---------------------------------------------------------------- secret
# The password is generated here and only ever lives in Terraform state
# (gitignored) and in the cluster Secret. Nothing sensitive is in the code.
resource "random_password" "db" {
  length  = 24
  special = false
}

resource "kubernetes_secret" "db" {
  metadata {
    name      = "bookmycut-db"
    namespace = kubernetes_namespace.bookmycut.metadata[0].name
    labels    = local.labels
  }
  data = {
    DB_USER     = var.db_user
    DB_PASSWORD = random_password.db.result
  }
}

# ---------------------------------------------------------------- database node
# Label one node for the database so the app's failover demo can drain a
# different node without taking the (single) database down with it.
resource "kubernetes_labels" "database_node" {
  api_version = "v1"
  kind        = "Node"
  metadata {
    name = var.database_node
  }
  labels = {
    "bookmycut/role" = "database"
  }
}

# ---------------------------------------------------------------- postgres
resource "kubernetes_service" "postgres" {
  metadata {
    name      = "postgres"
    namespace = kubernetes_namespace.bookmycut.metadata[0].name
    labels    = local.db_labels
  }
  spec {
    selector = { "app.kubernetes.io/name" = "postgres" }
    port {
      name        = "postgres"
      port        = 5432
      target_port = 5432
    }
  }
}

resource "kubernetes_stateful_set" "postgres" {
  metadata {
    name      = "postgres"
    namespace = kubernetes_namespace.bookmycut.metadata[0].name
    labels    = local.db_labels
  }

  spec {
    service_name = kubernetes_service.postgres.metadata[0].name
    replicas     = 1

    selector {
      match_labels = { "app.kubernetes.io/name" = "postgres" }
    }

    template {
      metadata {
        labels = local.db_labels
      }
      spec {
        node_selector = { "bookmycut/role" = "database" }

        container {
          name  = "postgres"
          image = var.postgres_image

          port {
            container_port = 5432
          }

          env {
            name  = "POSTGRES_DB"
            value = var.db_name
          }
          env {
            name = "POSTGRES_USER"
            value_from {
              secret_key_ref {
                name = kubernetes_secret.db.metadata[0].name
                key  = "DB_USER"
              }
            }
          }
          env {
            name = "POSTGRES_PASSWORD"
            value_from {
              secret_key_ref {
                name = kubernetes_secret.db.metadata[0].name
                key  = "DB_PASSWORD"
              }
            }
          }
          env {
            name  = "PGDATA"
            value = "/var/lib/postgresql/data/pgdata"
          }

          readiness_probe {
            exec {
              command = ["sh", "-c", "pg_isready -U \"$POSTGRES_USER\" -d \"$POSTGRES_DB\""]
            }
            period_seconds    = 5
            failure_threshold = 3
          }
          liveness_probe {
            exec {
              command = ["sh", "-c", "pg_isready -U \"$POSTGRES_USER\" -d \"$POSTGRES_DB\""]
            }
            initial_delay_seconds = 20
            period_seconds        = 10
            failure_threshold     = 6
          }

          resources {
            requests = { cpu = "100m", memory = "128Mi" }
            limits   = { cpu = "500m", memory = "512Mi" }
          }

          volume_mount {
            name       = "data"
            mount_path = "/var/lib/postgresql/data"
          }
        }
      }
    }

    volume_claim_template {
      metadata {
        name = "data"
      }
      spec {
        access_modes = ["ReadWriteOnce"]
        resources {
          requests = { storage = var.db_storage_size }
        }
      }
    }
  }

  depends_on = [kubernetes_labels.database_node]
}
