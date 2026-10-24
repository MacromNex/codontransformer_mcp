#!/usr/bin/env python3
"""
CodonTransformer Use Case 1: Single Sequence Optimization

This script demonstrates basic codon optimization for a single protein sequence
using CodonTransformer. It loads the model and tokenizer, and predicts an
optimized DNA sequence for a specified organism.

Usage:
    python examples/use_case_1_single_sequence_optimization.py [--protein SEQUENCE] [--organism ORGANISM] [--deterministic]

Examples:
    # Use default insulin protein sequence for E. coli
    python examples/use_case_1_single_sequence_optimization.py

    # Optimize custom sequence for yeast
    python examples/use_case_1_single_sequence_optimization.py --protein "MSEKYIV" --organism "Saccharomyces cerevisiae"

    # Non-deterministic optimization with temperature control
    python examples/use_case_1_single_sequence_optimization.py --protein "MSEKYIV" --no-deterministic --temperature 0.5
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

from lib.codon_prediction import get_model_provenance, load_model_and_tokenizer

def main():
    parser = argparse.ArgumentParser(description='Single sequence codon optimization with CodonTransformer')
    parser.add_argument('--protein', type=str,
                       default="MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAEDLQVGQVELGG",
                       help='Protein sequence to optimize (default: human insulin signal peptide)')
    parser.add_argument('--organism', type=str, default="Escherichia coli general",
                       help='Target organism for optimization (default: E. coli)')
    parser.add_argument('--deterministic', action='store_true', default=True,
                       help='Use deterministic prediction (default: True)')
    parser.add_argument('--no-deterministic', action='store_false', dest='deterministic',
                       help='Use non-deterministic prediction with sampling')
    parser.add_argument('--temperature', type=float, default=0.2,
                       help='Temperature for non-deterministic sampling (default: 0.2)')
    parser.add_argument('--attention-type', type=str, default="original_full",
                       choices=["original_full", "block_sparse"],
                       help='Type of attention mechanism to use')
    parser.add_argument('--output', type=str, help='Output file to save results')

    args = parser.parse_args()

    try:
        # Import CodonTransformer modules
        from CodonTransformer.CodonPrediction import predict_dna_sequence
        from CodonTransformer.CodonJupyter import format_model_output

        print("🧬 CodonTransformer Single Sequence Optimization")
        print("=" * 50)
        print(f"Protein: {args.protein}")
        print(f"Organism: {args.organism}")
        print(f"Deterministic: {args.deterministic}")
        if not args.deterministic:
            print(f"Temperature: {args.temperature}")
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

        # Predict optimized DNA sequence
        print("🔬 Predicting optimized DNA sequence...")
        output = predict_dna_sequence(
            protein=args.protein,
            organism=args.organism,
            device=device,
            tokenizer=tokenizer,
            model=model,
            attention_type=args.attention_type,
            deterministic=args.deterministic,
            temperature=args.temperature
        )

        # Format and display results
        formatted_output = format_model_output(output)
        print(formatted_output)

        # Save to file if requested
        if args.output:
            with open(args.output, 'w') as f:
                f.write(formatted_output)
            print(f"\n💾 Results saved to: {args.output}")

        # Print additional statistics
        predicted_dna = output.predicted_dna
        print(f"\n📊 Sequence Statistics:")
        print(f"Input protein length: {len(args.protein)} amino acids")
        print(f"Predicted DNA length: {len(predicted_dna)} nucleotides")
        print(f"GC content: {(predicted_dna.count('G') + predicted_dna.count('C')) / len(predicted_dna) * 100:.1f}%")

        return 0

    except ImportError as e:
        print(f"❌ Error importing CodonTransformer modules: {e}")
        print("Please ensure CodonTransformer is properly installed in your environment.")
        return 1
    except Exception as e:
        print(f"❌ Error during prediction: {e}")
        return 1

if __name__ == "__main__":
    sys.exit(main())
