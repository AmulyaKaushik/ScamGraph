"""Paths and settings shared across the package."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
WORLD_DIR = ROOT / "data" / "world"
ANSWER_KEY_DIR = ROOT / "answer_key"  # read only by scoring/, never by the tool
WEB_DIR = ROOT / "web"
OUTPUT_DIR = ROOT / "output"

load_dotenv(ROOT / ".env")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
