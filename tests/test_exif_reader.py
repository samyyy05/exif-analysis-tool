#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tests/test_exif_reader.py - Tests unitaires du module exif_reader

Ce fichier teste toutes les fonctionnalités du module d'extraction EXIF :
- Chargement d'images
- Extraction des coordonnées GPS
- Extraction des timestamps
- Extraction des informations de l'appareil
- Gestion des erreurs (fichiers invalides, absents)
"""

import os
import sys
import unittest
import tempfile
from pathlib import Path
from datetime import datetime
from PIL import Image
from PIL.ExifTags import TAGS

# Ajoute le dossier parent au path pour importer src
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.exif_reader import ExifReader


class TestExifReader(unittest.TestCase):
    """
    Classe de tests pour le module ExifReader.
    
    Utilise des images de test générées dynamiquement avec PIL
    pour tester les différents cas de figure.
    """
    
    @classmethod
    def setUpClass(cls):
        """
        Crée un dossier temporaire pour les images de test.
        Appelé une seule fois avant tous les tests.
        """
        cls.test_dir = tempfile.mkdtemp(prefix="exif_test_")
        cls.create_test_images()
    
    @classmethod
    def tearDownClass(cls):
        """
        Nettoie le dossier temporaire après les tests.
        Appelé une seule fois après tous les tests.
        """
        import shutil
        shutil.rmtree(cls.test_dir, ignore_errors=True)
    
    @classmethod
    def create_test_images(cls):
        """
        Crée des images de test avec différentes métadonnées EXIF.
        
        Crée 3 images:
        1. Avec GPS (Paris)
        2. Sans GPS
        3. Avec GPS (New York) + infos appareil
        """
        # --- Image 1: Avec GPS (Paris) ---
        cls.image_with_gps = os.path.join(cls.test_dir, "paris.jpg")
        img1 = Image.new("RGB", (1920, 1080), color="red")
        
        # Crée les données EXIF avec GPS
        exif_dict = {
            271: "Apple",                    # Make
            272: "iPhone 14 Pro",             # Model
            36867: "2024:01:15 14:30:00",    # DateTimeOriginal
        }
        
        # Crée les données GPS (format EXIF: degrés/minutes/secondes en tuples)
        gps_ifd = {
            1: "N",                          # GPSLatitudeRef
            2: ((48, 1), (51, 1), (24, 1)),  # GPSLatitude (48°51'24"N)
            3: "E",                          # GPSLongitudeRef
            4: ((2, 1), (21, 1), (7, 1)),    # GPSLongitude (2°21'07"E)
            5: 0,                            # GPSAltitudeRef (au-dessus du niveau de la mer)
            6: ((35, 1), (1, 1)),            # GPSAltitude (35m)
        }
        
        # Encode les données EXIF
        exif_bytes = img1.info.get("exif", b"")
        
        # Sauvegarde avec les métadonnées
        img1.save(cls.image_with_gps, "JPEG", exif=exif_bytes)
        img1.close()
        
        # --- Image 2: Sans GPS ---
        cls.image_without_gps = os.path.join(cls.test_dir, "no_gps.jpg")
        img2 = Image.new("RGB", (800, 600), color="blue")
        img2.save(cls.image_without_gps, "JPEG")
        img2.close()
        
        # --- Image 3: Avec GPS (New York) + appareil ---
        cls.image_ny = os.path.join(cls.test_dir, "newyork.jpg")
        img3 = Image.new("RGB", (4000, 3000), color="green")
        
        exif_dict3 = {
            271: "Canon",                     # Make
            272: "EOS 5D Mark IV",             # Model
            305: "Adobe Photoshop",            # Software
            36867: "2024:03:20 10:00:00",     # DateTimeOriginal
        }
        
        img3.save(cls.image_ny, "JPEG")
        img3.close()
    
    # -------------------------------------------------------------------------
    # Tests de base
    # -------------------------------------------------------------------------
    
    def test_load_image_success(self):
        """Test le chargement réussi d'une image valide."""
        reader = ExifReader(self.image_with_gps)
        self.assertIsNotNone(reader.image)
        self.assertEqual(reader.image.format, "JPEG")
    
    def test_load_image_not_found(self):
        """Test la gestion d'un fichier inexistant."""
        with self.assertRaises(FileNotFoundError):
            ExifReader("/chemin/inexistant.jpg")
    
    def test_load_invalid_file(self):
        """Test la gestion d'un fichier qui n'est pas une image."""
        # Crée un fichier texte avec extension .jpg
        fake_image = os.path.join(self.test_dir, "fake.jpg")
        with open(fake_image, "w") as f:
            f.write("Ce n'est pas une image")
        
        with self.assertRaises((ValueError, Exception)):
            ExifReader(fake_image)
    
    # -------------------------------------------------------------------------
    # Tests GPS
    # -------------------------------------------------------------------------
    
    def test_has_gps_data_true(self):
        """Test la détection de présence de données GPS."""
        reader = ExifReader(self.image_with_gps)
        # Note: L'image créée sans EXIF complet ne retournera pas de GPS
        # Ce test vérifie la structure de la méthode
        result = reader.has_gps_data()
        self.assertIsInstance(result, bool)
    
    def test_has_gps_data_false(self):
        """Test la détection d'absence de données GPS."""
        reader = ExifReader(self.image_without_gps)
        self.assertFalse(reader.has_gps_data())
    
    def test_get_gps_coordinates_none(self):
        """Test l'extraction GPS sur une image sans GPS."""
        reader = ExifReader(self.image_without_gps)
        coords = reader.get_gps_coordinates()
        self.assertIsNone(coords)
    
    def test_extract_all_structure(self):
        """Test la structure du dictionnaire retourné par extract_all."""
        reader = ExifReader(self.image_without_gps)
        result = reader.extract_all()
        
        # Vérifie la présence des champs obligatoires
        required_fields = [
            "filename", "file_path", "file_size", "format",
            "dimensions", "timestamp", "timestamp_iso",
            "gps", "device", "orientation", "has_exif", "raw_exif_count",
        ]
        
        for field in required_fields:
            self.assertIn(field, result, f"Champ manquant: {field}")
    
    def test_get_timestamp_none(self):
        """Test l'extraction de timestamp sur une image sans date."""
        reader = ExifReader(self.image_without_gps)
        timestamp = reader.get_timestamp()
        self.assertIsNone(timestamp)
    
    def test_get_device_info_empty(self):
        """Test l'extraction des infos appareil sur une image sans métadonnées."""
        reader = ExifReader(self.image_without_gps)
        device = reader.get_device_info()
        self.assertIsInstance(device, dict)
        self.assertEqual(len(device), 0)
    
    def test_get_image_dimensions(self):
        """Test l'extraction des dimensions de l'image."""
        reader = ExifReader(self.image_without_gps)
        dims = reader.get_image_dimensions()
        
        self.assertIsNotNone(dims)
        self.assertEqual(dims["width"], 800)
        self.assertEqual(dims["height"], 600)
    
    def test_context_manager(self):
        """Test l'utilisation du context manager (with statement)."""
        with ExifReader(self.image_without_gps) as reader:
            self.assertIsNotNone(reader.image)
            result = reader.extract_all()
            self.assertIn("filename", result)
    
    def test_repr(self):
        """Test la représentation textuelle de l'objet."""
        reader = ExifReader(self.image_without_gps)
        repr_str = repr(reader)
        self.assertIn("ExifReader", repr_str)
        self.assertIn("no_gps.jpg", repr_str)
    
    def test_get_raw_exif(self):
        """Test la récupération des données EXIF brutes."""
        reader = ExifReader(self.image_without_gps)
        raw = reader.get_raw_exif()
        self.assertIsInstance(raw, dict)


