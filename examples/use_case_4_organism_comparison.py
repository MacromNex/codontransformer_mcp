#!/usr/bin/env python3
"""
CodonTransformer Use Case 4: Organism Comparison

This script demonstrates codon optimization of the same protein across multiple
organisms, allowing comparison of organism-specific optimization strategies.
Useful for selecting the best expression host or understanding codon usage differences.

Usage:
    python examples/use_case_4_organism_comparison.py --protein SEQUENCE [--organisms ORG1,ORG2,ORG3] [--output OUTPUT.csv]

Examples:
    # Compare insulin optimization across common expression hosts
    python examples/use_case_4_organism_comparison.py

    # Compare custom protein across specific organisms
    python examples/use_case_4_organism_comparison.py --protein "MSEKYIV" --organisms "Homo sapiens,Mus musculus,Saccharomyces cerevisiae"

    # Include eukaryotic and prokaryotic hosts
    python examples/use_case_4_organism_comparison.py --organisms "Escherichia coli general,Bacillus subtilis,Saccharomyces cerevisiae,Homo sapiens"
"""

import argparse
import os
from pathlib import Path

os.environ.setdefault(
    "MPLCONFIGDIR",
    str(Path(__file__).resolve().parents[1] / ".cache" / "matplotlib"),
)

import pandas as pd
import torch
import sys
import matplotlib.pyplot as plt
import seaborn as sns
from tqdm import tqdm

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
from lib.io import (
    UnsafeOutputPath,
    atomic_output,
    save_dataframe_csv,
    save_text,
    validate_output_path,
)

def calculate_gc_content(dna_sequence):
    """Calculate GC content of a DNA sequence."""
    if not dna_sequence:
        return 0.0
    gc_count = dna_sequence.count('G') + dna_sequence.count('C')
    return (gc_count / len(dna_sequence)) * 100

def calculate_codon_usage_similarity(seq1, seq2):
    """Calculate codon usage similarity between two sequences."""
    # Simple metric: percentage of identical codons at each position
    if len(seq1) != len(seq2):
        return 0.0

    # Split into codons
    codons1 = [seq1[i:i+3] for i in range(0, len(seq1), 3)]
    codons2 = [seq2[i:i+3] for i in range(0, len(seq2), 3)]

    if len(codons1) != len(codons2):
        return 0.0

    identical = sum(1 for c1, c2 in zip(codons1, codons2) if c1 == c2)
    return (identical / len(codons1)) * 100

def plot_comparison_results(results_df, output_dir):
    """Create visualizations for organism comparison results."""
    if not results_df.empty:
        plt.style.use('seaborn-v0_8' if 'seaborn-v0_8' in plt.style.available else 'default')

        # GC content comparison
        plt.figure(figsize=(12, 6))

        plt.subplot(1, 2, 1)
        sns.barplot(data=results_df, x='organism', y='gc_content')
        plt.title('GC Content by Organism')
        plt.ylabel('GC Content (%)')
        plt.xticks(rotation=45, ha='right')

        plt.subplot(1, 2, 2)
        sns.barplot(data=results_df, x='organism', y='dna_length')
        plt.title('DNA Length by Organism')
        plt.ylabel('DNA Length (bp)')
        plt.xticks(rotation=45, ha='right')

        plt.tight_layout()
        plot_path = os.path.join(output_dir, 'organism_comparison.png')
        with atomic_output(plot_path, "wb") as handle:
            plt.savefig(
                handle,
                format="png",
                dpi=300,
                bbox_inches="tight",
            )
        plt.close()

        return True
    return False

