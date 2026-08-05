#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
src/geolocation.py - Géocodage inverse et analyse géographique

Ce module permet de convertir des coordonnées GPS en informations géographiques
lisibles (pays, ville, adresse) grâce au géocodage inverse.

Il permet également de :
- Déterminer le pays à partir des coordonnées
- Vérifier si une localisation est dans une zone sensible
- Obtenir des informations sur la localisation (fuseau horaire, etc.)
- Comparer une localisation avec une liste de pays autorisés/interdits

Dépendance externe: geopy (Nominatim - OpenStreetMap)
"""

import time
import logging
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from geopy.geocoders import Nominatim
from geopy.exc import GeocoderTimedOut, GeocoderServiceError

from .gps_utils import GPSUtils

logger = logging.getLogger(__name__)


@dataclass
class LocationInfo:
    """
    Classe représentant les informations géographiques d'un point GPS.
    
    Attributes:
        address: Adresse complète lisible
        country: Pays
        country_code: Code ISO du pays (ex: 'FR', 'US')
        city: Ville
        region: Région/État
        postcode: Code postal
        latitude, longitude: Coordonnées d'origine
        raw_data: Données brutes du géocodeur
    """
    address: Optional[str] = None
    country: Optional[str] = None
    country_code: Optional[str] = None
    city: Optional[str] = None
    region: Optional[str] = None
    postcode: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    is_suspicious: bool = False
    suspicion_reasons: List[str] = field(default_factory=list)
    raw_data: Optional[Dict] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convertit en dictionnaire pour sérialisation JSON."""
        return {
            "address": self.address,
            "country": self.country,
            "country_code": self.country_code,
            "city": self.city,
            "region": self.region,
            "postcode": self.postcode,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "is_suspicious": self.is_suspicious,
            "suspicion_reasons": self.suspicion_reasons,
        }


