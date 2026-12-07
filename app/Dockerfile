# Blue Cart Check app as a container (Google Cloud Run, a VM, or any Docker host).
# Build from the repository root:   docker build -f app/Dockerfile -t blue-cart-check .
# Run:                              docker run -p 7860:7860 blue-cart-check
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 TORCH_HOME=/opt/torch PORT=7860 GRADIO_ANALYTICS_ENABLED=False
WORKDIR /srv
COPY app/requirements.txt app/requirements.txt
RUN pip install -r app/requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu
# Download the ResNet-50 weights while building, so the first visitor does not wait for them.
RUN python -c "from torchvision.models import resnet50, ResNet50_Weights; resnet50(weights=ResNet50_Weights.IMAGENET1K_V2)"
COPY app/ app/
RUN useradd --create-home appuser && chown -R appuser /opt/torch
USER appuser
EXPOSE 7860
CMD ["python", "app/app.py"]
