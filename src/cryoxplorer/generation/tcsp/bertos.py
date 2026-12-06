"""Local token-classification inference using official Transformers APIs.

This is a new inference implementation, not a copy/import of GPLv3 BERTOS code.
The external checkpoint's label convention is index - 5. Repeated element tokens
retain their last prediction, as required by the recorded TCSP baseline.
"""

from pathlib import Path
from typing import Any


class BertosPredictor:
    def __init__(self, model_dir: Path, tokenizer_dir: Path):
        self.model_dir = Path(model_dir).expanduser().resolve()
        self.tokenizer_dir = Path(tokenizer_dir).expanduser().resolve()
        self._model: Any = None
        self._tokenizer: Any = None

    def __call__(self, formula: str) -> dict[str, int]:
        from pymatgen.core import Composition

        if not self.model_dir.is_dir() or not self.tokenizer_dir.is_dir():
            raise FileNotFoundError("BERTOS requires local model and tokenizer directories")
        try:
            import torch
            from transformers import AutoModelForTokenClassification, BertTokenizer
        except ImportError as error:
            raise ImportError("TCSP inference requires the optional cryoxplorer[tcsp] dependencies") from error
        if self._model is None:
            # v5's direct-file WordPiece loader strips token whitespace. BERTOS's Nb/Re
            # entries have trailing spaces: preserve those tokens and their original IDs.
            with (self.tokenizer_dir / "vocab.txt").open(encoding="utf-8") as stream:
                vocabulary = {line.removesuffix("\n"): index for index, line in enumerate(stream)}
            tokenizer = BertTokenizer(vocab=vocabulary, do_lower_case=False)
            model, loading = AutoModelForTokenClassification.from_pretrained(
                str(self.model_dir),
                local_files_only=True,
                output_loading_info=True,
            )
            if model.config.num_labels != 14 or any(
                loading.get(key)
                for key in (
                    "missing_keys",
                    "unexpected_keys",
                    "mismatched_keys",
                    "error_msgs",
                )
            ):
                raise ValueError("BERTOS checkpoint must supply a complete 14-label token classifier")
            if tokenizer.vocab_size != model.config.vocab_size:
                raise ValueError("BERTOS tokenizer vocabulary does not match checkpoint")
            self._tokenizer, self._model = tokenizer, model.eval()

        amounts = Composition(formula).reduced_composition.as_dict()
        if any(count <= 0 or count != int(count) for count in amounts.values()):
            raise ValueError("BERTOS requires positive integer reduced atom counts")
        symbols = [symbol for symbol, count in amounts.items() for _ in range(int(count))]
        tokens = self._tokenizer.encode("".join(symbol + " " for symbol in symbols), add_special_tokens=True)
        if len(tokens) != len(symbols) + 2 or len(tokens) > self._model.config.max_position_embeddings:
            raise ValueError("BERTOS requires one token per atom within the checkpoint position limit")
        with torch.inference_mode():
            labels = self._model(torch.tensor([tokens])).logits.argmax(dim=-1)[0, 1:-1].tolist()
        return {symbol: label - 5 for symbol, label in zip(symbols, labels)}
