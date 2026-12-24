# Ce qui a été vérifié

Essais du 24 décembre 2026 avec Proxmox VE 9.3-1, dans des machines virtuelles QEMU/KVM. Rien n'a été essayé sur un vrai serveur.

## Essayé pour de vrai

| Sujet | Essai |
|---|---|
| ISO | téléchargement officiel, SHA-256, création avec l'outil officiel, installation sans aucune question |
| Mode ISO | deux nœuds : ZFS RAID1 choisi par numéro de série, agrégation `active-backup`, noms de cartes fixes |
| Serveur simple | ext4 et LVM-thin, `pib vm` |
| Mode MULTI-SERVEUR | une ISO commune, configuration reçue en HTTPS d'après l'adresse MAC |
| Réseau | vmbr1 en MTU 9000, VLAN sur vmbr0 et vmbr1, retour arrière après une vraie coupure de la passerelle |
| Cluster | création, ajout d'un nœud, deux liens Corosync, réseau de migration, QDevice |
| Disques de données | pool ZFS sur chaque nœud |
| Ceph Tentacle | MON, MGR, OSD, MDS, pool RBD, CephFS ; **sur 2 nœuds et 2 copies**, faute de mémoire pour 3 machines |
| Stockages | SMB/CIFS, iSCSI avec LVM ; un LUN contenant des données est bien refusé |
| Sauvegarde | Proxmox Backup Server, tâche planifiée, sauvegarde réelle d'une VM |
| Haute disponibilité | VM gérée, règle de préférence de nœud, réplication ZFS |
| Mises à jour | mise à jour complète et nouveau noyau, redémarrage, retour dans le cluster |
| Reprise | déploiement rejoué entièrement sans rien casser |
| Recréation d'ISO | projet en 9.2-1 recréé en 9.3-1 par `pib recreate` et par le menu, puis serveur installé avec cette ISO |
| Ubuntu 24.04 et Debian 12 | systèmes neufs, sans conteneur : `install.sh` avec `sudo`, réinstallation, tous les tests, création d'une ISO |
| Installation sans `sudo` | Ubuntu 24.04 : installation, création d'une ISO, désinstallation ; Debian 12 : chemin d'installation rejoué sur Ubuntu seulement |
| ISO fabriquée sur Debian 12 | serveur installé avec cette ISO |

## Vérifié sans installation réelle

- Tous les systèmes de fichiers, niveaux RAID, compressions, modes d'agrégation et claviers sont acceptés par l'outil officiel `validate-answer`.
- Commandes de post-installation contrôlées en simulation, scripts contrôlés par ShellCheck.

## Pas essayé

- Un vrai serveur, un vrai switch : **LACP** et VLAN d'administration étiqueté, en particulier.
- Installation en Btrfs, xfs, ZFS RAID10 et RAIDZ ; données en LVM-thin, ext4 ou xfs.
- Ceph sur 3 nœuds et plus, disque séparé pour la base des OSD, réseau interne séparé.
- NFS, LVM sur SAN Fibre Channel, multipath (non géré par l'outil).
- Dépôt entreprise et clés d'abonnement ; ISO 9.1 et 9.2.

Avant la production, passez par `pib vm`, puis par un serveur sans données.

## Sources officielles

- [Automated Installation](https://pve.proxmox.com/wiki/Automated_Installation)
- [Proxmox VE Administration Guide](https://pve.proxmox.com/pve-docs/pve-admin-guide.html)
- [API Proxmox VE](https://pve.proxmox.com/pve-docs/api-viewer/)
- [Proxmox Backup Server](https://pbs.proxmox.com/docs/)
- [ISO et sommes SHA-256](https://enterprise.proxmox.com/iso/)
