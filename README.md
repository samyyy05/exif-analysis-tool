# EXIF Analyzer - Détection de géolocalisations suspectes

Application complète d'analyse des métadonnées EXIF pour la détection d'anomalies de géolocalisation dans les images. L'outil permet d'extraire automatiquement les données GPS, de détecter les comportements suspects (voyages impossibles, pays non autorisés, coordonnées nulles) et de générer des rapports avec cartes interactives.

## Fonctionnalités

- **Extraction EXIF complète** : Récupère les coordonnées GPS, timestamps, infos appareil, dimensions
- **Détection d'anomalies avancée** :
  - Vitesses de déplacement impossibles (> 900 km/h)
  - Distances anormales entre deux photos consécutives
  - Photos prises dans des pays non autorisés
  - Coordonnées GPS nulles (0, 0) - valeur par défaut suspecte
  - Détection statistique par Machine Learning (Isolation Forest, DBSCAN)
- **Cartes interactives** : Génération de cartes Folium avec trajectoires, clusters et heatmaps
- **Rapports détaillés** : Rapports HTML et JSON avec résumé exécutif
- **Interface web Flask** : Upload drag & drop, tableau de bord en temps réel, visualisation des cartes
- **Interface CLI** : Analyse de dossiers complets avec barre de progression

## Architecture du projet

```
exif-analysis-tool/
|
├── README.md                  # Ce fichier
├── requirements.txt           # Dépendances Python
├── .env                       # Variables d'environnement
├── config.py                  # Configuration centralisée
|
├── main.py                    # Point d'entrée CLI
├── app.py                     # Application web Flask
|
├── src/                       # Modules Python
│   ├── __init__.py           # Package initialization
│   ├── exif_reader.py        # Extraction des métadonnées EXIF
│   ├── gps_utils.py          # Utilitaires de calcul GPS
│   ├── geolocation.py        # Géocodage inverse (Nominatim)
│   ├── anomaly_detector.py   # Algorithmes de détection d'anomalies
│   ├── map_generator.py      # Génération de cartes Folium
│   ├── report_generator.py   # Génération de rapports HTML/JSON
│   └── utils.py              # Fonctions utilitaires générales
|
├── templates/                 # Templates Jinja2 pour Flask
│   ├── base.html             # Layout de base
│   ├── upload.html           # Page d'upload
│   ├── dashboard.html        # Tableau de bord
│   ├── map_view.html         # Visualisation de carte
│   └── report_view.html      # Visualisation de rapport
|
├── static/                    # Fichiers statiques
│   ├── uploads/              # Images uploadées
│   ├── maps/                 # Cartes générées (HTML)
│   └── reports/              # Rapports générés (HTML, JSON)
|
└── tests/                     # Tests unitaires
    ├── __init__.py
    ├── test_exif_reader.py
    ├── test_gps_utils.py
    └── test_anomaly_detector.py
```

## Installation

### Prérequis

- Python 3.8+
- pip

### Étapes

1. **Cloner le projet** :
```bash
git clone <url-du-projet>
cd exif-analysis-tool
```

2. **Créer un environnement virtuel** (recommandé) :
```bash
python -m venv venv

# Linux/Mac
source venv/bin/activate

# Windows
venv\Scripts\activate
```

3. **Installer les dépendances** :
```bash
pip install -r requirements.txt
```

4. **Configurer les variables d'environnement** (optionnel) :
```bash
cp .env .env.local
# Modifier .env.local selon vos besoins
```

## Utilisation

### Interface en ligne de commande (CLI)

#### Analyser une image unique
```bash
python main.py -i photo.jpg
```

#### Analyser un dossier complet
```bash
python main.py -d ./photos/
```

#### Analyser avec détection d'anomalies
```bash
python main.py -d ./photos/ --detect-anomalies
```

#### Générer une carte interactive
```bash
python main.py -d ./photos/ --generate-map
```

