#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
config.py - Configuration centralisée du projet

Ce module gère toute la configuration de l'application EXIF Analyzer.
Il charge les variables d'environnement depuis le fichier .env et définit
les constantes globales utilisées par tous les modules.

Classes:
    Config: Configuration de base (partagée CLI et Web)
    DevelopmentConfig: Configuration mode développement
    ProductionConfig: Configuration mode production
    TestingConfig: Configuration pour les tests unitaires
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Chargement des variables d'environnement depuis le fichier .env
# load_dotenv() cherche le fichier .env dans le répertoire courant
load_dotenv()


class Config:
    """
    Configuration de base commune à tous les environnements.
    
    Cette classe centralise tous les paramètres de l'application :
    - Chemins des dossiers de stockage
    - Limites de sécurité (taille fichiers, extensions)
    - Seuils de détection d'anomalies
    - Paramètres de logging
    """
    
    # --- Informations projet ---
    PROJECT_NAME = "Analyse des métadonnées EXIF - Détection de géolocalisations suspectes"
    VERSION = "1.0.0"
    AUTHOR = "Équipe Cybersécurité"
    
    # --- Chemins absolus basés sur la racine du projet ---
    # Path(__file__).parent retourne le dossier contenant ce fichier (racine du projet)
    BASE_DIR = Path(__file__).parent.absolute()
    
    # Dossier pour les images uploadées via l'interface web
    UPLOAD_FOLDER = BASE_DIR / os.getenv("UPLOAD_FOLDER", "static/uploads")
    
    # Dossier pour les cartes générées (fichiers HTML Folium)
    MAPS_FOLDER = BASE_DIR / os.getenv("MAPS_FOLDER", "static/maps")
    
    # Dossier pour les rapports générés (HTML et PDF)
    REPORTS_FOLDER = BASE_DIR / os.getenv("REPORTS_FOLDER", "static/reports")
    
    # Dossier pour les logs
    LOG_FOLDER = BASE_DIR / "logs"
    
    # --- Sécurité et limites ---
    # Taille maximale des fichiers uploadés (16 Mo par défaut)
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH", 16 * 1024 * 1024))
    
    # Extensions d'images acceptées
    ALLOWED_EXTENSIONS = set(
        os.getenv("ALLOWED_EXTENSIONS", "jpg,jpeg,png,tiff,tif,heic").split(",")
    )
    
    # --- Seuils de détection d'anomalies ---
    # Distance maximale "normale" entre deux photos consécutives (en km)
    # Au-delà, c'est considéré comme suspect
    ANOMALY_DISTANCE_KM = float(os.getenv("ANOMALY_DISTANCE_KM", 500))
    
    # Vitesse maximale "normale" entre deux photos (en km/h)
    # Une vitesse > 900 km/h (vitesse avion commercial) est suspecte
    ANOMALY_SPEED_KMH = float(os.getenv("ANOMALY_SPEED_KMH", 900))
    
    # Intervalle de temps minimal entre deux photos à des endroits différents (en heures)
    ANOMALY_TIME_HOURS = float(os.getenv("ANOMALY_TIME_HOURS", 24))
    
    # --- Paramètres Flask ---
    SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "dev-secret-key-change-me")
    
    # --- Paramètres Geopy ---
    GEOPY_USER_AGENT = os.getenv("GEOPY_USER_AGENT", "exif-analyzer/1.0")
    
    # --- Logging ---
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
    LOG_FILE = BASE_DIR / os.getenv("LOG_FILE", "logs/exif_analysis.log")
    
    @classmethod
    def ensure_directories(cls):
        """
        Crée tous les dossiers nécessaires s'ils n'existent pas.
        Appelé au démarrage de l'application.
        """
        directories = [
            cls.UPLOAD_FOLDER,
            cls.MAPS_FOLDER,
            cls.REPORTS_FOLDER,
            cls.LOG_FOLDER,
        ]
        for directory in directories:
            # exist_ok=True évite l'erreur si le dossier existe déjà
            directory.mkdir(parents=True, exist_ok=True)
    
    @classmethod
    def is_allowed_file(cls, filename):
        """
        Vérifie si un fichier a une extension autorisée.
        
        Args:
            filename (str): Nom du fichier à vérifier
            
        Returns:
            bool: True si l'extension est autorisée, False sinon
        """
        # Rsplit sépare à partir de la droite, maxsplit=1 prend la dernière extension
        return "." in filename and \
               filename.rsplit(".", 1)[1].lower() in cls.ALLOWED_EXTENSIONS


class DevelopmentConfig(Config):
    """Configuration pour le développement local."""
    DEBUG = True
    TESTING = False
    # En dev, on utilise SQLite en mémoire pour plus de rapidité
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False


class ProductionConfig(Config):
    """Configuration pour la production."""
    DEBUG = False
    TESTING = False
    # En production, utiliser une base SQLite fichier
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{Config.BASE_DIR / 'data/exif_analysis.db'}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False


class TestingConfig(Config):
    """Configuration pour les tests unitaires."""
    DEBUG = True
    TESTING = True
    # Base en mémoire pour les tests (rapide et isolée)
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # Désactive le CSRF pour les tests de formulaires
    WTF_CSRF_ENABLED = False
    # Dossiers temporaires pour les tests
    UPLOAD_FOLDER = Config.BASE_DIR / "tests/temp/uploads"
    MAPS_FOLDER = Config.BASE_DIR / "tests/temp/maps"
    REPORTS_FOLDER = Config.BASE_DIR / "tests/temp/reports"


# Dictionnaire pour accéder facilement aux configurations
config_by_name = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
    "default": DevelopmentConfig,
}


def get_config(env=None):
    """
    Retourne la configuration appropriée selon l'environnement.
    
    Args:
        env (str): Nom de l'environnement (development, production, testing)
        
    Returns:
        Config: Instance de la classe de configuration
    """
    if env is None:
        # FLASK_ENV définit l'environnement, par défaut "development"
        env = os.getenv("FLASK_ENV", "development")
    return config_by_name.get(env, DevelopmentConfig)
