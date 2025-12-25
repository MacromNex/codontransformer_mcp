"""
Utility functions extracted from CodonTransformer use cases.

These functions are inlined from the original use case scripts to minimize
dependencies and repo reliance.
"""

import torch
from typing import List, Dict, Any, Optional


def calculate_gc_content(dna_sequence: str) -> float:
    """
    Calculate GC content of a DNA sequence.

    Inlined from use case scripts to avoid repo dependency.

    Args:
        dna_sequence: DNA sequence string

    Returns:
        GC content as percentage (0.0-100.0)
    """
    if not dna_sequence:
        return 0.0
    gc_count = dna_sequence.count('G') + dna_sequence.count('C')
    return (gc_count / len(dna_sequence)) * 100


def calculate_sequence_diversity(sequences: List[str]) -> Dict[str, Any]:
    """
    Calculate diversity metrics for a set of sequences.

    Inlined from use_case_2_multi_sequence_generation.py

    Args:
        sequences: List of DNA sequences

    Returns:
        Dictionary with diversity statistics
    """
    if len(sequences) < 2:
        return {"unique_sequences": len(sequences), "diversity_percentage": 0.0}

    unique_sequences = len(set(sequences))
    diversity_percentage = (unique_sequences / len(sequences)) * 100

    return {
        "total_sequences": len(sequences),
        "unique_sequences": unique_sequences,
        "diversity_percentage": diversity_percentage
    }


def calculate_codon_usage_similarity(seq1: str, seq2: str) -> float:
    """
    Calculate codon usage similarity between two sequences.

    Inlined from use_case_4_organism_comparison.py

    Args:
        seq1: First DNA sequence
        seq2: Second DNA sequence

    Returns:
        Percentage of identical codons at each position
    """
    if len(seq1) != len(seq2):
        return 0.0

    # Split into codons
    codons1 = [seq1[i:i+3] for i in range(0, len(seq1), 3)]
    codons2 = [seq2[i:i+3] for i in range(0, len(seq2), 3)]

    if len(codons1) != len(codons2):
        return 0.0

    identical = sum(1 for c1, c2 in zip(codons1, codons2) if c1 == c2)
    return (identical / len(codons1)) * 100


def format_model_output(output) -> str:
    """
    Format DNA sequence prediction output in an easy-to-read manner.

    Simplified version of CodonTransformer.CodonJupyter.format_model_output
    to avoid repo dependency.

    Args:
        output: DNASequencePrediction object with attributes:
                - organism (str)
                - protein (str)
                - processed_input (str)
                - predicted_dna (str)

    Returns:
        Formatted string with organized output
    """
    def format_section(title: str, content: str) -> str:
        """Helper function to format individual sections."""
        separator = "-" * 29
        title_line = f"| {title.center(25)} |"
        return f"{separator}\n{title_line}\n{separator}\n{content}\n\n"

    sections = [
        ("Organism", getattr(output, 'organism', 'Unknown')),
        ("Input Protein", getattr(output, 'protein', 'Unknown')),
        ("Processed Input", getattr(output, 'processed_input', 'Unknown')),
        ("Predicted DNA", getattr(output, 'predicted_dna', 'Unknown')),
    ]

    formatted_output = ""
    for title, content in sections:
        formatted_output += format_section(title, content)

    # Remove the last newline to avoid extra space at the end
    return formatted_output.rstrip()


def get_device_info() -> Dict[str, Any]:
    """
    Get device information for GPU/CPU usage.

    Returns:
        Dictionary with device information
    """
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    info = {
        "device": str(device),
        "cuda_available": torch.cuda.is_available(),
        "device_count": torch.cuda.device_count() if torch.cuda.is_available() else 0
    }

    if torch.cuda.is_available():
        info.update({
            "cuda_version": torch.version.cuda,
            "current_device": torch.cuda.current_device(),
            "device_name": torch.cuda.get_device_name()
        })

    return info