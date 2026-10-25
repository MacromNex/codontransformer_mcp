#!/usr/bin/env python3
"""
CodonTransformer Use Case 2: Multi-Sequence Generation

This script demonstrates generating multiple variable DNA sequences from a single
protein using non-deterministic sampling with temperature control. Useful for
exploring sequence diversity while maintaining functional equivalence.

Usage:
    python examples/use_case_2_multi_sequence_generation.py [--protein SEQUENCE] [--organism ORGANISM] [--num-sequences N] [--temperature T]

Examples:
    # Generate 5 variants of insulin for E. coli
    python examples/use_case_2_multi_sequence_generation.py --num-sequences 5

    # Generate 10 variants with high diversity
    python examples/use_case_2_multi_sequence_generation.py --num-sequences 10 --temperature 0.8

    # Conservative variants for human expression
    python examples/use_case_2_multi_sequence_generation.py --organism "Homo sapiens" --temperature 0.2 --num-sequences 3
"""

import argparse
import torch
import sys
import os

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
from lib.io import save_csv_rows, save_text

def calculate_gc_content(dna_sequence):
    """Calculate GC content of a DNA sequence."""
    if not dna_sequence:
        return 0.0
    gc_count = dna_sequence.count('G') + dna_sequence.count('C')
    return (gc_count / len(dna_sequence)) * 100

def calculate_sequence_diversity(sequences):
    """Calculate diversity metrics for a set of sequences."""
    if len(sequences) < 2:
        return {"unique_sequences": len(sequences), "diversity_percentage": 0.0}

    unique_sequences = len(set(sequences))
    diversity_percentage = (unique_sequences / len(sequences)) * 100

    return {
        "total_sequences": len(sequences),
        "unique_sequences": unique_sequences,
        "diversity_percentage": diversity_percentage
    }

def main():
    parser = argparse.ArgumentParser(description='Multi-sequence generation with CodonTransformer')
    parser.add_argument('--protein', type=str,
                       default="MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAEDLQVGQVELGG",
                       help='Protein sequence to optimize (default: human insulin signal peptide)')
    parser.add_argument('--organism', type=str, default="Escherichia coli general",
                       help='Target organism for optimization (default: E. coli)')
    parser.add_argument('--num-sequences', type=int, default=5,
                       help='Number of sequences to generate (default: 5)')
    parser.add_argument('--temperature', type=float, default=0.5,
                       help='Temperature for sampling diversity (0.2=conservative, 0.8=diverse) (default: 0.5)')
    parser.add_argument('--top-p', type=float, default=0.95,
                       help='Nucleus sampling threshold (default: 0.95)')
    parser.add_argument('--match-protein', action='store_true',
                       help='Ensure all sequences translate back to input protein')
    parser.add_argument('--output', type=str,
                       help='Output file to save all sequences (FASTA format)')
    parser.add_argument('--stats-output', type=str,
                       help='Output file to save sequence statistics (CSV format)')

    args = parser.parse_args()

    try:
        protein = validate_protein_input(args.protein)

        print("🧬 CodonTransformer Multi-Sequence Generation")
        print("=" * 55)
        print(f"Protein: {protein}")
        print(f"Organism: {args.organism}")
        print(f"Number of sequences: {args.num_sequences}")
        print(f"Temperature: {args.temperature}")
        print(f"Top-p: {args.top_p}")
        print(f"Match protein: {args.match_protein}")
        print()

        # Setup device
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        print(f"Using device: {device}")

        # Load model and tokenizer
        print("Loading CodonTransformer model and tokenizer...")
        tokenizer, model = load_model_and_tokenizer(device)
        print("✅ Model and tokenizer loaded successfully!")
        print(f"Model provenance: {get_model_provenance()}")
        print()

        # Generate multiple sequences
        print(f"🔬 Generating {args.num_sequences} DNA sequence variants...")

        outputs = predict_dna_sequence_wrapper(
            protein=protein,
            organism=args.organism,
            device=device,
            tokenizer=tokenizer,
            model=model,
            attention_type="original_full",
            deterministic=False,  # Enable non-deterministic sampling
            temperature=args.temperature,
            top_p=args.top_p,
            num_sequences=args.num_sequences,
            match_protein=args.match_protein
        )

        # Handle single vs multiple outputs
        if not isinstance(outputs, list):
            outputs = [outputs]

        print("🎯 Generated sequences:")
        print("-" * 80)

        sequences = []
        gc_contents = []

        for i, output in enumerate(outputs, 1):
            dna_seq = output.predicted_dna
            gc_content = calculate_gc_content(dna_seq)
            sequences.append(dna_seq)
            gc_contents.append(gc_content)

            print(f"Sequence {i}:")
            print(f"  DNA: {dna_seq}")
            print(f"  Length: {len(dna_seq)} bp")
            print(f"  GC content: {gc_content:.1f}%")
            print()

        # Calculate diversity metrics
        diversity = calculate_sequence_diversity(sequences)
        print("📊 Diversity Analysis:")
        print(f"  Total sequences: {diversity['total_sequences']}")
        print(f"  Unique sequences: {diversity['unique_sequences']}")
        print(f"  Diversity: {diversity['diversity_percentage']:.1f}%")
        print(f"  GC content range: {min(gc_contents):.1f}% - {max(gc_contents):.1f}%")
        print(f"  Mean GC content: {sum(gc_contents)/len(gc_contents):.1f}%")
        print()

        # Save sequences to FASTA file if requested
        if args.output:
            fasta_lines = []
            for i, seq in enumerate(sequences, 1):
                fasta_lines.append(
                    f">Sequence_{i}_temp_{args.temperature}_organism_{args.organism.replace(' ', '_')}"
                )
                fasta_lines.append(seq)
            save_text("\n".join(fasta_lines) + "\n", args.output)
            print(f"💾 Sequences saved to: {args.output}")

        # Save statistics to CSV if requested
        if args.stats_output:
            rows = [
                {
                    "sequence_id": f"Sequence_{i}",
                    "dna_sequence": seq,
                    "length": len(seq),
                    "gc_content": f"{gc:.2f}",
                    "organism": args.organism,
                    "temperature": args.temperature,
                }
                for i, (seq, gc) in enumerate(zip(sequences, gc_contents), 1)
            ]
            save_csv_rows(
                rows,
                [
                    "sequence_id",
                    "dna_sequence",
                    "length",
                    "gc_content",
                    "organism",
                    "temperature",
                ],
                args.stats_output,
            )
            print(f"📈 Statistics saved to: {args.stats_output}")

        return 0

    except ImportError as e:
        print(f"❌ Error importing CodonTransformer modules: {e}")
        print("Please ensure CodonTransformer is properly installed in your environment.")
        return 1
    except Exception as e:
        print(f"❌ Error during generation: {e}")
        return 1

if __name__ == "__main__":
    sys.exit(main())
