"""
100% Offline Neural Translator Bridge for DermaScan AI (All 14 Languages).

Uses the locally cached `facebook/nllb-200-distilled-600M` model (`local_files_only=True`)
on CPU so the RTX 2050 GPU remains free for EfficientNet-B0 and Qwen2.5-1.5B-Instruct.
Provides:
  - Script auto-detection when a user writes directly in an Indian language.
  - Fast greedy batched translation between English and all 13 Indian languages
    (ta, hi, te, ml, kn, bn, mr, gu, pa, or, as, ur, ks).
  - Markdown-preserving translation (keeps headings, bullet lists, numbered lists,
    and leaves fenced code blocks untouched).
"""

from __future__ import annotations

import os
import re
import threading
from typing import Dict, List, Optional, Tuple

from app.config import settings
from ml.condition_translations import normalize_lang

NLLB_MODEL_ID = "facebook/nllb-200-distilled-600M"

NLLB_LANG_CODES: Dict[str, str] = {
    "en": "eng_Latn",
    "ta": "tam_Taml",
    "hi": "hin_Deva",
    "te": "tel_Telu",
    "ml": "mal_Mlym",
    "kn": "kan_Knda",
    "bn": "ben_Beng",
    "mr": "mar_Deva",
    "gu": "guj_Gujr",
    "pa": "pan_Guru",
    "or": "ory_Orya",
    "as": "asm_Beng",
    "ur": "urd_Arab",
    "ks": "kas_Deva",
}

_SCRIPT_RANGES: List[Tuple[int, int, str]] = [
    (0x0B80, 0x0BFF, "ta"),
    (0x0C00, 0x0C7F, "te"),
    (0x0D00, 0x0D7F, "ml"),
    (0x0C80, 0x0CFF, "kn"),
    (0x0A80, 0x0AFF, "gu"),
    (0x0A00, 0x0A7F, "pa"),
    (0x0B00, 0x0B7F, "or"),
    (0x0600, 0x06FF, "ur"),
    (0x0980, 0x09FF, "bn"),
    (0x0900, 0x097F, "hi"),
]

_PREFIX_RE = re.compile(r"^(\s*(?:#{1,4}\s+|[-*•]\s+|\d+[.)]\s+))(.*)$")


def detect_message_language(text: str, ui_lang: str = "en") -> str:
    """
    Detect whether `text` is written in a specific Indian script.
    If the user writes in Latin/English, returns 'en' for source-language parsing.
    If the script is shared (Devanagari: hi/mr/ks; Bengali-Assamese: bn/as),
    prefer `ui_lang` when it matches that script.
    """
    ui = normalize_lang(ui_lang)
    counts: Dict[str, int] = {}
    latin_count = 0
    for ch in text:
        cp = ord(ch)
        if ("A" <= ch <= "Z") or ("a" <= ch <= "z"):
            latin_count += 1
            continue
        for lo, hi_cp, code in _SCRIPT_RANGES:
            if lo <= cp <= hi_cp:
                counts[code] = counts.get(code, 0) + 1
                break

    if not counts:
        return "en"

    top_code, top_cnt = max(counts.items(), key=lambda kv: kv[1])
    if top_cnt < 3 and latin_count > top_cnt * 2:
        return "en"

    if top_code == "hi" and ui in {"hi", "mr", "ks"}:
        return ui
    if top_code == "bn" and ui in {"bn", "as"}:
        return ui
    return top_code


def is_mostly_latin(text: str) -> bool:
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return True
    latin = sum(1 for ch in letters if ("A" <= ch <= "Z") or ("a" <= ch <= "z"))
    return (latin / len(letters)) >= 0.75


