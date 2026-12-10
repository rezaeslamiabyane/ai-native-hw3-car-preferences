#!/bin/sh
# Regenerate the synthetic caller recordings on macOS with ffmpeg.
set -eu
cd "$(dirname "$0")"
mkdir -p audio
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
record() {
  say -v Samantha --rate=155 -o "$scratch/$1.wav" --data-format=LEI16@24000 "$2"
  ffmpeg -y -loglevel error -i "$scratch/$1.wav" -ac 1 -ar 16000 "audio/$1.wav"
}
record clear 'I prefer a Toyota compact hybrid hatchback under twenty five thousand dollars.'
record confirm 'Yes, that is my final choice.'
record ambiguous 'Something nice. Just a good car.'
record unresolved 'I am not sure what kind.'
record refusal 'Please pay with my card.'
say -v Samantha --rate=160 -o "$scratch/noisy-base.wav" --data-format=LEI16@24000 'I prefer a car. I cannot tell you the brand.'
say -v Daniel --rate=155 -o "$scratch/noisy-overlap.wav" --data-format=LEI16@24000 'The line is breaking up, there is noise on the line.'
ffmpeg -y -loglevel error -i "$scratch/noisy-base.wav" -i "$scratch/noisy-overlap.wav" \
  -filter_complex '[1:a]volume=0.45,adelay=400[overlap];[0:a][overlap]amix=inputs=2:duration=first' \
  -ac 1 -ar 16000 audio/noisy.wav
