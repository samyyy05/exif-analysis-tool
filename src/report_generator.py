#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
src/report_generator.py - Génération de rapports d'analyse

Ce module génère des rapports détaillés au format HTML et optionnellement PDF
présentant les résultats de l'analyse EXIF : métadonnées extraites, anomalies
détectées, cartes générées, et statistiques.

Types de rapports:
    - Rapport HTML complet avec styles CSS intégrés
    - Résumé exécutif pour les décideurs
    - Rapport technique détaillé pour les analystes
    - Export JSON des données brutes
"""

import json
import logging
from typing import Dict, List, Optional, Any
from pathlib import Path
from datetime import datetime

from jinja2 import Template

from .anomaly_detector import Anomaly

logger = logging.getLogger(__name__)


class ReportGenerator:
    """
    Générateur de rapports d'analyse EXIF.
    
    Attributes:
        output_dir: Dossier où sauvegarder les rapports
        template_dir: Dossier contenant les templates Jinja2
    """
    
    # Template HTML principal du rapport
    HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{{ title }}</title>
    <style>
        :root {
            --primary: #2563eb;
            --danger: #dc2626;
            --warning: #f59e0b;
            --success: #16a34a;
            --gray-100: #f3f4f6;
            --gray-200: #e5e7eb;
            --gray-600: #4b5563;
            --gray-800: #1f2937;
        }
        
        * { margin: 0; padding: 0; box-sizing: border-box; }
        
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            line-height: 1.6;
            color: var(--gray-800);
            background: #f8fafc;
        }
        
        .container {
            max-width: 1200px;
            margin: 0 auto;
            padding: 20px;
        }
        
        /* Header */
        .header {
            background: linear-gradient(135deg, var(--primary), #1d4ed8);
            color: white;
            padding: 40px;
            border-radius: 12px;
            margin-bottom: 30px;
            box-shadow: 0 4px 20px rgba(37, 99, 235, 0.2);
        }
        
        .header h1 { font-size: 2em; margin-bottom: 10px; }
        .header .meta { opacity: 0.9; font-size: 0.95em; }
        
        /* Cards */
        .card {
            background: white;
            border-radius: 12px;
            padding: 24px;
            margin-bottom: 24px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }
        
        .card h2 {
            font-size: 1.4em;
            margin-bottom: 16px;
            padding-bottom: 8px;
            border-bottom: 2px solid var(--gray-200);
            color: var(--gray-800);
        }
        
        /* Summary stats */
        .stats-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 16px;
            margin-bottom: 24px;
        }
        
        .stat-card {
            background: white;
            border-radius: 12px;
            padding: 20px;
            text-align: center;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
            border-top: 4px solid var(--primary);
        }
        
        .stat-card.critical { border-top-color: var(--danger); }
        .stat-card.high { border-top-color: var(--warning); }
        .stat-card.success { border-top-color: var(--success); }
        
        .stat-value {
            font-size: 2.5em;
            font-weight: bold;
            color: var(--gray-800);
        }
        
        .stat-label {
            color: var(--gray-600);
            font-size: 0.9em;
            margin-top: 4px;
        }
        
        /* Anomalies table */
        .anomalies-table {
            width: 100%;
            border-collapse: collapse;
            margin-top: 12px;
        }
        
        .anomalies-table th {
            background: var(--gray-100);
            padding: 12px;
            text-align: left;
            font-weight: 600;
            color: var(--gray-600);
            font-size: 0.85em;
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }
        
        .anomalies-table td {
            padding: 12px;
            border-bottom: 1px solid var(--gray-200);
        }
        
        .anomalies-table tr:hover { background: var(--gray-100); }
        
        .severity-badge {
            display: inline-block;
            padding: 4px 12px;
            border-radius: 20px;
            font-size: 0.8em;
            font-weight: 600;
        }
        
        .severity-CRITICAL {
            background: #fecaca;
            color: #991b1b;
        }
        
        .severity-HIGH {
            background: #fde68a;
            color: #92400e;
        }
        
        .severity-MEDIUM {
            background: #bfdbfe;
            color: #1e40af;
        }
        
        .severity-LOW {
            background: #bbf7d0;
            color: #166534;
        }
        
        /* Photos grid */
        .photos-grid {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
            gap: 16px;
        }
        
        .photo-card {
            background: white;
            border-radius: 8px;
            padding: 16px;
            border: 1px solid var(--gray-200);
        }
        
        .photo-card.has-gps {
            border-left: 4px solid var(--success);
        }
        
        .photo-card.no-gps {
            border-left: 4px solid var(--gray-200);
            opacity: 0.7;
        }
        
        .photo-name {
            font-weight: 600;
            margin-bottom: 8px;
            word-break: break-all;
        }
        
        .photo-meta {
            font-size: 0.85em;
            color: var(--gray-600);
        }
        
        .photo-meta span {
            display: inline-block;
            margin-right: 12px;
            margin-bottom: 4px;
        }
        
        .gps-coords {
            font-family: 'Courier New', monospace;
            background: var(--gray-100);
            padding: 2px 8px;
            border-radius: 4px;
            font-size: 0.9em;
        }
        
        /* Maps section */
        .maps-links {
            display: flex;
            flex-wrap: wrap;
            gap: 12px;
            margin-top: 12px;
        }
        
        .map-link {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            padding: 12px 20px;
            background: var(--primary);
            color: white;
            text-decoration: none;
            border-radius: 8px;
            font-weight: 500;
            transition: background 0.2s;
        }
        
        .map-link:hover {
            background: #1d4ed8;
        }
        
        /* Footer */
        .footer {
            text-align: center;
            padding: 30px;
            color: var(--gray-600);
            font-size: 0.9em;
        }
        
        /* Severity summary */
        .severity-summary {
            display: flex;
            gap: 16px;
            flex-wrap: wrap;
            margin-top: 12px;
        }
        
        .severity-item {
            display: flex;
            align-items: center;
            gap: 8px;
            padding: 8px 16px;
            background: var(--gray-100);
            border-radius: 8px;
        }
        
        .severity-dot {
            width: 12px;
            height: 12px;
            border-radius: 50%;
        }
        
        .dot-CRITICAL { background: var(--danger); }
        .dot-HIGH { background: var(--warning); }
        .dot-MEDIUM { background: var(--primary); }
        .dot-LOW { background: var(--success); }
        
        @media print {
            .header { background: var(--primary) !important; -webkit-print-color-adjust: exact; }
            .card { break-inside: avoid; }
        }
    </style>
</head>
<body>
    <div class="container">
        <!-- Header -->
        <div class="header">
            <h1>{{ title }}</h1>
            <div class="meta">
                <p>Généré le {{ generation_date }} à {{ generation_time }}</p>
                <p>{{ total_images }} image(s) analysée(s) | {{ total_with_gps }} avec données GPS | {{ total_anomalies }} anomalie(s) détectée(s)</p>
            </div>
        </div>
        
        <!-- Summary Stats -->
        <div class="stats-grid">
            <div class="stat-card critical">
                <div class="stat-value">{{ critical_count }}</div>
                <div class="stat-label">Anomalies critiques</div>
            </div>
            <div class="stat-card high">
                <div class="stat-value">{{ high_count }}</div>
                <div class="stat-label">Anomalies élevées</div>
            </div>
            <div class="stat-card success">
                <div class="stat-value">{{ total_with_gps }}</div>
                <div class="stat-label">Photos géolocalisées</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">{{ total_images }}</div>
                <div class="stat-label">Total images analysées</div>
            </div>
        </div>
        
        <!-- Executive Summary -->
        <div class="card">
            <h2>Résumé exécutif</h2>
            <p>{{ executive_summary }}</p>
            
            <div class="severity-summary">
                {% for severity, count in severity_summary.items() %}
                <div class="severity-item">
                    <span class="severity-dot dot-{{ severity }}"></span>
                    <span><strong>{{ severity }}:</strong> {{ count }}</span>
                </div>
                {% endfor %}
            </div>
        </div>
        
        <!-- Anomalies Detail -->
        {% if anomalies %}
        <div class="card">
            <h2>Détail des anomalies ({{ anomalies|length }})</h2>
            <table class="anomalies-table">
                <thead>
                    <tr>
                        <th>Type</th>
                        <th>Sévérité</th>
                        <th>Description</th>
                        <th>Fichiers concernés</th>
                        <th>Coordonnées</th>
                    </tr>
                </thead>
                <tbody>
                    {% for anomaly in anomalies %}
                    <tr>
                        <td><strong>{{ anomaly.type }}</strong></td>
                        <td><span class="severity-badge severity-{{ anomaly.severity }}">{{ anomaly.severity }}</span></td>
                        <td>{{ anomaly.description }}</td>
                        <td>{{ anomaly.affected_files|join(', ') }}</td>
                        <td>
                            {% if anomaly.coordinates %}
                            <span class="gps-coords">{{ "%.4f"|format(anomaly.coordinates[0]) }}, {{ "%.4f"|format(anomaly.coordinates[1]) }}</span>
                            {% else %}
                            N/A
                            {% endif %}
                        </td>
                    </tr>
                    {% endfor %}
                </tbody>
            </table>
        </div>
        {% endif %}
        
        <!-- Maps -->
        {% if map_files %}
        <div class="card">
            <h2>Cartes générées</h2>
            <p>Cliquez sur les liens ci-dessous pour ouvrir les cartes interactives dans votre navigateur :</p>
            <div class="maps-links">
                {% for map_file in map_files %}
                <a href="{{ map_file }}" class="map-link" target="_blank">
                    🗺️ {{ map_file.name }}
                </a>
                {% endfor %}
            </div>
        </div>
        {% endif %}
        
        <!-- Photos Detail -->
        <div class="card">
            <h2>Détail des images analysées ({{ total_images }})</h2>
            <div class="photos-grid">
                {% for photo in photos_detail %}
                <div class="photo-card {{ 'has-gps' if photo.has_gps else 'no-gps' }}">
                    <div class="photo-name">{{ photo.filename }}</div>
                    <div class="photo-meta">
                        {% if photo.has_gps %}
                        <span>📍 <span class="gps-coords">{{ "%.4f"|format(photo.gps.latitude) }}, {{ "%.4f"|format(photo.gps.longitude) }}</span></span>
                        {% if photo.gps.altitude %}
                        <span>⛰️ {{ "%.0f"|format(photo.gps.altitude) }}m</span>
                        {% endif %}
                        {% else %}
                        <span>❌ Pas de données GPS</span>
                        {% endif %}
                        <br>
                        {% if photo.timestamp %}
                        <span>📅 {{ photo.timestamp }}</span>
                        {% endif %}
                        {% if photo.device.make or photo.device.model %}
                        <span>📷 {{ photo.device.make }} {{ photo.device.model }}</span>
                        {% endif %}
                        <br>
                        <span>📐 {{ photo.dimensions.width }}x{{ photo.dimensions.height }}</span>
                        <span>💾 {{ photo.file_size }}</span>
                    </div>
                </div>
                {% endfor %}
            </div>
        </div>
        
        <!-- Footer -->
        <div class="footer">
            <p>Rapport généré par EXIF Analyzer v{{ version }} | {{ generation_date }} {{ generation_time }}</p>
        </div>
    </div>
</body>
</html>
"""
    
    def __init__(self, output_dir: str = "static/reports"):
        """
        Initialise le générateur de rapports.
        
        Args:
            output_dir: Dossier de sortie pour les rapports
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"ReportGenerator initialisé (output: {self.output_dir})")
    
    def generate_html_report(
        self,
        metadata_list: List[Dict[str, Any]],
        anomalies: List[Anomaly],
        map_files: Optional[List[str]] = None,
        title: Optional[str] = None,
        filename: Optional[str] = None,
    ) -> str:
        """
        Génère un rapport HTML complet.
        
        Args:
            metadata_list: Liste des métadonnées EXIF
            anomalies: Liste des anomalies détectées
            map_files: Liste des chemins des cartes générées
            title: Titre du rapport
            filename: Nom du fichier de sortie
            
        Returns:
            str: Chemin du fichier HTML généré
        """
        now = datetime.now()
        
        # Titre par défaut
        if title is None:
            title = "Rapport d'analyse EXIF - Détection de géolocalisations suspectes"
        
        # Compte les statistiques
        total_images = len(metadata_list)
        total_with_gps = sum(1 for m in metadata_list if m.get("gps"))
        total_anomalies = len(anomalies)
        
        # Compte par sévérité
        severity_summary = {}
        critical_count = high_count = 0
        for a in anomalies:
            severity_summary[a.severity] = severity_summary.get(a.severity, 0) + 1
            if a.severity == "CRITICAL":
                critical_count += 1
            elif a.severity == "HIGH":
                high_count += 1
        
        # Génère le résumé exécutif
        executive_summary = self._generate_executive_summary(
            total_images, total_with_gps, total_anomalies, 
            critical_count, high_count, anomalies
        )
        
        # Prépare les données des photos
        photos_detail = []
        for meta in metadata_list:
            gps = meta.get("gps")
            photos_detail.append({
                "filename": meta.get("filename", "Inconnu"),
                "has_gps": gps is not None,
                "gps": type('GPS', (), {
                    'latitude': gps.get("latitude", 0) if gps else 0,
                    'longitude': gps.get("longitude", 0) if gps else 0,
                    'altitude': gps.get("altitude") if gps else None,
                })(),
                "timestamp": meta.get("timestamp_iso", "N/A"),
                "device": meta.get("device", {}),
                "dimensions": meta.get("dimensions", {"width": 0, "height": 0}),
                "file_size": self._format_file_size(meta.get("file_size", 0)),
            })
        
        # Prépare les chemins des cartes
        map_paths = [Path(f) for f in (map_files or [])]
        
        # Rendu du template
        template = Template(self.HTML_TEMPLATE)
        html_content = template.render(
            title=title,
            generation_date=now.strftime("%d/%m/%Y"),
            generation_time=now.strftime("%H:%M:%S"),
            total_images=total_images,
            total_with_gps=total_with_gps,
            total_anomalies=total_anomalies,
            critical_count=critical_count,
            high_count=high_count,
            severity_summary=severity_summary,
            executive_summary=executive_summary,
            anomalies=anomalies,
            map_files=map_paths,
            photos_detail=photos_detail,
            version="1.0.0",
        )
        
        # Sauvegarde
        if filename is None:
            filename = f"report_{now.strftime('%Y%m%d_%H%M%S')}.html"
        
        output_path = self.output_dir / filename
        output_path.write_text(html_content, encoding="utf-8")
        
        logger.info(f"Rapport HTML généré: {output_path}")
        
        return str(output_path.absolute())
    
    def generate_json_report(
        self,
        metadata_list: List[Dict[str, Any]],
        anomalies: List[Anomaly],
        filename: Optional[str] = None,
    ) -> str:
        """
        Génère un rapport au format JSON (données brutes).
        
        Args:
            metadata_list: Liste des métadonnées EXIF
            anomalies: Liste des anomalies
            filename: Nom du fichier de sortie
            
        Returns:
            str: Chemin du fichier JSON généré
        """
        report_data = {
            "generated_at": datetime.now().isoformat(),
            "version": "1.0.0",
            "summary": {
                "total_images": len(metadata_list),
                "total_with_gps": sum(1 for m in metadata_list if m.get("gps")),
                "total_anomalies": len(anomalies),
            },
            "anomalies": [a.to_dict() for a in anomalies],
            "images": metadata_list,
        }
        
        if filename is None:
            filename = f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        
        output_path = self.output_dir / filename
        
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(report_data, f, indent=2, ensure_ascii=False, default=str)
        
        logger.info(f"Rapport JSON généré: {output_path}")
        
        return str(output_path.absolute())
    
    def _generate_executive_summary(
        self,
        total_images: int,
        total_with_gps: int,
        total_anomalies: int,
        critical_count: int,
        high_count: int,
        anomalies: List[Anomaly],
    ) -> str:
        """
        Génère un résumé exécutif en langage naturel.
        
        Args:
            total_images: Nombre total d'images
            total_with_gps: Nombre d'images avec GPS
            total_anomalies: Nombre total d'anomalies
            critical_count: Nombre d'anomalies critiques
            high_count: Nombre d'anomalies élevées
            anomalies: Liste détaillée des anomalies
            
        Returns:
            str: Résumé en langage naturel
        """
        parts = []
        
        # Introduction
        parts.append(
            f"Sur {total_images} image(s) analysée(s), "
            f"{total_with_gps} contien(nen)t des données GPS exploitables. "
        )
        
        if total_anomalies == 0:
            parts.append("Aucune anomalie de géolocalisation n'a été détectée. ")
            parts.append("Le profil de géolocalisation apparaît normal.")
            return "".join(parts)
        
        parts.append(
            f"{total_anomalies} anomalie(s) ont été identifiée(s), "
            f"dont {critical_count} critique(s) et {high_count} de niveau élevé. "
        )
        
        # Types d'anomalies détectées
        anomaly_types = set(a.type for a in anomalies)
        if "SPEED" in anomaly_types:
            speed_anomalies = [a for a in anomalies if a.type == "SPEED"]
            max_speed = max(
                (a.details.get("speed_kmh", 0) for a in speed_anomalies),
                default=0
            )
            parts.append(
                f"Des vitesses de déplacement impossibles ont été détectées "
                f"(maximum: {max_speed:.0f} km/h), suggérant des photos prises "
                f"à des localisations très éloignées dans un intervalle de temps court. "
            )
        
        if "COUNTRY" in anomaly_types:
            countries = set()
            for a in anomalies:
                if a.type == "COUNTRY":
                    countries.add(a.details.get("country", "Inconnu"))
            parts.append(
                f"Des photos ont été prises dans des pays non autorisés: "
                f"{', '.join(countries)}. "
            )
        
        if "ZERO_COORDS" in anomaly_types:
            count = len([a for a in anomalies if a.type == "ZERO_COORDS"])
            parts.append(
                f"{count} photo(s) présente(nt) des coordonnées GPS nulles (0,0), "
                f"ce qui peut indiquer une valeur par défaut ou une manipulation. "
            )
        
        if critical_count > 0:
            parts.append(
                "<strong>Une investigation immédiate est recommandée "
                "en raison de la présence d'anomalies critiques.</strong>"
            )
        elif high_count > 0:
            parts.append(
                "<strong>Une investigation est recommandée "
                "pour les anomalies de niveau élevé.</strong>"
            )
        
        return "".join(parts)
    
    @staticmethod
    def _format_file_size(size_bytes: int) -> str:
        """
        Formate une taille en octets en chaîne lisible.
        
        Args:
            size_bytes: Taille en octets
            
        Returns:
            str: Format lisible (ex: "2.5 Mo")
        """
        for unit in ["o", "Ko", "Mo", "Go"]:
            if size_bytes < 1024.0:
                return f"{size_bytes:.1f} {unit}"
            size_bytes /= 1024.0
        return f"{size_bytes:.1f} To"
