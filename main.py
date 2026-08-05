#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
main.py - Interface en ligne de commande (CLI)

Point d'entrée principal pour l'utilisation en mode ligne de commande.
Permet d'analyser des images individuelles ou des dossiers entiers,
de générer des cartes et des rapports sans interface web.

Usage:
    # Analyser une seule image
    python main.py -i photo.jpg
    
    # Analyser un dossier entier
    python main.py -d ./photos/
    
    # Analyser avec détection d'anomalies
    python main.py -d ./photos/ --detect-anomalies
    
    # Générer une carte
    python main.py -d ./photos/ --generate-map
    
    # Rapport complet
    python main.py -d ./photos/ --full-report -o ./resultats/
    
    # Spécifier les pays autorisés
    python main.py -d ./photos/ --allowed-countries FR BE CH

Arguments:
    -i, --image: Chemin vers une image
    -d, --directory: Chemin vers un dossier d'images
    --detect-anomalies: Active la détection d'anomalies
    --generate-map: Génère une carte interactive
    --full-report: Génère le rapport complet (HTML + JSON + Carte)
    -o, --output: Dossier de sortie
    --allowed-countries: Liste des pays autorisés (codes ISO)
    --max-speed: Vitesse maximale normale en km/h (défaut: 900)
    -v, --verbose: Mode verbeux (logs DEBUG)
"""

import argparse
import sys
import logging
from pathlib import Path
from datetime import datetime

# Ajoute le dossier parent au path pour les imports
sys.path.insert(0, str(Path(__file__).parent))

from config import Config, get_config
from src.exif_reader import ExifReader
from src.gps_utils import GPSUtils
from src.geolocation import GeoLocator
from src.anomaly_detector import AnomalyDetector
from src.map_generator import MapGenerator
from src.report_generator import ReportGenerator
from src.utils import (
    setup_logging, print_banner, print_section, print_success,
    print_error, print_warning, print_info, ProgressBar, scan_directory,
    validate_image_file,
)


def parse_arguments() -> argparse.Namespace:
    """
    Configure et parse les arguments de la ligne de commande.
    
    Returns:
        Namespace: Arguments parsés
    """
    parser = argparse.ArgumentParser(
        description="EXIF Analyzer - Détection de géolocalisations suspectes",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemples d'utilisation:
  %(prog)s -i photo.jpg                           # Analyser une image
  %(prog)s -d ./photos/                           # Analyser un dossier
  %(prog)s -d ./photos/ --detect-anomalies        # Avec détection d'anomalies
  %(prog)s -d ./photos/ --full-report -o ./out/   # Rapport complet
  %(prog)s -d ./photos/ --allowed-countries FR CH # Pays autorisés
        """,
    )
    
    # --- Source des images (mutuellement exclusifs) ---
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument(
        "-i", "--image",
        type=str,
        help="Chemin vers une image à analyser",
    )
    source_group.add_argument(
        "-d", "--directory",
        type=str,
        help="Chemin vers un dossier d'images à analyser",
    )
    
    # --- Options d'analyse ---
    parser.add_argument(
        "--detect-anomalies",
        action="store_true",
        help="Active la détection d'anomalies de géolocalisation",
    )
    parser.add_argument(
        "--generate-map",
        action="store_true",
        help="Génère une carte interactive des localisations",
    )
    parser.add_argument(
        "--full-report",
        action="store_true",
        help="Génère un rapport complet (HTML + JSON + carte)",
    )
    
    # --- Paramètres de détection ---
    parser.add_argument(
        "--allowed-countries",
        nargs="+",
        default=[],
        help="Liste des codes pays autorisés (ex: FR BE CH)",
    )
    parser.add_argument(
        "--max-speed",
        type=float,
        default=900.0,
        help="Vitesse maximale normale en km/h (défaut: 900)",
    )
    parser.add_argument(
        "--max-distance",
        type=float,
        default=500.0,
        help="Distance maximale normale en km (défaut: 500)",
    )
    
    # --- Options de sortie ---
    parser.add_argument(
        "-o", "--output",
        type=str,
        default=None,
        help="Dossier de sortie pour les rapports et cartes",
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="Désactive les couleurs dans la console",
    )
    
    # --- Options de logging ---
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Mode verbeux (affiche les logs DEBUG)",
    )
    parser.add_argument(
        "--log-file",
        type=str,
        default=None,
        help="Fichier de log (défaut: pas de fichier)",
    )
    
    return parser.parse_args()


