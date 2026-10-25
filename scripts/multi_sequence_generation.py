#!/usr/bin/env python3
"""
Script: multi_sequence_generation.py
Description: Generate multiple DNA sequence variants from a single protein using sampling

Original Use Case: examples/use_case_2_multi_sequence_generation.py
Dependencies Removed: Inlined diversity calculation, simplified I/O handling

Usage:
    python scripts/multi_sequence_generation.py --input <protein> --organism <organism> --num-sequences <N> --output <output_file>

Example:
    python scripts/multi_sequence_generation.py --input "MSEKYIV" --organism "Homo sapiens" --num-sequences 5 --output results/variants.fasta
"""

# ==============================================================================
# Minimal Imports (only essential packages)
# ==============================================================================
import argparse
from pathlib import Path
from typing import Union, Optional, Dict, Any, List
import json
import torch

# Essential packages
import sys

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
    "generation": {
        "num_sequences": 5,
        "deterministic": False,
        "temperature": 0.5,
        "top_p": 0.95,
        "match_protein": False
    },
    "defaults": {
        "protein": "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAEDLQVGQVELGG",
        "organism": "Escherichia coli general"
    },
    "output": {
        "fasta_format": True,
        "include_statistics": True,
        "include_diversity_analysis": True
    }
}

# ==============================================================================
# Shared library imports (local dependencies)
# ==============================================================================
script_dir = Path(__file__).parent
sys.path.insert(0, str(script_dir))

from lib.io import load_json, save_csv_rows, save_text
from lib.utils import calculate_gc_content, calculate_sequence_diversity, get_device_info
from lib.codon_prediction import (
    get_model_provenance,
    load_model_and_tokenizer,
    predict_dna_sequence_wrapper,
    validate_protein_input,
    write_model_provenance,
)

# ==============================================================================
# Utility functions specific to this script
# ==============================================================================
def save_sequences_as_fasta(sequences: List[str], file_path: Path,
                           organism: str, temperature: float):
    """Save sequences in FASTA format."""
    lines = []
    for i, seq in enumerate(sequences, 1):
        header = f">Sequence_{i}_temp_{temperature}_organism_{organism.replace(' ', '_')}"
        lines.extend([header, seq])
    save_text("\n".join(lines) + "\n", file_path)


def save_statistics_csv(sequences: List[str], gc_contents: List[float],
                       file_path: Path, organism: str, temperature: float):
    """Save sequence statistics as CSV."""
    rows = [
        {
            "sequence_id": f"Sequence_{i}",
            "dna_sequence": seq,
            "length": len(seq),
            "gc_content": f"{gc:.2f}",
            "organism": organism,
            "temperature": temperature,
        }
        for i, (seq, gc) in enumerate(zip(sequences, gc_contents), 1)
    ]
    save_csv_rows(
        rows,
        ["sequence_id", "dna_sequence", "length", "gc_content", "organism", "temperature"],
        file_path,
    )


