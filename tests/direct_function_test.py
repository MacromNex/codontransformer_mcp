#!/usr/bin/env python3
"""
Direct function testing - test the actual implementation functions
"""

import sys
from pathlib import Path
sys.path.insert(0, 'scripts')  # Add scripts to path

def test_codon_optimization():
    """Test the core codon optimization functionality."""
    print("🧬 Testing CodonTransformer Core Functions")
    print("=" * 60)

    # Test 1: Single sequence optimization
    print("\n⚡ Testing Single Sequence Optimization")
    try:
        from single_sequence_optimization import run_single_sequence_optimization

        result = run_single_sequence_optimization(
            input_protein="MKLLVVDD",
            organism="Escherichia coli general",
            deterministic=True
        )

        print(f"✅ Single sequence optimization: {result.get('status', 'unknown')}")
        if result.get('result'):
            dna = result['result'].get('predicted_dna', '')
            gc = result['result'].get('statistics', {}).get('gc_content')
            print(f"   → DNA: {dna[:30]}{'...' if len(dna) > 30 else ''}")
            print(f"   → GC content: {gc}")

    except ImportError as e:
        print(f"❌ Import failed: {e}")
        print(f"   → Checking if scripts are available...")
        scripts_dir = Path('scripts')
        print(f"   → Scripts dir exists: {scripts_dir.exists()}")
        if scripts_dir.exists():
            print(f"   → Scripts: {list(scripts_dir.glob('*.py'))}")
    except Exception as e:
        print(f"❌ Single sequence optimization failed: {e}")

    # Test 2: Multi sequence generation
    print("\n🔀 Testing Multi Sequence Generation")
    try:
        from multi_sequence_generation import run_multi_sequence_generation

        result = run_multi_sequence_generation(
            input_protein="MKLLVVDD",
            organism="Escherichia coli general",
            num_sequences=3,
            temperature=0.5
        )

        print(f"✅ Multi sequence generation: {result.get('status', 'unknown')}")
        if result.get('result'):
            seqs = result['result'].get('sequences', [])
            print(f"   → Generated {len(seqs)} sequences")
            diversity = result['result'].get('diversity_metrics', {})
            print(f"   → Diversity: {diversity}")

    except Exception as e:
        print(f"❌ Multi sequence generation failed: {e}")

    # Test 3: Batch optimization (with sample file)
    print("\n📁 Testing Batch Optimization")
    try:
        from batch_optimization import run_batch_optimization

        result = run_batch_optimization(
            input_file="examples/data/test_proteins.csv",
            max_sequences=2
        )

        print(f"✅ Batch optimization: {result.get('status', 'unknown')}")
        if result.get('result'):
            stats = result['result'].get('statistics', {})
            print(f"   → Processed: {stats.get('total_processed', 'N/A')}")
            print(f"   → Success rate: {stats.get('success_rate', 'N/A')}")

    except FileNotFoundError as e:
        print(f"❌ File not found: {e}")
        print(f"   → Creating minimal test data...")
        create_minimal_test_data()

    except Exception as e:
        print(f"❌ Batch optimization failed: {e}")

    # Test 4: Organism comparison
    print("\n🌍 Testing Organism Comparison")
    try:
        from organism_comparison import run_organism_comparison

        result = run_organism_comparison(
            input_protein="MKLLVVDD",
            organisms=["Escherichia coli general", "Homo sapiens"],
            deterministic=True
        )

        print(f"✅ Organism comparison: {result.get('status', 'unknown')}")
        if result.get('result'):
            comparison = result['result'].get('comparison_results', [])
            print(f"   → Compared {len(comparison)} organisms")
            similarities = result['result'].get('similarities', {})
            print(f"   → Similarities calculated: {len(similarities) > 0}")

    except Exception as e:
        print(f"❌ Organism comparison failed: {e}")

    # Test 5: Check dependencies
    print("\n📦 Testing Dependencies")
    dependencies = ['torch', 'transformers', 'pandas', 'numpy']
    for dep in dependencies:
        try:
            __import__(dep)
            print(f"✅ {dep}: Available")
        except ImportError:
            print(f"❌ {dep}: Missing")

    print("\n" + "=" * 60)
    print("🏁 Core Function Tests Complete")

def create_minimal_test_data():
    """Create minimal test data if missing."""
    import os
    os.makedirs("examples/data", exist_ok=True)

    test_data = """protein_sequence,organism,sequence_id,description
MKLLVVDD,Escherichia coli general,test1,Short test protein
MSEKYIV,Homo sapiens,test2,Another test protein
"""
    with open("examples/data/test_proteins.csv", "w") as f:
        f.write(test_data)
    print("   → Created examples/data/test_proteins.csv")

if __name__ == "__main__":
    test_codon_optimization()