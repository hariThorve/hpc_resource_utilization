FROM python:2.7-slim

ENV LPBS_HOME=/root/.lpbs
ENV SCRATCH_ROOT=/tmp/lpbs_scratch

RUN pip install LPBS && \
    mkdir -p $LPBS_HOME && \
    mkdir -p $SCRATCH_ROOT && \
    chmod 777 $SCRATCH_ROOT

WORKDIR /app

CMD ["/bin/bash"]
