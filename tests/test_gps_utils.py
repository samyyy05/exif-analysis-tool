#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tests/test_gps_utils.py - Tests unitaires du module gps_utils

Teste toutes les fonctions de calcul et conversion GPS :
- Conversion DMS <-> décimal
- Calcul de distance (Haversine)
- Calcul de vitesse
- Validation des coordonnées
- Calcul de centroïde et bounding box
"""

import sys
import math
import unittest
from pathlib import Path
from datetime import datetime, timedelta

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.gps_utils import GPSUtils, GPSCoordinate


class TestGPSCoordinate(unittest.TestCase):
    """Tests pour la classe GPSCoordinate."""
    
    def test_valid_creation(self):
        """Test la création d'une coordonnée valide."""
        coord = GPSCoordinate(latitude=48.8566, longitude=2.3522)
        self.assertEqual(coord.latitude, 48.8566)
        self.assertEqual(coord.longitude, 2.3522)
        self.assertIsNone(coord.altitude)
    
    def test_with_altitude(self):
        """Test la création avec altitude."""
        coord = GPSCoordinate(48.8566, 2.3522, altitude=35.0)
        self.assertEqual(coord.altitude, 35.0)
    
    def test_invalid_latitude_high(self):
        """Test la validation de latitude trop élevée."""
        with self.assertRaises(ValueError):
            GPSCoordinate(latitude=91.0, longitude=0.0)
    
    def test_invalid_latitude_low(self):
        """Test la validation de latitude trop basse."""
        with self.assertRaises(ValueError):
            GPSCoordinate(latitude=-91.0, longitude=0.0)
    
    def test_invalid_longitude_high(self):
        """Test la validation de longitude trop élevée."""
        with self.assertRaises(ValueError):
            GPSCoordinate(latitude=0.0, longitude=181.0)
    
    def test_to_dict(self):
        """Test la conversion en dictionnaire."""
        coord = GPSCoordinate(48.8566, 2.3522, 35.0)
        d = coord.to_dict()
        self.assertIn("latitude", d)
        self.assertIn("longitude", d)
        self.assertIn("altitude", d)
    
    def test_str(self):
        """Test la représentation textuelle."""
        coord = GPSCoordinate(48.8566, 2.3522)
        s = str(coord)
        self.assertIn("N", s)
        self.assertIn("E", s)


class TestHaversineDistance(unittest.TestCase):
    """Tests pour le calcul de distance par la formule de Haversine."""
    
    # Coordonnées de référence
    PARIS = (48.8566, 2.3522)
    LONDON = (51.5074, -0.1278)
    NEW_YORK = (40.7128, -74.0060)
    SYDNEY = (-33.8688, 151.2093)
    
    def test_paris_to_london(self):
        """Test la distance Paris -> Londres (~344 km)."""
        distance = GPSUtils.haversine_distance(
            self.PARIS[0], self.PARIS[1],
            self.LONDON[0], self.LONDON[1]
        )
        # Distance attendue: ~344 km (avec une marge de 5 km)
        self.assertAlmostEqual(distance, 344, delta=5)
    
    def test_paris_to_new_york(self):
        """Test la distance Paris -> New York (~5837 km)."""
        distance = GPSUtils.haversine_distance(
            self.PARIS[0], self.PARIS[1],
            self.NEW_YORK[0], self.NEW_YORK[1]
        )
        self.assertAlmostEqual(distance, 5837, delta=50)
    
    def test_same_point(self):
        """Test la distance entre un point et lui-même (0 km)."""
        distance = GPSUtils.haversine_distance(
            self.PARIS[0], self.PARIS[1],
            self.PARIS[0], self.PARIS[1]
        )
        self.assertAlmostEqual(distance, 0, delta=0.001)
    
    def test_symmetry(self):
        """Test que la distance est symétrique (A->B = B->A)."""
        d1 = GPSUtils.haversine_distance(
            self.PARIS[0], self.PARIS[1],
            self.LONDON[0], self.LONDON[1]
        )
        d2 = GPSUtils.haversine_distance(
            self.LONDON[0], self.LONDON[1],
            self.PARIS[0], self.PARIS[1]
        )
        self.assertAlmostEqual(d1, d2, delta=0.001)
    
    def test_very_long_distance(self):
        """Test une très longue distance (antipodes ~20015 km)."""
        distance = GPSUtils.haversine_distance(
            0, 0,  # Équateur, méridien de Greenwich
            0, 180  # Équateur, côté opposé
        )
        # Demi-circonférence de la Terre
        self.assertAlmostEqual(distance, 20015, delta=50)


