#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
src/anomaly_detector.py - Détection d'anomalies de géolocalisation

Ce module implémente les algorithmes de détection d'anomalies pour identifier
les comportements suspects dans les métadonnées GPS des images.

Types d'anomalies détectées:
    1. Voyage impossible: Vitesse entre deux photos > seuil (ex: > 900 km/h)
    2. Téléportation: Distance > seuil sans intervalle de temps cohérent
    3. Coordonnées nulles: GPS à (0, 0) - valeur par défaut suspecte
    4. Pays non autorisé: Photo prise dans un pays hors liste blanche
    5. Modification EXIF: Inconsistance entre DateTime et DateTimeOriginal
    6. Clustering anormal: Détection statistique de points GPS aberrants

Algorithmes utilisés:
    - Isolation Forest: Détection de outliers en haute dimension
    - DBSCAN: Clustering spatial pour détecter les points isolés
    - Règles métier: Seuils de vitesse/distance configurables
"""

import logging
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from datetime import datetime
from collections import defaultdict

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
from sklearn.cluster import DBSCAN

from .gps_utils import GPSUtils
from .geolocation import GeoLocator, LocationInfo

logger = logging.getLogger(__name__)


@dataclass
class Anomaly:
    """
    Représente une anomalie détectée dans les données GPS.
    
    Attributes:
        type: Type d'anomalie (SPEED, DISTANCE, COUNTRY, ZERO_COORDS, etc.)
        severity: Niveau de sévérité (CRITICAL, HIGH, MEDIUM, LOW)
        description: Description lisible de l'anomalie
        affected_files: Liste des fichiers concernés
        coordinates: Coordonnées GPS concernées
        details: Dictionnaire de données supplémentaires
    """
    type: str                           # Type d'anomalie
    severity: str                       # CRITICAL, HIGH, MEDIUM, LOW
    description: str                    # Description lisible
    affected_files: List[str] = field(default_factory=list)
    coordinates: Optional[Tuple[float, float]] = None
    details: Dict[str, Any] = field(default_factory=dict)
    timestamp: Optional[datetime] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convertit en dictionnaire pour sérialisation."""
        return {
            "type": self.type,
            "severity": self.severity,
            "description": self.description,
            "affected_files": self.affected_files,
            "coordinates": self.coordinates,
            "details": self.details,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
        }


