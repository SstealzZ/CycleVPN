# CycleVPN v2.0 — OpenVPN et Transmission avec Docker Compose

CycleVPN fait tourner OpenVPN dans un conteneur et change automatiquement de serveur. Transmission partage obligatoirement le namespace réseau de ce conteneur : il ne dispose d’aucune route Internet indépendante.

## Architecture

```mermaid
flowchart LR
    UI[Navigateur] -->|127.0.0.1:9091| C[CycleVPN + OpenVPN]
    T[Transmission] -->|namespace réseau partagé| C
    C -->|tun0 chiffré| VPN[Serveur OpenVPN]
    C -.->|sorties hors VPN bloquées| X[Internet direct]
```

- `cyclevpn` est le seul service avec `NET_ADMIN` et l’accès à `/dev/net/tun`.
- `transmission` utilise `network_mode: service:cyclevpn`.
- Le healthcheck de CycleVPN retarde le premier démarrage de Transmission jusqu’à la vérification du changement d’IP.
- Les règles `iptables` et `ip6tables` bloquent les sorties directes pendant les rotations et les pannes.
- Les ports de Transmission sont publiés par `cyclevpn`, puisqu’ils appartiennent au namespace réseau partagé.

## Prérequis

- Docker avec le plugin Compose v2
- Un hôte Docker Linux, ou Docker Desktop avec sa machine virtuelle Linux
- Un compte chez le fournisseur des fichiers `.ovpn`

## Configuration

Le fichier `.env` est déjà créé localement et ignoré par Git. Pour une nouvelle installation :

```bash
cp .env.example .env
chmod 600 .env
```

Renseigner au minimum :

```dotenv
VPN_USERNAME=votre_identifiant
VPN_PASSWORD=votre_mot_de_passe
```

Ne pas commiter `.env`. Les variables d’environnement sont pratiques pour Compose, mais restent lisibles par un utilisateur ayant accès à la configuration du conteneur ou au daemon Docker. Elles ne remplacent pas un coffre de secrets.

### Variables CycleVPN

| Variable | Défaut | Rôle |
|---|---:|---|
| `VPN_USERNAME` | — | Identifiant du fournisseur VPN, obligatoire |
| `VPN_PASSWORD` | — | Mot de passe du fournisseur VPN, obligatoire |
| `VPN_SERVER` | vide | Nom d’un fichier `.ovpn` précis ; vide pour la rotation complète |
| `VPN_DNS_SERVER` | `1.1.1.1` | Résolveur non-loopback dont le trafic Transmission passe par le tunnel |
| `VPN_ROTATION_INTERVAL` | `3600` | Durée d’une session en secondes |
| `VPN_ESTABLISH_WAIT` | `20` | Délai avant la vérification de la connexion |
| `VPN_HEALTHCHECK_INTERVAL` | `30` | Intervalle de surveillance de l’IP et d’OpenVPN |
| `VPN_MAX_CONNECTION_FAILURES` | `3` | Échecs avant une pause de nouvelle tentative |
| `VPN_FAILURE_RETRY_DELAY` | `60` | Pause après la série d’échecs, en secondes |
| `IP_CHECK_RETRIES` | `3` | Tentatives par vérification d’IP |
| `IP_CHECK_TIMEOUT` | `8` | Timeout HTTP de chaque service d’IP |
| `VPN_VERIFY_IP_CHANGE` | `true` | Exiger une IP publique différente de l’IP initiale |
| `LOG_LEVEL` | `INFO` | Niveau de log : `DEBUG`, `INFO`, etc. |

### Variables Transmission

Les chemins sont internes au conteneur. Les valeurs sont fusionnées avec `/config/settings.json` avant le démarrage de Transmission ; les autres réglages déjà présents sont conservés.

| Variable | Défaut | Clé Transmission |
|---|---:|---|
| `TZ` | `Europe/Paris` | Fuseau horaire LinuxServer |
| `PUID`, `PGID` | `1000` | Propriétaire des fichiers |
| `TRANSMISSION_DOWNLOAD_DIR` | `/downloads/complete` | `download-dir` |
| `TRANSMISSION_INCOMPLETE_DIR` | `/downloads/incomplete` | `incomplete-dir` |
| `TRANSMISSION_INCOMPLETE_ENABLED` | `true` | `incomplete-dir-enabled` |
| `TRANSMISSION_WATCH_DIR` | `/watch` | `watch-dir` |
| `TRANSMISSION_WATCH_ENABLED` | `true` | `watch-dir-enabled` |
| `TRANSMISSION_RATIO_LIMIT` | `2.0` | `ratio-limit` |
| `TRANSMISSION_RATIO_LIMIT_ENABLED` | `false` | `ratio-limit-enabled` |
| `TRANSMISSION_DOWNLOAD_SPEED_KB_S` | `0` | `speed-limit-down`, en Kio/s |
| `TRANSMISSION_DOWNLOAD_SPEED_ENABLED` | `false` | `speed-limit-down-enabled` |
| `TRANSMISSION_UPLOAD_SPEED_KB_S` | `0` | `speed-limit-up`, en Kio/s |
| `TRANSMISSION_UPLOAD_SPEED_ENABLED` | `false` | `speed-limit-up-enabled` |
| `TRANSMISSION_MAX_PEERS_GLOBAL` | `200` | `peer-limit-global` |
| `TRANSMISSION_MAX_PEERS_PER_TORRENT` | `50` | `peer-limit-per-torrent` |
| `TRANSMISSION_PORT_FORWARDING_ENABLED` | `false` | `port-forwarding-enabled` |
| `TRANSMISSION_DHT_ENABLED` | `true` | `dht-enabled` |
| `TRANSMISSION_PEX_ENABLED` | `true` | `pex-enabled` |
| `TRANSMISSION_LPD_ENABLED` | `false` | `lpd-enabled` |
| `TRANSMISSION_RPC_USERNAME` | vide | Utilisateur de l’interface Web |
| `TRANSMISSION_RPC_PASSWORD` | vide | Mot de passe de l’interface Web |
| `TRANSMISSION_RPC_PORT` | `9091` | Port hôte de l’interface Web |
| `TRANSMISSION_PEER_PORT` | `51413` | Port entrant TCP et UDP |

