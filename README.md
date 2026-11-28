# Petite fabrique d’étoiles

Le navigateur ne décide plus des ressources ni des achats : le serveur Python
calcule les clics, la production, les coûts et les déblocages, puis enregistre
la progression dans SQLite par compte.

## Lancer en local

Python 3.10 ou plus récent suffit, sans dépendance externe :

```sh
python3 server.py
```

Ouvre ensuite <http://127.0.0.1:8000>. Le serveur crée `clicker.sqlite3` au
premier démarrage. Pour choisir une autre base :

```sh
CLICKER_DATABASE=/chemin/vers/clicker.sqlite3 python3 server.py
```

Les noms de joueur sont uniques. Le mot de passe doit contenir au moins
10 caractères; il est stocké sous forme de dérivé PBKDF2, jamais en clair.
La session est un cookie `HttpOnly` et `SameSite=Strict`. La production hors
ligne est créditée par le serveur, avec une limite de huit heures, et le serveur
limite les clics à 12 par seconde.

## Définir les améliorations

`upgrades.json` est la source de configuration utilisée à la fois par le client
et par le serveur. L'ordre des entrées définit l'ordre de déblocage; les autres
champs décrivent le prix, le bonus par clic et la production. `unlockAfterPrevious`
peut définir le nombre requis (10 par défaut).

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

## Temps de travail
1 heure