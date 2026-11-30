FROM condaforge/miniforge3:24.11.3-2

ENV DEBIAN_FRONTEND=noninteractive
WORKDIR /app

# Single env (/app/env): MCP server + CodonTransformer stack. The job manager runs
# scripts with /app/env/bin/python. Scripts use CUDA when available, else CPU.
RUN mamba create -y -p /app/env python=3.10 pip && mamba clean -afy
RUN /app/env/bin/pip install --no-cache-dir \
      torch==2.4.1 --index-url https://download.pytorch.org/whl/cu121
RUN /app/env/bin/pip install --no-cache-dir \
      fastmcp==2.14.1 "mcp<2" loguru==0.7.3 \
      transformers==4.57.3 "numpy==1.26.4" pandas==2.3.3 scipy==1.15.3 "scikit-learn>=1.2.2,<2" \
      biopython==1.86 "CAI-PyPI>=2.0.1,<3" onnxruntime==1.23.2 "python_codon_tables>=0.1.12,<1" \
      pytorch_lightning==2.6.0 tqdm ipywidgets matplotlib==3.10.8 seaborn==0.13.2 \
      pyyaml requests click "setuptools<81"

# CodonTransformer source (scripts add repo/CodonTransformer to sys.path), pinned commit
ARG CT_COMMIT=4a447b01dab860feb81b647ff1ff88ad598517f4
RUN for i in 1 2 3; do git clone https://github.com/Adibvafa/CodonTransformer /app/repo/CodonTransformer && break; sleep 5; done \
    && git -C /app/repo/CodonTransformer checkout ${CT_COMMIT} \
    && rm -rf /app/repo/CodonTransformer/.git

# Bake the HF model adibvafa/CodonTransformer (BigBird, ~360 MB) into HF_HOME, pinned revision
ENV HF_HOME=/opt/hf
RUN /app/env/bin/python -c "from huggingface_hub import snapshot_download; \
snapshot_download('adibvafa/CodonTransformer', revision='9744dcc920d813066391fc828d7a590207f148e8')" \
    && mkdir -p /opt/hf/hub/models--adibvafa--CodonTransformer/refs \
    && printf 9744dcc920d813066391fc828d7a590207f148e8 > /opt/hf/hub/models--adibvafa--CodonTransformer/refs/main \
    && echo "23994e1e7324e78c9d9da71040e8677c0a635287cf1c7c9ea5096b7eadc44dfd  $(ls /opt/hf/hub/models--adibvafa--CodonTransformer/blobs/23994e1e*)" | sha256sum -c -
ENV HF_HUB_OFFLINE=1

COPY --chmod=a+rX src/ ./src/
COPY --chmod=a+rX scripts/ ./scripts/
COPY --chmod=a+rX configs/ ./configs/
COPY --chmod=a+rX examples/ ./examples/

RUN mkdir -p /app/jobs /app/results /app/tmp \
    && chmod a+rwx /app/jobs /app/results /app/tmp

ENV HOME=/tmp \
    PYTHONUNBUFFERED=1 \
    MPLCONFIGDIR=/tmp/matplotlib \
    NUMBA_CACHE_DIR=/tmp/numba_cache \
    TORCHINDUCTOR_CACHE_DIR=/tmp/torch_cache \
    PATH=/app/env/bin:$PATH
ENTRYPOINT []
CMD ["/app/env/bin/python", "src/server.py"]
