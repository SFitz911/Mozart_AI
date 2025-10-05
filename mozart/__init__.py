"""
Mozart AI Package
================

A sophisticated dual AI code review system.
"""

__version__ = "1.0.0"
__author__ = "Sean Fitz"

# Main imports for easy access
from .core.mozart_engine import Mozart, create_mozart_from_env

__all__ = ['Mozart', 'create_mozart_from_env']