"""Paths and settings shared across the package."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
WORLD_DIR = ROOT / "data" / "world"
SAMPLES_DIR = ROOT / "data" / "samples"
WEB_DIR = ROOT / "web"
OUTPUT_DIR = ROOT / "output"

load_dotenv(ROOT / ".env")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# Public demo mode: the graph is read-only and the AI endpoint is rate limited.
READ_ONLY = os.getenv("SCAMGRAPH_READONLY", "").lower() in {"1", "true", "yes"}
AI_LIMIT_PER_HOUR = int(os.getenv("SCAMGRAPH_AI_LIMIT", "20"))
