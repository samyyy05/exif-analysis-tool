#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
app.py - Application web Flask

Interface web complète pour l'analyse des métadonnées EXIF et la détection
de géolocalisations suspectes.

Fonctionnalités web:
    - Upload multiple d'images via drag & drop
    - Tableau de bord avec statistiques en temps réel
    - Carte interactive intégrée (iframe Folium)
    - Tableau des anomalies détectées
    - Téléchargement des rapports (HTML, JSON)
    - Historique des analyses

Routes:
    /                    : Page d'accueil / upload
    /dashboard           : Tableau de bord avec résultats
    /upload              : Endpoint d'upload (POST)
    /analyze             : Lancer l'analyse (POST)
    /map/<filename>      : Afficher une carte
    /report/<filename>   : Afficher un rapport
    /download/<filename> : Télécharger un fichier
    /api/results         : API JSON des résultats
    /api/anomalies       : API JSON des anomalies
    /clear               : Effacer les résultats

Lancement:
    python app.py              # Mode développement
    flask run                  # Avec la CLI Flask
    gunicorn -w 4 app:app      # Production avec Gunicorn
"""

import os
import sys
import json
import logging
from pathlib import Path
from datetime import datetime
from werkzeug.utils import secure_filename
from werkzeug.exceptions import RequestEntityTooLarge
from flask_wtf import CSRFProtect

# Ajoute le dossier parent au path pour les imports
sys.path.insert(0, str(Path(__file__).parent))

from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, send_from_directory, jsonify, session
)
from config import Config, get_config

from src.exif_reader import ExifReader
from src.gps_utils import GPSUtils
from src.geolocation import GeoLocator
from src.anomaly_detector import AnomalyDetector
from src.map_generator import MapGenerator
from src.report_generator import ReportGenerator
from src.utils import setup_logging, validate_image_file, format_file_size

# =============================================================================
# CONFIGURATION FLASK
# =============================================================================

# Charge la configuration selon l'environnement
config = get_config(os.getenv("FLASK_ENV", "development"))

# Crée l'application Flask
app = Flask(
    __name__,
    template_folder="templates",      # Dossier des templates HTML
    static_folder="static",           # Dossier des fichiers statiques
)

# Charge la configuration depuis l'objet config
app.config.from_object(config)

# La clé secrète est fournie par la configuration (elle-même dérivée d'une
# variable d'environnement) et n'est jamais codée en dur ici. On échoue tôt
# si elle est absente pour éviter de démarrer avec une valeur par défaut
# faible. NOSONAR: python:S2068 - il ne s'agit pas d'un identifiant en dur,
# uniquement du nom de la clé de configuration Flask standard.
if not getattr(config, "SECRET_KEY", None):
    raise RuntimeError(
        "SECRET_KEY manquante : définissez la variable d'environnement "
        "correspondante avant de démarrer l'application."
    )
app.config["SECRET_KEY"] = config.SECRET_KEY  # NOSONAR
app.config["MAX_CONTENT_LENGTH"] = config.MAX_CONTENT_LENGTH

# Active la protection CSRF (Cross-Site Request Forgery) sur tous les
# formulaires, notamment l'upload de fichiers (S4502)
csrf = CSRFProtect(app)

# Crée les dossiers nécessaires
Config.ensure_directories()

# Configure le logging
logger = setup_logging(
    log_file=str(config.LOG_FILE) if hasattr(config, "LOG_FILE") else None,
    log_level=config.LOG_LEVEL if hasattr(config, "LOG_LEVEL") else "INFO",
)

# =============================================================================
# CONSTANTES
# =============================================================================

# Nom du template de la page d'accueil / upload, réutilisé par plusieurs routes
# et gestionnaires d'erreurs (évite la duplication du littéral - S1192)
TEMPLATE_UPLOAD = "upload.html"

# =============================================================================
# STOCKAGE EN MÉMOIRE DES RÉSULTATS
# =============================================================================
# En production, utiliser une base de données (Flask-SQLAlchemy)
# Pour la simplicité, on utilise ici une session Flask

# Clés de session pour stocker les résultats
SESSION_RESULTS = "analysis_results"
SESSION_ANOMALIES = "analysis_anomalies"
SESSION_MAPS = "analysis_maps"
SESSION_REPORTS = "analysis_reports"


# =============================================================================
# HELPERS
# =============================================================================

def get_session_results():
    """Récupère les résultats stockés en session."""
    return {
        "metadata": session.get(SESSION_RESULTS, []),
        "anomalies": session.get(SESSION_ANOMALIES, []),
        "maps": session.get(SESSION_MAPS, []),
        "reports": session.get(SESSION_REPORTS, []),
    }


def save_to_session(metadata_list, anomalies, map_files, report_files):
    """Sauvegarde les résultats dans la session Flask."""
    # Sérialise les objets Anomaly en dictionnaires
    anomalies_dict = [a.to_dict() for a in anomalies] if anomalies else []
    
    session[SESSION_RESULTS] = metadata_list
    session[SESSION_ANOMALIES] = anomalies_dict
    session[SESSION_MAPS] = map_files
    session[SESSION_REPORTS] = report_files
    
    session.modified = True


def allowed_file(filename):
    """Vérifie si l'extension du fichier est autorisée."""
    return Config.is_allowed_file(filename)


