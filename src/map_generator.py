#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
src/map_generator.py - Génération de cartes interactives

Ce module génère des cartes interactives HTML avec Folium (basé sur Leaflet.js)
pour visualiser les emplacements GPS extraits des images et mettre en évidence
les anomalies détectées.

Fonctionnalités:
    - Carte avec marqueurs pour chaque photo (colorés par statut)
    - Lignes de trajectoire entre points consécutifs
    - Marqueurs d'anomalies en rouge avec popup explicatif
    - Heatmap de densité des points GPS
    - Clusters de marqueurs pour les grandes quantités de photos
    - Légende interactive

Types de cartes générées:
    - Carte standard avec trajectoire
    - Carte des anomalies uniquement
    - Heatmap de densité
"""

import logging
from typing import Dict, List, Optional, Any
from pathlib import Path
from datetime import datetime

import folium
from folium.plugins import MarkerCluster, HeatMap
from folium import Icon

from .gps_utils import GPSUtils
from .anomaly_detector import Anomaly

logger = logging.getLogger(__name__)


class MapGenerator:
    """
    Générateur de cartes interactives Folium pour visualiser les données GPS.
    
    Attributes:
        output_dir: Dossier où sauvegarder les cartes générées
        default_tiles: Fond de carte par défaut (OpenStreetMap)
    """
    
    # Couleurs des marqueurs selon le statut
    MARKER_COLORS = {
        "normal": "blue",      # Point GPS normal
        "anomaly_critical": "red",     # Anomalie CRITIQUE
        "anomaly_high": "orange",      # Anomalie HIGH
        "anomaly_medium": "yellow",    # Anomalie MEDIUM
        "anomaly_low": "lightblue",    # Anomalie LOW
        "start": "green",              # Point de départ
        "end": "purple",               # Point d'arrivée
    }
    
    # Icônes pour les différents types
    MARKER_ICONS = {
        "normal": "camera",
        "anomaly": "exclamation-triangle",
        "start": "play",
        "end": "stop",
    }
    
    def __init__(self, output_dir: str = "static/maps"):
        """
        Initialise le générateur de cartes.
        
        Args:
            output_dir: Dossier de sortie pour les fichiers HTML
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"MapGenerator initialisé (output: {self.output_dir})")
    
    def generate_full_map(
        self,
        metadata_list: List[Dict[str, Any]],
        anomalies: Optional[List[Anomaly]] = None,
        title: str = "Carte des géolocalisations",
        filename: Optional[str] = None,
    ) -> str:
        """
        Génère une carte complète avec trajectoire et anomalies.
        
        C'est la méthode principale qui crée une carte interactive contenant:
        - Un marqueur pour chaque photo avec coordonnées GPS
        - Des lignes connectant les points chronologiques
        - Des marqueurs spéciaux pour les anomalies
        - Une légende explicative
        
        Args:
            metadata_list: Liste des métadonnées EXIF
            anomalies: Liste des anomalies détectées (optionnel)
            title: Titre de la carte
            filename: Nom du fichier de sortie (auto-généré si None)
            
        Returns:
            str: Chemin absolu du fichier HTML généré
        """
        # Filtre les entrées avec coordonnées GPS
        gps_points = self._extract_gps_points(metadata_list)
        
        if not gps_points:
            logger.warning("Aucun point GPS à afficher sur la carte")
            return None
        
        # Calcule le centre de la carte (centroïde des points)
        center = GPSUtils.calculate_centroid(
            [(p["lat"], p["lon"]) for p in gps_points]
        )
        
        # Crée la carte Folium
        m = folium.Map(
            location=[center[0], center[1]],
            zoom_start=6,  # Niveau de zoom initial (1=monde, 18=bâtiment)
            tiles="OpenStreetMap",
            title=title,
        )
        
        # Ajoute plusieurs fonds de carte
        folium.TileLayer("CartoDB positron", name="Clair").add_to(m)
        folium.TileLayer("CartoDB dark_matter", name="Sombre").add_to(m)
        folium.TileLayer(
            tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
            attr="Esri",
            name="Satellite",
            overlay=False,
            control=True,
        ).add_to(m)
        
        # Crée un groupe de clusters pour les marqueurs normaux
        marker_cluster = MarkerCluster(name="Photos (clusters)").add_to(m)
        
        # Index des fichiers avec anomalies pour les marquer différemment
        anomalous_files = set()
        file_anomalies = {}
        if anomalies:
            for anomaly in anomalies:
                for f in anomaly.affected_files:
                    anomalous_files.add(f)
                    if f not in file_anomalies:
                        file_anomalies[f] = []
                    file_anomalies[f].append(anomaly)
        
        # --- Ajoute les marqueurs pour chaque point ---
        for i, point in enumerate(gps_points):
            filename = point.get("filename", "Inconnu")
            is_anomalous = filename in anomalous_files
            
            # Détermine la couleur et l'icône
            if i == 0:
                color = self.MARKER_COLORS["start"]
                icon = self.MARKER_ICONS["start"]
            elif i == len(gps_points) - 1:
                color = self.MARKER_COLORS["end"]
                icon = self.MARKER_ICONS["end"]
            elif is_anomalous:
                # Prend la sévérité la plus élevée
                max_severity = max(
                    (a.severity for a in file_anomalies.get(filename, [])),
                    key=lambda s: {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}.get(s, 0)
                )
                color = self.MARKER_COLORS.get(f"anomaly_{max_severity.lower()}", "red")
                icon = self.MARKER_ICONS["anomaly"]
            else:
                color = self.MARKER_COLORS["normal"]
                icon = self.MARKER_ICONS["normal"]
            
            # Construit le popup HTML
            popup_html = self._build_popup_html(point, file_anomalies.get(filename, []))
            
            # Ajoute le marqueur
            marker = folium.Marker(
                location=[point["lat"], point["lon"]],
                popup=folium.Popup(popup_html, max_width=400),
                tooltip=filename,
                icon=Icon(color=color, icon=icon, prefix="fa"),
            )
            
            # Ajoute au cluster ou directement à la carte
            if is_anomalous:
                marker.add_to(m)  # Anomalies toujours visibles
            else:
                marker.add_to(marker_cluster)
        
        # --- Ajoute les lignes de trajectoire ---
        if len(gps_points) > 1:
            trajectory = [(p["lat"], p["lon"]) for p in gps_points]
            folium.PolyLine(
                locations=trajectory,
                color="blue",
                weight=2,
                opacity=0.6,
                tooltip="Trajectoire",
                name="Trajectoire",
            ).add_to(m)
        
        # --- Ajoute les cercles d'anomalies ---
        if anomalies:
            anomaly_group = folium.FeatureGroup(name="Zones d'anomalies")
            for anomaly in anomalies:
                if anomaly.coordinates:
                    color = {
                        "CRITICAL": "red",
                        "HIGH": "orange", 
                        "MEDIUM": "yellow",
                        "LOW": "blue",
                    }.get(anomaly.severity, "gray")
                    
                    folium.CircleMarker(
                        location=[anomaly.coordinates[0], anomaly.coordinates[1]],
                        radius=10,
                        color=color,
                        fill=True,
                        fillColor=color,
                        fillOpacity=0.3,
                        popup=folium.Popup(
                            f"<b>{anomaly.type}</b><br>{anomaly.description}<br>"
                            f"Sévérité: {anomaly.severity}",
                            max_width=300,
                        ),
                    ).add_to(anomaly_group)
            anomaly_group.add_to(m)
        
        # --- Ajoute la légende ---
        legend_html = self._build_legend_html()
        m.get_root().html.add_child(folium.Element(legend_html))
        
        # --- Contrôles de la carte ---
        folium.LayerControl(collapsed=False).add_to(m)
        
        # --- Sauvegarde ---
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"map_{timestamp}.html"
        
        output_path = self.output_dir / filename
        m.save(str(output_path))
        
        logger.info(f"Carte générée: {output_path} ({len(gps_points)} points)")
        
        return str(output_path.absolute())
    
    def generate_anomaly_map(
        self,
        anomalies: List[Anomaly],
        title: str = "Carte des anomalies",
        filename: Optional[str] = None,
    ) -> str:
        """
        Génère une carte ne montrant que les anomalies.
        
        Args:
            anomalies: Liste des anomalies à afficher
            title: Titre de la carte
            filename: Nom du fichier de sortie
            
        Returns:
            str: Chemin du fichier HTML généré
        """
        if not anomalies:
            logger.warning("Aucune anomalie à afficher")
            return None
        
        # Filtre les anomalies avec coordonnées
        geo_anomalies = [a for a in anomalies if a.coordinates]
        
        if not geo_anomalies:
            logger.warning("Aucune anomalie avec coordonnées géographiques")
            return None
        
        # Centre sur la première anomalie
        center_lat = sum(a.coordinates[0] for a in geo_anomalies) / len(geo_anomalies)
        center_lon = sum(a.coordinates[1] for a in geo_anomalies) / len(geo_anomalies)
        
        m = folium.Map(
            location=[center_lat, center_lon],
            zoom_start=4,
            tiles="CartoDB positron",
        )
        
        # Ajoute chaque anomalie comme marqueur
        for anomaly in geo_anomalies:
            color = {
                "CRITICAL": "red",
                "HIGH": "orange",
                "MEDIUM": "yellow", 
                "LOW": "blue",
            }.get(anomaly.severity, "gray")
            
            popup_content = f"""
            <div style="min-width: 250px;">
                <h4 style="color: {color}; margin-bottom: 5px;">
                    ⚠️ {anomaly.type}
                </h4>
                <p><b>Sévérité:</b> {anomaly.severity}</p>
                <p><b>Description:</b> {anomaly.description}</p>
                <p><b>Fichiers:</b> {', '.join(anomaly.affected_files)}</p>
                <hr style="margin: 8px 0;">
                <p style="font-size: 0.9em; color: #666;">
                    Coord: {anomaly.coordinates[0]:.4f}, {anomaly.coordinates[1]:.4f}
                </p>
            </div>
            """
            
            folium.Marker(
                location=[anomaly.coordinates[0], anomaly.coordinates[1]],
                popup=folium.Popup(popup_content, max_width=400),
                tooltip=f"{anomaly.type} ({anomaly.severity})",
                icon=Icon(color=color, icon="exclamation-triangle", prefix="fa"),
            ).add_to(m)
        
        # Sauvegarde
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"anomaly_map_{timestamp}.html"
        
        output_path = self.output_dir / filename
        m.save(str(output_path))
        
        logger.info(f"Carte d'anomalies générée: {output_path}")
        
        return str(output_path.absolute())
    
    def generate_heatmap(
        self,
        metadata_list: List[Dict[str, Any]],
        filename: Optional[str] = None,
    ) -> str:
        """
        Génère une heatmap de densité des points GPS.
        
        Args:
            metadata_list: Liste des métadonnées EXIF
            filename: Nom du fichier de sortie
            
        Returns:
            str: Chemin du fichier HTML généré
        """
        gps_points = self._extract_gps_points(metadata_list)
        
        if not gps_points:
            logger.warning("Aucun point GPS pour la heatmap")
            return None
        
        center = GPSUtils.calculate_centroid(
            [(p["lat"], p["lon"]) for p in gps_points]
        )
        
        m = folium.Map(
            location=[center[0], center[1]],
            zoom_start=4,
            tiles="CartoDB dark_matter",
        )
        
        # HeatMap attend une liste de [lat, lon, intensité]
        heat_data = [[p["lat"], p["lon"], 1.0] for p in gps_points]
        
        HeatMap(
            data=heat_data,
            radius=15,
            blur=25,
            max_zoom=10,
            name="Densité des photos",
        ).add_to(m)
        
        folium.LayerControl().add_to(m)
        
        # Sauvegarde
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"heatmap_{timestamp}.html"
        
        output_path = self.output_dir / filename
        m.save(str(output_path))
        
        logger.info(f"Heatmap générée: {output_path}")
        
        return str(output_path.absolute())
    
    def _extract_gps_points(self, metadata_list: List[Dict]) -> List[Dict]:
        """
        Extrait les points GPS à partir des métadonnées.
        
        Args:
            metadata_list: Liste des métadonnées
            
        Returns:
            Liste de dicts avec lat, lon, filename, timestamp
        """
        points = []
        for meta in metadata_list:
            gps = meta.get("gps")
            if gps and gps.get("latitude") and gps.get("longitude"):
                points.append({
                    "lat": gps["latitude"],
                    "lon": gps["longitude"],
                    "altitude": gps.get("altitude"),
                    "filename": meta.get("filename", "Inconnu"),
                    "timestamp": meta.get("timestamp"),
                    "device": meta.get("device", {}),
                    "address": meta.get("address"),
                })
        
        # Trie par timestamp si disponible
        points.sort(key=lambda p: p["timestamp"] or datetime.min)
        
        return points
    
    def _build_popup_html(self, point: Dict, anomalies: List[Any]) -> str:
        """
        Construit le HTML du popup pour un marqueur.
        
        Args:
            point: Données du point GPS
            anomalies: Liste des anomalies associées à ce point
            
        Returns:
            str: HTML formaté
        """
        # Format DMS
        dms_str = GPSUtils.format_coordinate_dms(point["lat"], point["lon"])
        
        # Format timestamp
        timestamp_str = "Non disponible"
        if point.get("timestamp"):
            timestamp_str = point["timestamp"].strftime("%Y-%m-%d %H:%M:%S")
        
        # Info appareil
        device_str = "Non disponible"
        device = point.get("device", {})
        if device:
            parts = []
            if device.get("make"):
                parts.append(device["make"])
            if device.get("model"):
                parts.append(device["model"])
            device_str = " ".join(parts) if parts else "Non disponible"
        
        html = f"""
        <div style="min-width: 280px; font-family: Arial, sans-serif;">
            <h4 style="margin: 0 0 8px 0; color: #333; border-bottom: 2px solid #4CAF50; padding-bottom: 4px;">
                📷 {point.get('filename', 'Inconnu')}
            </h4>
            
            <table style="width: 100%; font-size: 0.9em;">
                <tr>
                    <td style="color: #666; padding: 2px 8px 2px 0;"><b>Coordonnées:</b></td>
                    <td>{point['lat']:.6f}, {point['lon']:.6f}</td>
                </tr>
                <tr>
                    <td style="color: #666;"><b>Format DMS:</b></td>
                    <td>{dms_str}</td>
                </tr>
        """
        
        if point.get("altitude"):
            html += f"""
                <tr>
                    <td style="color: #666;"><b>Altitude:</b></td>
                    <td>{point['altitude']:.1f} m</td>
                </tr>
            """
        
        html += f"""
                <tr>
                    <td style="color: #666;"><b>Date:</b></td>
                    <td>{timestamp_str}</td>
                </tr>
                <tr>
                    <td style="color: #666;"><b>Appareil:</b></td>
                    <td>{device_str}</td>
                </tr>
            </table>
        """
        
        # Ajoute les anomalies si présentes
        if anomalies:
            html += """
            <div style="margin-top: 10px; padding-top: 8px; border-top: 1px solid #ddd;">
                <h5 style="color: #d32f2f; margin: 0 0 6px 0;">⚠️ Anomalies détectées</h5>
            """
            for anomaly in anomalies:
                severity_color = {
                    "CRITICAL": "#d32f2f",
                    "HIGH": "#f57c00",
                    "MEDIUM": "#fbc02d",
                    "LOW": "#1976d2",
                }.get(anomaly.severity, "#666")
                
                html += f"""
                <div style="background: {severity_color}15; border-left: 3px solid {severity_color}; 
                            padding: 4px 8px; margin: 4px 0; border-radius: 0 4px 4px 0;">
                    <span style="color: {severity_color}; font-weight: bold; font-size: 0.85em;">
                        {anomaly.severity}
                    </span><br>
                    <span style="font-size: 0.85em;">{anomaly.description}</span>
                </div>
                """
            html += "</div>"
        
        html += "</div>"
        
        return html
    
    def _build_legend_html(self) -> str:
        """
        Construit le HTML de la légende de la carte.
        
        Returns:
            str: HTML de la légende positionnée en bas à droite
        """
        return """
        <div style="position: fixed; bottom: 50px; right: 50px; z-index: 1000; 
                    background: white; padding: 12px; border-radius: 8px; 
                    box-shadow: 0 2px 10px rgba(0,0,0,0.2); font-family: Arial, sans-serif;
                    font-size: 0.85em; min-width: 180px;">
            <h4 style="margin: 0 0 8px 0; color: #333;">Légende</h4>
            <div style="display: flex; align-items: center; margin: 4px 0;">
                <span style="background: #72b6b5; width: 12px; height: 12px; 
                           border-radius: 50%; display: inline-block; margin-right: 8px;"></span>
                <span>Photo normale</span>
            </div>
            <div style="display: flex; align-items: center; margin: 4px 0;">
                <span style="background: #28a745; width: 12px; height: 12px; 
                           border-radius: 50%; display: inline-block; margin-right: 8px;"></span>
                <span>Point de départ</span>
            </div>
            <div style="display: flex; align-items: center; margin: 4px 0;">
                <span style="background: #9c27b0; width: 12px; height: 12px; 
                           border-radius: 50%; display: inline-block; margin-right: 8px;"></span>
                <span>Point d'arrivée</span>
            </div>
            <div style="display: flex; align-items: center; margin: 4px 0;">
                <span style="background: #d32f2f; width: 12px; height: 12px; 
                           border-radius: 50%; display: inline-block; margin-right: 8px;"></span>
                <span>Anomalie critique</span>
            </div>
            <div style="display: flex; align-items: center; margin: 4px 0;">
                <span style="background: #f57c00; width: 12px; height: 12px; 
                           border-radius: 50%; display: inline-block; margin-right: 8px;"></span>
                <span>Anomalie élevée</span>
            </div>
            <div style="display: flex; align-items: center; margin: 4px 0;">
                <span style="background: #1976d2; width: 12px; height: 12px; 
                           border-radius: 50%; display: inline-block; margin-right: 8px;"></span>
                <span>Trajectoire</span>
            </div>
        </div>
        """
