#!/usr/bin/env python3
"""
Script: single_sequence_optimization.py
Description: Codon optimization for a single protein sequence using CodonTransformer

Original Use Case: examples/use_case_1_single_sequence_optimization.py
Dependencies Removed: Inlined format_model_output, simplified argument parsing

Usage:
    python scripts/single_sequence_optimization.py --input <protein_sequence> --organism <organism> --output <output_file>

Example:
    python scripts/single_sequence_optimization.py --input "MALWMRLL" --organism "Escherichia coli general" --output results/output.txt
"""

# ==============================================================================
# Minimal Imports (only essential packages)
# ==============================================================================
import argparse
from pathlib import Path
from typing import Union, Optional, Dict, Any
import json
import torch

# Essential scientific packages
import sys
import os

# ==============================================================================
# Configuration (extracted from use case)
# ==============================================================================
DEFAULT_CONFIG = {
    "model": {
        "name": "adibvafa/CodonTransformer",
        "revision": "9744dcc920d813066391fc828d7a590207f148e8",
        "sha256": "23994e1e7324e78c9d9da71040e8677c0a635287cf1c7c9ea5096b7eadc44dfd",
        "size_bytes": 358342232,
        "attention_type": "original_full",
        "device": "auto"
    },
    "prediction": {
        "deterministic": True,
        "temperature": 0.2,
        "top_p": 0.95,
        "match_protein": False
    },
    "defaults": {
        "protein": "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAEDLQVGQVELGG",
        "organism": "Escherichia coli general"
    },
    "output": {
        "include_statistics": True,
        "format": "formatted_text"
    }
}

# ==============================================================================
# Shared library imports (local dependencies)
# ==============================================================================
script_dir = Path(__file__).parent
sys.path.insert(0, str(script_dir))

from lib.io import save_text, load_json, ensure_directory
from lib.utils import calculate_gc_content, format_model_output, get_device_info
from lib.codon_prediction import (
    get_model_provenance,
    load_model_and_tokenizer,
    predict_dna_sequence_wrapper,
)

# ==============================================================================
# Core Function (main logic extracted from use case)
# ==============================================================================
def run_single_sequence_optimization(
    input_protein: str,
    organism: str = None,
    output_file: Optional[Union[str, Path]] = None,
    config: Optional[Dict[str, Any]] = None,
    **kwargs
) -> Dict[str, Any]:
    """
    Optimize a single protein sequence to DNA using CodonTransformer.

    Args:
        input_protein: Protein sequence to optimize
        organism: Target organism for optimization (uses default if not provided)
        output_file: Path to save output (optional)
        config: Configuration dict (uses DEFAULT_CONFIG if not provided)
        **kwargs: Override specific config parameters

    Returns:
        Dict containing:
            - result: Main computation result
            - output_file: Path to output file (if saved)
            - metadata: Execution metadata

    Example:
        >>> result = run_single_sequence_optimization("MSEKYIV", "Homo sapiens")
        >>> print(result['result']['predicted_dna'])
    """
    # Setup
    config = {**DEFAULT_CONFIG, **(config or {})}

    # Apply kwargs overrides
    for key, value in kwargs.items():
        if key in ['deterministic', 'temperature', 'top_p', 'match_protein']:
            config['prediction'][key] = value
        elif key in ['attention_type']:
            config['model'][key] = value

    if not isinstance(input_protein, str) or not input_protein.strip():
        raise ValueError("protein sequence is required and must not be blank")
    input_protein = input_protein.strip()

    # Use organism default only when the caller omitted it.
    if not organism:
        organism = config['defaults']['organism']

    # Setup device
    device_config = config['model']['device']
    if device_config == "auto":
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    else:
        device = torch.device(device_config)

    try:
        # Load model and tokenizer
        print("Loading CodonTransformer model and tokenizer...")
        tokenizer, model = load_model_and_tokenizer(device, config['model'])
        print("✅ Model and tokenizer loaded successfully!")

        # Predict optimized DNA sequence
        print("🔬 Predicting optimized DNA sequence...")
        output = predict_dna_sequence_wrapper(
            protein=input_protein,
            organism=organism,
            device=device,
            tokenizer=tokenizer,
            model=model,
            attention_type=config['model']['attention_type'],
            deterministic=config['prediction']['deterministic'],
            temperature=config['prediction']['temperature'],
            top_p=config['prediction']['top_p'],
            match_protein=config['prediction']['match_protein']
        )

        # Format results
        formatted_output = format_model_output(output)
        predicted_dna = output.predicted_dna

        # Calculate statistics if requested
        statistics = {}
        if config['output']['include_statistics']:
            statistics = {
                "input_protein_length": len(input_protein),
                "predicted_dna_length": len(predicted_dna),
                "gc_content": calculate_gc_content(predicted_dna),
                "organism": organism,
                "device_used": str(device)
            }

        # Save output if requested
        output_path = None
        if output_file:
            output_path = Path(output_file)
            ensure_directory(output_path.parent)

            # Prepare content to save
            content = formatted_output
            if statistics:
                content += f"\n\n📊 Statistics:\n"
                for key, value in statistics.items():
                    content += f"  {key}: {value}\n"

            save_text(content, output_path)

        result = {
            "predicted_dna": predicted_dna,
            "organism": organism,
            "formatted_output": formatted_output,
            "statistics": statistics
        }

        return {
            "result": result,
            "output_file": str(output_path) if output_path else None,
            "metadata": {
                "input_protein": input_protein,
                "organism": organism,
                "config": config,
                "model_provenance": get_model_provenance()
            }
        }

    except Exception as e:
        raise ValueError(f"Error during optimization: {e}")


# ==============================================================================
# CLI Interface
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--input', '-i', required=True,
                       help='Protein sequence to optimize')
    parser.add_argument('--organism', '-o',
                       help='Target organism for optimization (default: E. coli)')
    parser.add_argument('--output', help='Output file path')
    parser.add_argument('--config', '-c', help='Config file (JSON)')
    parser.add_argument('--deterministic', action='store_true',
                       help='Use deterministic prediction')
    parser.add_argument('--no-deterministic', action='store_false',
                       dest='deterministic', help='Use non-deterministic prediction')
    parser.add_argument('--temperature', type=float, default=0.2,
                       help='Temperature for sampling (default: 0.2)')

    args = parser.parse_args()

    # Load config if provided
    config = None
    if args.config:
        config = load_json(args.config)

    # Prepare kwargs for overrides
    kwargs = {}
    if args.deterministic is not None:
        kwargs['deterministic'] = args.deterministic
    if args.temperature != 0.2:
        kwargs['temperature'] = args.temperature

    try:
        # Run optimization
        print("🧬 CodonTransformer Single Sequence Optimization")
        print("=" * 50)
        print(f"Protein: {args.input}")
        print(f"Organism: {args.organism or 'Default (E. coli)'}")
        print()

        result = run_single_sequence_optimization(
            input_protein=args.input,
            organism=args.organism,
            output_file=args.output,
            config=config,
            **kwargs
        )

        # Display results
        print(result['result']['formatted_output'])

        if result['result']['statistics']:
            stats = result['result']['statistics']
            print(f"\n📊 Statistics:")
            for key, value in stats.items():
                print(f"  {key}: {value}")

        if result['output_file']:
            print(f"\n💾 Results saved to: {result['output_file']}")

        print("\n✅ Success!")
        return 0

    except Exception as e:
        print(f"❌ Error: {e}")
        return 1


if __name__ == '__main__':
    exit(main())
