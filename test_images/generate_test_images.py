#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
generate_test_images.py - Génère des images JPEG de test avec métadonnées EXIF/GPS

Ce script crée un jeu d'images JPEG synthétiques (couleur unie) avec des
métadonnées EXIF réalistes (GPS, date de prise de vue, appareil) pour tester
l'application EXIF Analyzer sans avoir besoin de vraies photos géolocalisées.

Scénarios générés (voir SCENARIOS ci-dessous):
    - Photos normales à Paris (pas d'anomalie)
    - Téléportation Paris -> New York en 1h (anomalie de VITESSE)
    - Photo dans un pays non autorisé (anomalie de PAYS, si vous filtrez sur FR)
    - Coordonnées GPS nulles (0, 0) (anomalie ZERO_COORDS)
    - Photo sans aucune donnée GPS (pour comparaison)

Dépendances:
    pip install pillow piexif

Usage:
    python generate_test_images.py
    python generate_test_images.py --output ./mes_images_test
"""

import argparse
from pathlib import Path
from datetime import datetime

import piexif
from PIL import Image


def decimal_to_dms_rational(value: float):
    """
    Convertit une coordonnée en degrés décimaux vers le format DMS rationnel
    attendu par le tag EXIF GPS (piexif) : ((deg,1), (min,1), (sec*1000,1000)).

    Args:
        value: Coordonnée en degrés décimaux (valeur absolue attendue)

    Returns:
        tuple: ((deg, 1), (min, 1), (sec_millis, 1000))
    """
    value = abs(value)
    degrees = int(value)
    minutes_float = (value - degrees) * 60
    minutes = int(minutes_float)
    seconds = (minutes_float - minutes) * 60
    # On garde 3 décimales de précision sur les secondes via un dénominateur 1000
    seconds_rational = (int(round(seconds * 1000)), 1000)
    return ((degrees, 1), (minutes, 1), seconds_rational)


def build_gps_ifd(latitude: float, longitude: float, altitude_m: float = None) -> dict:
    """
    Construit le dictionnaire GPS IFD (EXIF) à partir de coordonnées décimales.

    Args:
        latitude: Latitude en degrés décimaux (positif = Nord, négatif = Sud)
        longitude: Longitude en degrés décimaux (positif = Est, négatif = Ouest)
        altitude_m: Altitude en mètres (optionnel)

    Returns:
        dict: GPS IFD prêt à être inséré dans exif_dict["GPS"]
    """
    gps_ifd = {
        piexif.GPSIFD.GPSLatitudeRef: "N" if latitude >= 0 else "S",
        piexif.GPSIFD.GPSLatitude: decimal_to_dms_rational(latitude),
        piexif.GPSIFD.GPSLongitudeRef: "E" if longitude >= 0 else "W",
        piexif.GPSIFD.GPSLongitude: decimal_to_dms_rational(longitude),
    }
    if altitude_m is not None:
        gps_ifd[piexif.GPSIFD.GPSAltitudeRef] = 0 if altitude_m >= 0 else 1
        gps_ifd[piexif.GPSIFD.GPSAltitude] = (int(round(abs(altitude_m) * 100)), 100)
    return gps_ifd


def create_test_image(
    output_path: Path,
    color: str,
    size=(1600, 1200),
    latitude: float = None,
    longitude: float = None,
    altitude_m: float = None,
    timestamp: datetime = None,
    make: str = "TestCam",
    model: str = "EXIF-Analyzer Test Rig",
):
    """
    Crée une image JPEG de couleur unie avec les métadonnées EXIF fournies.

    Args:
        output_path: Chemin de sortie du fichier JPEG
        color: Couleur de fond (nom CSS ou hex, ex: "steelblue")
        size: Dimensions (largeur, hauteur) en pixels
        latitude, longitude: Coordonnées GPS (None = pas de tag GPS du tout)
        altitude_m: Altitude en mètres (optionnel)
        timestamp: Date/heure de prise de vue (None = pas de tag date)
        make, model: Informations sur l'appareil
    """
    img = Image.new("RGB", size, color=color)

    zeroth_ifd = {
        piexif.ImageIFD.Make: make,
        piexif.ImageIFD.Model: model,
        piexif.ImageIFD.Software: "generate_test_images.py",
    }

    exif_ifd = {}
    if timestamp is not None:
        date_str = timestamp.strftime("%Y:%m:%d %H:%M:%S").encode("ascii")
        exif_ifd[piexif.ExifIFD.DateTimeOriginal] = date_str
        exif_ifd[piexif.ExifIFD.DateTimeDigitized] = date_str

    exif_dict = {"0th": zeroth_ifd, "Exif": exif_ifd, "GPS": {}, "1st": {}, "thumbnail": None}

    if latitude is not None and longitude is not None:
        exif_dict["GPS"] = build_gps_ifd(latitude, longitude, altitude_m)

    exif_bytes = piexif.dump(exif_dict)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, "JPEG", exif=exif_bytes, quality=90)
    print(f"  Créé: {output_path.name}"
          + (f"  (GPS: {latitude:.4f}, {longitude:.4f})" if latitude is not None else "  (sans GPS)"))


# =============================================================================
# SCÉNARIOS DE TEST
# =============================================================================
# Chaque scénario illustre un cas d'usage différent de l'application.

SCENARIOS = [
    # --- Cas normal : deux photos à Paris, 1h d'intervalle, ~500m de distance ---
    dict(
        filename="01_paris_matin.jpg",
        color="steelblue",
        latitude=48.8566, longitude=2.3522, altitude_m=35,
        timestamp=datetime(2024, 6, 15, 9, 0, 0),
    ),
    dict(
        filename="02_paris_midi.jpg",
        color="cornflowerblue",
        latitude=48.8600, longitude=2.3550, altitude_m=35,
        timestamp=datetime(2024, 6, 15, 10, 0, 0),
    ),

    # --- Anomalie VITESSE : Paris -> New York en 1h (~5800 km/h) ---
    dict(
        filename="03_teleportation_newyork.jpg",
        color="crimson",
        latitude=40.7128, longitude=-74.0060, altitude_m=10,
        timestamp=datetime(2024, 6, 15, 11, 0, 0),
    ),

    # --- Anomalie PAYS : photo au Caire (si vous filtrez sur "FR" dans le formulaire) ---
    dict(
        filename="04_pays_non_autorise_le_caire.jpg",
        color="darkorange",
        latitude=30.0444, longitude=31.2357, altitude_m=23,
        timestamp=datetime(2024, 6, 16, 14, 0, 0),
    ),

    # --- Anomalie ZERO_COORDS : coordonnées (0, 0), souvent un défaut d'appareil ---
    dict(
        filename="05_coordonnees_nulles.jpg",
        color="gray",
        latitude=0.0, longitude=0.0, altitude_m=0,
        timestamp=datetime(2024, 6, 17, 8, 0, 0),
    ),

    # --- Aucune donnée GPS (pour comparaison avec les cas ci-dessus) ---
    dict(
        filename="06_sans_gps.jpg",
        color="seagreen",
        latitude=None, longitude=None,
        timestamp=datetime(2024, 6, 18, 12, 0, 0),
    ),
]


def main():
    parser = argparse.ArgumentParser(
        description="Génère des images JPEG de test avec métadonnées EXIF/GPS"
    )
    parser.add_argument(
        "--output", "-o",
        type=str,
        default="./test_images",
        help="Dossier de sortie pour les images générées (défaut: ./test_images)",
    )
    args = parser.parse_args()

    output_dir = Path(args.output)
    print(f"Génération des images de test dans: {output_dir.resolve()}\n")

    for scenario in SCENARIOS:
        filename = scenario.pop("filename")
        create_test_image(output_dir / filename, **scenario)

    print(f"\n{len(SCENARIOS)} image(s) générée(s) avec succès.")
    print("\nSuggestion d'utilisation dans l'app web:")
    print("  1. Uploadez les 6 images ensemble via /upload")
    print("  2. Cochez 'Détecter les anomalies'")
    print("  3. Dans 'Pays autorisés', entrez: FR")
    print("  4. Vitesse maximale: laissez 900 (défaut)")
    print("  -> Vous devriez voir: 1 anomalie de VITESSE, 1 de PAYS, 1 ZERO_COORDS,")
    print("     4 images avec GPS sur 6, et une carte avec les trajectoires.")


if __name__ == "__main__":
    main()
