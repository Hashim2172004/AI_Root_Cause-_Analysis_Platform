"""CPU-only sentence embeddings using the pinned MiniLM ONNX export."""

import os
from pathlib import Path

import numpy as np
import onnxruntime as ort
from langchain_core.embeddings import Embeddings
from tokenizers import Tokenizer

REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
DEFAULT = (
    Path.home()
    / ".cache/huggingface/hub/models--sentence-transformers--all-MiniLM-L6-v2/snapshots"
    / REVISION
)


class MiniLM(Embeddings):
    def __init__(self):
        path = Path(os.getenv("RCA_MINILM_PATH", str(DEFAULT)))
        self.tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokenizer.no_padding()
        self.tokenizer.no_truncation()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.model = ort.InferenceSession(
            str(path / "onnx/model.onnx"), opts, providers=["CPUExecutionProvider"]
        )

    def length(self, text):
        return len(self.tokenizer.encode(text, add_special_tokens=False).ids)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for start in range(0, len(texts), 16):
            batch = self.tokenizer.encode_batch(texts[start : start + 16])
            width = max(len(item.ids) for item in batch)
            if width > 256:
                raise ValueError("Passage exceeds the model's token limit.")
            ids = np.zeros((len(batch), width), dtype=np.int64)
            mask = np.zeros_like(ids)
            for i, item in enumerate(batch):
                ids[i, : len(item.ids)] = item.ids
                mask[i, : len(item.ids)] = 1
            inputs = {
                "input_ids": ids,
                "attention_mask": mask,
                "token_type_ids": np.zeros_like(ids),
            }
            tokens = self.model.run(
                None, {arg.name: inputs[arg.name] for arg in self.model.get_inputs()}
            )[0]
            pooled = (tokens * mask[:, :, None]).sum(axis=1) / mask.sum(
                axis=1, keepdims=True
            )
            vectors.extend(
                (pooled / np.linalg.norm(pooled, axis=1, keepdims=True)).tolist()
            )
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]
