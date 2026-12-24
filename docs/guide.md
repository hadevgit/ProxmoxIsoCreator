# Guide

## Connaître les disques et cartes du serveur

Le poste qui crée l'ISO n'est en général pas le serveur à installer. Trois façons de donner le bon matériel à l'assistant :

- **le serveur tourne déjà sous Linux** : choisissez « détecter par SSH » ;
- **il est vide** : démarrez-le sur une clé Debian ou Ubuntu « live », copiez-y `outils/inventaire.sh`, lancez `sudo bash inventaire.sh > pve01.json`,
  puis donnez ce fichier à l'assistant ;
- **à la main** : adresse MAC (souvent sur une étiquette ou dans le BIOS) et nom des disques.

Le numéro de série est plus sûr que le nom : `sda` et `sdb` peuvent s'échanger d'un démarrage à l'autre.

## Écrire l'ISO sur une clé USB

Repérez la clé avec `lsblk`, puis (son contenu sera perdu, remplacez `sdX`) :

```bash
sudo dd bs=1M conv=fdatasync status=progress if=pve01-pve9.3-1-EFFACE-DISQUES.iso of=/dev/sdX
```

Retirez la clé dès la fin de l'installation, ou choisissez « S'éteindre » à la fin : un serveur qui redémarre sur la clé se réinstalle.

## Mode MULTI-SERVEUR

Une seule ISO sert à tous. Au démarrage, le serveur demande sa configuration au poste qui a lancé `pib multi`, en HTTPS ; il est reconnu à
l'une de ses adresses MAC. Le certificat est épinglé dans l'ISO et un jeton protège les réponses. Il faut :

- un DHCP sur le réseau pendant l'installation (l'adresse fixe du projet est ensuite appliquée) ;
- le port 8443 ouvert sur votre poste, et la commande laissée active jusqu'à ce que chaque serveur ait reçu sa configuration ;
- si le réseau est étiqueté, `--vlan NUMERO`.

L'ISO et le dossier `serveur/` contiennent le jeton : ne les partagez pas.

## Post-installation

Elle est séparée de l'ISO. Chaque étape passe sur tous les nœuds avant la suivante, et chaque réussite est notée dans `etat.json`.

| Étape | Rôle |
|---|---|
| `verification` | version, nom, disques, liaison entre les nœuds |
| `depots` | dépôts Proxmox et mises à jour (`systeme.mises_a_jour = false` pour les éviter) |
| `reseau` | DNS, vmbr1, VLAN ; l'ancienne configuration revient si la passerelle ne répond plus |
| `cluster`, `cluster-options`, `qdevice-paquet`, `qdevice` | cluster, réseau de migration, QDevice |
| `donnees` | stockage local sur les disques de données |
| `ceph-installer` à `ceph-pool` | Ceph |
| `stockages`, `vlans-vm`, `sauvegarde` | stockages en réseau, réseaux nommés pour les VM, PBS |
| `ha` | haute disponibilité et réplication des VM **qui existent déjà** ; relancez `pib deployer maison --etape ha` après leur création |
| `etat` | état final |

**Disques.** Seuls les disques vides sont acceptés pour les données et Ceph. L'outil ne vide jamais un disque : il s'arrête et montre son contenu. La même règle vaut pour un LUN iSCSI.
Le nom du nœud doit être retapé avant toute utilisation d'un disque.

**QDevice.** Préparez la machine extérieure avec `apt install corosync-qnetd`. Son mot de passe root est demandé pendant l'étape.

**Mots de passe** des partages SMB et de PBS : demandés au lancement, jamais enregistrés dans le projet. Proxmox les garde ensuite dans `/etc/pve/priv`.

**Rejouer une étape** : `pib deployer maison --etape reseau`. Une étape demandée ainsi est rejouée même si elle avait réussi.

**Nouveau noyau** : après les mises à jour, redémarrez les nœuds un par un.

**Sans SSH depuis votre poste** : `pib scripts maison` prépare un dossier par nœud. Copiez-le sur le serveur et lancez les scripts dans l'ordre
des numéros. `SIMULATION=1 bash 20-reseau.sh` montre les commandes sans les exécuter.

## Dépannage

| Problème | Solution |
|---|---|
| L'installation s'arrête sur un écran de commande | Lisez `/tmp/auto_installer.log` et `/tmp/fetch_answer.log` sur le serveur |
| « disques insuffisants » pendant l'installation | Le nom ou le numéro de série ne correspond pas : refaites l'inventaire |
| LACP : pas de réseau après l'installation | Les ports du switch ne sont pas en LACP, ou le VLAN n'est pas transmis |
| « n'est pas vide » | Ce disque contient quelque chose : vérifiez, puis videz-le vous-même |
| `apt-get update` échoue sur `download.proxmox.com` | Le serveur n'atteint pas ce site : vérifiez passerelle, DNS et pare-feu, puis relancez |
| « Not allowed at this time » en SSH | Protection d'OpenSSH après plusieurs connexions coupées : attendez quelques minutes |
| Une étape échoue | Corrigez, relancez la même commande : elle reprend à cette étape |
| « REMOTE HOST IDENTIFICATION HAS CHANGED » après une réinstallation | Supprimez `known_hosts` dans le dossier du projet |

Journaux : `~/proxmox-iso-builder/<nom>/journaux/`.
