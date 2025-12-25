# Step 3: Use Cases Report

## Scan Information
- **Scan Date**: 2025-12-24
- **Filter Applied**: codon optimization, species-specific codon adaptation, protein expression optimization, multispecies codon usage
- **Python Version**: 3.10.19
- **Environment Strategy**: single
- **Repository**: CodonTransformer (multispecies codon optimization)

## Use Cases

### UC-001: Single Sequence Optimization
- **Description**: Basic codon optimization for a single protein sequence using deterministic or stochastic prediction
- **Script Path**: `examples/use_case_1_single_sequence_optimization.py`
- **Complexity**: simple
- **Priority**: high
- **Environment**: `./env`
- **Source**: CodonTransformer README.md basic usage example

**Inputs:**
| Name | Type | Description | Parameter |
|------|------|-------------|----------|
| protein | string | Protein sequence to optimize | --protein |
| organism | string | Target organism name | --organism |
| deterministic | boolean | Use deterministic prediction | --deterministic/--no-deterministic |
| temperature | float | Temperature for sampling (0.2-0.8) | --temperature |
| attention_type | string | Attention mechanism type | --attention-type |

**Outputs:**
| Name | Type | Description |
|------|------|-------------|
| predicted_dna | string | Optimized DNA sequence |
| formatted_output | text | Human-readable results |
| statistics | dict | Sequence length, GC content |

**Example Usage:**
```bash
mamba run -p ./env python examples/use_case_1_single_sequence_optimization.py --protein "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAEDLQVGQVELGG" --organism "Escherichia coli general"
```

**Example Data**: Built-in default protein (human insulin signal peptide)

---

### UC-002: Multi-Sequence Generation
- **Description**: Generate multiple variable DNA sequences from a single protein with diversity control
- **Script Path**: `examples/use_case_2_multi_sequence_generation.py`
- **Complexity**: medium
- **Priority**: high
- **Environment**: `./env`
- **Source**: CodonTransformer README.md section on generating variable sequences

**Inputs:**
| Name | Type | Description | Parameter |
|------|------|-------------|----------|
| protein | string | Protein sequence to optimize | --protein |
| organism | string | Target organism name | --organism |
| num_sequences | integer | Number of variants to generate | --num-sequences |
| temperature | float | Diversity control (0.2=conservative, 0.8=diverse) | --temperature |
| top_p | float | Nucleus sampling threshold | --top-p |
| match_protein | boolean | Ensure sequences translate back correctly | --match-protein |

**Outputs:**
| Name | Type | Description |
|------|------|-------------|
| sequences | list | Multiple optimized DNA sequences |
| diversity_analysis | dict | Uniqueness and diversity metrics |
| fasta_file | file | FASTA format output (optional) |
| statistics | csv | Per-sequence statistics (optional) |

**Example Usage:**
```bash
mamba run -p ./env python examples/use_case_2_multi_sequence_generation.py --num-sequences 5 --temperature 0.5 --output variants.fasta
```

**Example Data**: Built-in default protein with configurable parameters

---

### UC-003: Batch Optimization
- **Description**: Process multiple protein sequences from CSV file with comprehensive analysis
- **Script Path**: `examples/use_case_3_batch_optimization.py`
- **Complexity**: medium
- **Priority**: high
- **Environment**: `./env`
- **Source**: CodonTransformer batch inference documentation and sample dataset

**Inputs:**
| Name | Type | Description | Parameter |
|------|------|-------------|----------|
| input_file | file | CSV with protein_sequence and organism columns | --input |
| organism_override | string | Override organism for all sequences | --organism |
| deterministic | boolean | Prediction mode | --deterministic |
| max_sequences | integer | Limit processing for testing | --max-sequences |

**Outputs:**
| Name | Type | Description |
|------|------|-------------|
| results_csv | file | Complete optimization results |
| summary_stats | file | Processing statistics and metrics |
| performance_report | text | Timing and success rates |