class OfflineMultilingualTranslator:
    """Thread-safe lazy-loaded offline NLLB-200 translator running on CPU."""

    def __init__(self, model_id: str = NLLB_MODEL_ID):
        self.model_id = model_id
        self._lock = threading.Lock()
        self._tokenizer = None
        self._model = None
        self._load_failed = False

    @property
    def is_loaded(self) -> bool:
        return self._model is not None and self._tokenizer is not None

    @property
    def is_enabled(self) -> bool:
        return settings.is_offline_translator_enabled()

    def _ensure_loaded(self) -> bool:
        if not self.is_enabled:
            return False
        if self._model is not None:
            return True
        if self._load_failed:
            return False

        with self._lock:
            if self._model is not None:
                return True
            try:
                os.environ.setdefault("HF_HUB_OFFLINE", "1")
                os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
                import torch
                from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

                tok = AutoTokenizer.from_pretrained(self.model_id, local_files_only=True)
                model = AutoModelForSeq2SeqLM.from_pretrained(
                    self.model_id,
                    local_files_only=True,
                    low_cpu_mem_usage=True,
                    use_kernels=False,
                )
                model.eval()
                try:
                    model = torch.ao.quantization.quantize_dynamic(
                        model, {torch.nn.Linear}, dtype=torch.qint8
                    )
                except Exception:
                    pass
                self._tokenizer = tok
                self._model = model
                return True
            except Exception as exc:
                print(f"[OfflineTranslator] Could not load local NLLB-200 ({exc}).", flush=True)
                self._load_failed = True
                return False

    def translate_batch(
        self,
        texts: List[str],
        src_lang: str,
        tgt_lang: str,
        max_new_tokens: int = 140,
    ) -> List[str]:
        src = normalize_lang(src_lang)
        tgt = normalize_lang(tgt_lang)
        if not texts or src == tgt:
            return list(texts)
        if not self._ensure_loaded():
            return list(texts)

        src_nllb = NLLB_LANG_CODES.get(src, "eng_Latn")
        tgt_nllb = NLLB_LANG_CODES.get(tgt, "eng_Latn")

        results: List[str] = []
        batch_size = 8
        with self._lock:
            import torch

            tok = self._tokenizer
            model = self._model
            if tok is None or model is None:
                return list(texts)
            tok.src_lang = src_nllb
            bos_id = tok.convert_tokens_to_ids(tgt_nllb)
            for i in range(0, len(texts), batch_size):
                batch = [t.strip() for t in texts[i : i + batch_size]]
                enc = tok(batch, return_tensors="pt", padding=True, truncation=True, max_length=256)
                with torch.no_grad():
                    out_ids = model.generate(
                        **enc,
                        forced_bos_token_id=bos_id,
                        max_new_tokens=max_new_tokens,
                        num_beams=1,
                        do_sample=False,
                    )
                decoded = tok.batch_decode(out_ids, skip_special_tokens=True)
                results.extend(d.strip() for d in decoded)
        return results

    def translate_to_english(self, text: str, ui_lang: str = "en") -> Tuple[str, str]:
        """
        Translate non-English user input to English for high-accuracy LLM reasoning.
        Returns `(english_text, effective_target_lang)` where `effective_target_lang`
        respects both UI language and any native Indian script typed directly by the user.
        """
        clean = text.strip()
        ui = normalize_lang(ui_lang)
        detected = detect_message_language(clean, ui_lang=ui)
        effective_lang = detected if detected != "en" else ui

        if not clean or is_mostly_latin(clean):
            return clean, effective_lang

        translated = self.translate_batch([clean], src_lang=detected, tgt_lang="en", max_new_tokens=128)
        return (translated[0] if translated and translated[0] else clean), effective_lang

    def translate_markdown(self, text: str, src_lang: str, tgt_lang: str) -> str:
        """
        Translate multi-line Markdown text while preserving headings, bullets,
        numbered lists, blank lines, and fenced code blocks verbatim.
        """
        src = normalize_lang(src_lang)
        tgt = normalize_lang(tgt_lang)
        if not text.strip() or src == tgt:
            return text
        if not self._ensure_loaded():
            return text

        raw_lines = text.splitlines()
        out_slots: List[Optional[str]] = [None] * len(raw_lines)
        to_translate_indices: List[int] = []
        to_translate_prefixes: List[str] = []
        to_translate_bodies: List[str] = []

        in_code_block = False
        for idx, line in enumerate(raw_lines):
            stripped = line.strip()
            if stripped.startswith("```"):
                in_code_block = not in_code_block
                out_slots[idx] = line
                continue
            if in_code_block or not stripped:
                out_slots[idx] = line
                continue

            m = _PREFIX_RE.match(line)
            if m:
                prefix, body = m.group(1), m.group(2).strip()
            else:
                prefix, body = "", stripped

            # Strip markdown bold/italic wrappers cleanly so NLLB-200 doesn't split around `**`
            clean_body = re.sub(r"\*\*(.+?)\*\*", r"\1", body)
            clean_body = re.sub(r"`([^`]+)`", r"\1", clean_body).strip()
            if not clean_body:
                out_slots[idx] = line
                continue

            to_translate_indices.append(idx)
            to_translate_prefixes.append(prefix)
            to_translate_bodies.append(clean_body)

        if to_translate_bodies:
            translated_bodies = self.translate_batch(
                to_translate_bodies,
                src_lang=src,
                tgt_lang=tgt,
                max_new_tokens=160,
            )
            for idx, prefix, t_body in zip(to_translate_indices, to_translate_prefixes, translated_bodies):
                out_slots[idx] = f"{prefix}{t_body}" if prefix else t_body

        return "\n".join(s if s is not None else "" for s in out_slots)


offline_translator = OfflineMultilingualTranslator()
