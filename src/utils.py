#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
src/utils.py - Fonctions utilitaires générales

Ce module regroupe les fonctions utilitaires partagées par tous les autres modules :
- Configuration du logging
- Formatage des dates et timestamps
- Sérialisation JSON sécurisée
- Gestion des fichiers et répertoires
- Validation des entrées utilisateur
"""

import os
import sys
import json
import logging
import logging.handlers
from typing import Any, Optional
from pathlib import Path
from datetime import datetime

from colorama import init, Fore, Style

# Initialise colorama pour les couleurs dans le terminal (cross-platform)
init(autoreset=True)


# =============================================================================
# LOGGING
# =============================================================================

def setup_logging(
    log_file: Optional[str] = None,
    log_level: str = "INFO",
    console_output: bool = True,
) -> logging.Logger:
    """
    Configure le système de logging avec sortie fichier et/ou console.
    
    Crée un logger avec deux handlers:
    - FileHandler: Écrit les logs dans un fichier rotatif
    - StreamHandler: Affiche les logs colorés dans la console
    
    Args:
        log_file: Chemin du fichier de log (None = pas de fichier)
        log_level: Niveau de log (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        console_output: Active l'affichage dans la console
        
    Returns:
        Logger configuré
        
    Example:
        >>> logger = setup_logging("logs/app.log", "DEBUG")
        >>> logger.info("Application démarrée")
    """
    # Crée le logger racine
    logger = logging.getLogger("exif_analyzer")
    logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    
    # Évite les doublons de handlers si la fonction est appelée plusieurs fois
    logger.handlers = []
    
    # Format des messages de log (chaînes de format)
    # %(asctime)s = timestamp | %(levelname)s = niveau | %(name)s = nom du logger
    # %(message)s = message | %(filename)s:%(lineno)d = position dans le code
    file_format_str = "%(asctime)s | %(levelname)-8s | %(name)s | %(filename)s:%(lineno)d | %(message)s"
    file_datefmt = "%Y-%m-%d %H:%M:%S"
    
    console_format_str = "%(asctime)s | %(levelname)-8s | %(message)s"
    console_datefmt = "%H:%M:%S"
    
    # --- Handler fichier (rotatif) ---
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        
        # RotatingFileHandler: le fichier est renommé quand il atteint une taille max
        file_handler = logging.handlers.RotatingFileHandler(
            filename=str(log_path),
            maxBytes=10 * 1024 * 1024,  # 10 Mo max par fichier
            backupCount=5,               # Garde les 5 derniers fichiers
            encoding="utf-8",
        )
        file_handler.setFormatter(logging.Formatter(file_format_str, datefmt=file_datefmt))
        logger.addHandler(file_handler)
    
    # --- Handler console (avec couleurs) ---
    if console_output:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(ColoredFormatter(console_format_str, datefmt=console_datefmt))
        logger.addHandler(console_handler)
    
    return logger


class ColoredFormatter(logging.Formatter):
    """
    Formatter personnalisé qui ajoute des couleurs aux logs dans la console.
    
    Utilise colorama pour un rendu cross-platform (Windows, Linux, Mac).
    """
    
    # Couleurs associées à chaque niveau de log
    COLORS = {
        "DEBUG": Fore.CYAN,
        "INFO": Fore.GREEN,
        "WARNING": Fore.YELLOW,
        "ERROR": Fore.RED,
        "CRITICAL": Fore.MAGENTA + Style.BRIGHT,
    }
    
    def format(self, record: logging.LogRecord) -> str:
        """
        Formate un enregistrement de log avec des couleurs.
        
        Args:
            record: Enregistrement de log à formater
            
        Returns:
            str: Message formaté avec couleurs
        """
        # Sauvegarde le niveau original
        original_levelname = record.levelname
        
        # Ajoute la couleur au niveau
        color = self.COLORS.get(record.levelname, "")
        record.levelname = f"{color}{record.levelname}{Style.RESET_ALL}"
        
        # Formate le message
        result = super().format(record)
        
        # Restaure le niveau original
        record.levelname = original_levelname
        
        return result


# =============================================================================
# DATES ET TIMESTAMPS
# =============================================================================

def format_timestamp(dt: Optional[datetime], fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    """
    Formate un datetime en chaîne lisible.
    
    Args:
        dt: Objet datetime (ou None)
        fmt: Format de sortie (syntaxe strftime)
        
    Returns:
        str: Date formatée ou "N/A" si dt est None
        
    Example:
        >>> format_timestamp(datetime.now())
        '2024-01-15 14:30:00'
    """
    if dt is None:
        return "N/A"
    return dt.strftime(fmt)


def parse_timestamp(date_str: str) -> Optional[datetime]:
    """
    Parse une chaîne de date en objet datetime.
    
    Essaie plusieurs formats courants.
    
    Args:
        date_str: Chaîne de date à parser
        
    Returns:
        datetime ou None si le parsing échoue
    """
    formats = [
        "%Y:%m:%d %H:%M:%S",    # Format EXIF standard
        "%Y-%m-%d %H:%M:%S",    # Format ISO-like
        "%Y/%m/%d %H:%M:%S",    # Format avec slash
        "%d/%m/%Y %H:%M:%S",    # Format français
        "%Y-%m-%dT%H:%M:%S",    # Format ISO 8601
        "%Y-%m-%dT%H:%M:%S%z",  # ISO 8601 avec timezone
    ]
    
    for fmt in formats:
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue
    
    return None


# =============================================================================
# SÉRIALISATION JSON
# =============================================================================

def safe_json_dump(data: Any, filepath: str, indent: int = 2) -> bool:
    """
    Sauvegarde des données en JSON de manière sécurisée.
    
    Gère les types non-sérialisables natifs (datetime, Path, etc.).
    
    Args:
        data: Données à sérialiser
        filepath: Chemin du fichier de sortie
        indent: Niveau d'indentation
        
    Returns:
        bool: True si la sauvegarde a réussi
        
    Example:
        >>> safe_json_dump({"date": datetime.now()}, "output.json")
        True
    """
    def json_serializer(obj):
        """Fonction de sérialisation personnalisée pour les types non-natifs."""
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, Path):
            return str(obj)
        raise TypeError(f"Type non sérialisable: {type(obj)}")
    
    try:
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=indent, ensure_ascii=False, default=json_serializer)
        
        return True
    except Exception as e:
        logging.error(f"Erreur lors de la sauvegarde JSON: {e}")
        return False


def safe_json_load(filepath: str) -> Optional[Any]:
    """
    Charge des données depuis un fichier JSON de manière sécurisée.
    
    Args:
        filepath: Chemin du fichier JSON
        
    Returns:
        Données désérialisées ou None en cas d'erreur
    """
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logging.error(f"Erreur lors du chargement JSON: {e}")
        return None


# =============================================================================
# VALIDATION ET UTILITAIRES FICHIERS
# =============================================================================

def validate_image_file(filepath: str) -> tuple[bool, str]:
    """
    Valide qu'un fichier est une image supportée.
    
    Vérifie:
    - L'existence du fichier
    - La taille (non vide)
    - L'extension
    - L'en-tête magique (magic number) pour confirmer le format
    
    Args:
        filepath: Chemin du fichier à valider
        
    Returns:
        tuple: (is_valid: bool, message: str)
    """
    path = Path(filepath)
    
    # Vérifie l'existence
    if not path.exists():
        return False, f"Fichier non trouvé: {filepath}"
    
    # Vérifie que c'est un fichier
    if not path.is_file():
        return False, f"Ce n'est pas un fichier: {filepath}"
    
    # Vérifie la taille
    if path.stat().st_size == 0:
        return False, f"Fichier vide: {filepath}"
    
    # Extensions supportées
    valid_extensions = {".jpg", ".jpeg", ".png", ".tiff", ".tif", ".heic", ".webp"}
    if path.suffix.lower() not in valid_extensions:
        return False, f"Extension non supportée: {path.suffix}"
    
    # Vérifie l'en-tête magique (vérification du format réel)
    try:
        with open(path, "rb") as f:
            header = f.read(12)
        
        # Signatures magiques des formats d'images
        magic_numbers = {
            b"\xff\xd8\xff": "JPEG",           # JPEG
            b"\x89PNG\r\n\x1a\n": "PNG",        # PNG
            b"II*\x00": "TIFF little-endian",   # TIFF LE
            b"MM\x00*": "TIFF big-endian",      # TIFF BE
            b"RIFF": "WEBP/AVIF",               # RIFF-based
            b"ftyp": "HEIC/MOV",                # ISO Base Media
        }
        
        is_valid_image = any(header.startswith(magic) for magic in magic_numbers)
        
        if not is_valid_image:
            # Vérifie aussi au décalage 4 pour HEIC
            if len(header) > 8 and header[4:8] == b"ftyp":
                is_valid_image = True
        
        if not is_valid_image:
            return False, f"Format d'image invalide (en-tête incorrect): {filepath}"
            
    except Exception as e:
        return False, f"Impossible de lire le fichier: {e}"
    
    return True, "Fichier valide"


def scan_directory(
    directory: str, 
    extensions: Optional[list] = None,
    recursive: bool = True,
) -> list[str]:
    """
    Scan un répertoire à la recherche de fichiers images.
    
    Args:
        directory: Dossier à scanner
        extensions: Liste d'extensions à rechercher (None = toutes)
        recursive: Scanner les sous-dossiers
        
    Returns:
        list: Chemins des fichiers trouvés
    """
    if extensions is None:
        extensions = [".jpg", ".jpeg", ".png", ".tiff", ".tif", ".heic", ".webp"]
    
    extensions = [ext.lower() if ext.startswith(".") else f".{ext.lower()}" 
                  for ext in extensions]
    
    dir_path = Path(directory)
    if not dir_path.exists():
        return []
    
    files = []
    
    if recursive:
        # rglob parcourt récursivement tous les sous-dossiers
        pattern = "**/*"
    else:
        pattern = "*"
    
    for path in dir_path.glob(pattern):
        if path.is_file() and path.suffix.lower() in extensions:
            files.append(str(path))
    
    return sorted(files)


def format_file_size(size_bytes: int) -> str:
    """
    Formate une taille en octets en chaîne lisible.
    
    Args:
        size_bytes: Taille en octets
        
    Returns:
        str: Format lisible (ex: "2.5 Mo")
    """
    if size_bytes == 0:
        return "0 o"
    for unit in ["o", "Ko", "Mo", "Go", "To"]:
        if abs(size_bytes) < 1024.0:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} Po"


def format_duration(seconds: float) -> str:
    """
    Formate une durée en secondes en chaîne lisible.
    
    Args:
        seconds: Durée en secondes
        
    Returns:
        str: Format lisible (ex: "2m 30s", "1h 15m")
    """
    if seconds < 60:
        return f"{seconds:.1f}s"
    elif seconds < 3600:
        minutes = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{minutes}m {secs}s"
    else:
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        return f"{hours}h {minutes}m"


# =============================================================================
# PROGRESS BAR
# =============================================================================

class ProgressBar:
    """
    Barre de progression simple pour la console.
    
    Affiche une barre de progression avec pourcentage et temps estimé.
    """
    
    def __init__(self, total: int, desc: str = "Traitement", width: int = 50):
        """
        Initialise la barre de progression.
        
        Args:
            total: Nombre total d'éléments
            desc: Description affichée avant la barre
            width: Largeur de la barre en caractères
        """
        self.total = total
        self.desc = desc
        self.width = width
        self.current = 0
        self.start_time = datetime.now()
    
    def update(self, n: int = 1):
        """
        Met à jour la progression.
        
        Args:
            n: Nombre d'éléments traités depuis la dernière mise à jour
        """
        self.current += n
        self._display()
    
    def _display(self):
        """Affiche la barre de progression dans la console."""
        if self.total == 0:
            return
        
        percent = min(100, int(100 * self.current / self.total))
        filled = int(self.width * self.current / self.total)
        bar = "█" * filled + "░" * (self.width - filled)
        
        # Calcule le temps écoulé
        elapsed = (datetime.now() - self.start_time).total_seconds()
        
        # Estimation du temps restant
        if self.current > 0:
            eta = elapsed * (self.total - self.current) / self.current
            eta_str = format_duration(eta)
        else:
            eta_str = "?"
        
        print(
            f"\r{Fore.CYAN}{self.desc}{Style.RESET_ALL} |{bar}| "
            f"{percent}% ({self.current}/{self.total}) "
            f"[ETA: {eta_str}]" + " " * 10,
            end="",
            flush=True,
        )
        
        if self.current >= self.total:
            print()  # Nouvelle ligne à la fin
    
    def close(self):
        """Termine la barre de progression."""
        self.current = self.total
        self._display()


# =============================================================================
# FONCTIONS D'AFFICHAGE CLI
# =============================================================================

def print_banner():
    """Affiche la bannière ASCII de l'application dans la console."""
    banner = f"""
{Fore.CYAN}╔══════════════════════════════════════════════════════════════════╗
║                     EXIF ANALYZER v1.0.0                          ║
║          Détection de géolocalisations suspectes                  ║
╚══════════════════════════════════════════════════════════════════╝{Style.RESET_ALL}
"""
    print(banner)


def print_section(title: str):
    """
    Affiche un titre de section formaté.
    
    Args:
        title: Titre de la section
    """
    print(f"\n{Fore.YELLOW}{'─' * 60}{Style.RESET_ALL}")
    print(f"{Fore.YELLOW}  {title}{Style.RESET_ALL}")
    print(f"{Fore.YELLOW}{'─' * 60}{Style.RESET_ALL}\n")


def print_success(message: str):
    """Affiche un message de succès."""
    print(f"{Fore.GREEN}✓ {message}{Style.RESET_ALL}")


def print_error(message: str):
    """Affiche un message d'erreur."""
    print(f"{Fore.RED}✗ {message}{Style.RESET_ALL}", file=sys.stderr)


def print_warning(message: str):
    """Affiche un message d'avertissement."""
    print(f"{Fore.YELLOW}⚠ {message}{Style.RESET_ALL}")


def print_info(message: str):
    """Affiche un message d'information."""
    print(f"{Fore.BLUE}ℹ {message}{Style.RESET_ALL}")