def main():
    parser = argparse.ArgumentParser(description='Compare codon optimization across organisms')
    parser.add_argument('--protein', type=str,
                       default="MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAEDLQVGQVELGG",
                       help='Protein sequence to optimize (default: human insulin signal peptide)')
    parser.add_argument('--organisms', type=str,
                       default="Escherichia coli general,Bacillus subtilis,Saccharomyces cerevisiae,Homo sapiens,Mus musculus",
                       help='Comma-separated list of organisms (default: common expression hosts)')
    parser.add_argument('--output', type=str, default="organism_comparison.csv",
                       help='Output CSV file for results (default: organism_comparison.csv)')
    parser.add_argument('--plot-dir', type=str, default=".",
                       help='Directory to save plots (default: current directory)')
    parser.add_argument('--deterministic', action='store_true', default=True,
                       help='Use deterministic prediction (default: True)')
    parser.add_argument('--temperature', type=float, default=0.2,
                       help='Temperature for non-deterministic sampling (default: 0.2)')

    args = parser.parse_args()

    try:
        protein = validate_protein_input(args.protein)

        print("🧬 CodonTransformer Organism Comparison")
        print("=" * 50)
        print(f"Protein: {protein}")
        print(f"Protein length: {len(protein)} amino acids")
        print(f"Deterministic: {args.deterministic}")
        print()

        # Parse organisms
        organisms = [org.strip() for org in args.organisms.split(',')]
        print(f"🦠 Comparing {len(organisms)} organisms:")
        for i, org in enumerate(organisms, 1):
            print(f"  {i}. {org}")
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

        # Process each organism
        print("🔬 Optimizing for each organism...")
        results = []

        for organism in tqdm(organisms, desc="Processing organisms"):
            try:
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
                    'organism': organism,
                    'predicted_dna': predicted_dna,
                    'dna_length': len(predicted_dna),
                    'gc_content': round(gc_content, 2),
                    'protein_length': len(protein),
                    'deterministic': args.deterministic,
                    'temperature': args.temperature if not args.deterministic else None
                }

                results.append(result)

            except Exception as e:
                print(f"⚠️ Error processing {organism}: {e}")
                continue

        # Create results DataFrame
        results_df = pd.DataFrame(results)

        if len(results_df) == 0:
            print("❌ No organisms were successfully processed")
            return 1

        # Calculate pairwise similarities
        print("\n🧮 Calculating sequence similarities...")
        similarities = {}
        for i, org1 in enumerate(results_df['organism']):
            for j, org2 in enumerate(results_df['organism']):
                if i < j:  # Avoid duplicate comparisons
                    seq1 = results_df.iloc[i]['predicted_dna']
                    seq2 = results_df.iloc[j]['predicted_dna']
                    similarity = calculate_codon_usage_similarity(seq1, seq2)
                    similarities[f"{org1} vs {org2}"] = similarity

        # Display results
        print("\n🎯 Optimization Results:")
        print("-" * 100)
        print(f"{'Organism':<30} {'DNA Length':<12} {'GC Content':<12} {'Preview (first 30 bp)'}")
        print("-" * 100)

        for _, row in results_df.iterrows():
            preview = row['predicted_dna'][:30] + "..." if len(row['predicted_dna']) > 30 else row['predicted_dna']
            print(f"{row['organism']:<30} {row['dna_length']:<12} {row['gc_content']:<12} {preview}")

        print()
        print("📊 Summary Statistics:")
        print(f"  GC content range: {results_df['gc_content'].min():.1f}% - {results_df['gc_content'].max():.1f}%")
        print(f"  Mean GC content: {results_df['gc_content'].mean():.1f}%")
        print(f"  DNA length range: {results_df['dna_length'].min()} - {results_df['dna_length'].max()} bp")

        # Display top similarities
        if similarities:
            print("\n🔗 Top Sequence Similarities (codon usage):")
            sorted_similarities = sorted(similarities.items(), key=lambda x: x[1], reverse=True)
            for pair, similarity in sorted_similarities[:5]:
                print(f"  {pair}: {similarity:.1f}% identical codons")

        # Save results
        analysis_file = args.output.replace('.csv', '_analysis.txt')
        plot_path = os.path.join(args.plot_dir, "organism_comparison.png")
        validate_output_path(args.output)
        validate_output_path(analysis_file)
        validate_output_path(plot_path)

        save_dataframe_csv(results_df, args.output)
        print(f"\n💾 Results saved to: {args.output}")

        # Create visualizations
        try:
            plot_created = plot_comparison_results(results_df, args.plot_dir)
            if plot_created:
                print(f"📈 Plots saved to: {args.plot_dir}/organism_comparison.png")
        except ImportError:
            print("⚠️ Matplotlib/seaborn not available. Skipping visualizations.")
        except UnsafeOutputPath:
            raise
        except Exception as e:
            print(f"⚠️ Error creating plots: {e}")

        # Save detailed analysis
        lines = [
            "CodonTransformer Organism Comparison Analysis",
            "=" * 50,
            "",
            f"Input protein: {protein}",
            f"Protein length: {len(protein)} amino acids",
            "",
            "Organism Results:",
        ]
        for _, row in results_df.iterrows():
            lines.extend(
                [
                    "",
                    f"{row['organism']}:",
                    f"  DNA length: {row['dna_length']} bp",
                    f"  GC content: {row['gc_content']}%",
                    f"  DNA sequence: {row['predicted_dna']}",
                ]
            )

        if similarities:
            lines.extend(["", "Sequence Similarities:"])
            for pair, similarity in sorted_similarities:
                lines.append(f"  {pair}: {similarity:.1f}%")
        save_text("\n".join(lines) + "\n", analysis_file)

        print(f"📋 Detailed analysis saved to: {analysis_file}")

        return 0

    except ImportError as e:
        print(f"❌ Error importing required modules: {e}")
        print("Please ensure CodonTransformer is properly installed in your environment.")
        return 1
    except Exception as e:
        print(f"❌ Error during organism comparison: {e}")
        return 1

if __name__ == "__main__":
    sys.exit(main())
