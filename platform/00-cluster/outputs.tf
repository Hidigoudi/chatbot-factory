output "cluster_id" {
  description = "Identifiant du cluster (kaas_id)."
  value       = infomaniak_kaas.cluster.id
}

output "kubeconfig_fichier" {
  description = "Où se trouve le kubeconfig."
  value       = var.write_kubeconfig ? pathexpand("~/.kube/${var.cluster_name}.yaml") : "non écrit (write_kubeconfig = false)"
}

output "capacite_maximale" {
  description = "Pire cas si l'autoscaling monte au plafond, à comparer aux quotas du projet."
  value = {
    noeuds = "${local.max_nodes} sur ${var.quota_instances}"
    vcpu   = "${local.max_vcpu} sur ${var.quota_vcpu}"
    ram_go = "${local.max_ram} sur ${var.quota_ram_gb}"
  }
}

output "rappel_budget" {
  description = "À lire."
  value       = "Les nœuds sont facturés tant qu'ils existent. Fini pour aujourd'hui ? Vous pouvez laisser tourner (CPU) ou : tofu destroy"
}

output "etat_noeuds" {
  description = "Les nœuds existent-ils (donc facturés) ?"
  value       = var.nodes_on ? "ACTIFS : les nœuds sont facturés" : "EN PAUSE : aucun nœud, rien n'est facturé (le plan de contrôle est gratuit)"
}

output "cle_etiquette" {
  description = "Clé de l'étiquette posée sur les nœuds (pour kubectl -L / -l)."
  value       = var.label_key
}
