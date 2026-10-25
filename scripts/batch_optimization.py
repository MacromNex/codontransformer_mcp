#!/usr/bin/env python3
"""
Script: batch_optimization.py
Description: Batch optimization of multiple protein sequences from CSV input

Original Use Case: examples/use_case_3_batch_optimization.py
Dependencies Removed: Integrated pandas operations, simplified progress tracking

Usage:
    python scripts/batch_optimization.py --input <input_csv> --output <output_csv>

Example:
    python scripts/batch_optimization.py --input examples/data/sample_dataset.csv --output results/batch_results.csv
"""

# ==============================================================================
# Minimal Imports (only essential packages)
# ==============================================================================
import argparse
from pathlib import Path
from typing import Union, Optional, Dict, Any, List
import json
import torch
import time

# Essential data processing
import pandas as pd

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
    "processing": {
        "deterministic": True,
        "temperature": 0.2,
        "batch_size": 1,
        "max_sequences": None
    },
    "input": {
        "required_columns": ["protein_sequence"],
        "optional_columns": ["organism", "sequence_id", "description"]
    },
    "output": {
        "csv_format": True,
        "include_summary": True,
        "include_statistics": True
    }
}

# ==============================================================================
# Shared library imports (local dependencies)
# ==============================================================================
script_dir = Path(__file__).parent
sys.path.insert(0, str(script_dir))

from lib.io import (
    load_json,
    save_dataframe_csv,
    save_text,
    validate_output_path,
)
from lib.utils import calculate_gc_content, get_device_info
from lib.codon_prediction import (
    get_model_provenance,
    load_model_and_tokenizer,
    predict_dna_sequence_wrapper,
    validate_protein_input,
    write_model_provenance,
)

