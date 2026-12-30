"""Find the song's tempo. Prints candidates, the first beat and the energy per second, so you can fill "song" in project.json.

Always listen to check: tempo finders often report half, double or 3/4 of the real tempo.
"""
import numpy as np
import librosa
from scipy.signal import butter, sosfiltfilt

from config import P, PROJECT

HOP = 128


def main():
    y, sr = librosa.load(PROJECT / P["song"]["file"], sr=22050, mono=True)
    rate, secs = sr / HOP, len(y) / sr
    low = sosfiltfilt(butter(4, [35, 130], "band", fs=sr, output="sos"), y)
    kick = np.maximum(np.diff(np.log(librosa.feature.rms(y=low, frame_length=1024, hop_length=HOP)[0] + 1e-3), prepend=0), 0)
    kick = (kick / np.percentile(kick, 99.5)).clip(0, 1)
    onset = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP)
    n = min(len(kick), len(onset))
    hits = 0.6 * kick[:n] + 0.4 * onset[:n] / onset.max()
    hits = np.max([np.roll(hits, k) for k in range(-2, 3)], 0)
    results = []
    for bpm in np.arange(70, 180, 0.1):
        grid = np.arange(0, secs, 60 / bpm)
        scores = [hits[np.minimum(((grid + p) * rate).astype(int), n - 1)].mean() for p in np.arange(0, 60 / bpm, 0.01)]
        k = int(np.argmax(scores))
        results.append((scores[k], bpm, k * 0.01))
    print("score   bpm    first beat (s)")
    for score, bpm, phase in sorted(results, reverse=True)[:8]:
        print(f"{score:.3f}  {bpm:6.1f}  {phase:.2f}")
    loud = librosa.feature.rms(y=y, frame_length=2048, hop_length=HOP)[0]
    print("energy per second:", " ".join(f"{loud[int(t * rate):int((t + 1) * rate)].mean():.2f}" for t in range(int(secs))))


if __name__ == "__main__":
    main()