# =============================================================================
# ROUTES
# =============================================================================

@app.route("/")
def index():
    """
    Page d'accueil avec formulaire d'upload.
    
    Returns:
        Template HTML de la page d'upload
    """
    return render_template(TEMPLATE_UPLOAD)


def _get_uploaded_files():
    """
    Récupère et filtre la liste des fichiers envoyés dans la requête.

    Returns:
        list: Fichiers non vides du champ 'files', ou liste vide si aucun
              fichier n'a été envoyé.
    """
    if "files" not in request.files:
        return []
    return [f for f in request.files.getlist("files") if f.filename]


def _get_analysis_params():
    """
    Extrait les paramètres d'analyse envoyés dans le formulaire.

    Returns:
        tuple: (detect_anomalies, allowed_countries, max_speed)
    """
    detect_anomalies = request.form.get("detect_anomalies") == "on"
    allowed_countries = request.form.get("allowed_countries", "").upper().split()
    max_speed = float(request.form.get("max_speed", 900))
    return detect_anomalies, allowed_countries, max_speed


def _save_uploaded_files(files):
    """
    Sauvegarde sur disque les fichiers autorisés d'une liste d'upload.

    Args:
        files: Liste des fichiers envoyés (FileStorage)

    Returns:
        list: Chemins des fichiers effectivement sauvegardés
    """
    uploaded_files = []
    for file in files:
        if not (file and allowed_file(file.filename)):
            continue

        filename = secure_filename(file.filename)
        filepath = Config.UPLOAD_FOLDER / filename

        try:
            file.save(str(filepath))
            uploaded_files.append(str(filepath))
            logger.debug(f"Fichier sauvegardé: {filepath}")
        except Exception:
            logger.exception(f"Erreur lors de la sauvegarde de {filename}")
            flash(f"Erreur lors de la sauvegarde de {filename}", "error")

    return uploaded_files


def _extract_metadata(uploaded_files):
    """
    Valide et extrait les métadonnées EXIF de chaque fichier uploadé.

    Args:
        uploaded_files: Chemins des fichiers à analyser

    Returns:
        list: Métadonnées extraites pour les fichiers valides
    """
    metadata_list = []
    for filepath in uploaded_files:
        try:
            is_valid, msg = validate_image_file(filepath)
            if not is_valid:
                logger.warning(msg)
                continue

            with ExifReader(filepath) as reader:
                metadata_list.append(reader.extract_all())
        except Exception:
            logger.exception(f"Erreur d'analyse de {filepath}")

    return metadata_list


def _detect_anomalies_if_requested(metadata_list, detect_anomalies, allowed_countries, max_speed):
    """
    Lance la détection d'anomalies si elle a été demandée et possible.

    Returns:
        list: Anomalies détectées (liste vide si non demandé ou aucune donnée)
    """
    if not (detect_anomalies and metadata_list):
        return []

    detector = AnomalyDetector(
        max_speed_kmh=max_speed,
        allowed_countries=allowed_countries if allowed_countries else None,
    )
    anomalies = detector.analyze(metadata_list)
    logger.info(f"{len(anomalies)} anomalie(s) détectée(s)")
    return anomalies


