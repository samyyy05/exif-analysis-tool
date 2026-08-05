#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
src/gps_utils.py - Utilitaires de calcul et conversion GPS

Ce module fournit des fonctions utilitaires pour manipuler les coordonnées GPS :
- Conversion entre différents formats de coordonnées (DMS, décimal, UTM)
- Calcul de distances entre deux points (formule de Haversine)
- Calcul de vitesse entre deux points temporellement espacés
- Vérification de la validité des coordonnées
- Calcul de bounding boxes et centroïdes

Ces fonctions sont essentielles pour la détection d'anomalies géographiques
(ex: calculer si un déplacement entre deux photos est physiquement possible).
"""

import math
import logging
from typing import Dict, List, Optional, Tuple, Union
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class GPSCoordinate:
    """
    Classe représentant une coordonnée GPS avec métadonnées.
    
    Attributes:
        latitude (float): Latitude en degrés décimaux (-90 à 90)
        longitude (float): Longitude en degrés décimaux (-180 à 180)
        altitude (float, optional): Altitude en mètres
        timestamp (datetime, optional): Date/heure associée
    """
    latitude: float
    longitude: float
    altitude: Optional[float] = None
    timestamp: Optional["datetime"] = None  # Forward reference
    
    def __post_init__(self):
        """Validation des coordonnées après création."""
        if not (-90 <= self.latitude <= 90):
            raise ValueError(f"Latitude invalide: {self.latitude}")
        if not (-180 <= self.longitude <= 180):
            raise ValueError(f"Longitude invalide: {self.longitude}")
    
    def to_dict(self) -> Dict[str, float]:
        """Convertit en dictionnaire sérialisable."""
        result = {
            "latitude": round(self.latitude, 6),
            "longitude": round(self.longitude, 6),
        }
        if self.altitude is not None:
            result["altitude"] = round(self.altitude, 2)
        return result
    
    def __str__(self) -> str:
        """Format lisible: 48.8566°N, 2.3522°E"""
        lat_dir = "N" if self.latitude >= 0 else "S"
        lon_dir = "E" if self.longitude >= 0 else "W"
        return f"{abs(self.latitude):.4f}°{lat_dir}, {abs(self.longitude):.4f}°{lon_dir}"


class GPSUtils:
    """
    Classe utilitaire regroupant toutes les fonctions de calcul GPS.
    
    Toutes les méthodes sont statiques (@staticmethod) car elles n'ont pas
    besoin d'état interne - ce sont des fonctions pures de calcul.
    """
    
    # Rayon moyen de la Terre en kilomètres (utilisé par la formule de Haversine)
    EARTH_RADIUS_KM = 6371.0
    
    # Rayon moyen de la Terre en mètres
    EARTH_RADIUS_M = 6371000.0
    
    @staticmethod
    def haversine_distance(
        lat1: float, 
        lon1: float, 
        lat2: float, 
        lon2: float
    ) -> float:
        """
        Calcule la distance entre deux points GPS sur la surface terrestre.
        
        Utilise la formule de Haversine qui calcule la distance le long d'un
        grand cercle (orthodromie) - le plus court chemin entre deux points
        sur une sphère.
        
        Args:
            lat1, lon1: Coordonnées du premier point (en degrés décimaux)
            lat2, lon2: Coordonnées du deuxième point (en degrés décimaux)
            
        Returns:
            float: Distance en kilomètres
            
        Example:
            >>> d = GPSUtils.haversine_distance(48.8566, 2.3522, 40.7128, -74.0060)
            >>> print(f"Paris -> New York: {d:.0f} km")  # ~5837 km
        """
        # Conversion des degrés en radians (math.radians = * π/180)
        phi1 = math.radians(lat1)
        phi2 = math.radians(lat2)
        delta_phi = math.radians(lat2 - lat1)    # Différence de latitude
        delta_lambda = math.radians(lon2 - lon1)  # Différence de longitude
        
        # --- Formule de Haversine ---
        # a = sin²(Δφ/2) + cos(φ1) * cos(φ2) * sin²(Δλ/2)
        a = (math.sin(delta_phi / 2) ** 2 + 
             math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2)
        
        # c = 2 * atan2(√a, √(1-a))
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
        
        # Distance = Rayon * c
        distance = GPSUtils.EARTH_RADIUS_KM * c
        
        logger.debug(f"Distance calculée: {distance:.2f} km "
                    f"entre ({lat1:.4f}, {lon1:.4f}) et ({lat2:.4f}, {lon2:.4f})")
        
        return distance
    
    @staticmethod
    def calculate_speed(
        lat1: float, lon1: float, time1: "datetime",
        lat2: float, lon2: float, time2: "datetime"
    ) -> Optional[float]:
        """
        Calcule la vitesse de déplacement entre deux points temporellement espacés.
        
        Cette vitesse est cruciale pour détecter les anomalies : une vitesse
        impossible (> 900 km/h = avion commercial) entre deux photos suggère
        une manipulation ou un vol avec un appareil.
        
        Args:
            lat1, lon1, time1: Premier point (coordonnées + datetime)
            lat2, lon2, time2: Deuxième point (coordonnées + datetime)
            
        Returns:
            float: Vitesse en km/h, ou None si les dates sont identiques
        """
        from datetime import datetime
        
        # Calcule la distance entre les deux points
        distance_km = GPSUtils.haversine_distance(lat1, lon1, lat2, lon2)
        
        # Calcule la différence de temps en heures
        time_diff = (time2 - time1).total_seconds() / 3600.0  # 3600 secondes = 1 heure
        
        if time_diff == 0:
            logger.warning("Intervalle de temps nul - impossible de calculer la vitesse")
            return None
        
        # Vitesse = Distance / Temps
        speed = abs(distance_km / time_diff)
        
        logger.debug(f"Vitesse calculée: {speed:.1f} km/h "
                    f"(distance: {distance_km:.1f} km, temps: {time_diff:.2f} h)")
        
        return speed
    
    @staticmethod
    def decimal_to_dms(
        decimal: float, 
        coord_type: str = "latitude"
    ) -> Tuple[int, int, float, str]:
        """
        Convertit des degrés décimaux en format DMS (Degrés Minutes Secondes).
        
        Args:
            decimal: Coordonnée en degrés décimaux (ex: 48.8566)
            coord_type: "latitude" ou "longitude" - détermine la direction
            
        Returns:
            Tuple (degrés, minutes, secondes, direction)
            Ex: (48, 51, 24.84, 'N') pour 48.8566°N
        """
        # Détermine la direction
        if coord_type == "latitude":
            direction = "N" if decimal >= 0 else "S"
        else:
            direction = "E" if decimal >= 0 else "W"
        
        decimal = abs(decimal)
        
        # Extraction des degrés (partie entière)
        degrees = int(decimal)
        
        # Minutes = partie décimale * 60
        minutes_decimal = (decimal - degrees) * 60
        minutes = int(minutes_decimal)
        
        # Secondes = partie décimale restante * 60
        seconds = (minutes_decimal - minutes) * 60
        
        return (degrees, minutes, seconds, direction)
    
    @staticmethod
    def dms_to_decimal(
        degrees: int, 
        minutes: int, 
        seconds: float, 
        direction: str
    ) -> float:
        """
        Convertit des coordonnées DMS en degrés décimaux.
        
        Args:
            degrees: Degrés (0-89 pour lat, 0-179 pour lon)
            minutes: Minutes (0-59)
            seconds: Secondes (0-59.99...)
            direction: 'N', 'S', 'E', ou 'W'
            
        Returns:
            float: Coordonnée en degrés décimaux
        """
        decimal = degrees + (minutes / 60.0) + (seconds / 3600.0)
        
        if direction in ["S", "W"]:
            decimal = -decimal
            
        return decimal
    
    @staticmethod
    def is_valid_coordinate(lat: float, lon: float) -> bool:
        """
        Vérifie si une paire de coordonnées est valide.
        
        Args:
            lat: Latitude
            lon: Longitude
            
        Returns:
            bool: True si les coordonnées sont dans les plages valides
        """
        return (-90 <= lat <= 90) and (-180 <= lon <= 180)
    
    @staticmethod
    def is_zero_coordinate(lat: float, lon: float) -> bool:
        """
        Détecte les coordonnées (0, 0) qui sont souvent des valeurs par défaut
        incorrectes dans certains appareils photos.
        
        Args:
            lat: Latitude
            lon: Longitude
            
        Returns:
            bool: True si les deux coordonnées sont exactement 0
        """
        return lat == 0.0 and lon == 0.0
    
    @staticmethod
    def get_bounding_box(
        coordinates: List[Tuple[float, float]], 
        padding_km: float = 0.0
    ) -> Dict[str, float]:
        """
        Calcule la bounding box (rectangle englobant) d'un ensemble de coordonnées.
        
        Args:
            coordinates: Liste de tuples (lat, lon)
            padding_km: Marge supplémentaire autour de la box (en km)
            
        Returns:
            dict avec 'min_lat', 'max_lat', 'min_lon', 'max_lon', 'center_lat', 'center_lon'
        """
        if not coordinates:
            return {}
        
        lats = [c[0] for c in coordinates]
        lons = [c[1] for c in coordinates]
        
        min_lat, max_lat = min(lats), max(lats)
        min_lon, max_lon = min(lons), max(lons)
        
        # Ajoute le padding si demandé
        # 1 degré de latitude ≈ 111 km
        lat_padding = padding_km / 111.0
        lon_padding = padding_km / (111.0 * math.cos(math.radians((min_lat + max_lat) / 2)))
        
        return {
            "min_lat": max(-90, min_lat - lat_padding),
            "max_lat": min(90, max_lat + lat_padding),
            "min_lon": max(-180, min_lon - lon_padding),
            "max_lon": min(180, max_lon + lon_padding),
            "center_lat": (min_lat + max_lat) / 2,
            "center_lon": (min_lon + max_lon) / 2,
        }
    
    @staticmethod
    def calculate_centroid(coordinates: List[Tuple[float, float]]) -> Tuple[float, float]:
        """
        Calcule le centroïde (point moyen) d'un ensemble de coordonnées.
        
        Pour des coordonnées GPS, on ne peut pas simplement faire la moyenne
        des latitudes et longitudes car la Terre est sphérique. Cette méthode
        utilise une approximation cartésienne 3D puis reconvertit en coordonnées
        sphériques.
        
        Args:
            coordinates: Liste de tuples (lat, lon)
            
        Returns:
            Tuple (latitude_centroide, longitude_centroide)
        """
        if not coordinates:
            return (0.0, 0.0)
        
        # Conversion en coordonnées cartésiennes 3D
        x_sum, y_sum, z_sum = 0, 0, 0
        
        for lat, lon in coordinates:
            lat_rad = math.radians(lat)
            lon_rad = math.radians(lon)
            
            x_sum += math.cos(lat_rad) * math.cos(lon_rad)
            y_sum += math.cos(lat_rad) * math.sin(lon_rad)
            z_sum += math.sin(lat_rad)
        
        n = len(coordinates)
        x_avg, y_avg, z_avg = x_sum / n, y_sum / n, z_sum / n
        
        # Reconversion en coordonnées sphériques
        lon_centroid = math.degrees(math.atan2(y_avg, x_avg))
        hyp = math.sqrt(x_avg ** 2 + y_avg ** 2)
        lat_centroid = math.degrees(math.atan2(z_avg, hyp))
        
        return (lat_centroid, lon_centroid)
    
    @staticmethod
    def format_coordinate_dms(lat: float, lon: float) -> str:
        """
        Formate les coordonnées en chaîne DMS lisible.
        
        Args:
            lat: Latitude en degrés décimaux
            lon: Longitude en degrés décimaux
            
        Returns:
            str: Format "48°51'24.8\"N, 2°21'07.8\"E"
        """
        lat_dms = GPSUtils.decimal_to_dms(lat, "latitude")
        lon_dms = GPSUtils.decimal_to_dms(lon, "longitude")
        
        return (f"{lat_dms[0]}°{lat_dms[1]}'{lat_dms[2]:.1f}\"{lat_dms[3]}, "
                f"{lon_dms[0]}°{lon_dms[1]}'{lon_dms[2]:.1f}\"{lon_dms[3]}")
    
    @staticmethod
    def is_in_france(lat: float, lon: float) -> bool:
        """
        Vérifie approximativement si un point est en France métropolitaine.
        
        Utilisé pour détecter si une photo interne a été prise à l'étranger.
        
        Args:
            lat, lon: Coordonnées à vérifier
            
        Returns:
            bool: True si le point est approximativement en France
        """
        # Bounding box approximative de la France métropolitaine
        # (incluant la Corse)
        france_bbox = {
            "min_lat": 41.3, "max_lat": 51.5,
            "min_lon": -5.5, "max_lon": 9.8,
        }
        
        return (france_bbox["min_lat"] <= lat <= france_bbox["max_lat"] and
                france_bbox["min_lon"] <= lon <= france_bbox["max_lon"])