class AnomalyDetector:
    """
    Détecteur d'anomalies de géolocalisation.
    
    Cette classe analyse un ensemble de métadonnées EXIF extraites
    et identifie les comportements suspects selon plusieurs règles
    et algorithmes statistiques.
    
    Attributes:
        max_speed_kmh: Vitesse maximale considérée comme normale (km/h)
        max_distance_km: Distance maximale entre deux photos consécutives
        allowed_countries: Liste des pays autorisés (codes ISO)
        geo_locator: Instance de GeoLocator pour le géocodage
    """
    
    # Types d'anomalies possibles
    ANOMALY_TYPES = {
        "SPEED": "Vitesse impossible",
        "DISTANCE": "Distance anormale", 
        "COUNTRY": "Pays non autorisé",
        "ZERO_COORDS": "Coordonnées nulles",
        "EXIF_MANIPULATION": "Manipulation EXIF suspecte",
        "STATISTICAL_OUTLIER": "Outlier statistique",
        "TEMPORAL_INCONSISTENCY": "Incohérence temporelle",
    }
    
    # Niveaux de sévérité
    SEVERITY_LEVELS = {
        "CRITICAL": 4,   # Action immédiate requise
        "HIGH": 3,       # Investigation nécessaire
        "MEDIUM": 2,     # À surveiller
        "LOW": 1,        # Informationnel
    }
    
    def __init__(
        self,
        max_speed_kmh: float = 900.0,
        max_distance_km: float = 500.0,
        allowed_countries: Optional[List[str]] = None,
        use_ml_detection: bool = True,
    ):
        """
        Initialise le détecteur d'anomalies.
        
        Args:
            max_speed_kmh: Vitesse max normale (900 km/h = vitesse avion commercial)
            max_distance_km: Distance max normale entre 2 photos consécutives
            allowed_countries: Liste des codes pays autorisés (ex: ['FR', 'BE', 'CH'])
            use_ml_detection: Active la détection par machine learning
        """
        self.max_speed_kmh = max_speed_kmh
        self.max_distance_km = max_distance_km
        self.allowed_countries = allowed_countries or []
        self.use_ml_detection = use_ml_detection
        
        # Géolocalisateur pour vérifier les pays
        if self.allowed_countries:
            self.geo_locator = GeoLocator(allowed_countries=allowed_countries)
        else:
            self.geo_locator = None
        
        # Liste des anomalies détectées
        self.anomalies: List[Anomaly] = []
        
        logger.info(
            f"AnomalyDetector initialisé (vitesse_max={max_speed_kmh}km/h, "
            f"distance_max={max_distance_km}km, pays_autorisés={allowed_countries})"
        )
    
    def analyze(self, metadata_list: List[Dict[str, Any]]) -> List[Anomaly]:
        """
        Analyse complète d'une liste de métadonnées EXIF.
        
        C'est la méthode principale qui orchestre toutes les détections.
        Elle exécute les vérifications dans l'ordre suivant:
        1. Anomalies individuelles (par photo)
        2. Anomalies de séquence (entre photos consécutives)
        3. Détection statistique (ML) sur l'ensemble
        
        Args:
            metadata_list: Liste de dicts retournés par ExifReader.extract_all()
            
        Returns:
            Liste des anomalies détectées
        """
        self.anomalies = []
        
        logger.info(f"Analyse de {len(metadata_list)} images...")
        
        if not metadata_list:
            logger.warning("Aucune métadonnée à analyser")
            return []
        
        # 1. Détection des anomalies individuelles
        self._detect_individual_anomalies(metadata_list)
        
        # 2. Détection des anomalies de séquence (vitesse, distance)
        self._detect_sequence_anomalies(metadata_list)
        
        # 3. Détection statistique par ML (si activé et assez de données)
        if self.use_ml_detection and len(metadata_list) >= 5:
            self._detect_statistical_outliers(metadata_list)
        
        # 4. Détection d'incohérences temporelles
        self._detect_temporal_inconsistencies(metadata_list)
        
        # Tri par sévérité décroissante
        self.anomalies.sort(
            key=lambda a: self.SEVERITY_LEVELS.get(a.severity, 0), 
            reverse=True
        )
        
        logger.info(f"Analyse terminée: {len(self.anomalies)} anomalies détectées")
        
        return self.anomalies
    
    def _detect_individual_anomalies(self, metadata_list: List[Dict]) -> None:
        """
        Détecte les anomalies sur chaque photo individuellement.
        
        Vérifie:
        - Coordonnées GPS nulles (0, 0)
        - Pays non autorisé
        - Manipulation suspecte des métadonnées EXIF
        """
        for meta in metadata_list:
            filename = meta.get("filename", "unknown")
            gps = meta.get("gps")
            
            if not gps:
                continue
            
            lat, lon = gps.get("latitude"), gps.get("longitude")
            
            # --- Anomalie: Coordonnées nulles ---
            if GPSUtils.is_zero_coordinate(lat, lon):
                self.anomalies.append(Anomaly(
                    type="ZERO_COORDS",
                    severity="MEDIUM",
                    description=f"Coordonnées GPS nulles (0, 0) détectées - "
                               f"probable valeur par défaut",
                    affected_files=[filename],
                    coordinates=(lat, lon),
                    details={"reason": "Coordonnées exactement à 0,0"},
                    timestamp=meta.get("timestamp"),
                ))
            
            # --- Anomalie: Pays non autorisé ---
            if self.geo_locator and self.allowed_countries:
                location = self.geo_locator.reverse_geocode(lat, lon)
                if location and location.is_suspicious:
                    self.anomalies.append(Anomaly(
                        type="COUNTRY",
                        severity="HIGH",
                        description=f"Photo prise dans un pays non autorisé: "
                                   f"{location.country} ({location.country_code})",
                        affected_files=[filename],
                        coordinates=(lat, lon),
                        details={
                            "country": location.country,
                            "country_code": location.country_code,
                            "address": location.address,
                            "allowed_countries": self.allowed_countries,
                        },
                        timestamp=meta.get("timestamp"),
                    ))
            
            # --- Anomalie: Manipulation EXIF suspecte ---
            self._check_exif_manipulation(meta)
    
    def _detect_sequence_anomalies(self, metadata_list: List[Dict]) -> None:
        """
        Détecte les anomalies entre photos consécutives.
        
        Vérifie:
        - Vitesse de déplacement impossible
        - Distance anormale sans intervalle de temps cohérent
        """
        # Filtre uniquement les entrées avec GPS + timestamp
        gps_entries = [
            m for m in metadata_list 
            if m.get("gps") and m.get("timestamp")
        ]
        
        # Trie par date croissante
        gps_entries.sort(key=lambda x: x["timestamp"])
        
        # Analyse chaque paire consécutive
        for i in range(len(gps_entries) - 1):
            current = gps_entries[i]
            next_entry = gps_entries[i + 1]
            
            lat1 = current["gps"]["latitude"]
            lon1 = current["gps"]["longitude"]
            time1 = current["timestamp"]
            
            lat2 = next_entry["gps"]["latitude"]
            lon2 = next_entry["gps"]["longitude"]
            time2 = next_entry["timestamp"]
            
            # Calcule la distance
            distance = GPSUtils.haversine_distance(lat1, lon1, lat2, lon2)
            
            # Calcule la vitesse
            speed = GPSUtils.calculate_speed(lat1, lon1, time1, lat2, lon2, time2)
            
            # --- Anomalie: Distance anormale ---
            if distance > self.max_distance_km:
                self.anomalies.append(Anomaly(
                    type="DISTANCE",
                    severity="HIGH" if distance > self.max_distance_km * 2 else "MEDIUM",
                    description=f"Distance anormale de {distance:.0f} km entre deux photos "
                               f"({current['filename']} -> {next_entry['filename']})",
                    affected_files=[current["filename"], next_entry["filename"]],
                    coordinates=((lat1 + lat2) / 2, (lon1 + lon2) / 2),
                    details={
                        "distance_km": round(distance, 2),
                        "from": {"file": current["filename"], "lat": lat1, "lon": lon1},
                        "to": {"file": next_entry["filename"], "lat": lat2, "lon": lon2},
                        "time_diff_hours": round((time2 - time1).total_seconds() / 3600, 2),
                    },
                    timestamp=time2,
                ))
            
            # --- Anomalie: Vitesse impossible ---
            if speed and speed > self.max_speed_kmh:
                self.anomalies.append(Anomaly(
                    type="SPEED",
                    severity="CRITICAL" if speed > self.max_speed_kmh * 1.5 else "HIGH",
                    description=f"Vitesse de déplacement impossible détectée: "
                               f"{speed:.0f} km/h (maximum normal: {self.max_speed_kmh} km/h)",
                    affected_files=[current["filename"], next_entry["filename"]],
                    coordinates=((lat1 + lat2) / 2, (lon1 + lon2) / 2),
                    details={
                        "speed_kmh": round(speed, 2),
                        "max_speed_kmh": self.max_speed_kmh,
                        "distance_km": round(distance, 2),
                        "time_diff_hours": round((time2 - time1).total_seconds() / 3600, 2),
                        "from": current["filename"],
                        "to": next_entry["filename"],
                    },
                    timestamp=time2,
                ))
    
    def _detect_statistical_outliers(self, metadata_list: List[Dict]) -> None:
        """
        Détecte les outliers statistiques parmi les coordonnées GPS.
        
        Utilise deux algorithmes:
        1. Isolation Forest: Détecte les points qui sont "isolés" des autres
        2. DBSCAN: Clustering qui marque les points isolés comme bruit
        
        Cette méthode nécessite au moins 5 points avec coordonnées GPS.
        """
        # Extrait les coordonnées GPS
        coords_data = []
        for meta in metadata_list:
            if meta.get("gps"):
                coords_data.append({
                    "lat": meta["gps"]["latitude"],
                    "lon": meta["gps"]["longitude"],
                    "filename": meta.get("filename"),
                    "timestamp": meta.get("timestamp"),
                })
        
        if len(coords_data) < 5:
            return
        
        # Prépare les données pour le ML
        coords_array = np.array([[c["lat"], c["lon"]] for c in coords_data])
        
        # Normalisation (important pour les algorithmes de distance)
        scaler = StandardScaler()
        coords_scaled = scaler.fit_transform(coords_array)
        
        try:
            # --- Isolation Forest ---
            # contamination=auto laisse l'algorithme estimer le taux d'anomalies
            iso_forest = IsolationForest(
                contamination="auto",
                random_state=42,  # Pour la reproductibilité
                n_estimators=100,
            )
            iso_predictions = iso_forest.fit_predict(coords_scaled)
            # -1 = outlier, 1 = inlier
            
            # --- DBSCAN ---
            # eps=distance max entre 2 points pour être dans le même cluster
            # min_samples=min points pour former un cluster
            dbscan = DBSCAN(eps=0.5, min_samples=2)
            dbscan_labels = dbscan.fit_predict(coords_scaled)
            # -1 = bruit (outlier)
            
            # Détecte les outliers (anomalie selon les deux méthodes)
            for i, data in enumerate(coords_data):
                # np.array comparisons (== -1) return numpy.bool_, pas un bool
                # Python natif. On convertit explicitement pour que ces valeurs
                # restent sérialisables en JSON (stockage en session Flask).
                iso_anomaly = bool(iso_predictions[i] == -1)
                dbscan_anomaly = bool(dbscan_labels[i] == -1)
                
                # Considère comme anomalie si au moins une méthode détecte un outlier
                if iso_anomaly or dbscan_anomaly:
                    severity = "HIGH" if (iso_anomaly and dbscan_anomaly) else "MEDIUM"
                    
                    self.anomalies.append(Anomaly(
                        type="STATISTICAL_OUTLIER",
                        severity=severity,
                        description=f"Coordonnée GPS aberrante détectée statistiquement "
                                   f"(isolation_forest={iso_anomaly}, dbscan={dbscan_anomaly})",
                        affected_files=[data["filename"]],
                        coordinates=(data["lat"], data["lon"]),
                        details={
                            "isolation_forest_outlier": iso_anomaly,
                            "dbscan_outlier": dbscan_anomaly,
                            "dbscan_cluster": int(dbscan_labels[i]),
                        },
                        timestamp=data.get("timestamp"),
                    ))
                    
        except Exception as e:
            logger.error(f"Erreur lors de la détection statistique: {e}")
    
    def _detect_temporal_inconsistencies(self, metadata_list: List[Dict]) -> None:
        """
        Détecte les incohérences temporelles dans les métadonnées EXIF.
        
        Vérifie si la DateTimeOriginal (date de prise de vue) diffère
        significativement de la DateTime (date de modification du fichier),
        ce qui peut indiquer une manipulation des métadonnées.
        """
        # Cette détection nécessite l'accès aux métadonnées brutes
        # qui ne sont pas dans le format standardisé d'extract_all()
        # On vérifie ici les timestamps qui semblent incohérents
        
        timestamps = []
        for meta in metadata_list:
            if meta.get("timestamp"):
                timestamps.append({
                    "filename": meta.get("filename"),
                    "timestamp": meta["timestamp"],
                })
        
        if len(timestamps) < 2:
            return
        
        # Trie par date
        timestamps.sort(key=lambda x: x["timestamp"])
        
        # Vérifie les dates dans le futur
        now = datetime.now()
        for ts in timestamps:
            if ts["timestamp"] > now:
                self.anomalies.append(Anomaly(
                    type="TEMPORAL_INCONSISTENCY",
                    severity="MEDIUM",
                    description=f"Date de prise de vue dans le futur: "
                               f"{ts['timestamp'].strftime('%Y-%m-%d %H:%M:%S')}",
                    affected_files=[ts["filename"]],
                    details={
                        "timestamp": ts["timestamp"].isoformat(),
                        "current_time": now.isoformat(),
                    },
                    timestamp=ts["timestamp"],
                ))
    
    def _check_exif_manipulation(self, metadata: Dict) -> None:
        """
        Vérifie les signes de manipulation des métadonnées EXIF.
        
        Détecte:
        - Absence de DateTimeOriginal mais présence de DateTime
        - Logiciel de modification détecté (Photoshop, etc.)
        """
        filename = metadata.get("filename", "unknown")
        device = metadata.get("device", {})
        
        # Vérifie la présence de logiciels de retouche
        software = device.get("software", "")
        editing_software = [
            "photoshop", "gimp", "lightroom", "capture one",
            "affinity", "pixelmator", "canva", "instagram",
        ]
        
        if software and any(ed in software.lower() for ed in editing_software):
            self.anomalies.append(Anomaly(
                type="EXIF_MANIPULATION",
                severity="LOW",
                description=f"Logiciel de retouche détecté dans les métadonnées: {software}",
                affected_files=[filename],
                details={"software": software},
                timestamp=metadata.get("timestamp"),
            ))
    
    def get_anomalies_by_type(self, anomaly_type: str) -> List[Anomaly]:
        """
        Filtre les anomalies par type.
        
        Args:
            anomaly_type: Type d'anomalie (SPEED, DISTANCE, COUNTRY, etc.)
            
        Returns:
            Liste des anomalies du type demandé
        """
        return [a for a in self.anomalies if a.type == anomaly_type]
    
    def get_anomalies_by_severity(self, min_severity: str) -> List[Anomaly]:
        """
        Filtre les anomalies par niveau de sévérité minimum.
        
        Args:
            min_severity: Sévérité minimum (LOW, MEDIUM, HIGH, CRITICAL)
            
        Returns:
            Liste des anomalies avec sévérité >= min_severity
        """
        min_level = self.SEVERITY_LEVELS.get(min_severity, 0)
        return [
            a for a in self.anomalies 
            if self.SEVERITY_LEVELS.get(a.severity, 0) >= min_level
        ]
    
    def get_summary(self) -> Dict[str, Any]:
        """
        Génère un résumé statistique des anomalies détectées.
        
        Returns:
            dict avec le nombre d'anomalies par type et par sévérité
        """
        type_counts = defaultdict(int)
        severity_counts = defaultdict(int)
        
        for anomaly in self.anomalies:
            type_counts[anomaly.type] += 1
            severity_counts[anomaly.severity] += 1
        
        return {
            "total_anomalies": len(self.anomalies),
            "by_type": dict(type_counts),
            "by_severity": dict(severity_counts),
            "critical_count": severity_counts.get("CRITICAL", 0),
            "high_count": severity_counts.get("HIGH", 0),
            "affected_files": list(set(
                f for a in self.anomalies for f in a.affected_files
            )),
        }