`PUID` ne doit valoir ni `0` ni l’UID du compte `openvpn` (`999` dans l’image actuelle). CycleVPN refuse ces valeurs, qui permettraient sinon à Transmission d’utiliser les exceptions réservées au handshake OpenVPN.

Pour toute autre clé de `settings.json`, utiliser un objet JSON sur une seule ligne. Ces valeurs sont appliquées en dernier et peuvent donc remplacer un réglage ci-dessus :

```dotenv
TRANSMISSION_EXTRA_SETTINGS='{"alt-speed-enabled":false,"queue-stalled-enabled":true,"queue-stalled-minutes":30}'
```

Après modification de `.env`, recréer les deux services pour que Transmission ne réécrive pas ensuite l’ancienne configuration :

```bash
docker compose up -d --force-recreate cyclevpn transmission
```

Les modifications faites directement dans l’interface Web peuvent être remplacées au prochain redémarrage par les valeurs de `.env`.

L’interface Web n’est exposée que sur `127.0.0.1`. Pour l’exposer à d’autres machines, modifier délibérément le binding dans `docker-compose.yml` et configurer des identifiants RPC forts.

## Démarrage

```bash
docker compose build cyclevpn
docker compose up -d
docker compose ps
docker compose logs -f cyclevpn
```

Puis ouvrir <http://127.0.0.1:9091>.

Transmission démarre uniquement après la première connexion vérifiée. Les rotations suivantes conservent le même conteneur et le même namespace réseau ; le pare-feu reste actif pendant la déconnexion et la reconnexion.

## Données persistantes

Compose crée trois volumes :

| Volume | Contenu |
|---|---|
| `transmission-config` | Configuration et état de Transmission |
| `transmission-downloads` | Téléchargements |
| `transmission-watch` | Surveillance des fichiers `.torrent` |

Pour sauvegarder ou déplacer les données, utiliser les outils de volumes Docker. Ne pas supprimer les volumes avec `docker compose down -v` sans sauvegarde.

## Serveurs OpenVPN

Les fichiers du dossier `./openvpn` sont montés en lecture seule dans `/app/openvpn`. Après ajout ou suppression d’un fichier :

```bash
docker compose restart cyclevpn transmission
```

Pour fixer un serveur au lieu de faire une rotation :

```dotenv
VPN_SERVER=us_florida.ovpn
```

## Exploitation

```bash
# Voir l’état du VPN et le healthcheck
docker compose ps

# Suivre les rotations et les vérifications d’IP
docker compose logs -f cyclevpn

# Suivre Transmission
docker compose logs -f transmission

# Arrêter la stack sans supprimer les volumes
docker compose down

# Recréer les deux services après modification de Compose ou de .env
docker compose up -d --force-recreate
```

Si le conteneur `cyclevpn` doit être recréé, recréer aussi `transmission` : un conteneur utilisant `network_mode: service:cyclevpn` ne peut pas se rattacher automatiquement à un nouveau namespace réseau.

## Vérifier le kill switch

Pendant une rotation, le fichier de santé disparaît et seul le compte système `openvpn` peut communiquer hors du tunnel. Une exception `root` temporaire autorise le handshake initial ; elle est supprimée dès qu’OpenVPN change d’UID et avant toute vérification d’IP. Transmission doit utiliser un UID distinct et ne bénéficie jamais de cette exception.

Le résolveur `VPN_DNS_SERVER` est externe au loopback Docker. Les requêtes DNS de Transmission empruntent donc `tun+` lorsque le VPN est actif et restent bloquées pendant une coupure, au lieu d’être relayées par le daemon Docker et l’hôte.

Inspection depuis le conteneur CycleVPN :

```bash
docker compose exec cyclevpn iptables -S OUTPUT
docker compose exec cyclevpn ip6tables -S OUTPUT
```

Le healthcheck Compose vérifie le fichier `/run/cyclevpn/healthy`, créé uniquement après une vérification d’IP réussie et supprimé avant chaque déconnexion.

## Développement local avec uv

```bash
uv sync --locked
uv run --locked python -m compileall -q main.py config_manager.py logger_manager.py kill_switch.py vpn_manager.py
```

L’exécution fonctionnelle est faite dans Docker : le kill switch requiert `iptables`, `ip6tables`, l’utilisateur système `openvpn` et la capacité `NET_ADMIN`.

## Structure

```text
CycleVPN/
├── main.py
├── config_manager.py
├── logger_manager.py
├── kill_switch.py
├── transmission_config.py
├── vpn_manager.py
├── config.json
├── openvpn/
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── pyproject.toml
├── uv.lock
└── .python-version
```

**Version** : 2.0  
**Licence** : MIT
