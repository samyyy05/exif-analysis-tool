#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
src/exif_reader.py - Module d'extraction des métadonnées EXIF

Ce module permet d'extraire toutes les métadonnées EXIF (Exchangeable Image File Format)
des images (JPEG, TIFF, PNG, HEIC). Il se concentre particulièrement sur les données GPS
qui permettent de localiser précisément où une photo a été prise.

Données extraites:
    - Coordonnées GPS (latitude, longitude, altitude)
    - Date et heure de prise de vue (DateTimeOriginal)
    - Appareil photo (marque, modèle)
    - Logiciel de traitement
    - Orientation de l'image
    - Dimensions de l'image
    - Tous les tags EXIF bruts pour analyse approfondie

Usage:
    reader = ExifReader("photo.jpg")
    metadata = reader.extract_all()
    gps = reader.get_gps_coordinates()
"""

import os
import json
import logging
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any, Union
from PIL import Image
from PIL.ExifTags import TAGS, GPSTAGS
from PIL.TiffImagePlugin import IFDRational

# Logger du module
logger = logging.getLogger(__name__)


def _to_json_safe(value: Any) -> Any:
    """
    Convertit récursivement les types spécifiques à Pillow/EXIF (IFDRational,
    bytes, tuples imbriqués, ...) en types Python natifs sérialisables en JSON.

    Certains tags EXIF (ex: LensSpecification, ExposureTime, FNumber) sont
    retournés par Pillow sous forme d'objets IFDRational plutôt que de float,
    ce qui fait échouer json.dumps() - et donc la sérialisation de la session
    Flask - si ces valeurs ne sont pas converties au préalable.

    Args:
        value: Valeur brute potentiellement issue des tags EXIF

    Returns:
        Any: Valeur équivalente utilisant uniquement des types JSON-safe
             (float, int, str, bool, None, list, dict)
    """
    if isinstance(value, IFDRational):
        try:
            return float(value)
        except (ZeroDivisionError, TypeError):
            return None
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8", errors="replace")
        except Exception:
            return value.hex()
    if isinstance(value, dict):
        return {k: _to_json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        converted = [_to_json_safe(v) for v in value]
        return converted if isinstance(value, list) else tuple(converted)
    return value


def _rational_to_float(value: Any) -> float:
    """
    Convertit une valeur rationnelle EXIF en float, quel que soit son format.

    Selon la version de Pillow et la façon dont l'image a été encodée, une
    composante GPS (degrés, minutes ou secondes) peut être représentée soit
    par un objet IFDRational, soit par un tuple classique (numérateur,
    dénominateur). Cette fonction gère les deux cas de façon uniforme.

    Args:
        value: IFDRational, tuple (num, den), ou nombre déjà simple

    Returns:
        float: Valeur convertie
    """
    if isinstance(value, tuple) and len(value) == 2:
        numerator, denominator = value
        return float(numerator) / float(denominator) if denominator else 0.0
    return float(value)


class ExifReader:
    """
    Classe principale pour lire et extraire les métadonnées EXIF d'une image.
    
    Attributes:
        image_path (Path): Chemin vers le fichier image
        image (PIL.Image): Objet image PIL chargé en mémoire
        exif_data (dict): Dictionnaire contenant tous les tags EXIF bruts
    
    Example:
        >>> reader = ExifReader("vacances.jpg")
        >>> coords = reader.get_gps_coordinates()
        >>> print(f"Photo prise à: {coords}")
    """
    
    def __init__(self, image_path: Union[str, Path]):
        """
        Initialise le lecteur EXIF avec le chemin d'une image.
        
        Args:
            image_path: Chemin vers le fichier image (str ou Path)
            
        Raises:
            FileNotFoundError: Si le fichier n'existe pas
            ValueError: Si le fichier n'est pas une image valide
        """
        self.image_path = Path(image_path)
        self.image: Optional[Image.Image] = None
        self.exif_data: Dict[int, Any] = {}
        
        # Vérifie que le fichier existe
        if not self.image_path.exists():
            raise FileNotFoundError(f"Fichier non trouvé: {self.image_path}")
        
        # Vérifie que c'est un fichier (pas un dossier)
        if not self.image_path.is_file():
            raise ValueError(f"Le chemin spécifié n'est pas un fichier: {self.image_path}")
        
        # Charge l'image et extrait les données EXIF
        self._load_image()
    
    def _load_image(self) -> None:
        """
        Charge l'image en mémoire et extrait les données EXIF brutes.
        Cette méthode privée est appelée automatiquement lors de l'initialisation.
        """
        try:
            # Ouvre l'image avec PIL - le format est auto-détecté
            self.image = Image.open(self.image_path)
            
            # ExifTags.TAGS est un dictionnaire qui mappe les IDs numériques EXIF 
            # vers des noms lisibles (ex: 271 -> 'Make', 272 -> 'Model')
            
            # Récupère les données EXIF brutes de l'image
            raw_exif = self.image._getexif()
            
            if raw_exif is not None:
                # Convertit les IDs numériques en noms lisibles
                for tag_id, value in raw_exif.items():
                    tag_name = TAGS.get(tag_id, f"Unknown_{tag_id}")
                    self.exif_data[tag_name] = value
                logger.info(f"EXIF extrait avec succès: {len(self.exif_data)} tags trouvés")
            else:
                logger.warning(f"Aucune donnée EXIF trouvée dans {self.image_path.name}")
                
        except Exception as e:
            logger.error(f"Erreur lors du chargement de l'image: {e}")
            raise ValueError(f"Impossible de lire l'image: {e}")
    
    def get_gps_coordinates(self) -> Optional[Dict[str, float]]:
        """
        Extrait les coordonnées GPS de l'image et les convertit en degrés décimaux.
        
        Le format EXIF stocke les coordonnées en degrés/minutes/secondes (DMS)
        avec une indication de direction (N/S pour latitude, E/W pour longitude).
        Cette méthode convertit ce format en degrés décimaux utilisables par
        les systèmes de cartographie modernes.
        
        Returns:
            dict avec 'latitude', 'longitude', 'altitude' (optionnel) ou None
            
        Example:
            >>> coords = reader.get_gps_coordinates()
            >>> # {'latitude': 48.8566, 'longitude': 2.3522, 'altitude': 35.0}
        """
        # Vérifie si des données GPS existent dans les tags EXIF
        if "GPSInfo" not in self.exif_data:
            logger.debug("Aucune information GPS trouvée dans les métadonnées")
            return None
        
        gps_info = self.exif_data["GPSInfo"]
        gps_data = {}
        
        try:
            # GPSTAGS mappe les IDs des tags GPS vers leurs noms
            # Ex: 2 -> 'GPSLatitude', 4 -> 'GPSLongitude'
            for key in gps_info.keys():
                tag_name = GPSTAGS.get(key, f"GPS_Unknown_{key}")
                gps_data[tag_name] = gps_info[key]
            
            # --- Extraction de la latitude ---
            # Format EXIF: ((deg, 1), (min, 1), (sec, 100)) + 'N' ou 'S'
            lat_dms = gps_data.get("GPSLatitude")           # Tuple de tuples: ((deg,1), (min,1), (sec,100))
            lat_ref = gps_data.get("GPSLatitudeRef")         # 'N' ou 'S'
            
            # --- Extraction de la longitude ---
            lon_dms = gps_data.get("GPSLongitude")          # Même format que latitude
            lon_ref = gps_data.get("GPSLongitudeRef")        # 'E' ou 'W'
            
            # --- Extraction de l'altitude ---
            altitude = gps_data.get("GPSAltitude")           # Ratio (altitude, 1) ou (altitude, 100)
            alt_ref = gps_data.get("GPSAltitudeRef", 0)      # 0 = au-dessus du niveau de la mer
            
            # Vérifie que les coordonnées essentielles sont présentes
            if not all([lat_dms, lat_ref, lon_dms, lon_ref]):
                logger.warning("Données GPS incomplètes dans l'image")
                return None
            
            # Conversion DMS (Degrés Minutes Secondes) -> Degrés décimaux
            # Formule: deg + min/60 + sec/3600
            latitude = self._dms_to_decimal(lat_dms, lat_ref)
            longitude = self._dms_to_decimal(lon_dms, lon_ref)
            
            result = {
                "latitude": latitude,
                "longitude": longitude,
            }
            
            # Ajoute l'altitude si disponible
            if altitude:
                # L'altitude est stockée comme une valeur rationnelle
                # (IFDRational ou tuple (numérateur, dénominateur))
                result["altitude"] = _rational_to_float(altitude)
                
                # altitude_ref = 1 signifie "sous le niveau de la mer"
                if alt_ref == 1:
                    result["altitude"] = -result["altitude"]
            
            logger.info(f"Coordonnées GPS extraites: ({latitude:.6f}, {longitude:.6f})")
            return result
            
        except Exception as e:
            logger.error(f"Erreur lors de l'extraction GPS: {e}")
            return None
    
    def _dms_to_decimal(self, dms_tuple: tuple, direction: str) -> float:
        """
        Convertit les coordonnées Degrés/Minutes/Secondes en degrés décimaux.
        
        Le format EXIF stocke chaque composante comme un ratio (numérateur, dénominateur)
        pour préserver la précision sans utiliser de flottants.
        
        Args:
            dms_tuple: Tuple de 3 tuples ((deg,1), (min,1), (sec,100))
            direction: 'N', 'S', 'E', ou 'W' - détermine le signe
            
        Returns:
            float: Coordonnée en degrés décimaux (ex: 48.8566)
        """
        # DMS = Degrés + Minutes/60 + Secondes/3600
        # Chaque composante peut être un IFDRational ou un tuple (num, den)
        # selon la version de Pillow / la façon dont l'image a été encodée.
        degrees = _rational_to_float(dms_tuple[0])
        minutes = _rational_to_float(dms_tuple[1])
        seconds = _rational_to_float(dms_tuple[2])
        
        decimal = degrees + (minutes / 60.0) + (seconds / 3600.0)
        
        # Applique le signe négatif pour Sud et Ouest
        if direction in ["S", "W"]:
            decimal = -decimal
            
        return decimal
    
    def get_timestamp(self) -> Optional[datetime]:
        """
        Extrait la date et l'heure de prise de vue de l'image.
        
        Le tag EXIF 'DateTimeOriginal' contient la date/heure exacte où
        le déclencheur a été actionné, ce qui est crucial pour détecter
        les anomalies temporelles (ex: deux photos à des endroits 
        impossibles à atteindre dans l'intervalle).
        
        Returns:
            datetime: Objet datetime représentant la date de prise de vue
            None: Si aucune date n'est trouvée
        """
        # DateTimeOriginal (tag 36867) = date/heure de prise de vue
        # DateTime (tag 306) = date de dernière modification du fichier
        # DateTimeDigitized (tag 36868) = date de numérisation
        
        date_fields = ["DateTimeOriginal", "DateTime", "DateTimeDigitized"]
        
        for field in date_fields:
            if field in self.exif_data:
                date_str = self.exif_data[field]
                try:
                    # Format EXIF: "YYYY:MM:DD HH:MM:SS"
                    dt = datetime.strptime(date_str, "%Y:%m:%d %H:%M:%S")
                    logger.debug(f"Date extraite ({field}): {dt}")
                    return dt
                except ValueError:
                    # Essaie le format avec timezone si disponible
                    try:
                        dt = datetime.strptime(date_str, "%Y:%m:%d %H:%M:%S%z")
                        return dt
                    except ValueError:
                        continue
        
        logger.debug("Aucune date de prise de vue trouvée")
        return None
    
    def get_device_info(self) -> Dict[str, str]:
        """
        Extrait les informations sur l'appareil photo utilisé.
        
        Ces informations peuvent aider à identifier si la photo a été prise
        avec un appareil interne à l'entreprise ou un appareil personnel.
        
        Returns:
            dict avec les clés: make, model, software, lens_model (si disponibles)
        """
        device_info = {}
        
        # Mapping des tags EXIF vers des noms de champs lisibles
        tag_mapping = {
            "Make": "make",                    # Marque de l'appareil (ex: "Apple", "Canon")
            "Model": "model",                  # Modèle (ex: "iPhone 14 Pro", "EOS 5D")
            "Software": "software",            # Logiciel de traitement/edition
            "LensModel": "lens_model",         # Modèle d'objectif
            "LensSpecification": "lens_spec",  # Spécifications de l'objectif
            "BodySerialNumber": "serial",      # Numéro de série (rare, souvent absent)
        }
        
        for exif_tag, field_name in tag_mapping.items():
            if exif_tag in self.exif_data:
                value = self.exif_data[exif_tag]
                # Nettoie la valeur (supprime les espaces superflus)
                if isinstance(value, str):
                    value = value.strip()
                device_info[field_name] = _to_json_safe(value)
        
        if device_info:
            logger.debug(f"Infos appareil: {device_info}")
        
        return device_info
    
    def get_image_dimensions(self) -> Optional[Dict[str, int]]:
        """
        Retourne les dimensions de l'image en pixels.
        
        Returns:
            dict avec 'width' et 'height'
        """
        if self.image:
            return {
                "width": self.image.width,
                "height": self.image.height,
            }
        return None
    
    def get_orientation(self) -> Optional[int]:
        """
        Retourne l'orientation de l'image (tag 274).
        
        1 = Normal, 3 = Rotation 180°, 6 = Rotation 90° horaire, 
        8 = Rotation 90° anti-horaire
        
        Returns:
            int: Valeur d'orientation ou None
        """
        return _to_json_safe(self.exif_data.get("Orientation"))
    
    def extract_all(self) -> Dict[str, Any]:
        """
        Extrait toutes les métadonnées pertinentes et retourne un dictionnaire complet.
        
        C'est la méthode principale qui agrège toutes les informations
        utiles pour l'analyse de sécurité.
        
        Returns:
            dict structuré contenant:
                - filename: Nom du fichier
                - file_size: Taille en octets
                - format: Format de l'image (JPEG, PNG, etc.)
                - dimensions: {width, height}
                - timestamp: DateTime de prise de vue
                - gps: {latitude, longitude, altitude} ou None
                - device: {make, model, software, ...}
                - orientation: Valeur d'orientation
                - has_exif: True/False
                - raw_exif_count: Nombre total de tags EXIF
        """
        result = {
            "filename": self.image_path.name,
            "file_path": str(self.image_path.absolute()),
            "file_size": self.image_path.stat().st_size,  # Taille en octets
            "format": self.image.format if self.image else "Unknown",
            "mode": self.image.mode if self.image else "Unknown",
            "dimensions": self.get_image_dimensions(),
            "timestamp": self.get_timestamp(),
            "timestamp_iso": self.get_timestamp().isoformat() if self.get_timestamp() else None,
            "gps": self.get_gps_coordinates(),
            "device": self.get_device_info(),
            "orientation": self.get_orientation(),
            "has_exif": len(self.exif_data) > 0,
            "raw_exif_count": len(self.exif_data),
        }
        
        result = _to_json_safe(result)
        logger.info(f"Extraction complète terminée pour: {result['filename']}")
        return result
    
    def get_raw_exif(self) -> Dict[str, Any]:
        """
        Retourne toutes les données EXIF brutes sous forme de dictionnaire.
        
        Returns:
            dict: Clés = noms des tags EXIF, Valeurs = valeurs brutes
        """
        return dict(self.exif_data)
    
    def has_gps_data(self) -> bool:
        """
        Vérifie rapidement si l'image contient des données GPS.
        
        Returns:
            bool: True si des coordonnées GPS sont présentes
        """
        return "GPSInfo" in self.exif_data and self.get_gps_coordinates() is not None
    
    def __repr__(self) -> str:
        """Représentation textuelle de l'objet pour le debug."""
        return f"ExifReader('{self.image_path.name}', {len(self.exif_data)} tags)"
    
    def __enter__(self):
        """Support du context manager (with statement)."""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Ferme proprement l'image à la sortie du context manager."""
        if self.image:
            self.image.close()
