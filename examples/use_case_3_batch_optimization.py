#!/usr/bin/env python3
"""
CodonTransformer Use Case 3: Batch Optimization

This script demonstrates batch optimization of multiple protein sequences from
a CSV file. It processes multiple sequences efficiently and provides comprehensive
analysis of the optimization results.

Input CSV format should have columns: protein_sequence, organism
Optional columns: sequence_id, description

Usage:
    python examples/use_case_3_batch_optimization.py --input INPUT.csv [--output OUTPUT.csv] [--organism DEFAULT_ORGANISM]

Examples:
    # Process sample dataset with default organisms
    python examples/use_case_3_batch_optimization.py --input examples/data/sample_dataset.csv

    # Override organism for all sequences
    python examples/use_case_3_batch_optimization.py --input examples/data/sample_dataset.csv --organism "Homo sapiens"

    # Save results with custom output name
    python examples/use_case_3_batch_optimization.py --input examples/data/sample_dataset.csv --output my_results.csv
"""

import argparse
import pandas as pd
import torch
import sys
import os
from tqdm import tqdm
import time

# Add the CodonTransformer repository to the Python path
repo_path = os.path.join(os.path.dirname(__file__), '..', 'repo', 'CodonTransformer')
sys.path.insert(0, os.path.abspath(repo_path))
scripts_path = os.path.join(os.path.dirname(__file__), '..', 'scripts')
sys.path.insert(0, os.path.abspath(scripts_path))

from lib.codon_prediction import (
    get_model_provenance,
    load_model_and_tokenizer,
    predict_dna_sequence_wrapper,
    validate_protein_input,
)
from lib.io import save_dataframe_csv, save_text, validate_output_path

def calculate_gc_content(dna_sequence):
    """Calculate GC content of a DNA sequence."""
    if not dna_sequence:
        return 0.0
    gc_count = dna_sequence.count('G') + dna_sequence.count('C')
    return (gc_count / len(dna_sequence)) * 100