# ==============================================================================
# Core Function (main logic extracted from use case)
# ==============================================================================
def run_batch_optimization(
    input_file: Union[str, Path],
    output_file: Optional[Union[str, Path]] = None,
    summary_output_file: Optional[Union[str, Path]] = None,
    organism_override: Optional[str] = None,
    max_sequences: Optional[int] = None,
    config: Optional[Dict[str, Any]] = None,
    **kwargs
) -> Dict[str, Any]:
    """
    Batch optimize multiple protein sequences from CSV input.

    Args:
        input_file: Path to CSV file with protein sequences
        output_file: Path to save results (CSV format)
        summary_output_file: Optional path to save the summary text
        organism_override: Override organism for all sequences
        max_sequences: Maximum number of sequences to process
        config: Configuration dict (uses DEFAULT_CONFIG if not provided)
        **kwargs: Override specific config parameters

    Returns:
        Dict containing:
            - result: Batch processing results
            - output_file: Path to output file (if saved)
            - metadata: Execution metadata

    Example:
        >>> result = run_batch_optimization("proteins.csv", "results.csv")
        >>> print(f"Processed {result['result']['processed_count']} sequences")
    """
    # Setup
    config = {**DEFAULT_CONFIG, **(config or {})}

    # Apply kwargs overrides
    for key, value in kwargs.items():
        if key in ['deterministic', 'temperature', 'batch_size']:
            config['processing'][key] = value
        elif key in ['attention_type']:
            config['model'][key] = value

    # Override max_sequences if provided
    if max_sequences is not None:
        config['processing']['max_sequences'] = max_sequences

    input_file = Path(input_file)
    if not input_file.exists():
        raise FileNotFoundError(f"Input file not found: {input_file}")

    try:
        # Read input CSV
        print("📁 Loading input dataset...")
        df = pd.read_csv(input_file)

        # Check required columns
        required_cols = config['input']['required_columns']
        if organism_override is None:
            required_cols.append('organism')

        missing_cols = [col for col in required_cols if col not in df.columns]
        if missing_cols:
            raise ValueError(f"Missing required columns: {missing_cols}. "
                           f"Available columns: {list(df.columns)}")

        # Limit sequences if specified
        max_seq = config['processing']['max_sequences']
        if max_seq is not None:
            df = df.head(max_seq)

        print(f"✅ Loaded {len(df)} sequences")
        print(f"Columns: {list(df.columns)}")

        validated_proteins = {}
        validation_errors = {}
        for idx, row in df.iterrows():
            try:
                validated_proteins[idx] = validate_protein_input(
                    row['protein_sequence']
                )
            except ValueError as exc:
                validation_errors[idx] = str(exc)
                print(f"⚠️ Invalid protein at row {idx}: {exc}")

        if not validated_proteins:
            first_error = next(iter(validation_errors.values()), "no rows")
            raise ValueError(
                "No valid protein sequences were found; "
                f"{len(df)} row(s) failed validation. First error: {first_error}"
            )

        # Setup device
        device_config = config['model']['device']
        if device_config == "auto":
            device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        else:
            device = torch.device(device_config)

        # Load model and tokenizer
        print("Loading CodonTransformer model and tokenizer...")
        tokenizer, model = load_model_and_tokenizer(device, config['model'])
        print("✅ Model and tokenizer loaded successfully!")

        # Process sequences
        print("🔬 Processing sequences...")
        results = []
        start_time = time.time()
        processed_count = 0
        failed_count = len(validation_errors)

        for idx, row in df.iterrows():
            try:
                if idx not in validated_proteins:
                    continue
                protein = validated_proteins[idx]
                organism = organism_override if organism_override else row['organism']

                # Predict optimized DNA sequence
                output = predict_dna_sequence_wrapper(
                    protein=protein,
                    organism=organism,
                    device=device,
                    tokenizer=tokenizer,
                    model=model,
                    attention_type=config['model']['attention_type'],
                    deterministic=config['processing']['deterministic'],
                    temperature=config['processing']['temperature']
                )

                predicted_dna = output.predicted_dna
                gc_content = calculate_gc_content(predicted_dna)

                # Store results
                result = {
                    'sequence_id': row.get('sequence_id', f'seq_{idx}'),
                    'input_protein': protein,
                    'organism': organism,
                    'predicted_dna': predicted_dna,
                    'protein_length': len(protein),
                    'dna_length': len(predicted_dna),
                    'gc_content': round(gc_content, 2),
                    'deterministic': config['processing']['deterministic'],
                    'temperature': config['processing']['temperature'] if not config['processing']['deterministic'] else None
                }

                # Add any additional columns from input
                for col in df.columns:
                    if col not in ['protein_sequence', 'organism'] and col not in result:
                        result[col] = row.get(col, '')

                results.append(result)
                processed_count += 1

                # Progress update
                if processed_count % 10 == 0 or processed_count == len(df):
                    elapsed = time.time() - start_time
                    rate = processed_count / elapsed if elapsed > 0 else 0
                    print(f"Processed {processed_count}/{len(df)} sequences ({rate:.1f} seq/s)")

            except Exception as e:
                print(f"⚠️ Error processing sequence at row {idx}: {e}")
                failed_count += 1
                continue

        processing_time = time.time() - start_time

        # Create results DataFrame
        if not results:
            raise ValueError("No sequences were successfully processed")

        results_df = pd.DataFrame(results)

        # Calculate summary statistics
        statistics = {
            "total_input": len(df),
            "successfully_processed": processed_count,
            "failed": failed_count,
            "processing_time": processing_time,
            "average_time_per_sequence": processing_time / processed_count if processed_count > 0 else 0,
            "mean_protein_length": results_df['protein_length'].mean(),
            "mean_dna_length": results_df['dna_length'].mean(),
            "gc_content_range": [results_df['gc_content'].min(), results_df['gc_content'].max()],
            "mean_gc_content": results_df['gc_content'].mean()
        }

        # Organism distribution (if not overridden)
        organism_distribution = None
        if not organism_override:
            organism_distribution = results_df['organism'].value_counts().to_dict()

        # Save results
        output_paths = {}
        if output_file:
            output_path = Path(output_file)
            validate_output_path(output_path)

            summary_path = None
            if config['output']['include_summary']:
                summary_path = (
                    Path(summary_output_file)
                    if summary_output_file
                    else output_path.with_suffix('.txt').with_stem(
                        output_path.stem + '_summary'
                    )
                )
                validate_output_path(summary_path)

            # Save main results
            save_dataframe_csv(results_df, output_path)
            output_paths['results'] = str(output_path)

            # Save summary if requested
            if summary_path is not None:
                summary_content = create_summary_content(
                    input_file, output_path, statistics, organism_distribution
                )
                save_text(summary_content, summary_path)
                output_paths['summary'] = str(summary_path)

        result = {
            "results_df": results_df,
            "statistics": statistics,
            "organism_distribution": organism_distribution,
            "processed_count": processed_count,
            "failed_count": failed_count
        }

        return {
            "result": result,
            "output_files": output_paths,
            "metadata": {
                "input_file": str(input_file),
                "organism_override": organism_override,
                "config": config,
                "model_provenance": get_model_provenance()
            }
        }

    except Exception as e:
        raise ValueError(f"Error during batch processing: {e}")