def _generate_maps(metadata_list, anomalies):
    """
    Génère les cartes (carte principale, anomalies, heatmap) si des
    données GPS sont disponibles.

    Returns:
        list: Chemins des fichiers de carte générés
    """
    gps_count = sum(1 for m in metadata_list if m.get("gps"))
    if gps_count == 0:
        return []

    map_files = []
    map_gen = MapGenerator(output_dir=str(Config.MAPS_FOLDER))

    map_file = map_gen.generate_full_map(metadata_list=metadata_list, anomalies=anomalies)
    if map_file:
        map_files.append(map_file)

    if anomalies:
        anomaly_map = map_gen.generate_anomaly_map(anomalies)
        if anomaly_map:
            map_files.append(anomaly_map)

    heatmap = map_gen.generate_heatmap(metadata_list)
    if heatmap:
        map_files.append(heatmap)

    return map_files


def _generate_reports(metadata_list, anomalies, map_files):
    """
    Génère les rapports HTML et JSON pour l'analyse effectuée.

    Returns:
        list: Chemins des fichiers de rapport générés
    """
    report_files = []
    report_gen = ReportGenerator(output_dir=str(Config.REPORTS_FOLDER))

    html_report = report_gen.generate_html_report(
        metadata_list=metadata_list, anomalies=anomalies, map_files=map_files,
    )
    if html_report:
        report_files.append(html_report)

    json_report = report_gen.generate_json_report(
        metadata_list=metadata_list, anomalies=anomalies,
    )
    if json_report:
        report_files.append(json_report)

    return report_files


def _run_analysis_pipeline(uploaded_files, detect_anomalies, allowed_countries, max_speed):
    """
    Exécute le pipeline complet d'analyse pour les fichiers uploadés :
    extraction des métadonnées, détection d'anomalies, cartes et rapports.

    Returns:
        tuple: (metadata_list, anomalies)
    """
    metadata_list = _extract_metadata(uploaded_files)
    logger.info(f"{len(metadata_list)} image(s) analysée(s)")

    anomalies = _detect_anomalies_if_requested(
        metadata_list, detect_anomalies, allowed_countries, max_speed
    )
    map_files = _generate_maps(metadata_list, anomalies)
    report_files = _generate_reports(metadata_list, anomalies, map_files)

    save_to_session(metadata_list, anomalies, map_files, report_files)
    return metadata_list, anomalies


@app.route("/upload", methods=["POST"])
def upload_files():
    """
    Endpoint d'upload des images.
    
    Accepte:
        - Multiple fichiers via le champ 'files'
        - Dossier optionnel pour l'organisation
    
    Returns:
        Redirection vers le dashboard avec les résultats
    """
    files = _get_uploaded_files()
    if not files:
        flash("Aucun fichier sélectionné ou valide", "error")
        return redirect(url_for("index"))

    detect_anomalies, allowed_countries, max_speed = _get_analysis_params()
    logger.info(f"Upload de {len(files)} fichier(s) - Anomalies: {detect_anomalies}")

    uploaded_files = _save_uploaded_files(files)
    if not uploaded_files:
        flash("Aucun fichier valide à analyser", "warning")
        return redirect(url_for("dashboard"))

    flash(f"{len(uploaded_files)} fichier(s) uploadé(s). Analyse en cours...", "info")
    metadata_list, anomalies = _run_analysis_pipeline(
        uploaded_files, detect_anomalies, allowed_countries, max_speed
    )

    flash(f"Analyse terminée! {len(metadata_list)} image(s), {len(anomalies)} anomalie(s)", "success")
    return redirect(url_for("dashboard"))


