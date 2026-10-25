"""
Shared library for CodonTransformer MCP scripts.

This module provides common utilities and functions extracted from the
CodonTransformer repository to minimize dependencies and create
self-contained MCP tools.
"""

from .io import (
    atomic_output,
    ensure_directory,
    escape_csv_cell,
    load_json,
    load_text,
    save_csv_rows,
    save_dataframe_csv,
    save_json,
    save_text,
    UnsafeOutputPath,
    validate_no_symlink_components,
    validate_output_path,
)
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
    'atomic_output', 'load_json', 'save_json', 'save_text', 'load_text',
    'ensure_directory', 'escape_csv_cell', 'save_csv_rows',
    'save_dataframe_csv', 'UnsafeOutputPath',
    'validate_no_symlink_components', 'validate_output_path',
    'calculate_gc_content', 'calculate_sequence_diversity', 'calculate_codon_usage_similarity',
    'format_model_output', 'get_device_info', 'MAX_PROTEIN_LENGTH',
    'predict_dna_sequence_wrapper', 'validate_protein_input'
]

__version__ = "1.0.0"