def create_summary_content(input_file: Path, output_file: Path,
                         statistics: Dict[str, Any],
                         organism_distribution: Optional[Dict[str, int]]) -> str:
    """Create summary content for batch processing results."""
    content = [
        "CodonTransformer Batch Optimization Summary",
        "=" * 45,
        "",
        f"Input file: {input_file}",
        f"Output file: {output_file}",
        f"Processing time: {statistics['processing_time']:.2f} seconds",
        f"Successfully processed: {statistics['successfully_processed']}/{statistics['total_input']} sequences",
        "",
        "Sequence Statistics:",
        f"  Mean protein length: {statistics['mean_protein_length']:.1f} aa",
        f"  Mean DNA length: {statistics['mean_dna_length']:.1f} bp",
        f"  GC content range: {statistics['gc_content_range'][0]:.1f}% - {statistics['gc_content_range'][1]:.1f}%",
        f"  Mean GC content: {statistics['mean_gc_content']:.1f}%",
    ]

    if organism_distribution:
        content.extend([
            "",
            "Organism Distribution:",
        ])
        for organism, count in list(organism_distribution.items())[:5]:
            content.append(f"  {organism}: {count} sequences")

    return "\n".join(content)


# ==============================================================================
# CLI Interface
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--input', '-i', required=True,
                       help='Input CSV file with protein sequences')
    parser.add_argument('--output', '-o',
                       help='Output CSV file for results (auto-generated if not provided)')
    parser.add_argument('--summary-output',
                       help='Output text file for the summary (optional)')
    parser.add_argument('--provenance-output',
                       help='Output JSON file for verified model provenance')
    parser.add_argument('--organism',
                       help='Override organism for all sequences')
    parser.add_argument('--max-sequences', type=int,
                       help='Maximum number of sequences to process')
    parser.add_argument('--deterministic', action='store_true', default=True,
                       help='Use deterministic prediction (default: True)')
    parser.add_argument('--temperature', type=float, default=0.2,
                       help='Temperature for sampling (default: 0.2)')
    parser.add_argument('--config', '-c', help='Config file (JSON)')

    args = parser.parse_args()

    # Load config if provided
    config = None
    if args.config:
        config = load_json(args.config)

    # Prepare output file name if not provided
    if not args.output:
        input_path = Path(args.input)
        args.output = input_path.with_stem(input_path.stem + '_optimized').with_suffix('.csv')

    # Prepare kwargs for overrides
    kwargs = {}
    if not args.deterministic:
        kwargs['deterministic'] = False
    if args.temperature != 0.2:
        kwargs['temperature'] = args.temperature

    try:
        # Run batch optimization
        print("🧬 CodonTransformer Batch Optimization")
        print("=" * 45)
        print(f"Input file: {args.input}")
        if args.organism:
            print(f"Override organism: {args.organism}")
        if args.max_sequences:
            print(f"Max sequences: {args.max_sequences}")
        print()

        result = run_batch_optimization(
            input_file=args.input,
            output_file=args.output,
            summary_output_file=args.summary_output,
            organism_override=args.organism,
            max_sequences=args.max_sequences,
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
        stats = res['statistics']

        print("📊 Optimization Summary:")
        print(f"  Successfully processed: {stats['successfully_processed']}/{stats['total_input']} sequences")
        print(f"  Processing time: {stats['processing_time']:.2f} seconds")
        print(f"  Average time per sequence: {stats['average_time_per_sequence']:.2f} seconds")
        print(f"  Mean protein length: {stats['mean_protein_length']:.1f} aa")
        print(f"  Mean DNA length: {stats['mean_dna_length']:.1f} bp")
        print(f"  GC content range: {stats['gc_content_range'][0]:.1f}% - {stats['gc_content_range'][1]:.1f}%")
        print(f"  Mean GC content: {stats['mean_gc_content']:.1f}%")

        # Show organism distribution
        if res['organism_distribution']:
            print("\nOrganism distribution:")
            for org, count in list(res['organism_distribution'].items())[:5]:
                print(f"  {org}: {count} sequences")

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