# ==============================================================================
# Core Function (main logic extracted from use case)
# ==============================================================================
def run_multi_sequence_generation(
    input_protein: str,
    organism: str = None,
    num_sequences: int = None,
    output_file: Optional[Union[str, Path]] = None,
    stats_output_file: Optional[Union[str, Path]] = None,
    config: Optional[Dict[str, Any]] = None,
    **kwargs
) -> Dict[str, Any]:
    """
    Generate multiple DNA sequence variants from a single protein.

    Args:
        input_protein: Protein sequence to optimize
        organism: Target organism for optimization
        num_sequences: Number of sequences to generate
        output_file: Path to save sequences (FASTA format)
        stats_output_file: Path to save statistics (CSV format)
        config: Configuration dict (uses DEFAULT_CONFIG if not provided)
        **kwargs: Override specific config parameters

    Returns:
        Dict containing:
            - result: Main computation result with sequences and analysis
            - output_file: Path to output file (if saved)
            - metadata: Execution metadata

    Example:
        >>> result = run_multi_sequence_generation("MSEKYIV", "Homo sapiens", num_sequences=3)
        >>> print(f"Generated {len(result['result']['sequences'])} sequences")
    """
    # Setup
    config = {**DEFAULT_CONFIG, **(config or {})}

    # Apply kwargs overrides
    for key, value in kwargs.items():
        if key in ['deterministic', 'temperature', 'top_p', 'match_protein']:
            config['generation'][key] = value
        elif key in ['attention_type']:
            config['model'][key] = value

    input_protein = validate_protein_input(input_protein)

    # Use organism and count defaults only when omitted.
    if not organism:
        organism = config['defaults']['organism']
    if num_sequences is None:
        num_sequences = config['generation']['num_sequences']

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

        # Generate multiple sequences
        print(f"🔬 Generating {num_sequences} DNA sequence variants...")

        outputs = predict_dna_sequence_wrapper(
            protein=input_protein,
            organism=organism,
            device=device,
            tokenizer=tokenizer,
            model=model,
            attention_type=config['model']['attention_type'],
            deterministic=config['generation']['deterministic'],
            temperature=config['generation']['temperature'],
            top_p=config['generation']['top_p'],
            num_sequences=num_sequences,
            match_protein=config['generation']['match_protein']
        )

        # Handle single vs multiple outputs
        if not isinstance(outputs, list):
            outputs = [outputs]

        # Extract sequences and calculate metrics
        sequences = []
        gc_contents = []

        for output in outputs:
            dna_seq = output.predicted_dna
            gc_content = calculate_gc_content(dna_seq)
            sequences.append(dna_seq)
            gc_contents.append(gc_content)

        # Calculate diversity metrics
        diversity = calculate_sequence_diversity(sequences)

        # Prepare result
        result = {
            "sequences": sequences,
            "gc_contents": gc_contents,
            "diversity": diversity,
            "organism": organism,
            "temperature": config['generation']['temperature'],
            "num_sequences": len(sequences)
        }

        # Add statistics summary
        if gc_contents:
            result["statistics"] = {
                "total_sequences": len(sequences),
                "unique_sequences": diversity['unique_sequences'],
                "diversity_percentage": diversity['diversity_percentage'],
                "gc_content_range": [min(gc_contents), max(gc_contents)],
                "mean_gc_content": sum(gc_contents) / len(gc_contents),
                "sequence_length": len(sequences[0]) if sequences else 0
            }

        # Save sequences if requested
        output_paths = {}
        if output_file:
            output_path = Path(output_file)

            if config['output']['fasta_format']:
                save_sequences_as_fasta(
                    sequences, output_path, organism, config['generation']['temperature']
                )
            else:
                # Save as simple text file
                content = "\n".join(f"Sequence_{i}: {seq}"
                                  for i, seq in enumerate(sequences, 1))
                save_text(content, output_path)

            output_paths['sequences'] = str(output_path)

        # Save statistics if requested
        if stats_output_file:
            stats_path = Path(stats_output_file)
            save_statistics_csv(sequences, gc_contents, stats_path, organism,
                               config['generation']['temperature'])
            output_paths['statistics'] = str(stats_path)

        return {
            "result": result,
            "output_files": output_paths,
            "metadata": {
                "input_protein": input_protein,
                "organism": organism,
                "config": config,
                "model_provenance": get_model_provenance()
            }
        }

    except Exception as e:
        raise ValueError(f"Error during multi-sequence generation: {e}")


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
                       help='Target organism for optimization')
    parser.add_argument('--num-sequences', type=int, default=5,
                       help='Number of sequences to generate (default: 5)')
    parser.add_argument('--temperature', type=float, default=0.5,
                       help='Temperature for sampling (default: 0.5)')
    parser.add_argument('--top-p', type=float, default=0.95,
                       help='Nucleus sampling threshold (default: 0.95)')
    parser.add_argument('--output', help='Output file for sequences (FASTA format)')
    parser.add_argument('--stats-output', help='Output file for statistics (CSV format)')
    parser.add_argument('--provenance-output',
                       help='Output JSON file for verified model provenance')
    parser.add_argument('--config', '-c', help='Config file (JSON)')
    parser.add_argument('--match-protein', action='store_true',
                       help='Ensure sequences translate back to input protein')
    parser.add_argument('--deterministic', action='store_true',
                       help='Use deterministic prediction (requires one sequence)')

    args = parser.parse_args()
    if args.deterministic and args.num_sequences != 1:
        parser.error("deterministic requires num_sequences=1")

    # Load config if provided
    config = None
    if args.config:
        config = load_json(args.config)

    # Prepare kwargs for overrides
    kwargs = {}
    if args.temperature != 0.5:
        kwargs['temperature'] = args.temperature
    if args.top_p != 0.95:
        kwargs['top_p'] = args.top_p
    if args.match_protein:
        kwargs['match_protein'] = True
    if args.deterministic:
        kwargs['deterministic'] = True

    try:
        # Run generation
        print("🧬 CodonTransformer Multi-Sequence Generation")
        print("=" * 55)
        print(f"Protein: {args.input}")
        print(f"Organism: {args.organism or 'Default (E. coli)'}")
        print(f"Number of sequences: {args.num_sequences}")
        print(f"Temperature: {args.temperature}")
        print()

        result = run_multi_sequence_generation(
            input_protein=args.input,
            organism=args.organism,
            num_sequences=args.num_sequences,
            output_file=args.output,
            stats_output_file=args.stats_output,
            config=config,
            **kwargs
        )
        if args.provenance_output:
            write_model_provenance(
                args.provenance_output,
                result['metadata']['model_provenance'],
            )

        # Display results
        res = result['result']
        print("🎯 Generated sequences:")
        print("-" * 80)

        for i, (seq, gc) in enumerate(zip(res['sequences'], res['gc_contents']), 1):
            print(f"Sequence {i}:")
            print(f"  DNA: {seq}")
            print(f"  Length: {len(seq)} bp")
            print(f"  GC content: {gc:.1f}%")
            print()

        # Show diversity analysis
        if 'statistics' in res:
            stats = res['statistics']
            print("📊 Diversity Analysis:")
            print(f"  Total sequences: {stats['total_sequences']}")
            print(f"  Unique sequences: {stats['unique_sequences']}")
            print(f"  Diversity: {stats['diversity_percentage']:.1f}%")
            print(f"  GC content range: {stats['gc_content_range'][0]:.1f}% - {stats['gc_content_range'][1]:.1f}%")
            print(f"  Mean GC content: {stats['mean_gc_content']:.1f}%")

        # Show saved files
        if result['output_files']:
            print("\n💾 Files saved:")
            for file_type, path in result['output_files'].items():
                print(f"  {file_type}: {path}")

        print("\n✅ Success!")
        return 0

    except Exception as e:
        print(f"❌ Error: {e}")
        return 1


if __name__ == '__main__':
    exit(main())