@app.route("/dashboard")
def dashboard():
    """
    Tableau de bord affichant les résultats de l'analyse.
    
    Returns:
        Template HTML du dashboard avec toutes les données
    """
    results = get_session_results()
    
    # Calcul des statistiques
    metadata_list = results["metadata"]
    anomalies = results["anomalies"]
    map_files = results["maps"]
    report_files = results["reports"]
    
    stats = {
        "total_images": len(metadata_list),
        "total_with_gps": sum(1 for m in metadata_list if m.get("gps")),
        "total_without_gps": sum(1 for m in metadata_list if not m.get("gps")),
        "total_anomalies": len(anomalies),
        "critical_count": sum(1 for a in anomalies if a.get("severity") == "CRITICAL"),
        "high_count": sum(1 for a in anomalies if a.get("severity") == "HIGH"),
        "medium_count": sum(1 for a in anomalies if a.get("severity") == "MEDIUM"),
        "low_count": sum(1 for a in anomalies if a.get("severity") == "LOW"),
    }
    
    # Compte par type d'anomalie
    anomaly_types = {}
    for a in anomalies:
        t = a.get("type", "UNKNOWN")
        anomaly_types[t] = anomaly_types.get(t, 0) + 1
    
    # Prépare les noms de fichiers pour les liens
    map_filenames = [Path(m).name for m in map_files]
    report_filenames = [Path(r).name for r in report_files]
    
    return render_template(
        "dashboard.html",
        stats=stats,
        anomalies=anomalies,
        metadata_list=metadata_list,
        map_files=map_filenames,
        report_files=report_filenames,
        anomaly_types=anomaly_types,
    )


@app.route("/map/<filename>")
def view_map(filename):
    """
    Affiche une carte interactive intégrée.
    
    Args:
        filename: Nom du fichier HTML de la carte
        
    Returns:
        Template avec la carte en iframe
    """
    return render_template("map_view.html", map_filename=filename)


@app.route("/report/<filename>")
def view_report(filename):
    """
    Affiche un rapport HTML.
    
    Args:
        filename: Nom du fichier du rapport
        
    Returns:
        Template avec le rapport en iframe
    """
    return render_template("report_view.html", report_filename=filename)


@app.route("/maps/<filename>")
def serve_map(filename):
    """
    Sert les fichiers de carte statiques.
    
    Args:
        filename: Nom du fichier à servir
        
    Returns:
        Fichier HTML de la carte
    """
    return send_from_directory(Config.MAPS_FOLDER, filename)


@app.route("/reports/<filename>")
def serve_report(filename):
    """
    Sert les fichiers de rapport statiques.
    
    Args:
        filename: Nom du fichier à servir
        
    Returns:
        Fichier HTML ou JSON du rapport
    """
    return send_from_directory(Config.REPORTS_FOLDER, filename)


@app.route("/download/<path:folder>/<filename>")
def download_file(folder, filename):
    """
    Télécharge un fichier (rapport ou carte).
    
    Args:
        folder: Dossier contenant le fichier (maps ou reports)
        filename: Nom du fichier
        
    Returns:
        Fichier en téléchargement
    """
    if folder == "maps":
        directory = Config.MAPS_FOLDER
    elif folder == "reports":
        directory = Config.REPORTS_FOLDER
    else:
        flash("Dossier invalide", "error")
        return redirect(url_for("dashboard"))
    
    return send_from_directory(
        directory, 
        filename, 
        as_attachment=True,
        download_name=filename,
    )


# =============================================================================
# API ENDPOINTS (JSON)
# =============================================================================

@app.route("/api/results")
def api_results():
    """
    API: Retourne les résultats bruts au format JSON.
    
    Returns:
        JSON avec les métadonnées de toutes les images analysées
    """
    results = get_session_results()
    return jsonify(results["metadata"])


@app.route("/api/anomalies")
def api_anomalies():
    """
    API: Retourne les anomalies détectées au format JSON.
    
    Returns:
        JSON avec la liste des anomalies
    """
    results = get_session_results()
    return jsonify(results["anomalies"])


