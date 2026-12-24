# Format de `projet.toml`

L'assistant écrit ce fichier ; vous pouvez aussi le modifier. Une clé inconnue ou une valeur impossible est refusée avec une explication.

## `[projet]`

| Clé | Défaut | Rôle |
|---|---|---|
| `nom` | `""` | nom du projet |
| `type` | `"autonome"` | `autonome` ou `cluster` |
| `version_pve` | `"9.3-1"` | version de l'ISO officielle |
| `site` | `"SITE1"` | code du site, pour nommer les VLAN |
| `domaine` | `"lan"` | domaine DNS |

## `[systeme]`

| Clé | Défaut | Rôle |
|---|---|---|
| `clavier` | `"fr"` | de, de-ch, dk, en-gb, en-us, es, fi, fr, fr-be, fr-ca, fr-ch, hu, is, it, jp, lt, mk, nl, no, pl, pt, pt-br, se, si, tr |
| `pays` | `"fr"` | code à deux lettres |
| `fuseau` | `"Europe/Paris"` | fuseau horaire |
| `email` | `""` | adresse de l'administrateur |
| `mot_de_passe_hash` | `""` | empreinte du mot de passe root (`openssl passwd -6`) |
| `cles_ssh` | `[]` | clés publiques autorisées |
| `fin` | `"reboot"` | `reboot` ou `power-off` |
| `depot` | `"no-subscription"` | `no-subscription` ou `enterprise` |
| `mises_a_jour` | `true` | mettre à jour pendant la post-installation |

## `[reseau]`

| Clé | Défaut | Rôle |
|---|---|---|
| `mode` | `"fixe"` | `fixe` ou `dhcp` |
| `passerelle` | `""` |  |
| `dns` | `[]` | une à trois adresses |
| `vlan_admin` | `0` | VLAN d'administration, 0 = sans étiquette |
| `agregation` | `"aucune"` | aucune, active-backup, 802.3ad, balance-xor, balance-rr, broadcast, balance-tlb, balance-alb |
| `hachage` | `"layer3+4"` | layer2, layer2+3, layer3+4 |
| `second_pont` | `false` | créer vmbr1 sur `cartes2` |
| `second_agregation` | `"aucune"` | comme `agregation` |
| `second_mtu` | `1500` | MTU de vmbr1 |

## `[nomenclature]`

| Clé | Défaut | Rôle |
|---|---|---|
| `modele` | `"{site}-{role}-{id}"` | nom des VLAN ; `{site}`, `{role}`, `{id}` |

## `[disques]`

| Clé | Défaut | Rôle |
|---|---|---|
| `fs` | `"ext4"` | ext4, xfs, zfs, btrfs |
| `raid` | `""` | zfs : raid0, raid1, raid10, raidz-1, raidz-2, raidz-3 ; btrfs : raid0, raid1, raid10 |
| `hdsize` | `0` | Gio utilisés, 0 = tout |
| `swapsize` | `-1` | Gio, -1 = automatique (ext4, xfs) |
| `maxroot` | `0` | Gio, 0 = automatique (ext4, xfs) |
| `maxvz` | `-1` | Gio du volume des VM, -1 = tout, 0 = aucun (ext4, xfs) |
| `minfree` | `0` | Gio laissés libres dans LVM |
| `ashift` | `12` | ZFS |
| `arc_max` | `0` | cache ZFS en Mio, 0 = automatique |
| `compress` | `"on"` | zfs, btrfs |

## `[donnees]`

| Clé | Défaut | Rôle |
|---|---|---|
| `type` | `"aucun"` | aucun, zfs, lvmthin, ext4, xfs |
| `nom` | `"donnees"` | nom du stockage |
| `raid` | `"single"` | zfs : single, mirror, raid10, raidz, raidz2, raidz3 |

## `[cluster]`

| Clé | Défaut | Rôle |
|---|---|---|
| `nom` | `""` | 15 caractères au plus |
| `qdevice` | `""` | adresse IP, vide = aucun |

## `[ceph]`

| Clé | Défaut | Rôle |
|---|---|---|
| `actif` | `false` |  |
| `version` | `""` | tentacle ou squid, vide = conseillée |
| `pool` | `"vm-ceph"` | pool RBD |
| `taille` | `3` | nombre de copies |
| `taille_min` | `2` | copies minimales pour écrire |
| `cephfs` | `false` | créer un CephFS |

## `[ha]`

| Clé | Défaut | Rôle |
|---|---|---|
| `politique` | `"conditional"` | conditional, migrate, failover, freeze |

## `[sauvegarde]`

| Clé | Défaut | Rôle |
|---|---|---|
| `actif` | `false` |  |
| `id` | `"pbs"` | nom du stockage |
| `serveur` | `""` |  |
| `port` | `8007` |  |
| `datastore` | `""` |  |
| `utilisateur` | `""` | `nom@pbs` ou `nom@pbs!jeton` |
| `empreinte` | `""` | SHA-256 du certificat |
| `espace` | `""` | espace de noms (namespace) |
| `horaire` | `"02:00"` | format des planifications Proxmox |
| `conservation` | `"keep-daily=7,keep-weekly=4,keep-monthly=6"` | format `prune-backups` |

## `[[noeuds]]`, un bloc par serveur

| Clé | Rôle |
|---|---|
| `nom` | nom d'hôte |
| `ip` | adresse avec masque, ex. `192.168.1.11/24` |
| `cartes` | cartes de vmbr0 : adresses MAC, ou `["*"]` pour la première |
| `cartes2` | cartes de vmbr1 : adresses MAC |
| `disques` | disques système, **effacés à l'installation** : `["sda"]`, `["serie:S4EW..."]` ou `["modele:Samsung*"]` |
| `donnees` | disques de données : nom ou `serie:...` |
| `osd`, `osd_db` | disques Ceph, et disque rapide facultatif pour leur base |
| `abonnement` | clé d'abonnement Proxmox (ISO 9.2 ou plus) |
| `adresses` | adresses choisies dans certains VLAN, ex. `{ "30" = "10.10.30.99/24" }` |

Sans inventaire du matériel, deux disques système au plus peuvent être désignés par numéro de série.

## `[[vlans]]`

| Clé | Rôle |
|---|---|
| `id` | 2 à 4094 ; 0 = sans étiquette, sur vmbr1 seulement |
| `role` | admin, cluster, ceph-public, ceph-interne, stockage, migration, sauvegarde, vm |
| `reseau` | ex. `10.10.50.0/24` ; chaque nœud y prend le même numéro que dans le réseau d'administration |
| `pont` | `vmbr0` (défaut) ou `vmbr1` |
| `nom` | remplace le nom fait par la nomenclature |

## `[[stockages]]`

| `type` | Clés obligatoires | Facultatives |
|---|---|---|
| `nfs` | `id`, `serveur`, `export` | `contenu`, `options` |
| `cifs` | `id`, `serveur`, `partage`, `utilisateur` | `contenu`, `options` |
| `iscsi` | `id`, `portail`, `cible` | `lvm` (true : LVM partagé `<id>-lvm` sur l'unique LUN) |
| `san-lvm` | `id`, `vg` | |

## `[[ha_ressources]]` et `[[replications]]`

```toml
[[ha_ressources]]
ressource = "vm:100"
noeuds = ["pve01", "pve02"]     # facultatif, nœuds préférés

[[replications]]                # demande ZFS sur les nœuds
id = 100
cible = "pve02"
horaire = "*/15"
```
