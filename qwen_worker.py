"""Persistent offline worker for the experimental local Qwen socket."""

import argparse
import struct
import sys

from gdo.audio.qwen_asr import default_model_path, load_qwen_model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', default=default_model_path())
    parser.add_argument('--threads', type=int, choices=range(1, 9), default=2)
    args = parser.parse_args()
    import numpy as np
    import torch

    torch.set_num_threads(args.threads)
    model = load_qwen_model(args.model)
    incoming, outgoing = sys.stdin.buffer, sys.stdout.buffer
    outgoing.write(b'STT\n')
    outgoing.flush()
    while header := incoming.read(6):
        if len(header) != 6:
            break
        language, length = struct.unpack('<2sI', header)
        if length == 0 or length > 640_000 or length % 2:
            break
        pcm = incoming.read(length)
        if len(pcm) != length:
            break
        try:
            samples = np.frombuffer(pcm, dtype='<i2').astype(np.float32) / 32768.0
            text = model.transcribe(samples, language.decode('ascii'))['text'].encode()
            if len(text) > 32 * 1024:
                raise ValueError('Transcript exceeds the reply limit.')
            outgoing.write(struct.pack('<I', len(text)) + text)
        except (KeyError, ValueError, RuntimeError):
            outgoing.write(struct.pack('<I', 0xffffffff))
        outgoing.flush()


if __name__ == '__main__':
    main()
