"""Print speech segments of an audio file with Whisper text. usage: transcribe.py FILE [min_sil]"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from segments import speech_segments
from align import asr
f = sys.argv[1]; ms = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
for i, (s, e) in enumerate(speech_segments(f, -35, ms)):
    print(f'{i:02d} {asr(f, s, e)}')
