FROM python:3.12-slim
WORKDIR /app
COPY incident_commander ./incident_commander
COPY static ./static
COPY run.py ./
# No third-party dependencies: Python standard library only.
ENV PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s \
  CMD python3 -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/api/health')"
CMD ["python3", "run.py", "serve"]
