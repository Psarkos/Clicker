# AstreVive Énergies

AstreVive Énergies revitalise des étoiles mortes et vend l'énergie qu'elles
fournissent. Le contrat rémunère l'entreprise à raison d'un crédit par unité
d'énergie livrée. Le serveur calcule les clics, les revenus, les coûts et les
déblocages, puis enregistre la progression dans SQLite par compte.

## Architecture

- `client/index.html` est la page principale du jeu; `client/login.html` regroupe
  la connexion et la création de compte; `client/details.html` détaille la
  collection et les contributions calculées par le serveur.
- `client/css/styles.css` contient les styles partagés. La disposition du jeu
  privilégie l'affichage côte à côte sur écran large et s'adapte aux écrans plus
  étroits ou plus bas.
- `client/assets/` contient les illustrations SVG originales de l'étoile, des
  astéroïdes, des installations et des technologies.
- `client/js/` sépare l'API, l'authentification, l'affichage, le contrôleur du
  jeu et leurs points d'initialisation.
- `backend/` regroupe le serveur HTTP, les règles de jeu, les services et le
  stockage. Chaque classe Python a son propre fichier.
- `config/installations.json` définit les installations et
  `config/technologies.json` définit les technologies récupérées via les
  astéroïdes.
- `tests/` contient les tests, regroupés par classe de tests.
- `server.py` reste le lanceur compatible avec les commandes existantes.

## Lancer en local

Python 3.10 ou plus récent suffit, sans dépendance externe :

```sh
python3 server.py
```

Ouvre ensuite <http://127.0.0.1:8000>. La connexion et l'inscription sont sur
<http://127.0.0.1:8000/login>. Le serveur crée `clicker.sqlite3` au premier
démarrage. Au premier démarrage après cette refonte, les comptes et progressions
de l'ancien schéma sont réinitialisés, car leurs données utilisent l'ancien
modèle de jeu. Pour choisir une autre base :

```sh
CLICKER_DATABASE=/chemin/vers/astrevive.sqlite3 python3 server.py
```

Les noms de joueur sont uniques. Le mot de passe doit contenir au moins
10 caractères; il est stocké sous forme de dérivé PBKDF2, jamais en clair.
La session est un cookie `HttpOnly` et `SameSite=Strict`. La production hors
ligne est créditée par le serveur, avec une limite de huit heures, et le serveur
limite les clics à 12 par seconde.

## Définir les installations

`config/installations.json` est la source de configuration chargée et validée
par le serveur au démarrage; les identifiants doivent être uniques. Les entrées
représentent les équipes et systèmes de revitalisation; leur ordre définit le
déblocage. Les champs `baseCreditCost`, `energyPerIntervention` et
`energyPerSecond` décrivent le coût en crédits, l'énergie apportée par
intervention et le débit par seconde. `image` indique l'illustration SVG locale
de l'installation. `unlockAfterPrevious` définit le nombre requis (10 par défaut).

## Technologies et astéroïdes

`config/technologies.json` permet de modifier les technologies et les
apparitions :

- `spawnIntervalSeconds.min` et `max` définissent l'intervalle aléatoire entre
  les astéroïdes, en secondes (30 à 60 par défaut).
- `flightDurationSeconds` définit la durée de traversée; le serveur refuse une
  valeur inférieure à cinq secondes.
- Chaque astéroïde démarre hors du jardin, sur un bord choisi aléatoirement; le
  jardin le masque jusqu'à ce qu'il entre dans sa zone.
- Chaque entrée de `technologies` a un identifiant unique, un nom, une description,
  une illustration SVG `image`, un `revealInstallationId` et un effet. Le serveur ne révèle la
  technologie et son effet qu'une fois l'installation indiquée débloquée.
  `energy_bonus_per_installation` augmente l'énergie fournie par l'installation
  ciblée; `intervention_energy_bonus_per_installation` augmente l'énergie livrée
  lors d'une intervention manuelle.

Les technologies récupérées sont uniques par compte. Le serveur décide de
l'apparition et du gain : un fragment doit être actif et son identifiant valide
pour récupérer une technologie. Les récupérations sont sauvegardées avec le
compte. « Lancer une nouvelle mission » réinitialise également les
technologies et les crédits.

## Mise en ligne

Le serveur inclus est destiné au développement et à un déploiement privé
derrière un reverse proxy HTTPS; `http.server` n'est pas un serveur de production.
Ne l'expose pas directement à Internet. Configure le proxy pour ne transmettre
que les requêtes provenant de son domaine, active les cookies sécurisés avec
`CLICKER_COOKIE_SECURE=1`, protège la base et mets en place des sauvegardes.
Pour une publication publique, utiliser un serveur WSGI/ASGI de production,
HTTPS, une limitation de débit partagée et une procédure de récupération de
compte (aucune récupération par e-mail n'est incluse ici).

Les anciennes sauvegardes `localStorage` ne sont pas importées : le serveur ne
peut pas vérifier qu'elles n'ont pas été modifiées côté navigateur.

## Tests

```sh
python3 -m unittest -v
```

Les tests utilisent une base temporaire et ne modifient pas `clicker.sqlite3`.

## Temps de travail
Ce projet a demandé 3h30 de travail au total.
