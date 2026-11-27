# Hugging Face Space for the pdfaccess demo. Free CPU machine, no GPU, so no chart descriptions here.
#
# Stage 1 fetches veraPDF (the PDF/UA checker) from Maven Central, the same way it was fetched during development.
FROM maven:3.9-eclipse-temurin-21 AS vera
RUN mkdir /build && cd /build && printf '%s' '<project xmlns="http://maven.apache.org/POM/4.0.0"><modelVersion>4.0.0</modelVersion><groupId>x</groupId><artifactId>vera-fetch</artifactId><version>1</version><dependencies><dependency><groupId>org.verapdf.apps</groupId><artifactId>greenfield-apps</artifactId><version>1.28.2</version></dependency></dependencies></project>' > pom.xml \
 && mvn -q dependency:copy-dependencies -DoutputDirectory=/vera/lib

# Stage 2 is the real image. Java 21 is needed by the tagging tool (Java 8 breaks it).
FROM python:3.11-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends \
      tesseract-ocr tesseract-ocr-eng ocrmypdf ghostscript qpdf \
      wget ca-certificates \
 && rm -rf /var/lib/apt/lists/*
# Java 21 (Temurin) from Adoptium's tarball, because Debian bookworm only ships Java 17
RUN wget -q -O /tmp/jdk.tgz "https://api.adoptium.net/v3/binary/latest/21/ga/linux/x64/jre/hotspot/normal/eclipse" \
 && mkdir /opt/java && tar -xzf /tmp/jdk.tgz -C /opt/java --strip-components=1 && rm /tmp/jdk.tgz
ENV JAVA_HOME=/opt/java PATH=/opt/java/bin:$PATH
COPY --from=vera /vera/lib /opt/verapdf/lib
ENV VERAPDF_CLASSPATH=/opt/verapdf/lib/*

# Spaces run the container as user 1000
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user PATH=/home/user/.local/bin:/opt/java/bin:$PATH PORT=7860
WORKDIR /home/user/app
COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=user pyproject.toml .
COPY --chown=user src ./src
RUN pip install --no-cache-dir .
COPY --chown=user app.py .
EXPOSE 7860
CMD ["python", "app.py"]