def analyze_single_image(image_path: str, verbose: bool = False) -> dict:
    """
    Analyse une seule image et retourne ses métadonnées.
    
    Args:
        image_path: Chemin vers l'image
        verbose: Affiche les détails
        
    Returns:
        dict: Métadonnées extraites
    """
    print_info(f"Analyse de l'image: {image_path}")
    
    try:
        with ExifReader(image_path) as reader:
            metadata = reader.extract_all()
            
            # Affiche les résultats
            print_success(f"Métadonnées extraites: {metadata['raw_exif_count']} tags")
            
            if metadata["gps"]:
                lat = metadata["gps"]["latitude"]
                lon = metadata["gps"]["longitude"]
                print_success(f"GPS: {lat:.6f}, {lon:.6f}")
                print_info(f"DMS: {GPSUtils.format_coordinate_dms(lat, lon)}")
                
                # Vérifie si c'est en France
                if GPSUtils.is_in_france(lat, lon):
                    print_success("Localisation: France")
                else:
                    print_warning("Localisation: Hors de France")
            else:
                print_warning("Aucune donnée GPS trouvée")
            
            if metadata["timestamp"]:
                print_info(f"Date de prise de vue: {metadata['timestamp_iso']}")
            
            if metadata["device"]:
                device = metadata["device"]
                make = device.get("make", "Inconnu")
                model = device.get("model", "Inconnu")
                print_info(f"Appareil: {make} {model}")
            
            if verbose:
                print_section("Métadonnées complètes")
                import json
                print(json.dumps(metadata, indent=2, default=str, ensure_ascii=False))
            
            return metadata
            
    except Exception as e:
        print_error(f"Erreur lors de l'analyse: {e}")
        return None


def analyze_directory(
    directory: str, 
    detect_anomalies: bool = False,
    generate_map: bool = False,
    allowed_countries: list = None,
    max_speed: float = 900.0,
    max_distance: float = 500.0,
    output_dir: str = None,
) -> tuple:
    """
    Analyse un dossier entier d'images.
    
    Args:
        directory: Dossier à analyser
        detect_anomalies: Active la détection d'anomalies
        generate_map: Génère une carte
        allowed_countries: Pays autorisés
        max_speed: Vitesse max normale
        max_distance: Distance max normale
        output_dir: Dossier de sortie
        
    Returns:
        tuple: (metadata_list, anomalies, map_files)
    """
    print_section(f"Analyse du dossier: {directory}")
    
    # Scan le dossier
    image_files = scan_directory(directory)
    
    if not image_files:
        print_error(f"Aucune image trouvée dans: {directory}")
        return [], [], []
    
    print_info(f"{len(image_files)} image(s) trouvée(s)")
    
    # Analyse chaque image
    metadata_list = []
    gps_count = 0
    
    progress = ProgressBar(len(image_files), desc="Analyse des images")
    
    for image_path in image_files:
        try:
            is_valid, msg = validate_image_file(image_path)
            if not is_valid:
                logging.warning(f"Fichier ignoré: {msg}")
                progress.update()
                continue
            
            with ExifReader(image_path) as reader:
                metadata = reader.extract_all()
                metadata_list.append(metadata)
                
                if metadata.get("gps"):
                    gps_count += 1
                    
        except Exception as e:
            logging.error(f"Erreur sur {image_path}: {e}")
        
        progress.update()
    
    progress.close()
    
    print_success(f"{len(metadata_list)} image(s) analysée(s)")
    print_info(f"{gps_count} image(s) avec données GPS")
    
    # Détection d'anomalies
    anomalies = []
    if detect_anomalies and len(metadata_list) > 0:
        print_section("Détection d'anomalies")
        
        detector = AnomalyDetector(
            max_speed_kmh=max_speed,
            max_distance_km=max_distance,
            allowed_countries=allowed_countries,
        )
        
        anomalies = detector.analyze(metadata_list)
        summary = detector.get_summary()
        
        print_info(f"{summary['total_anomalies']} anomalie(s) détectée(s)")
        
        if summary['critical_count'] > 0:
            print_error(f"⚠️ {summary['critical_count']} anomalie(s) CRITIQUE(S)!")
        if summary['high_count'] > 0:
            print_warning(f"{summary['high_count']} anomalie(s) de niveau élevé")
        
        # Affiche le détail des anomalies
        if anomalies:
            print_section("Détail des anomalies")
            for anomaly in anomalies:
                severity_colors = {
                    "CRITICAL": "\033[91m",  # Rouge
                    "HIGH": "\033[93m",      # Jaune
                    "MEDIUM": "\033[94m",    # Bleu
                    "LOW": "\033[92m",       # Vert
                }
                color = severity_colors.get(anomaly.severity, "")
                reset = "\033[0m"
                print(f"  {color}[{anomaly.severity}]{reset} {anomaly.type}: {anomaly.description}")
    
    # Génération de cartes
    map_files = []
    if generate_map and gps_count > 0:
        print_section("Génération des cartes")
        
        maps_dir = Path(output_dir) / "maps" if output_dir else Config.MAPS_FOLDER
        map_gen = MapGenerator(output_dir=str(maps_dir))
        
        # Carte complète
        map_file = map_gen.generate_full_map(
            metadata_list=metadata_list,
            anomalies=anomalies,
            title="Carte des géolocalisations analysées",
        )
        if map_file:
            map_files.append(map_file)
            print_success(f"Carte générée: {map_file}")
        
        # Carte des anomalies
        if anomalies:
            anomaly_map = map_gen.generate_anomaly_map(anomalies)
            if anomaly_map:
                map_files.append(anomaly_map)
                print_success(f"Carte des anomalies: {anomaly_map}")
        
        # Heatmap
        heatmap = map_gen.generate_heatmap(metadata_list)
        if heatmap:
            map_files.append(heatmap)
            print_success(f"Heatmap: {heatmap}")
    
    return metadata_list, anomalies, map_files


