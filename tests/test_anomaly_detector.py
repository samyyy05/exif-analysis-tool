#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tests/test_anomaly_detector.py - Tests unitaires du module anomaly_detector

Teste les algorithmes de détection d'anomalies :
- Détection de vitesse impossible
- Détection de distance anormale
- Détection de pays non autorisé
- Détection de coordonnées nulles
- Détection statistique (ML)
- Résumé des anomalies
"""

import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.anomaly_detector import AnomalyDetector, Anomaly


class TestAnomalyDetection(unittest.TestCase):
    """
    Tests pour la détection d'anomalies.
    """
    
    def setUp(self):
        """Initialise le détecteur avant chaque test."""
        self.detector = AnomalyDetector(
            max_speed_kmh=900.0,
            max_distance_km=500.0,
            allowed_countries=["FR"],
        )
    
    def create_metadata_with_gps(self, lat, lon, timestamp=None, filename="test.jpg"):
        """
        Helper: Crée un dictionnaire de métadonnées avec GPS.
        
        Args:
            lat: Latitude
            lon: Longitude
            timestamp: Date/heure (datetime)
            filename: Nom du fichier
            
        Returns:
            dict: Métadonnées formatées comme ExifReader.extract_all()
        """
        if timestamp is None:
            timestamp = datetime(2024, 1, 1, 12, 0, 0)
        
        return {
            "filename": filename,
            "file_path": f"/tmp/{filename}",
            "file_size": 1024,
            "format": "JPEG",
            "dimensions": {"width": 1920, "height": 1080},
            "timestamp": timestamp,
            "timestamp_iso": timestamp.isoformat(),
            "gps": {
                "latitude": lat,
                "longitude": lon,
            },
            "device": {},
            "orientation": 1,
            "has_exif": True,
            "raw_exif_count": 10,
        }
    
    def test_no_anomalies_normal_data(self):
        """Test avec des données normales (pas d'anomalie)."""
        # Deux photos à Paris à 1 heure d'intervalle
        meta1 = self.create_metadata_with_gps(
            48.8566, 2.3522,
            datetime(2024, 1, 1, 12, 0, 0),
            "paris1.jpg"
        )
        meta2 = self.create_metadata_with_gps(
            48.86, 2.35,
            datetime(2024, 1, 1, 13, 0, 0),
            "paris2.jpg"
        )
        
        anomalies = self.detector.analyze([meta1, meta2])
        
        # Pas d'anomalie attendue (distance faible, vitesse normale)
        self.assertEqual(len(anomalies), 0)
    
    def test_speed_anomaly(self):
        """Test la détection de vitesse impossible (Paris -> New York en 1h)."""
        meta1 = self.create_metadata_with_gps(
            48.8566, 2.3522,  # Paris
            datetime(2024, 1, 1, 12, 0, 0),
            "paris.jpg"
        )
        meta2 = self.create_metadata_with_gps(
            40.7128, -74.0060,  # New York
            datetime(2024, 1, 1, 13, 0, 0),  # 1 heure plus tard
            "newyork.jpg"
        )
        
        anomalies = self.detector.analyze([meta1, meta2])
        
        # Devrait détecter une anomalie de vitesse
        speed_anomalies = [a for a in anomalies if a.type == "SPEED"]
        self.assertGreater(len(speed_anomalies), 0)
    
    def test_distance_anomaly(self):
        """Test la détection de distance anormale."""
        meta1 = self.create_metadata_with_gps(
            48.8566, 2.3522,  # Paris
            datetime(2024, 1, 1, 12, 0, 0),
            "paris.jpg"
        )
        meta2 = self.create_metadata_with_gps(
            40.7128, -74.0060,  # New York
            datetime(2024, 1, 2, 12, 0, 0),  # 24h plus tard
            "newyork.jpg"
        )
        
        anomalies = self.detector.analyze([meta1, meta2])
        
        # Devrait détecter une anomalie de distance
        dist_anomalies = [a for a in anomalies if a.type == "DISTANCE"]
        self.assertGreater(len(dist_anomalies), 0)
    
    def test_zero_coordinates(self):
        """Test la détection de coordonnées nulles (0, 0)."""
        meta = self.create_metadata_with_gps(
            0.0, 0.0,
            datetime(2024, 1, 1, 12, 0, 0),
            "zero_coords.jpg"
        )
        
        anomalies = self.detector.analyze([meta])
        
        # Devrait détecter une anomalie de coordonnées nulles
        zero_anomalies = [a for a in anomalies if a.type == "ZERO_COORDS"]
        self.assertGreater(len(zero_anomalies), 0)
    
    def test_country_anomaly(self):
        """Test la détection de pays non autorisé."""
        # Photo prise aux USA avec pays autorisés = ["FR"]
        meta = self.create_metadata_with_gps(
            40.7128, -74.0060,  # New York
            datetime(2024, 1, 1, 12, 0, 0),
            "usa_trip.jpg"
        )
        
        anomalies = self.detector.analyze([meta])
        
        # Devrait détecter une anomalie de pays
        country_anomalies = [a for a in anomalies if a.type == "COUNTRY"]
        self.assertGreater(len(country_anomalies), 0)
    
    def test_empty_metadata(self):
        """Test avec une liste vide de métadonnées."""
        anomalies = self.detector.analyze([])
        self.assertEqual(len(anomalies), 0)
    
    def test_single_image(self):
        """Test avec une seule image (pas de comparaison possible)."""
        meta = self.create_metadata_with_gps(
            48.8566, 2.3522,
            datetime(2024, 1, 1, 12, 0, 0),
        )
        
        anomalies = self.detector.analyze([meta])
        # Seules les anomalies individuelles sont possibles
        self.assertIsInstance(anomalies, list)
    
    def test_summary(self):
        """Test la génération du résumé."""
        # Crée des anomalies artificiellement
        meta1 = self.create_metadata_with_gps(
            0.0, 0.0,
            datetime(2024, 1, 1, 12, 0, 0),
            "zero.jpg"
        )
        meta2 = self.create_metadata_with_gps(
            40.7128, -74.0060,
            datetime(2024, 1, 1, 12, 0, 0),
            "usa.jpg"
        )
        
        self.detector.analyze([meta1, meta2])
        summary = self.detector.get_summary()
        
        self.assertIn("total_anomalies", summary)
        self.assertIn("by_type", summary)
        self.assertIn("by_severity", summary)
        self.assertGreater(summary["total_anomalies"], 0)
    
    def test_get_anomalies_by_type(self):
        """Test le filtrage par type."""
        meta = self.create_metadata_with_gps(
            0.0, 0.0,
            datetime(2024, 1, 1, 12, 0, 0),
            "zero.jpg"
        )
        
        self.detector.analyze([meta])
        zero_anomalies = self.detector.get_anomalies_by_type("ZERO_COORDS")
        
        self.assertGreater(len(zero_anomalies), 0)
        for a in zero_anomalies:
            self.assertEqual(a.type, "ZERO_COORDS")
    
    def test_get_anomalies_by_severity(self):
        """Test le filtrage par sévérité."""
        meta = self.create_metadata_with_gps(
            0.0, 0.0,
            datetime(2024, 1, 1, 12, 0, 0),
            "zero.jpg"
        )
        
        self.detector.analyze([meta])
        medium_anomalies = self.detector.get_anomalies_by_severity("MEDIUM")
        
        self.assertIsInstance(medium_anomalies, list)


class TestAnomalyStructure(unittest.TestCase):
    """Tests pour la structure de l'objet Anomaly."""
    
    def test_anomaly_creation(self):
        """Test la création d'une anomalie."""
        anomaly = Anomaly(
            type="SPEED",
            severity="CRITICAL",
            description="Vitesse de 5000 km/h détectée",
            affected_files=["photo1.jpg", "photo2.jpg"],
            coordinates=(48.8566, 2.3522),
        )
        
        self.assertEqual(anomaly.type, "SPEED")
        self.assertEqual(anomaly.severity, "CRITICAL")
        self.assertEqual(len(anomaly.affected_files), 2)
    
    def test_anomaly_to_dict(self):
        """Test la conversion en dictionnaire."""
        anomaly = Anomaly(
            type="SPEED",
            severity="HIGH",
            description="Test",
        )
        
        d = anomaly.to_dict()
        self.assertIsInstance(d, dict)
        self.assertIn("type", d)
        self.assertIn("severity", d)
        self.assertIn("description", d)


if __name__ == "__main__":
    unittest.main(verbosity=2)
