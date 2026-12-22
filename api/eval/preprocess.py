"""녹음 전처리 실험용 변형 파일을 만든다. 실험 전용 — 서비스 코드는 아니다.

    uv run --with noisereduce --with soundfile python -m eval.preprocess --audio ~/eval-audio --out /tmp/variants

변형(모두 16kHz 모노 wav):
- wav: 처리 없음. 형식 변환 자체의 효과를 가르는 대조군
- norm: 80Hz 이하 저음 제거 + 음량 맞추기 + 앞뒤 무음 자르기
- nr: noisereduce(비정상 잡음 모드)로 잡음 제거 후 음량 맞추기
"""

import argparse
import subprocess
from pathlib import Path

import noisereduce
import numpy as np
import soundfile

RATE = 16_000


def decode(path: Path) -> np.ndarray:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"],
        check=True,
        capture_output=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32)


def peak_normalize(audio: np.ndarray, target: float = 0.9) -> np.ndarray:
    peak = float(np.max(np.abs(audio))) or 1.0
    return audio * (target / peak)


def ffmpeg_norm(src: Path, dst: Path) -> None:
    trim = "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.2"
    chain = f"highpass=f=80,{trim},areverse,{trim},areverse,dynaudnorm=f=150:g=15"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-ac", "1", "-ar", str(RATE), "-af", chain, str(dst)],
        check=True,
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    for variant in ("wav", "norm", "nr"):
        (args.out / variant).mkdir(parents=True, exist_ok=True)

    for src in sorted(args.audio.glob("*.m4a")):
        audio = decode(src)
        soundfile.write(args.out / "wav" / f"{src.stem}.wav", audio, RATE)
        ffmpeg_norm(src, args.out / "norm" / f"{src.stem}.wav")
        cleaned = noisereduce.reduce_noise(y=audio, sr=RATE, stationary=False)
        soundfile.write(args.out / "nr" / f"{src.stem}.wav", peak_normalize(cleaned), RATE)
        print(src.stem, flush=True)


if __name__ == "__main__":
    main()