#### Rapport complet (HTML + JSON + Cartes)
```bash
python main.py -d ./photos/ --full-report -o ./resultats/
```

#### Spécifier les pays autorisés
```bash
python main.py -d ./photos/ --detect-anomalies --allowed-countries FR BE CH
```

#### Personnaliser les seuils
```bash
python main.py -d ./photos/ --detect-anomalies --max-speed 800 --max-distance 300
```

#### Mode verbeux
```bash
python main.py -d ./photos/ -v
```

### Interface web Flask

#### Lancer le serveur de développement
```bash
python app.py
```
Accéder à l'application : http://127.0.0.1:5000

#### Lancer avec Gunicorn (production)
```bash
gunicorn -w 4 -b 0.0.0.0:5000 app:app
```

#### Fonctionnalités web
- **Upload multiple** : Glisser-déposer plusieurs images
- **Options d'analyse** : Activation de la détection d'anomalies, pays autorisés, seuil de vitesse
- **Tableau de bord** : Statistiques en temps réel, tableau des anomalies, cartes intégrées
- **Téléchargement** : Rapports HTML/JSON, cartes interactives

### API REST

L'application expose plusieurs endpoints JSON :

| Endpoint | Description |
|----------|-------------|
| `GET /api/results` | Métadonnées de toutes les images |
| `GET /api/anomalies` | Anomalies détectées |
| `GET /api/stats` | Statistiques de l'analyse |

## Tests unitaires

### Exécuter tous les tests
```bash
pytest tests/ -v
```

### Avec couverture de code
```bash
pytest tests/ --cov=src --cov-report=html
```

### Tests spécifiques
```bash
pytest tests/test_exif_reader.py -v
pytest tests/test_gps_utils.py -v
pytest tests/test_anomaly_detector.py -v
```

## Types d'anomalies détectées

| Type | Description | Sévérité |
|------|-------------|----------|
| `SPEED` | Vitesse de déplacement impossible (> 900 km/h) | CRITICAL |
| `DISTANCE` | Distance anormale entre deux photos (> 500 km) | HIGH |
| `COUNTRY` | Photo prise dans un pays non autorisé | HIGH |
| `ZERO_COORDS` | Coordonnées GPS nulles (0, 0) | MEDIUM |
| `EXIF_MANIPULATION` | Logiciel de retouche détecté | LOW |
| `STATISTICAL_OUTLIER` | Outlier détecté par ML | MEDIUM/HIGH |
| `TEMPORAL_INCONSISTENCY` | Date de prise de vue dans le futur | MEDIUM |

## Configuration

Les paramètres sont configurables via le fichier `.env` ou les arguments CLI :

| Variable | Description | Défaut |
|----------|-------------|--------|
| `ANOMALY_DISTANCE_KM` | Distance max normale (km) | 500 |
| `ANOMALY_SPEED_KMH` | Vitesse max normale (km/h) | 900 |
| `ANOMALY_TIME_HOURS` | Intervalle temps min | 24 |
| `MAX_CONTENT_LENGTH` | Taille max upload | 16 Mo |
| `ALLOWED_EXTENSIONS` | Extensions supportées | jpg,jpeg,png,tiff,heic |

## Dépendances principales

| Package | Utilisation |
|---------|-------------|
| Pillow | Lecture des images et extraction EXIF |
| folium | Génération de cartes interactives |
| geopy | Géocodage inverse (Nominatim) |
| scikit-learn | Algorithmes ML (Isolation Forest, DBSCAN) |
| Flask | Framework web |
| pandas | Manipulation de données |
| numpy | Calculs numériques |
| colorama | Couleurs dans le terminal |

## Sécurité

- Validation des fichiers uploadés (extension + en-tête magique)
- Limite de taille des fichiers configurable
- Noms de fichiers sécurisés (secure_filename)
- Rate limiting pour les requêtes Nominatim
- Gestion des erreurs et exceptions

## Licence

Projet développé pour des fins de cybersécurité et d'analyse forensique.
