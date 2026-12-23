FROM localhost/rdclip-peer
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    libvpx9 libyuv0 libopus0 libaom3 python3-pil && rm -rf /var/lib/apt/lists/*
