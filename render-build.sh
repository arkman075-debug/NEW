#!/usr/bin/env bash
# exit on error
set -o errexit

# Install FFmpeg
STORAGE_DIR=/opt/render/project/src
mkdir -p $STORAGE_DIR/ffmpeg
cd $STORAGE_DIR/ffmpeg

if [ ! -f "ffmpeg" ]; then
  curl -L https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz | tar -xJ --strip-components=1
fi

export PATH=$STORAGE_DIR/ffmpeg:$PATH

cd $STORAGE_DIR
pip install -r requirements.txt