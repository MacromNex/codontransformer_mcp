#!/usr/bin/env python3
"""
Script: organism_comparison.py
Description: Compare codon optimization across multiple organisms for the same protein

Original Use Case: examples/use_case_4_organism_comparison.py
Dependencies Removed: Matplotlib/seaborn optional, inlined similarity calculations

Usage:
    python scripts/organism_comparison.py --input <protein> --organisms <org1,org2,org3> --output <output_csv>

Example:
    python scripts/organism_comparison.py --input "MSEKYIV" --organisms "Escherichia coli general,Homo sapiens,Saccharomyces cerevisiae" --output results/comparison.csv
"""

# ==============================================================================
# Minimal Imports (only essential packages)
# ==============================================================================
import argparse
import os
from pathlib import Path
from typing import Union, Optional, Dict, Any, List
import json
import torch

# Essential data processing
import pandas as pd

# Optional plotting (graceful degradation)
os.environ.setdefault(
    "MPLCONFIGDIR",
    str(Path(__file__).resolve().parents[1] / ".cache" / "matplotlib"),
)
try:
    import matplotlib.pyplot as plt
    import seaborn as sns
    HAS_PLOTTING = True
except ImportError:
    HAS_PLOTTING = False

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
    "comparison": {
        "deterministic": True,
        "temperature": 0.2,
        "default_organisms": [
            "Escherichia coli general",
            "Bacillus subtilis",
            "Saccharomyces cerevisiae",
            "Homo sapiens",
            "Mus musculus"
        ]
    },
    "defaults": {
        "protein": "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAEDLQVGQVELGG"
    },
    "analysis": {
        "calculate_similarities": True,
        "top_similarities": 5,
        "include_codon_usage": True
    },
    "output": {
        "csv_format": True,
        "create_plots": True,
        "include_detailed_analysis": True,
        "plot_dpi": 300
    }
}

# ==============================================================================
# Shared library imports (local dependencies)
# ==============================================================================
script_dir = Path(__file__).parent
sys.path.insert(0, str(script_dir))

from lib.io import (
    UnsafeOutputPath,
    atomic_output,
    load_json,
    save_dataframe_csv,
    save_text,
    validate_output_path,
)
from lib.utils import calculate_gc_content, calculate_codon_usage_similarity, get_device_info
from lib.codon_prediction import (
    get_model_provenance,
    load_model_and_tokenizer,
    predict_dna_sequence_wrapper,
    validate_protein_input,
    write_model_provenance,
)

# ==============================================================================
# Plotting utilities (optional)
# ==============================================================================
def plot_comparison_results(results_df: pd.DataFrame, output_dir: Path) -> bool:
    """Create visualizations for organism comparison results."""
    if not HAS_PLOTTING or results_df.empty:
        return False

    try:
        # Use available style
        available_styles = plt.style.available
        if 'seaborn-v0_8' in available_styles:
            plt.style.use('seaborn-v0_8')
        elif any('seaborn' in s for s in available_styles):
            seaborn_style = next(s for s in available_styles if 'seaborn' in s)
            plt.style.use(seaborn_style)

        # Create comparison plots
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 6))

        # GC content comparison
        sns.barplot(data=results_df, x='organism', y='gc_content', ax=ax1)
        ax1.set_title('GC Content by Organism')
        ax1.set_ylabel('GC Content (%)')
        ax1.tick_params(axis='x', rotation=45)

        # DNA length comparison
        sns.barplot(data=results_df, x='organism', y='dna_length', ax=ax2)
        ax2.set_title('DNA Length by Organism')
        ax2.set_ylabel('DNA Length (bp)')
        ax2.tick_params(axis='x', rotation=45)

        plt.tight_layout()
        plot_path = output_dir / 'organism_comparison.png'
        with atomic_output(plot_path, "wb") as handle:
            plt.savefig(
                handle,
                format="png",
                dpi=300,
                bbox_inches="tight",
            )
        plt.close()

        return True

    except UnsafeOutputPath:
        raise
    except Exception as e:
        print(f"⚠️ Error creating plots: {e}")
        return False