def generate_full_report(
    metadata_list: list,
    anomalies: list,
    map_files: list,
    output_dir: str,
):
    """
    Génère le rapport complet (HTML + JSON).
    
    Args:
        metadata_list: Liste des métadonnées
        anomalies: Liste des anomalies
        map_files: Liste des fichiers de carte
        output_dir: Dossier de sortie
    """
    print_section("Génération du rapport complet")
    
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    
    reports_dir = output_path / "reports"
    reports_dir.mkdir(exist_ok=True)
    
    # Rapport HTML
    report_gen = ReportGenerator(output_dir=str(reports_dir))
    
    html_report = report_gen.generate_html_report(
        metadata_list=metadata_list,
        anomalies=anomalies,
        map_files=map_files,
    )
    print_success(f"Rapport HTML: {html_report}")
    
    # Rapport JSON
    json_report = report_gen.generate_json_report(
        metadata_list=metadata_list,
        anomalies=anomalies,
    )
    print_success(f"Rapport JSON: {json_report}")
    
    return html_report, json_report


def main():
    """
    Fonction principale orchestrant l'analyse CLI.
    
    Cette fonction est le point d'entrée du programme. Elle :
    1. Parse les arguments de la ligne de commande
    2. Configure le logging
    3. Exécute l'analyse demandée
    4. Génère les sorties (rapports, cartes)
    """
    # Parse les arguments
    args = parse_arguments()
    
    # Configure le logging
    log_level = "DEBUG" if args.verbose else "INFO"
    logger = setup_logging(
        log_file=args.log_file,
        log_level=log_level,
        console_output=True,
    )
    
    # Affiche la bannière
    print_banner()
    
    # Crée les dossiers nécessaires
    Config.ensure_directories()
    
    # Détermine le dossier de sortie
    output_dir = args.output or str(Config.BASE_DIR / "output")
    
    # Variables pour stocker les résultats
    metadata_list = []
    anomalies = []
    map_files = []
    
    # --- Analyse d'une image unique ---
    if args.image:
        metadata = analyze_single_image(args.image, verbose=args.verbose)
        if metadata:
            metadata_list = [metadata]
            
            # Détection d'anomalies sur une seule image (limité)
            if args.detect_anomalies:
                print_warning("La détection d'anomalies nécessite plusieurs images")
        
        # Génération de carte pour une seule image
        if args.generate_map and metadata and metadata.get("gps"):
            maps_dir = Path(output_dir) / "maps"
            map_gen = MapGenerator(output_dir=str(maps_dir))
            map_file = map_gen.generate_full_map(
                metadata_list=[metadata],
                title=f"Localisation: {metadata['filename']}",
            )
            if map_file:
                map_files.append(map_file)
                print_success(f"Carte générée: {map_file}")
    
    # --- Analyse d'un dossier ---
    elif args.directory:
        metadata_list, anomalies, map_files = analyze_directory(
            directory=args.directory,
            detect_anomalies=args.detect_anomalies,
            generate_map=args.generate_map,
            allowed_countries=args.allowed_countries,
            max_speed=args.max_speed,
            max_distance=args.max_distance,
            output_dir=output_dir,
        )
    
    # --- Génération du rapport complet ---
    if args.full_report and metadata_list:
        html_report, json_report = generate_full_report(
            metadata_list=metadata_list,
            anomalies=anomalies,
            map_files=map_files,
            output_dir=output_dir,
        )
        
        print_section("Résumé")
        print_success(f"Analyse terminée avec succès!")
        print_info(f"Dossier de sortie: {output_dir}")
        print_info(f"Images analysées: {len(metadata_list)}")
        print_info(f"Anomalies détectées: {len(anomalies)}")
        print_info(f"Cartes générées: {len(map_files)}")
        
        if html_report:
            print_info(f"Rapport HTML: {html_report}")
    
    # --- Résumé simple si pas de rapport complet ---
    elif metadata_list:
        print_section("Résumé")
        print_success(f"Analyse terminée: {len(metadata_list)} image(s)")
        if anomalies:
            print_warning(f"{len(anomalies)} anomalie(s) détectée(s)")
        if map_files:
            print_info(f"Cartes: {', '.join(map_files)}")
    
    print()  # Ligne vide finale


if __name__ == "__main__":
    # Point d'entrée du programme
    # Ce bloc s'assure que main() n'est appelé que si le script est exécuté
    # directement (pas importé comme module)
    try:
        main()
    except KeyboardInterrupt:
        print_error("\nOpération annulée par l'utilisateur")
        sys.exit(1)
    except Exception as e:
        print_error(f"Erreur fatale: {e}")
        logging.exception("Erreur non gérée")
        sys.exit(1)