**Example Usage:**
```bash
mamba run -p ./env python examples/use_case_3_batch_optimization.py --input examples/data/sample_dataset.csv --output batch_results.csv
```

**Example Data**: `examples/data/sample_dataset.csv` (5 sequences from different organisms)

---

### UC-004: Organism Comparison
- **Description**: Compare codon optimization of the same protein across multiple organisms
- **Script Path**: `examples/use_case_4_organism_comparison.py`
- **Complexity**: medium
- **Priority**: medium
- **Environment**: `./env`
- **Source**: CodonTransformer organism support documentation (164 organisms)

**Inputs:**
| Name | Type | Description | Parameter |
|------|------|-------------|----------|
| protein | string | Single protein sequence to compare | --protein |
| organisms | string | Comma-separated organism list | --organisms |
| deterministic | boolean | Prediction mode | --deterministic |
| plot_dir | string | Directory for visualization plots | --plot-dir |

**Outputs:**
| Name | Type | Description |
|------|------|-------------|
| comparison_csv | file | Results across all organisms |
| analysis_report | file | Detailed sequence analysis |
| visualizations | png | GC content and length plots |
| similarity_matrix | dict | Pairwise sequence similarities |

**Example Usage:**
```bash
mamba run -p ./env python examples/use_case_4_organism_comparison.py --organisms "Escherichia coli general,Saccharomyces cerevisiae,Homo sapiens" --output comparison.csv
```

**Example Data**: Built-in protein with 5 default organisms (E. coli, B. subtilis, S. cerevisiae, H. sapiens, M. musculus)

---

## Summary

| Metric | Count |
|--------|-------|
| Total Found | 4 |
| Scripts Created | 4 |
| High Priority | 3 |
| Medium Priority | 1 |
| Low Priority | 0 |
| Demo Data Copied | ✅ |

## Demo Data Index

| Source | Destination | Description |
|--------|-------------|-------------|
| `repo/CodonTransformer/demo/sample_dataset.csv` | `examples/data/sample_dataset.csv` | Sample protein sequences from different organisms |
| `repo/CodonTransformer/demo/sample_predictions.csv` | `examples/data/sample_predictions.csv` | Example predictions output |
| `repo/CodonTransformer/src/CodonTransformer_inference_template.xlsx` | `examples/data/CodonTransformer_inference_template.xlsx` | Excel template for batch inference setup |

## Key Features Implemented

### Codon Optimization Focus Areas
All use cases target the specified filter areas:
1. **Codon Optimization**: Core functionality across all scripts
2. **Species-Specific Codon Adaptation**: 164 organism support with organism comparison
3. **Protein Expression Optimization**: Temperature control for sequence diversity
4. **Multispecies Codon Usage**: Cross-organism comparison and analysis

### Advanced Capabilities
- **Deterministic vs Stochastic**: Control prediction variability
- **Temperature Control**: Fine-tune sequence diversity (0.2-0.8 range)
- **Batch Processing**: Efficient handling of multiple sequences
- **Comprehensive Analysis**: GC content, sequence similarity, diversity metrics
- **Visualization Support**: Plots for organism comparison
- **Multiple Output Formats**: CSV, FASTA, plots, text reports

### Error Handling & Robustness
- **Input Validation**: Protein sequence and organism name checking
- **Graceful Failures**: Continue processing on individual sequence errors
- **Progress Tracking**: tqdm progress bars for long operations
- **Resource Management**: Efficient memory usage for large batches
- **Comprehensive Logging**: Detailed error messages and success reporting

### Organism Support
CodonTransformer supports 164 organisms across all kingdoms:
- **Bacteria**: 142 species (E. coli, Bacillus, Pseudomonas, etc.)
- **Archaea**: 11 species (Pyrococcus, Thermococcus, etc.)
- **Plantae**: 5 species (Arabidopsis, tobacco, algae)
- **Animalia**: 5 species (human, mouse, fly, worm, zebrafish)
- **Fungi**: 1 species (S. cerevisiae)