# ==============================================================================
# Core Function (main logic extracted from use case)
# ==============================================================================
def run_organism_comparison(
    input_protein: str,
    organisms: List[str] = None,
    output_file: Optional[Union[str, Path]] = None,
    plot_dir: Optional[Union[str, Path]] = None,
    config: Optional[Dict[str, Any]] = None,
    **kwargs
) -> Dict[str, Any]:
    """
    Compare codon optimization across multiple organisms for the same protein.

    Args:
        input_protein: Protein sequence to optimize
        organisms: List of organism names to compare
        output_file: Path to save results (CSV format)
        plot_dir: Directory to save plots
        config: Configuration dict (uses DEFAULT_CONFIG if not provided)
        **kwargs: Override specific config parameters

    Returns:
        Dict containing:
            - result: Comparison results with sequences and analysis
            - output_files: Paths to saved files
            - metadata: Execution metadata

    Example:
        >>> result = run_organism_comparison("MSEKYIV", ["E. coli", "H. sapiens"])
        >>> print(f"Compared {len(result['result']['organisms'])} organisms")
    """
    # Setup
    config = {**DEFAULT_CONFIG, **(config or {})}

    # Apply kwargs overrides
    for key, value in kwargs.items():
        if key in ['deterministic', 'temperature']:
            config['comparison'][key] = value
        elif key in ['attention_type']:
            config['model'][key] = value

    input_protein = validate_protein_input(input_protein)

    # Use organism defaults only when omitted.
    if not organisms:
        organisms = config['comparison']['default_organisms']
    if not organisms:
        raise ValueError("At least one organism is required")

    # Setup device
    device_config = config['model']['device']
    if device_config == "auto":
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    else:
        device = torch.device(device_config)

    try:
        print(f"🦠 Comparing {len(organisms)} organisms:")
        for i, org in enumerate(organisms, 1):
            print(f"  {i}. {org}")

        # Load model and tokenizer
        print("\nLoading CodonTransformer model and tokenizer...")
        tokenizer, model = load_model_and_tokenizer(device, config['model'])
        print("✅ Model and tokenizer loaded successfully!")

        # Process each organism
        print("\n🔬 Optimizing for each organism...")
        results = []
        failed_organisms = []

        for organism in organisms:
            try:
                # Predict optimized DNA sequence
                output = predict_dna_sequence_wrapper(
                    protein=input_protein,
                    organism=organism,
                    device=device,
                    tokenizer=tokenizer,
                    model=model,
                    attention_type=config['model']['attention_type'],
                    deterministic=config['comparison']['deterministic'],
                    temperature=config['comparison']['temperature']
                )

                predicted_dna = output.predicted_dna
                gc_content = calculate_gc_content(predicted_dna)

                # Store results
                result = {
                    'organism': organism,
                    'predicted_dna': predicted_dna,
                    'dna_length': len(predicted_dna),
                    'gc_content': round(gc_content, 2),
                    'protein_length': len(input_protein),
                    'deterministic': config['comparison']['deterministic'],
                    'temperature': config['comparison']['temperature'] if not config['comparison']['deterministic'] else None
                }

                results.append(result)
                print(f"  ✅ {organism}: {len(predicted_dna)} bp, {gc_content:.1f}% GC")

            except Exception as e:
                print(f"  ❌ {organism}: Error - {e}")
                failed_organisms.append(organism)
                continue

        if not results:
            raise ValueError("No organisms were successfully processed")

        # Create results DataFrame
        results_df = pd.DataFrame(results)

        # Calculate pairwise similarities if requested
        similarities = {}
        if config['analysis']['calculate_similarities']:
            print("\n🧮 Calculating sequence similarities...")
            for i, org1 in enumerate(results_df['organism']):
                for j, org2 in enumerate(results_df['organism']):
                    if i < j:  # Avoid duplicate comparisons
                        seq1 = results_df.iloc[i]['predicted_dna']
                        seq2 = results_df.iloc[j]['predicted_dna']
                        similarity = calculate_codon_usage_similarity(seq1, seq2)
                        similarities[f"{org1} vs {org2}"] = similarity

        # Calculate summary statistics
        statistics = {
            "total_organisms_attempted": len(organisms),
            "successful_optimizations": len(results),
            "failed_optimizations": len(failed_organisms),
            "protein_length": len(input_protein),
            "gc_content_range": [results_df['gc_content'].min(), results_df['gc_content'].max()],
            "mean_gc_content": results_df['gc_content'].mean(),
            "dna_length_range": [results_df['dna_length'].min(), results_df['dna_length'].max()],
            "mean_dna_length": results_df['dna_length'].mean()
        }

        # Save results
        output_paths = {}
        if output_file:
            output_path = Path(output_file)
            analysis_path = output_path.with_suffix('.txt').with_stem(
                output_path.stem + '_analysis'
            )
            validate_output_path(output_path)
            if config['output']['include_detailed_analysis']:
                validate_output_path(analysis_path)

            # Save main results
            save_dataframe_csv(results_df, output_path)
            output_paths['results'] = str(output_path)

            # Save detailed analysis if requested
            if config['output']['include_detailed_analysis']:
                analysis_content = create_analysis_content(
                    input_protein, results_df, similarities, statistics, failed_organisms
                )
                save_text(analysis_content, analysis_path)
                output_paths['analysis'] = str(analysis_path)

        # Create plots if requested
        if config['output']['create_plots'] and plot_dir:
            plot_dir_path = Path(plot_dir)
            plot_path = plot_dir_path / 'organism_comparison.png'
            validate_output_path(plot_path)

            if plot_comparison_results(results_df, plot_dir_path):
                output_paths['plots'] = str(plot_path)

        result = {
            "results_df": results_df,
            "similarities": similarities,
            "statistics": statistics,
            "failed_organisms": failed_organisms,
            "successful_count": len(results)
        }

        return {
            "result": result,
            "output_files": output_paths,
            "metadata": {
                "input_protein": input_protein,
                "organisms": organisms,
                "config": config,
                "model_provenance": get_model_provenance()
            }
        }

    except Exception as e:
        raise ValueError(f"Error during organism comparison: {e}")


