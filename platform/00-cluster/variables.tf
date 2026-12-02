# Les ID du projet se lisent sur sa page dans le Manager.

variable "public_cloud_id" {
  description = "ID du Public Cloud (page du projet dans le Manager : « ID Public Cloud »)."
  type        = number
}

variable "public_cloud_project_id" {
  description = "ID du projet Public Cloud (page du projet : « ID Project »)."
  type        = number
}

variable "infomaniak_host" {
  description = "Adresse de l'API Infomaniak."
  type        = string
  default     = "https://api.infomaniak.com"
}

variable "cluster_name" {
  description = "Nom du cluster tel qu'il apparaît dans le Manager."
  type        = string
  default     = "tuto-inference"
}

variable "kubernetes_version" {
  description = "Version de Kubernetes. Le Manager proposait 1.37 (dernière) le 28/11."
  type        = string
  default     = "1.37"
}

variable "pack_name" {
  description = "Offre du plan de contrôle : « shared » (gratuit, sans SLA) ou une offre dédiée (payante, avec SLA)."
  type        = string
  default     = "shared"
}

variable "region" {
  description = "Région du cluster. À confirmer au premier apply (dc3-a ou dc4-a) : le Manager affichait « Data Center 3 » pour l'ancien cluster."
  type        = string
  default     = "dc4-a"
}

variable "availability_zone" {
  description = "Zone de disponibilité des nœuds (az-1, az-2 ou az-3)."
  type        = string
  default     = "az-1"
}

variable "pools" {
  description = <<-EOT
    Pools de nœuds. Le total, au maximum, doit tenir dans les quotas du projet (20 vCPU, 64 Go de RAM).
    - system    : la plateforme (GitOps, passerelle, supervision, passerelle LLM, interface de chat)
    - inference : les modèles. L'autoscaling démarre à min et plafonne à max.
    Par défaut, au pire cas : 2×4 + 2×4 = 16 vCPU et 2×8 + 2×16 = 48 Go, soit 4 vCPU et 16 Go de marge
    pour qu'une mise à jour progressive puisse démarrer un nœud de plus.
  EOT
  type = map(object({
    flavor = string
    min    = number
    max    = number
  }))
  default = {
    system = {
      flavor = "a4-ram8-disk50-perf1"
      min    = 2
      max    = 2
    }
    inference = {
      flavor = "a4-ram16-disk50-perf1"
      min    = 1
      max    = 2
    }
  }

  validation {
    condition     = alltrue([for p in var.pools : p.min >= 1 && p.max >= p.min])
    error_message = "Chaque pool doit avoir au moins 1 nœud, et max >= min."
  }
  validation {
    condition     = alltrue([for p in var.pools : can(regex("^a[0-9]+-ram[0-9]+-disk[0-9]+", p.flavor))])
    error_message = "Les flavors doivent suivre le schéma aN-ramM-diskK-perfX (ex. a4-ram8-disk50-perf1) : c'est lui que le garde-fou de quota lit."
  }
}

variable "quota_vcpu" {
  description = "Quota de vCPU du projet (niveau de ressources 1 : 20, relevé dans Horizon)."
  type        = number
  default     = 20
}

variable "quota_ram_gb" {
  description = "Quota de RAM du projet en Go (niveau 1 : 64)."
  type        = number
  default     = 64
}

variable "quota_instances" {
  description = "Quota d'instances du projet (niveau 1 : 10)."
  type        = number
  default     = 10
}

variable "api_allowed_cidrs" {
  description = "Adresses IPv4 autorisées à joindre l'API Kubernetes, en /32 (ex. [\"203.0.113.7/32\"]). Vide = pas de filtre. À remplir APRÈS que les nœuds sont prêts."
  type        = list(string)
  default     = []

  validation {
    condition     = alltrue([for c in var.api_allowed_cidrs : can(regex("^([0-9]{1,3}\\.){3}[0-9]{1,3}/(2[4-9]|3[0-2])$", c)) && can(cidrhost(c, 0))])
    error_message = "Chaque entrée doit être une adresse IPv4 en /32 (ou /24 à /31), par exemple 203.0.113.7/32. Obtenez la vôtre avec : curl -4 -s https://ifconfig.me"
  }
}

variable "write_kubeconfig" {
  description = "true = écrit le kubeconfig dans ~/.kube/<nom du cluster>.yaml, en droits 600."
  type        = bool
  default     = true
}

variable "nodes_on" {
  description = "true = les nœuds existent (et sont facturés). false = PAUSE : les nœuds sont supprimés, le cluster reste (plan de contrôle gratuit). Reprise : repasser à true."
  type        = bool
  default     = true
}

variable "label_key" {
  description = "Clé de l'étiquette posée sur les nœuds de chaque pool. L'API d'Infomaniak n'accepte QUE ces préfixes : node-role.kubernetes.io, le domaine node-restriction.kubernetes.io, ou le domaine custom.kaas.infomaniak.cloud (celui prévu pour vos étiquettes)."
  type        = string
  default     = "custom.kaas.infomaniak.cloud/workload"

  validation {
    condition     = can(regex("^(node-role\\.kubernetes\\.io|([a-z0-9-]+\\.)*node-restriction\\.kubernetes\\.io|([a-z0-9-]+\\.)*custom\\.kaas\\.infomaniak\\.cloud)/[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?$", var.label_key))
    error_message = "Préfixe refusé par l'API d'Infomaniak. Autorisés : node-role.kubernetes.io, node-restriction.kubernetes.io ou custom.kaas.infomaniak.cloud. Exemple : custom.kaas.infomaniak.cloud/workload"
  }
}
