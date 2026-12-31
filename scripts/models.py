"""Install the four pinned model inputs for local development or CI."""

import hashlib
import os
import shutil
import tempfile
import urllib.request
from pathlib import Path

EMBED = "sentence-transformers/all-MiniLM-L6-v2"
RANK = "cross-encoder/ms-marco-MiniLM-L-6-v2"
REV = {
    EMBED: "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
    RANK: "233902d25c440f23af6f7d6e94d2946bac0bee0a",
}
FILES = {
    (
        EMBED,
        "tokenizer.json",
    ): "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    (
        EMBED,
        "onnx/model.onnx",
    ): "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452",
    (
        RANK,
        "tokenizer.json",
    ): "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    (
        RANK,
        "onnx/model_quint8_avx2.onnx",
    ): "c80a8b34256ea453093d612e3ac48d3d965a0c0a48c7906709af8b8e28461bf9",
}


def check(path, digest):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise SystemExit(f"Model checksum mismatch: {path}")


def main():
    paths = {
        EMBED: Path(
            os.getenv(
                "RCA_MINILM_PATH",
                Path.home()
                / ".cache/huggingface/hub/models--sentence-transformers--all-MiniLM-L6-v2/snapshots"
                / REV[EMBED],
            )
        ),
        RANK: Path(os.getenv("RCA_RERANKER_PATH", ".local/reranker")),
    }
    for (repo, rel), digest in FILES.items():
        path = paths[repo] / rel
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
                download = Path(tmp) / "download"
                url = f"https://huggingface.co/{repo}/resolve/{REV[repo]}/{rel}"
                with (
                    urllib.request.urlopen(url, timeout=120) as response,
                    download.open("wb") as out,
                ):
                    shutil.copyfileobj(response, out)
                check(download, digest)
                download.replace(path)
        check(path, digest)
        print("Verified", repo, rel)


if __name__ == "__main__":
    main()
