# Cluster Kubernetes managé chez Infomaniak (plan de contrôle chez eux, nœuds chez nous) et deux pools :
# « system » pour la plateforme, « inference » pour les modèles, pour qu'ils ne se gênent pas.
# Le plan échoue avant d'agir s'il peut dépasser les quotas du projet. Kubeconfig écrit dans ~/.kube en 600.

terraform {
  required_version = ">= 1.8.0"

  required_providers {
    infomaniak = {
      source  = "Infomaniak/infomaniak"
      version = "~> 1.4"
    }
    # uniquement pour écrire le kubeconfig en 600
    local = {
      source  = "hashicorp/local"
      version = "~> 2.5"
    }
  }
}

provider "infomaniak" {
  host = var.infomaniak_host
  # Jeton lu dans INFOMANIAK_TOKEN, jamais écrit dans un fichier.
}

locals {
  # nodes_on = false supprime les nœuds ; le cluster reste et ne coûte rien.
  active_pools = var.nodes_on ? var.pools : {}

  # La taille se lit dans le nom du flavor : a4-ram16-disk50-perf1 = 4 vCPU, 16 Go.
  pool_vcpu = { for k, p in local.active_pools : k => tonumber(regex("^a([0-9]+)-", p.flavor)[0]) }
  pool_ram  = { for k, p in local.active_pools : k => tonumber(regex("-ram([0-9]+)-", p.flavor)[0]) }

  # Pire cas, autoscaling au plafond. concat([0], ...) parce que sum() refuse une liste vide.
  max_vcpu  = sum(concat([0], [for k, p in local.active_pools : p.max * local.pool_vcpu[k]]))
  max_ram   = sum(concat([0], [for k, p in local.active_pools : p.max * local.pool_ram[k]]))
  max_nodes = sum(concat([0], [for k, p in local.active_pools : p.max]))
}

resource "infomaniak_kaas" "cluster" {
  public_cloud_id         = var.public_cloud_id
  public_cloud_project_id = var.public_cloud_project_id
  name                    = var.cluster_name
  pack_name               = var.pack_name
  kubernetes_version      = var.kubernetes_version
  region                  = var.region

  # Filtre IP de l'API Kubernetes. Vide au premier apply, posé une fois les nœuds Ready (voir le README).
  apiserver = length(var.api_allowed_cidrs) > 0 ? {
    ip_filters = var.api_allowed_cidrs
  } : null

  # Quotas du projet, vérifiés au plan plutôt que découverts à la création.
  lifecycle {
    precondition {
      condition     = local.max_vcpu <= var.quota_vcpu
      error_message = "Les pools, au maximum, demandent ${local.max_vcpu} vCPU : le quota du projet est de ${var.quota_vcpu}."
    }
    precondition {
      condition     = local.max_ram <= var.quota_ram_gb
      error_message = "Les pools, au maximum, demandent ${local.max_ram} Go de RAM : le quota du projet est de ${var.quota_ram_gb}."
    }
    precondition {
      condition     = local.max_nodes <= var.quota_instances
      error_message = "Les pools, au maximum, demandent ${local.max_nodes} nœuds : le quota du projet est de ${var.quota_instances}."
    }
  }
}

# Un pool par entrée active de var.pools. min = max fixe sa taille (system : 2) ; min < max laisse l'autoscaler de
# l'hébergeur ajouter un nœud quand un pod ne trouve pas de place (inference : 1 à 2).
resource "infomaniak_kaas_instance_pool" "pool" {
  for_each = local.active_pools

  public_cloud_id         = var.public_cloud_id
  public_cloud_project_id = var.public_cloud_project_id
  kaas_id                 = infomaniak_kaas.cluster.id

  name              = each.key
  flavor_name       = each.value.flavor
  availability_zone = var.availability_zone
  min_instances     = each.value.min
  max_instances     = each.value.max

  # Étiquette visée par les nodeSelector. L'API exige une clé préfixée : « workload » seul a été refusé au premier déploiement.
  labels = {
    (var.label_key) = each.key
  }
}

# Hors du dossier du projet, pour qu'il ne finisse pas dans un commit.
resource "local_sensitive_file" "kubeconfig" {
  count = var.write_kubeconfig ? 1 : 0

  content         = infomaniak_kaas.cluster.kubeconfig
  filename        = pathexpand("~/.kube/${var.cluster_name}.yaml")
  file_permission = "0600"
}