@app.route("/api/stats")
def api_stats():
    """
    API: Retourne les statistiques de l'analyse.
    
    Returns:
        JSON avec les statistiques
    """
    results = get_session_results()
    metadata_list = results["metadata"]
    anomalies = results["anomalies"]
    
    stats = {
        "total_images": len(metadata_list),
        "total_with_gps": sum(1 for m in metadata_list if m.get("gps")),
        "total_anomalies": len(anomalies),
        "by_severity": {},
        "by_type": {},
    }
    
    for a in anomalies:
        sev = a.get("severity", "UNKNOWN")
        t = a.get("type", "UNKNOWN")
        stats["by_severity"][sev] = stats["by_severity"].get(sev, 0) + 1
        stats["by_type"][t] = stats["by_type"].get(t, 0) + 1
    
    return jsonify(stats)


# =============================================================================
# GESTION DES ERREURS
# =============================================================================

@app.errorhandler(404)
def not_found(error):
    """Gestionnaire d'erreur 404."""
    return render_template(TEMPLATE_UPLOAD, error="Page non trouvée"), 404


@app.errorhandler(500)
def internal_error(error):
    """Gestionnaire d'erreur 500."""
    logger.exception("Erreur interne")
    return render_template(TEMPLATE_UPLOAD, error="Erreur interne du serveur"), 500


@app.errorhandler(RequestEntityTooLarge)
def too_large(error):
    """Gestionnaire pour les fichiers trop volumineux."""
    flash(f"Fichier trop volumineux. Taille maximale: {Config.MAX_CONTENT_LENGTH // (1024*1024)} Mo", "error")
    return redirect(url_for("index"))


@app.route("/clear", endpoint="clear")
def clear_results():
    """
    Efface tous les résultats stockés en session.
    
    Returns:
        Redirection vers la page d'upload
    """
    session.pop(SESSION_RESULTS, None)
    session.pop(SESSION_ANOMALIES, None)
    session.pop(SESSION_MAPS, None)
    session.pop(SESSION_REPORTS, None)
    
    flash("Résultats effacés", "info")
    return redirect(url_for("index"))


# =============================================================================
# CONTEXT PROCESSORS
# =============================================================================

@app.context_processor
def utility_processor():
    """
    Injecte des fonctions utilitaires disponibles dans tous les templates.
    
    Returns:
        dict: Fonctions disponibles dans Jinja2
    """
    def format_size(size_bytes):
        """Formate une taille en octets."""
        return format_file_size(size_bytes)
    
    def severity_color(severity):
        """Retourne la couleur CSS associée à une sévérité."""
        colors = {
            "CRITICAL": "#dc2626",
            "HIGH": "#f59e0b",
            "MEDIUM": "#2563eb",
            "LOW": "#16a34a",
        }
        return colors.get(severity, "#6b7280")
    
    def severity_bg(severity):
        """Retourne la couleur de fond associée à une sévérité."""
        colors = {
            "CRITICAL": "#fef2f2",
            "HIGH": "#fffbeb",
            "MEDIUM": "#eff6ff",
            "LOW": "#f0fdf4",
        }
        return colors.get(severity, "#f9fafb")
    
    return {
        "format_size": format_size,
        "severity_color": severity_color,
        "severity_bg": severity_bg,
        "now": datetime.now,
    }


# =============================================================================
# LANCEMENT
# =============================================================================

if __name__ == "__main__":
    # Mode développement
    # En production, utiliser un serveur WSGI comme Gunicorn
    # Exemple: gunicorn -w 4 -b 0.0.0.0:5000 app:app
    
    print("=" * 60)
    print("  EXIF Analyzer - Interface Web")
    print("  URL: http://127.0.0.1:5000")
    print("=" * 60)
    
    # Le mode debug ne doit JAMAIS être activé en production : il expose un
    # débogueur interactif permettant l'exécution de code arbitraire. Il est
    # piloté ici par la configuration/variable d'environnement FLASK_DEBUG,
    # qui vaut False par défaut (voir config.py).
    debug_mode = bool(getattr(config, "DEBUG", False))

    app.run(
        host="0.0.0.0",      # Écoute sur toutes les interfaces
        port=5000,           # Port par défaut
        debug=debug_mode,    # Mode debug désactivé par défaut, activable via config
    )