class TestCalculateSpeed(unittest.TestCase):
    """Tests pour le calcul de vitesse entre deux points."""
    
    def test_normal_speed(self):
        """Test une vitesse normale (voiture sur autoroute)."""
        # Distance Paris -> Lille ~200 km en 2h = 100 km/h
        time1 = datetime(2024, 1, 1, 12, 0, 0)
        time2 = datetime(2024, 1, 1, 14, 0, 0)
        
        speed = GPSUtils.calculate_speed(
            48.8566, 2.3522,   # Paris
            time1,
            50.6292, 3.0573,   # Lille (~200 km)
            time2,
        )
        
        self.assertIsNotNone(speed)
        self.assertGreater(speed, 50)   # > 50 km/h
        self.assertLess(speed, 500)     # < 500 km/h
    
    def test_zero_time_diff(self):
        """Test avec un intervalle de temps nul."""
        time1 = datetime(2024, 1, 1, 12, 0, 0)
        
        speed = GPSUtils.calculate_speed(
            48.8566, 2.3522,
            time1,
            49.0, 2.5,
            time1,  # Même heure
        )
        
        self.assertIsNone(speed)
    
    def test_impossible_speed(self):
        """Test une vitesse impossible (téléportation)."""
        # Paris -> New York en 1 heure = ~5837 km/h
        time1 = datetime(2024, 1, 1, 12, 0, 0)
        time2 = datetime(2024, 1, 1, 13, 0, 0)
        
        speed = GPSUtils.calculate_speed(
            48.8566, 2.3522,   # Paris
            time1,
            40.7128, -74.0060,  # New York
            time2,
        )
        
        self.assertIsNotNone(speed)
        self.assertGreater(speed, 5000)


class TestDMSConversion(unittest.TestCase):
    """Tests pour les conversions DMS <-> décimal."""
    
    def test_decimal_to_dms_north(self):
        """Test la conversion décimal -> DMS (Nord)."""
        dms = GPSUtils.decimal_to_dms(48.8566, "latitude")
        self.assertEqual(dms[3], "N")
        self.assertEqual(dms[0], 48)  # Degrés
    
    def test_decimal_to_dms_south(self):
        """Test la conversion décimal -> DMS (Sud)."""
        dms = GPSUtils.decimal_to_dms(-33.8688, "latitude")
        self.assertEqual(dms[3], "S")
    
    def test_decimal_to_dms_east(self):
        """Test la conversion décimal -> DMS (Est)."""
        dms = GPSUtils.decimal_to_dms(2.3522, "longitude")
        self.assertEqual(dms[3], "E")
    
    def test_decimal_to_dms_west(self):
        """Test la conversion décimal -> DMS (Ouest)."""
        dms = GPSUtils.decimal_to_dms(-74.0060, "longitude")
        self.assertEqual(dms[3], "W")
    
    def test_dms_to_decimal_north(self):
        """Test la conversion DMS -> décimal (Nord)."""
        decimal = GPSUtils.dms_to_decimal(48, 51, 24, "N")
        self.assertAlmostEqual(decimal, 48.8566, delta=0.01)
    
    def test_dms_to_decimal_south(self):
        """Test la conversion DMS -> décimal (Sud -> négatif)."""
        decimal = GPSUtils.dms_to_decimal(33, 52, 8, "S")
        self.assertLess(decimal, 0)
    
    def test_roundtrip_conversion(self):
        """Test que DMS -> décimal -> DMS donne le même résultat."""
        original = 48.8566
        dms = GPSUtils.decimal_to_dms(original, "latitude")
        result = GPSUtils.dms_to_decimal(dms[0], dms[1], dms[2], dms[3])
        self.assertAlmostEqual(original, result, delta=0.0001)


class TestCoordinateValidation(unittest.TestCase):
    """Tests pour la validation des coordonnées."""
    
    def test_valid_coordinates(self):
        """Test des coordonnées valides."""
        self.assertTrue(GPSUtils.is_valid_coordinate(48.8566, 2.3522))
        self.assertTrue(GPSUtils.is_valid_coordinate(0, 0))
        self.assertTrue(GPSUtils.is_valid_coordinate(-90, 180))
        self.assertTrue(GPSUtils.is_valid_coordinate(90, -180))
    
    def test_invalid_latitude_high(self):
        """Test une latitude invalide (trop élevée)."""
        self.assertFalse(GPSUtils.is_valid_coordinate(91, 0))
    
    def test_invalid_latitude_low(self):
        """Test une latitude invalide (trop basse)."""
        self.assertFalse(GPSUtils.is_valid_coordinate(-91, 0))
    
    def test_invalid_longitude_high(self):
        """Test une longitude invalide (trop élevée)."""
        self.assertFalse(GPSUtils.is_valid_coordinate(0, 181))
    
    def test_invalid_longitude_low(self):
        """Test une longitude invalide (trop basse)."""
        self.assertFalse(GPSUtils.is_valid_coordinate(0, -181))
    
    def test_zero_coordinate(self):
        """Test la détection des coordonnées nulles."""
        self.assertTrue(GPSUtils.is_zero_coordinate(0, 0))
        self.assertFalse(GPSUtils.is_zero_coordinate(0.0001, 0))
        self.assertFalse(GPSUtils.is_zero_coordinate(0, 0.0001))


