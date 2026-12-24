# Proxmox ISO Builder

Crée des ISO qui installent Proxmox VE toutes seules, puis configure les serveurs : réseau, VLAN, disques, cluster, Ceph, stockages, sauvegardes.

Fonctionne sur Ubuntu et Debian (amd64). Installe Proxmox VE 9.1 et suivantes, la dernière version par défaut.

> **Une ISO créée ici efface les disques système du serveur dès qu'il démarre dessus, sans poser de question.**
> Ne laissez jamais une telle clé USB branchée sur une autre machine.

## Installation

```bash
git clone git@github.com:hadevgit/ProxmoxIsoCreator.git proxmox-iso-builder
```
```bash
cd proxmox-iso-builder && ./install.sh
```

Sans droits `sudo`, tout s'installe dans votre dossier personnel :

```bash
./install.sh --no-sudo
```

`sudo` ne sert qu'à l'installation : créer une ISO n'en a jamais besoin. Pour écrire l'ISO sur une clé USB sans `sudo`, copiez-la sur un poste
Windows ou Mac et utilisez balenaEtcher, ou Rufus en mode « image DD ».

Systèmes pris en charge : **Ubuntu 24.04** et **Debian 12** (Debian 13 et les Ubuntu plus récentes conviennent aussi). Aucun conteneur n'est utilisé.
Sur Debian 12, l'outil officiel de Proxmox demande des bibliothèques plus récentes : elles sont rangées à part dans `/opt/proxmox-iso-builder`, le système n'est pas modifié.

Prévoyez environ 2 Go par ISO, plus 2 Go pour l'ISO d'origine.

## Utilisation

```bash
pib
```

1. **Nouveau projet** : l'assistant pose les questions utiles selon vos réponses. Tout est enregistré à chaque étape, vous pouvez quitter et reprendre.
   À la fin, s'il reste des erreurs, seules les questions concernées sont reposées.
2. **TEST** : vérifie tout et montre les commandes prévues, sans rien modifier.
3. **ISO** : télécharge l'ISO officielle, contrôle sa somme SHA-256 et crée une ISO par serveur.
4. Copiez chaque ISO sur une clé USB et démarrez le serveur dessus. L'installation dure quelques minutes.
5. **POST-INSTALLATION** : se connecte aux serveurs en SSH et met en place le reste. En cas d'arrêt, relancez : ça reprend où ça s'est arrêté.

Interface web ensuite : `https://adresse-du-serveur:8006`, utilisateur `root`.

## Refaire une ISO avec une version plus récente

```bash
pib recreate home
```

Toutes vos réponses sont reprises, aucune question n'est reposée. L'outil cherche la dernière version publiée par Proxmox, la télécharge, la vérifie et
refait les ISO. Pour une version précise : `pib recreate home --version 9.3-1`. La même action est dans le menu du projet : **RECRÉER L'ISO**.

- Le nom de chaque serveur reste à retaper, car l'ISO efface ses disques (en script : `--confirm-wipe pve01`).
- Les anciennes ISO sont conservées. En cas d'échec, le projet garde sa version précédente.
- Cela sert à **installer** un serveur. Pour mettre à jour un serveur déjà installé, passez par son interface web.
- Avant une nouvelle version, relancez `./install.sh` : il met à jour l'outil officiel.

## Ce que l'assistant demande

| Sujet | Choix |
|---|---|
| Serveurs | autonomes ou en cluster, nombre de nœuds, noms, domaine |
| Réseau | IP fixe ou DHCP, passerelle, DNS, agrégation de cartes (secours, LACP), second réseau physique, MTU |
| VLAN | administration, cluster, Ceph, stockage, migration, sauvegarde, VM ; noms selon un modèle modifiable |
| Disques système | ext4, xfs, ZFS (RAID0, 1, 10, Z1, Z2, Z3), Btrfs ; choisis par nom, numéro de série ou modèle |
| Disques de données | ZFS, LVM-thin, ext4, xfs |
| Ceph | version, copies, OSD, pool RBD, CephFS |
| Cluster | nom, QDevice, comportement de la haute disponibilité |
| Stockages en réseau | NFS, SMB/CIFS, iSCSI, LVM sur SAN |
| Sauvegarde | Proxmox Backup Server et planification |

## Commandes directes

| Commande | Effet |
|---|---|
| `pib test home` | mode TEST |
| `pib iso home` | mode ISO, une par serveur (`--node pve01` pour une seule) |
| `pib recreate home` | refait les ISO, mêmes réponses, dernière version de Proxmox |
| `pib multi home --address 192.168.1.5` | mode MULTI-SERVEUR : une seule ISO, chaque serveur est reconnu à son adresse MAC |
| `pib deploy home --dry-run` | affiche la post-installation sans l'exécuter |
| `pib deploy home` | mode POST-INSTALLATION |
| `pib vm home --node pve01` | essaie l'ISO dans une machine virtuelle, sur des disques virtuels |
| `pib hardware` ou `pib hardware --ssh root@IP` | liste disques et cartes réseau |
| `pib report home` | rapport technique |

Les projets sont dans `~/proxmox-iso-builder/<nom>/`, les ISO officielles dans `~/.cache/proxmox-iso-builder/`.

## Documentation

- [Guide](docs/guide.md) : connaître son matériel, multi-serveur, post-installation, dépannage
- [Format du projet](docs/format-projet.md) : toutes les clés de `project.toml`
- [Limites et vérifications](docs/verifications.md) : ce qui a été testé, ce qui ne l'a pas été
- [Exemples](examples/)

Tests : `tests/run.sh`. Désinstallation : `./uninstall.sh`.
