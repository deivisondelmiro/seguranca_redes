# NGINX image with the IP utility and Kathara's expected shell entry.
FROM nginx@sha256:600f7cd45e27aa13e9304c834ab7c1b0ff39df85ee1dcc5087955455d77bc83b
RUN apt-get update \
    && apt-get install -y --no-install-recommends iproute2 bash \
    && rm -rf /var/lib/apt/lists/*
ENTRYPOINT []
CMD ["bash"]