class TestBoundingBox(unittest.TestCase):
    """Tests pour le calcul de bounding box."""
    
    def test_basic_bounding_box(self):
        """Test le calcul d'une bounding box simple."""
        coords = [
            (48.8566, 2.3522),   # Paris
            (51.5074, -0.1278),  # Londres
            (40.7128, -74.0060), # New York
        ]
        
        bbox = GPSUtils.get_bounding_box(coords)
        
        self.assertIn("min_lat", bbox)
        self.assertIn("max_lat", bbox)
        self.assertIn("min_lon", bbox)
        self.assertIn("max_lon", bbox)
        self.assertIn("center_lat", bbox)
        self.assertIn("center_lon", bbox)
        
        self.assertLess(bbox["min_lat"], bbox["max_lat"])
        self.assertLess(bbox["min_lon"], bbox["max_lon"])
    
    def test_empty_coordinates(self):
        """Test avec une liste vide."""
        bbox = GPSUtils.get_bounding_box([])
        self.assertEqual(bbox, {})
    
    def test_single_coordinate(self):
        """Test avec une seule coordonnée."""
        bbox = GPSUtils.get_bounding_box([(48.8566, 2.3522)])
        self.assertEqual(bbox["min_lat"], 48.8566)
        self.assertEqual(bbox["max_lat"], 48.8566)


class TestCentroid(unittest.TestCase):
    """Tests pour le calcul du centroïde."""
    
    def test_basic_centroid(self):
        """Test le calcul d'un centroïde simple."""
        coords = [
            (0, 0),
            (0, 10),
            (10, 0),
            (10, 10),
        ]
        
        centroid = GPSUtils.calculate_centroid(coords)
        self.assertAlmostEqual(centroid[0], 5, delta=0.1)
        self.assertAlmostEqual(centroid[1], 5, delta=0.1)
    
    def test_empty_centroid(self):
        """Test avec une liste vide."""
        centroid = GPSUtils.calculate_centroid([])
        self.assertEqual(centroid, (0.0, 0.0))
    
    def test_single_point(self):
        """Test avec un seul point."""
        centroid = GPSUtils.calculate_centroid([(48.8566, 2.3522)])
        self.assertAlmostEqual(centroid[0], 48.8566, delta=0.001)
        self.assertAlmostEqual(centroid[1], 2.3522, delta=0.001)


class TestFormatCoordinateDMS(unittest.TestCase):
    """Tests pour le formatage DMS."""
    
    def test_format_paris(self):
        """Test le formatage des coordonnées de Paris."""
        result = GPSUtils.format_coordinate_dms(48.8566, 2.3522)
        self.assertIn("N", result)
        self.assertIn("E", result)
        self.assertIn("°", result)
        self.assertIn("'", result)
        self.assertIn('"', result)
    
    def test_format_sydney(self):
        """Test le formatage des coordonnées de Sydney."""
        result = GPSUtils.format_coordinate_dms(-33.8688, 151.2093)
        self.assertIn("S", result)
        self.assertIn("E", result)


class TestIsInFrance(unittest.TestCase):
    """Tests pour la vérification de localisation en France."""
    
    def test_paris(self):
        """Test Paris (en France)."""
        self.assertTrue(GPSUtils.is_in_france(48.8566, 2.3522))
    
    def test_marseille(self):
        """Test Marseille (en France)."""
        self.assertTrue(GPSUtils.is_in_france(43.2965, 5.3698))
    
    def test_london(self):
        """Test Londres (hors France)."""
        self.assertFalse(GPSUtils.is_in_france(51.5074, -0.1278))
    
    def test_new_york(self):
        """Test New York (hors France)."""
        self.assertFalse(GPSUtils.is_in_france(40.7128, -74.0060))


if __name__ == "__main__":
    unittest.main(verbosity=2)
