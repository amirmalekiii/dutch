"""Speech segments of an audio file, from ffmpeg silencedetect.

usage (as module): speech_segments(path, noise_db=-35, min_sil=1.0) -> [(start, end), ...]
cli: python3 -I segments.py FILE [noise_db] [min_sil]
"""
import re, subprocess, sys


def duration(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def silences(path, noise_db=-35, min_sil=1.0):
    err = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', path, '-af',
                          f'silencedetect=noise={noise_db}dB:d={min_sil}', '-f', 'null', '-'],
                         capture_output=True, text=True).stderr
    starts = [float(x) for x in re.findall(r'silence_start: ([\d.]+)', err)]
    ends = [float(x) for x in re.findall(r'silence_end: ([\d.]+)', err)]
    return list(zip(starts, ends + [None] * (len(starts) - len(ends))))


def speech_segments(path, noise_db=-35, min_sil=1.0, min_len=0.15):
    total = duration(path)
    segs, t = [], 0.0
    for s, e in silences(path, noise_db, min_sil):
        if s - t >= min_len:
            segs.append((round(t, 3), round(s, 3)))
        t = e if e is not None else total
    if total - t >= min_len:
        segs.append((round(t, 3), round(total, 3)))
    return segs


if __name__ == '__main__':
    f = sys.argv[1]
    nd = float(sys.argv[2]) if len(sys.argv) > 2 else -35
    ms = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
    segs = speech_segments(f, nd, ms)
    print(len(segs), 'segments')
    print(' '.join(f'{i}:{e - s:.1f}' for i, (s, e) in enumerate(segs)))