def main():
    parser = argparse.ArgumentParser(description='Batch codon optimization with CodonTransformer')
    parser.add_argument('--input', type=str, required=True,
                       help='Input CSV file with protein sequences')
    parser.add_argument('--output', type=str,
                       help='Output CSV file for results (default: input_name_optimized.csv)')
    parser.add_argument('--organism', type=str,
                       help='Override organism for all sequences (optional)')
    parser.add_argument('--deterministic', action='store_true', default=True,
                       help='Use deterministic prediction (default: True)')
    parser.add_argument('--temperature', type=float, default=0.2,
                       help='Temperature for non-deterministic sampling (default: 0.2)')
    parser.add_argument('--batch-size', type=int, default=1,
                       help='Number of sequences to process in parallel (default: 1)')
    parser.add_argument('--max-sequences', type=int,
                       help='Maximum number of sequences to process (for testing)')

    args = parser.parse_args()

    try:
        print("🧬 CodonTransformer Batch Optimization")
        print("=" * 45)
        print(f"Input file: {args.input}")
        print(f"Deterministic: {args.deterministic}")
        if args.organism:
            print(f"Override organism: {args.organism}")
        print()

        # Read input CSV
        if not os.path.exists(args.input):
            print(f"❌ Input file not found: {args.input}")
            return 1

        print("📁 Loading input dataset...")
        df = pd.read_csv(args.input)

        # Check required columns
        required_cols = ['protein_sequence']
        if not args.organism:
            required_cols.append('organism')

        missing_cols = [col for col in required_cols if col not in df.columns]
        if missing_cols:
            print(f"❌ Missing required columns: {missing_cols}")
            print(f"Available columns: {list(df.columns)}")
            return 1

        # Limit sequences if specified
        if args.max_sequences:
            df = df.head(args.max_sequences)

        print(f"✅ Loaded {len(df)} sequences")
        print(f"Columns: {list(df.columns)}")
        print()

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
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        print(f"Using device: {device}")

        # Load model and tokenizer
        print("Loading CodonTransformer model and tokenizer...")
        tokenizer, model = load_model_and_tokenizer(device)
        print("✅ Model and tokenizer loaded successfully!")
        print(f"Model provenance: {get_model_provenance()}")
        print()

        # Process sequences
        print("🔬 Processing sequences...")
        results = []
        start_time = time.time()

        for idx, row in tqdm(df.iterrows(), total=len(df), desc="Optimizing"):
            try:
                if idx not in validated_proteins:
                    continue
                protein = validated_proteins[idx]
                organism = args.organism if args.organism else row['organism']

                # Predict optimized DNA sequence
                output = predict_dna_sequence_wrapper(
                    protein=protein,
                    organism=organism,
                    device=device,
                    tokenizer=tokenizer,
                    model=model,
                    attention_type="original_full",
                    deterministic=args.deterministic,
                    temperature=args.temperature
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
                    'deterministic': args.deterministic,
                    'temperature': args.temperature if not args.deterministic else None
                }

                # Add any additional columns from input
                for col in df.columns:
                    if col not in ['protein_sequence', 'organism'] and col not in result:
                        result[col] = row.get(col, '')

                results.append(result)

            except Exception as e:
                print(f"⚠️ Error processing sequence at row {idx}: {e}")
                continue

        processing_time = time.time() - start_time

        # Create results DataFrame
        results_df = pd.DataFrame(results)

        if len(results_df) == 0:
            print("❌ No sequences were successfully processed")
            return 1

        # Calculate summary statistics
        print("\n📊 Optimization Summary:")
        print(f"  Successfully processed: {len(results_df)}/{len(df)} sequences")
        print(f"  Processing time: {processing_time:.2f} seconds")
        print(f"  Average time per sequence: {processing_time/len(results_df):.2f} seconds")
        print(f"  Mean protein length: {results_df['protein_length'].mean():.1f} aa")
        print(f"  Mean DNA length: {results_df['dna_length'].mean():.1f} bp")
        print(f"  GC content range: {results_df['gc_content'].min():.1f}% - {results_df['gc_content'].max():.1f}%")
        print(f"  Mean GC content: {results_df['gc_content'].mean():.1f}%")

        # Organism distribution
        if not args.organism:
            print(f"\nOrganism distribution:")
            organism_counts = results_df['organism'].value_counts()
            for org, count in organism_counts.head(5).items():
                print(f"  {org}: {count} sequences")

        # Save results
        if not args.output:
            base_name = os.path.splitext(os.path.basename(args.input))[0]
            args.output = f"{base_name}_optimized.csv"

        stats_file = args.output.replace('.csv', '_summary.txt')
        validate_output_path(args.output)
        validate_output_path(stats_file)

        save_dataframe_csv(results_df, args.output)
        print(f"\n💾 Results saved to: {args.output}")

        summary_content = [
            "CodonTransformer Batch Optimization Summary",
            "=" * 45,
            "",
            f"Input file: {args.input}",
            f"Output file: {args.output}",
            f"Processing time: {processing_time:.2f} seconds",
            f"Successfully processed: {len(results_df)}/{len(df)} sequences",
            "",
            "Sequence Statistics:",
            f"  Mean protein length: {results_df['protein_length'].mean():.1f} aa",
            f"  Mean DNA length: {results_df['dna_length'].mean():.1f} bp",
            f"  GC content range: {results_df['gc_content'].min():.1f}% - {results_df['gc_content'].max():.1f}%",
            f"  Mean GC content: {results_df['gc_content'].mean():.1f}%",
        ]
        save_text("\n".join(summary_content) + "\n", stats_file)

        print(f"📈 Summary saved to: {stats_file}")

        return 0

    except ImportError as e:
        print(f"❌ Error importing CodonTransformer modules: {e}")
        print("Please ensure CodonTransformer is properly installed in your environment.")
        return 1
    except Exception as e:
        print(f"❌ Error during batch processing: {e}")
        return 1

if __name__ == "__main__":
    sys.exit(main())