def create_analysis_content(input_protein: str, results_df: pd.DataFrame,
                          similarities: Dict[str, float], statistics: Dict[str, Any],
                          failed_organisms: List[str]) -> str:
    """Create detailed analysis content for organism comparison."""
    content = [
        "CodonTransformer Organism Comparison Analysis",
        "=" * 50,
        "",
        f"Input protein: {input_protein}",
        f"Protein length: {len(input_protein)} amino acids",
        "",
        "Organism Results:",
    ]

    for _, row in results_df.iterrows():
        content.extend([
            f"\n{row['organism']}:",
            f"  DNA length: {row['dna_length']} bp",
            f"  GC content: {row['gc_content']}%",
            f"  DNA sequence: {row['predicted_dna']}"
        ])

    if similarities:
        content.extend([
            "\nSequence Similarities (codon usage):",
        ])
        sorted_similarities = sorted(similarities.items(), key=lambda x: x[1], reverse=True)
        for pair, similarity in sorted_similarities:
            content.append(f"  {pair}: {similarity:.1f}%")

    if failed_organisms:
        content.extend([
            "\nFailed Organisms:",
        ])
        for org in failed_organisms:
            content.append(f"  {org}")

    content.extend([
        "\nSummary Statistics:",
        f"  Successful optimizations: {statistics['successful_optimizations']}/{statistics['total_organisms_attempted']}",
        f"  GC content range: {statistics['gc_content_range'][0]:.1f}% - {statistics['gc_content_range'][1]:.1f}%",
        f"  Mean GC content: {statistics['mean_gc_content']:.1f}%",
        f"  DNA length range: {statistics['dna_length_range'][0]} - {statistics['dna_length_range'][1]} bp"
    ])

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
                       help='Protein sequence to optimize')
    parser.add_argument('--organisms', '-o',
                       help='Comma-separated list of organisms to compare')
    parser.add_argument('--output',
                       help='Output CSV file for results')
    parser.add_argument('--plot-dir',
                       help='Directory to save plots')
    parser.add_argument('--provenance-output',
                       help='Output JSON file for verified model provenance')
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

    # Parse organisms
    organisms = None
    if args.organisms:
        organisms = [org.strip() for org in args.organisms.split(',')]

    # Prepare output file name if not provided
    if not args.output:
        args.output = "organism_comparison.csv"

    # Prepare plot directory if not provided
    if not args.plot_dir:
        args.plot_dir = Path(args.output).parent if args.output else "."

    # Prepare kwargs for overrides
    kwargs = {}
    if not args.deterministic:
        kwargs['deterministic'] = False
    if args.temperature != 0.2:
        kwargs['temperature'] = args.temperature

    try:
        # Run organism comparison
        print("🧬 CodonTransformer Organism Comparison")
        print("=" * 50)
        print(f"Protein: {args.input}")
        print(f"Protein length: {len(args.input)} amino acids")
        print()

        result = run_organism_comparison(
            input_protein=args.input,
            organisms=organisms,
            output_file=args.output,
            plot_dir=args.plot_dir,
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

        print("\n🎯 Optimization Results:")
        print("-" * 100)
        print(f"{'Organism':<30} {'DNA Length':<12} {'GC Content':<12} {'Preview (first 30 bp)'}")
        print("-" * 100)

        for _, row in res['results_df'].iterrows():
            preview = row['predicted_dna'][:30] + "..." if len(row['predicted_dna']) > 30 else row['predicted_dna']
            print(f"{row['organism']:<30} {row['dna_length']:<12} {row['gc_content']:<12} {preview}")

        print("\n📊 Summary Statistics:")
        print(f"  Successful optimizations: {stats['successful_optimizations']}/{stats['total_organisms_attempted']}")
        print(f"  GC content range: {stats['gc_content_range'][0]:.1f}% - {stats['gc_content_range'][1]:.1f}%")
        print(f"  Mean GC content: {stats['mean_gc_content']:.1f}%")

        # Display top similarities
        if res['similarities']:
            print("\n🔗 Top Sequence Similarities (codon usage):")
            sorted_similarities = sorted(res['similarities'].items(), key=lambda x: x[1], reverse=True)
            top_n = config['analysis']['top_similarities'] if config else 5
            for pair, similarity in sorted_similarities[:top_n]:
                print(f"  {pair}: {similarity:.1f}% identical codons")

        # Show saved files
        if result['output_files']:
            print("\n💾 Files saved:")
            for file_type, path in result['output_files'].items():
                print(f"  {file_type}: {path}")

        # Show plotting status
        if not HAS_PLOTTING and config and config.get('output', {}).get('create_plots', False):
            print("\n⚠️ Matplotlib/seaborn not available. Plots were skipped.")

        print("\n✅ Success!")
        return 0

    except Exception as e:
        print(f"❌ Error: {e}")
        return 1


if __name__ == '__main__':
    exit(main())
