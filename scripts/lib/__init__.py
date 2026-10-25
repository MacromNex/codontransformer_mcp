"""
Shared library for CodonTransformer MCP scripts.

This module provides common utilities and functions extracted from the
CodonTransformer repository to minimize dependencies and create
self-contained MCP tools.
"""

from .io import load_json, save_json, save_text, load_text, ensure_directory
from .utils import (
    calculate_gc_content,
    calculate_sequence_diversity,
    calculate_codon_usage_similarity,
    format_model_output,
    get_device_info
)
from .codon_prediction import (
    MAX_PROTEIN_LENGTH,
    predict_dna_sequence_wrapper,
    validate_protein_input,
)

__all__ = [
    'load_json', 'save_json', 'save_text', 'load_text', 'ensure_directory',
    'calculate_gc_content', 'calculate_sequence_diversity', 'calculate_codon_usage_similarity',
    'format_model_output', 'get_device_info', 'MAX_PROTEIN_LENGTH',
    'predict_dna_sequence_wrapper', 'validate_protein_input'
]

__version__ = "1.0.0"