class GeoLocator:
    """
    Classe principale pour le géocodage inverse et l'analyse géographique.
    
    Utilise Nominatim (OpenStreetMap) comme service de géocodage par défaut.
    Un délai minimum de 1 seconde est respecté entre les requêtes pour
    se conformer aux conditions d'utilisation de Nominatim.
    
    Attributes:
        geocoder: Instance du géocodeur Nominatim
        last_request_time: Timestamp de la dernière requête (rate limiting)
        allowed_countries: Liste des pays considérés comme "sûrs"
        sensitive_zones: Liste de zones géographiques sensibles
    """
    
    def __init__(
        self, 
        user_agent: str = "exif-analyzer/1.0",
        timeout: int = 10,
        allowed_countries: Optional[List[str]] = None
    ):
        """
        Initialise le géolocalisateur.
        
        Args:
            user_agent: User agent pour les requêtes Nominatim (obligatoire)
            timeout: Délai maximum d'attente pour une requête (secondes)
            allowed_countries: Liste des codes pays ISO autorisés (ex: ['FR', 'BE'])
        """
        self.geocoder = Nominatim(
            user_agent=user_agent,
            timeout=timeout,
        )
        
        # Rate limiting: Nominatim impose un délai minimum de 1 seconde
        # entre les requêtes pour les usages gratuits
        self.last_request_time: float = 0
        self.min_delay: float = 1.0  # 1 seconde minimum entre requêtes
        
        # Liste des pays autorisés (ex: pays où l'entreprise opère)
        # Si None, aucune restriction n'est appliquée
        self.allowed_countries = allowed_countries or []
        
        # Zones géographiques sensibles (ex: zones de conflit)
        self.sensitive_zones: List[Dict[str, Any]] = []
        
        logger.info(f"GeoLocator initialisé (user_agent: {user_agent})")
    
    def _rate_limit(self) -> None:
        """
        Respecte le rate limiting de Nominatim (1 requête/seconde max).
        Attend si nécessaire avant d'effectuer une nouvelle requête.
        """
        import time as time_module
        
        elapsed = time_module.time() - self.last_request_time
        if elapsed < self.min_delay:
            wait_time = self.min_delay - elapsed
            time_module.sleep(wait_time)
        
        self.last_request_time = time_module.time()
    
    def reverse_geocode(
        self, 
        latitude: float, 
        longitude: float,
        language: str = "fr"
    ) -> Optional[LocationInfo]:
        """
        Effectue un géocodage inverse: coordonnées GPS -> adresse.
        
        Args:
            latitude: Latitude en degrés décimaux
            longitude: Longitude en degrés décimaux
            language: Langue des résultats (fr, en, etc.)
            
        Returns:
            LocationInfo avec les détails de la localisation, ou None en cas d'erreur
            
        Example:
            >>> loc = geolocator.reverse_geocode(48.8566, 2.3522)
            >>> print(loc.country)  # "France"
            >>> print(loc.city)     # "Paris"
        """
        # Valide les coordonnées
        if not GPSUtils.is_valid_coordinate(latitude, longitude):
            logger.error(f"Coordonnées invalides: ({latitude}, {longitude})")
            return None
        
        # Rate limiting
        self._rate_limit()
        
        try:
            logger.debug(f"Géocodage inverse: ({latitude}, {longitude})")
            
            # Appel à l'API Nominatim
            location = self.geocoder.reverse(
                (latitude, longitude),
                language=language,
                exactly_one=True,  # Retourne un seul résultat (le plus précis)
            )
            
            if location is None:
                logger.warning(f"Aucun résultat pour ({latitude}, {longitude})")
                return None
            
            # Extraction des données structurées
            return self._parse_location(location, latitude, longitude)
            
        except GeocoderTimedOut:
            logger.error("Timeout du service de géocodage")
            return None
        except GeocoderServiceError as e:
            logger.error(f"Erreur du service de géocodage: {e}")
            return None
        except Exception as e:
            logger.error(f"Erreur inattendue lors du géocodage: {e}")
            return None
    
    def _parse_location(
        self, 
        location, 
        latitude: float, 
        longitude: float
    ) -> LocationInfo:
        """
        Parse le résultat brut de Nominatim en objet LocationInfo structuré.
        
        Args:
            location: Résultat brut de geopy
            latitude, longitude: Coordonnées d'origine
            
        Returns:
            LocationInfo: Informations structurées sur la localisation
        """
        # location.raw contient les données JSON brutes de Nominatim
        raw = location.raw if hasattr(location, 'raw') else {}
        address_data = raw.get("address", {})
        
        info = LocationInfo(
            address=location.address,
            latitude=latitude,
            longitude=longitude,
            raw_data=raw,
        )
        
        # Extraction des composants de l'adresse
        # Les clés peuvent varier selon le pays, d'où les multiples essais
        info.country = (address_data.get("country") or 
                       address_data.get("pays"))
        
        info.country_code = (address_data.get("country_code") or 
                            address_data.get("ISO3166-2-lvl4", "")).upper()
        
        info.city = (address_data.get("city") or 
                    address_data.get("town") or 
                    address_data.get("village") or 
                    address_data.get("municipality"))
        
        info.region = (address_data.get("state") or 
                      address_data.get("region") or 
                      address_data.get("county"))
        
        info.postcode = address_data.get("postcode")
        
        # Analyse de suspicion
        info = self._check_suspicious_location(info)
        
        logger.debug(f"Localisation résolue: {info.country}, {info.city}")
        
        return info
    
    def _check_suspicious_location(self, info: LocationInfo) -> LocationInfo:
        """
        Vérifie si une localisation est suspecte selon les règles configurées.
        
        Règles de suspicion:
        1. Le pays n'est pas dans la liste des pays autorisés
        2. La localisation est dans une zone sensible
        3. Pays par défaut (coordonnées 0,0 ou proches)
        
        Args:
            info: LocationInfo à analyser
            
        Returns:
            LocationInfo avec les champs is_suspicious et suspicion_reasons mis à jour
        """
        reasons = []
        
        # Vérifie si le pays est autorisé
        if self.allowed_countries and info.country_code:
            if info.country_code.upper() not in [c.upper() for c in self.allowed_countries]:
                reasons.append(
                    f"Pays non autorisé: {info.country} ({info.country_code})"
                )
                logger.info(f"Pays non autorisé détecté: {info.country}")
        
        # Vérifie les zones sensibles
        for zone in self.sensitive_zones:
            if self._is_in_zone(info.latitude, info.longitude, zone):
                reasons.append(f"Zone sensible: {zone.get('name', 'Inconnue')}")
        
        # Coordonnées nulles ou très proches de 0,0 (souvent une valeur par défaut)
        if GPSUtils.is_zero_coordinate(info.latitude, info.longitude):
            reasons.append("Coordonnées GPS nulles (0, 0) - valeur par défaut suspecte")
        
        info.is_suspicious = len(reasons) > 0
        info.suspicion_reasons = reasons
        
        return info
    
    def _is_in_zone(
        self, 
        lat: float, 
        lon: float, 
        zone: Dict[str, Any]
    ) -> bool:
        """
        Vérifie si un point est dans une zone géographique définie.
        
        Args:
            lat, lon: Coordonnées du point
            zone: Dict définissant la zone avec 'min_lat', 'max_lat', etc.
            
        Returns:
            bool: True si le point est dans la zone
        """
        return (
            zone.get("min_lat", -90) <= lat <= zone.get("max_lat", 90) and
            zone.get("min_lon", -180) <= lon <= zone.get("max_lon", 180)
        )
    
    def add_sensitive_zone(self, zone: Dict[str, Any]) -> None:
        """
        Ajoute une zone géographique sensible à surveiller.
        
        Args:
            zone: Dict avec 'name', 'min_lat', 'max_lat', 'min_lon', 'max_lon'
            
        Example:
            >>> geolocator.add_sensitive_zone({
            ...     "name": "Zone militaire",
            ...     "min_lat": 48.8, "max_lat": 48.9,
            ...     "min_lon": 2.3, "max_lon": 2.4,
            ... })
        """
        self.sensitive_zones.append(zone)
        logger.info(f"Zone sensible ajoutée: {zone.get('name')}")
    
    def batch_reverse_geocode(
        self, 
        coordinates: List[tuple],
        language: str = "fr"
    ) -> List[Optional[LocationInfo]]:
        """
        Effectue un géocodage inverse sur plusieurs coordonnées.
        
        Respecte automatiquement le rate limiting entre chaque requête.
        
        Args:
            coordinates: Liste de tuples (latitude, longitude)
            language: Langue des résultats
            
        Returns:
            Liste de LocationInfo (peut contenir None en cas d'erreur)
        """
        results = []
        
        logger.info(f"Géocodage batch de {len(coordinates)} coordonnées...")
        
        for i, (lat, lon) in enumerate(coordinates):
            result = self.reverse_geocode(lat, lon, language)
            results.append(result)
            
            # Affiche la progression tous les 5 points
            if (i + 1) % 5 == 0:
                logger.info(f"Progression: {i + 1}/{len(coordinates)}")
        
        logger.info("Géocodage batch terminé")
        return results
    
    def get_country_from_coordinates(
        self, 
        latitude: float, 
        longitude: float
    ) -> Optional[str]:
        """
        Méthode rapide pour obtenir uniquement le pays.
        
        Args:
            latitude, longitude: Coordonnées GPS
            
        Returns:
            str: Nom du pays ou None
        """
        location = self.reverse_geocode(latitude, longitude)
        return location.country if location else None
    
    def is_location_in_france(self, latitude: float, longitude: float) -> bool:
        """
        Vérifie rapidement si une localisation est en France.
        
        Args:
            latitude, longitude: Coordonnées GPS
            
        Returns:
            bool: True si le point est en France
        """
        return GPSUtils.is_in_france(latitude, longitude)
