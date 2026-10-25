#!/bin/bash
# Quick setup script for CodonTransformer MCP
# Advanced codon optimization for protein sequences

set -euo pipefail
cd "$(dirname "$0")"

echo "Setting up CodonTransformer MCP..."

ENV_DIR="${ENV_DIR:-$PWD/env}"
BOOTSTRAP_DIR="$PWD/.setup-bootstrap"
export TMPDIR="${TMPDIR:-$BOOTSTRAP_DIR/tmp}"
export PIP_CACHE_DIR="${PIP_CACHE_DIR:-$BOOTSTRAP_DIR/pip-cache}"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$BOOTSTRAP_DIR/uv-cache}"
export HF_HOME="${HF_HOME:-$BOOTSTRAP_DIR/hf-home}"
export HF_XET_CACHE="${HF_XET_CACHE:-$BOOTSTRAP_DIR/hf-xet}"
export TORCH_HOME="${TORCH_HOME:-$BOOTSTRAP_DIR/torch-home}"
export MPLCONFIGDIR="${MPLCONFIGDIR:-$BOOTSTRAP_DIR/matplotlib}"
export CONDA_PKGS_DIRS="${CONDA_PKGS_DIRS:-$BOOTSTRAP_DIR/conda-pkgs}"
export XDG_CACHE_HOME="${XDG_CACHE_HOME:-$BOOTSTRAP_DIR/xdg-cache}"
export VIRTUALENV_OVERRIDE_APP_DATA="${VIRTUALENV_OVERRIDE_APP_DATA:-$BOOTSTRAP_DIR/virtualenv-app-data}"
mkdir -p "$TMPDIR" "$PIP_CACHE_DIR" "$UV_CACHE_DIR" "$HF_HOME" \
    "$HF_XET_CACHE" "$TORCH_HOME" "$MPLCONFIGDIR" "$CONDA_PKGS_DIRS" \
    "$XDG_CACHE_HOME" "$VIRTUALENV_OVERRIDE_APP_DATA"

cleanup() {
    if [ -d "$BOOTSTRAP_DIR" ]; then
        rm -rf -- "$BOOTSTRAP_DIR"
    fi
}
trap cleanup EXIT

if [ ! -x "$ENV_DIR/bin/python" ]; then
    if command -v mamba >/dev/null 2>&1; then
        mamba create -p "$ENV_DIR" python=3.10 pip -y
    elif command -v conda >/dev/null 2>&1; then
        conda create -p "$ENV_DIR" python=3.10 pip -y
    elif python3 -m venv "$ENV_DIR"; then
        echo "Created venv with python3 -m venv"
    else
        echo "python3 venv unavailable; bootstrapping virtualenv in user space"
        python3 -m pip install --require-hashes --no-deps \
            --target "$BOOTSTRAP_DIR" -r requirements-bootstrap-hashes.txt
        PYTHONPATH="$BOOTSTRAP_DIR" python3 -m virtualenv \
            --python=python3 "$ENV_DIR"
    fi
fi

"$ENV_DIR/bin/python" -m pip install --require-hashes --no-deps \
    -r requirements-runtime-bootstrap-hashes.txt
"$ENV_DIR/bin/python" -m pip install --require-hashes --no-deps \
    -r requirements-lock-hashes.txt
"$ENV_DIR/bin/python" -c \
    "import fastmcp, CodonTransformer, torch, transformers; print('imports OK')"
"$ENV_DIR/bin/python" -m pip check

echo "Setup complete for CodonTransformer MCP!"
if command -v conda >/dev/null 2>&1 || command -v mamba >/dev/null 2>&1; then
    echo "To activate: conda activate $ENV_DIR"
else
    echo "To activate: source $ENV_DIR/bin/activate"
fi
