#!/bin/bash
# Quick setup script for CodonTransformer MCP
# Advanced codon optimization for protein sequences

set -e
cd "$(dirname "$0")"

echo "Setting up CodonTransformer MCP..."

# Create conda/mamba environment with Python 3.10
(command -v mamba >/dev/null 2>&1 && mamba create -p ./env python=3.10 pip -y) || \
(command -v conda >/dev/null 2>&1 && conda create -p ./env python=3.10 pip -y) || \
(echo "Warning: Neither mamba nor conda found, creating venv instead" && python3 -m venv ./env)

# Install MCP dependencies
./env/bin/pip install fastmcp loguru --ignore-installed

# Install scientific dependencies
./env/bin/pip install "biopython>=1.83,<2.0" "CAI-PyPI>=2.0.1,<3.0" "numpy>=1.26.4,<2.0" \
    "onnxruntime>=1.16.3,<3.0" "pandas>=2.0.0,<3.0" "python_codon_tables>=0.1.12,<1.0" \
    "pytorch_lightning>=2.2.1,<3.0" "scikit-learn>=1.2.2,<2.0" "scipy>=1.13.1,<3.0" \
    "torch>=2.0.0,<3.0" "tqdm>=4.66.2,<5.0" "transformers>=4.40.0,<5.0"

# Install additional utilities
./env/bin/pip install PyYAML requests click ipywidgets

echo "Setup complete for CodonTransformer MCP!"
echo "To activate: conda activate ./env"
