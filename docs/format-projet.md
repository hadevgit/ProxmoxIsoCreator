# Format de `project.toml`

Les clés sont en anglais. Un fichier écrit avant la version 1.2, en français, reste lisible ; il passe à l'anglais au prochain enregistrement.

L'assistant écrit ce fichier ; vous pouvez aussi le modifier. Une clé inconnue ou une valeur impossible est refusée avec une explication.

## `[project]`

| Clé | Défaut | Rôle |
|---|---|---|
| `name` | `""` | nom du projet |
| `type` | `"standalone"` | `standalone` ou `cluster` |
| `pve_version` | `"9.3-1"` | version de l'ISO officielle |
| `site` | `"SITE1"` | code du site, pour nommer les VLAN |
| `domain` | `"lan"` | domaine DNS |

## `[system]`

| Clé | Défaut | Rôle |
|---|---|---|
| `keyboard` | `"fr"` | de, de-ch, dk, en-gb, en-us, es, fi, fr, fr-be, fr-ca, fr-ch, hu, is, it, jp, lt, mk, nl, no, pl, pt, pt-br, se, si, tr |
| `country` | `"fr"` | code à deux lettres |
| `timezone` | `"Europe/Paris"` | fuseau horaire |
| `email` | `""` | adresse de l'administrateur |
| `password_hash` | `""` | empreinte du mot de passe root (`openssl passwd -6`) |
| `ssh_keys` | `[]` | clés publiques autorisées |
| `when_done` | `"reboot"` | `reboot` ou `power-off` |
| `repository` | `"no-subscription"` | `no-subscription` ou `enterprise` |
| `updates` | `true` | mettre à jour pendant la post-installation |

## `[network]`

| Clé | Défaut | Rôle |
|---|---|---|
| `mode` | `"static"` | `static` ou `dhcp` |
| `gateway` | `""` |  |
| `dns` | `[]` | une à trois adresses |
| `admin_vlan` | `0` | VLAN d'administration, 0 = sans étiquette |
| `bond` | `"none"` | none, active-backup, 802.3ad, balance-xor, balance-rr, broadcast, balance-tlb, balance-alb |
| `hash_policy` | `"layer3+4"` | layer2, layer2+3, layer3+4 |
| `second_bridge` | `false` | créer vmbr1 sur `nics2` |
| `second_bond` | `"none"` | comme `bond` |
| `second_mtu` | `1500` | MTU de vmbr1 |

## `[naming]`

| Clé | Défaut | Rôle |
|---|---|---|
| `template` | `"{site}-{role}-{id}"` | nom des VLAN ; `{site}`, `{role}`, `{id}` |

## `[disks]`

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

## `[data]`

| Clé | Défaut | Rôle |
|---|---|---|
| `type` | `"none"` | none, zfs, lvmthin, ext4, xfs |
| `name` | `"donnees"` | nom du stockage |
| `raid` | `"single"` | zfs : single, mirror, raid10, raidz, raidz2, raidz3 |

## `[cluster]`

| Clé | Défaut | Rôle |
|---|---|---|
| `name` | `""` | 15 caractères au plus |
| `qdevice` | `""` | adresse IP, vide = aucun |

## `[ceph]`

| Clé | Défaut | Rôle |
|---|---|---|
| `enabled` | `false` |  |
| `version` | `""` | tentacle ou squid, vide = conseillée |
| `pool` | `"vm-ceph"` | pool RBD |
| `size` | `3` | nombre de copies |
| `min_size` | `2` | copies minimales pour écrire |
| `cephfs` | `false` | créer un CephFS |

## `[ha]`

| Clé | Défaut | Rôle |
|---|---|---|
| `policy` | `"conditional"` | conditional, migrate, failover, freeze |

## `[backup]`

| Clé | Défaut | Rôle |
|---|---|---|
| `enabled` | `false` |  |
| `id` | `"pbs"` | nom du stockage |
| `server` | `""` |  |
| `port` | `8007` |  |
| `datastore` | `""` |  |
| `username` | `""` | `nom@pbs` ou `nom@pbs!jeton` |
| `fingerprint` | `""` | SHA-256 du certificat |
| `namespace` | `""` | espace de noms (namespace) |
| `schedule` | `"02:00"` | format des planifications Proxmox |
| `retention` | `"keep-daily=7,keep-weekly=4,keep-monthly=6"` | format `prune-backups` |

## `[[nodes]]`, un bloc par serveur

| Clé | Rôle |
|---|---|
| `name` | nom d'hôte |
| `ip` | adresse avec masque, ex. `192.168.1.11/24` |
| `nics` | cartes de vmbr0 : adresses MAC, ou `["*"]` pour la première |
| `nics2` | cartes de vmbr1 : adresses MAC |
| `disks` | disques système, **effacés à l'installation** : `["sda"]`, `["serial:S4EW..."]` ou `["model:Samsung*"]` |
| `data_disks` | disques de données : nom ou `serial:...` |
| `osd`, `osd_db` | disques Ceph, et disque rapide facultatif pour leur base |
| `subscription` | clé d'abonnement Proxmox (ISO 9.2 ou plus) |
| `addresses` | adresses choisies dans certains VLAN, ex. `{ "30" = "10.10.30.99/24" }` |

Sans inventaire du matériel, deux disques système au plus peuvent être désignés par numéro de série.

## `[[vlans]]`

| Clé | Rôle |
|---|---|
| `id` | 2 à 4094 ; 0 = sans étiquette, sur vmbr1 seulement |
| `role` | admin, cluster, ceph-public, ceph-internal, storage, migration, backup, vm |
| `network` | ex. `10.10.50.0/24` ; chaque nœud y prend le même numéro que dans le réseau d'administration |
| `bridge` | `vmbr0` (défaut) ou `vmbr1` |
| `name` | remplace le nom fait par la nomenclature |

## `[[storages]]`

| `type` | Clés obligatoires | Facultatives |
|---|---|---|
| `nfs` | `id`, `server`, `export` | `content`, `options` |
| `cifs` | `id`, `server`, `share`, `username` | `content`, `options` |
| `iscsi` | `id`, `portal`, `target` | `lvm` (true : LVM partagé `<id>-lvm` sur l'unique LUN) |
| `san-lvm` | `id`, `vg` | |

## `[[ha_resources]]` et `[[replications]]`

```toml
[[ha_resources]]
resource = "vm:100"
nodes = ["pve01", "pve02"]     # facultatif, nœuds préférés

[[replications]]                # demande ZFS sur les nœuds
id = 100
target = "pve02"
schedule = "*/15"
```