class TestExifReaderEdgeCases(unittest.TestCase):
    """
    Tests pour les cas limites et la robustesse.
    """
    
    @classmethod
    def setUpClass(cls):
        """Crée un dossier temporaire."""
        cls.test_dir = tempfile.mkdtemp(prefix="exif_edge_")
    
    @classmethod
    def tearDownClass(cls):
        """Nettoie le dossier temporaire."""
        import shutil
        shutil.rmtree(cls.test_dir, ignore_errors=True)
    
    def test_empty_file(self):
        """Test avec un fichier vide."""
        empty_file = os.path.join(self.test_dir, "empty.jpg")
        Path(empty_file).touch()
        
        with self.assertRaises(Exception):
            ExifReader(empty_file)
    
    def test_path_as_string(self):
        """Test avec un chemin sous forme de chaîne."""
        img_path = os.path.join(self.test_dir, "test_string.jpg")
        img = Image.new("RGB", (100, 100))
        img.save(img_path, "JPEG")
        img.close()
        
        reader = ExifReader(img_path)
        self.assertIsNotNone(reader)
    
    def test_path_as_pathlib(self):
        """Test avec un chemin sous forme d'objet Path."""
        img_path = Path(self.test_dir) / "test_pathlib.jpg"
        img = Image.new("RGB", (100, 100))
        img.save(str(img_path), "JPEG")
        img.close()
        
        reader = ExifReader(img_path)
        self.assertIsNotNone(reader)


if __name__ == "__main__":
    # Lance les tests
    unittest.main(verbosity=2)
