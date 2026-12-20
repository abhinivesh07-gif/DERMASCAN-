"""
Offline Local Personal Bot Inference Engine for DermaScan AI.

Loads the locally cached `Qwen2.5-1.5B-Instruct` + trained DermaScan PEFT LoRA
adapter from `backend/saved_model/personal_bot/` (`local_files_only=True`, 100%
offline) and answers EVERY user prompt — both dermatology/skin-scan questions
and any general / off-topic question (coding, math, science, writing, chat, etc.)
with ChatGPT / Gemini-style multi-turn conversational fluency.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Dict, List, Optional

from app.config import settings
from ml.condition_translations import SUPPORTED_LANGUAGE_META, normalize_lang
from ml.offline_translator import detect_message_language, is_mostly_latin, offline_translator

BACKEND_DIR = Path(__file__).resolve().parents[1]
BOT_DIR = BACKEND_DIR / "saved_model" / "personal_bot"
BASE_MODEL_DIR = BOT_DIR / "base_model"
LORA_ADAPTER_DIR = BOT_DIR / "lora_adapter"

SYSTEM_PROMPT = (
    "You are DermaScan Chitti, the friendly personal assistant of DermaScan AI — an intelligent, helpful, friendly general-purpose AI "
    "assistant (like ChatGPT and Gemini) with specialized expertise in dermatology and DermaScan AI's "
    "65 clinical skin conditions and 7 HAM10000 dermoscopic categories. "
    "Answer EVERY user message directly, accurately, and thoughtfully — whether it is about skin health, "
    "DermaScan AI scan results, coding, math, science, history, writing, travel, advice, or everyday chat. "
    "Never refuse harmless general or off-topic questions. "
    "When answering skin or medical questions, follow strict safety rules: never provide a confirmed medical "
    "diagnosis, never prescribe medications or dosages, and advise consulting a qualified dermatologist or "
    "seeking emergency medical care when red-flag symptoms appear."
)


class LocalPersonalBot:
    """Thread-safe lazy-loaded offline Qwen2.5-1.5B + LoRA conversational engine."""

    def __init__(self, bot_dir: Path = BOT_DIR):
        self.bot_dir = Path(bot_dir)
        self.base_dir = self.bot_dir / "base_model"
        self.lora_dir = self.bot_dir / "lora_adapter"
        self.int8_weights_path = self.bot_dir / "merged_int8.safetensors"
        self._lock = threading.Lock()
        self._tokenizer = None
        self._model = None
        self._load_failed = False

    @property
    def artifacts_exist(self) -> bool:
        has_int8 = (self.base_dir / "config.json").exists() and self.int8_weights_path.exists()
        has_lora = (self.base_dir / "config.json").exists() and (self.lora_dir / "adapter_config.json").exists()
        return has_int8 or has_lora

    @property
    def is_loaded(self) -> bool:
        return self._model is not None and self._tokenizer is not None

    @property
    def is_enabled(self) -> bool:
        return settings.is_personal_bot_enabled()

    def _ensure_loaded(self) -> bool:
        if not self.is_enabled:
            return False
        if self._model is not None:
            return True
        if self._load_failed or not self.artifacts_exist:
            return False

        with self._lock:
            if self._model is not None:
                return True
            try:
                os.environ.setdefault("HF_HUB_OFFLINE", "1")
                os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
                import torch
                from transformers import AutoConfig, AutoModelForCausalLM, AutoTokenizer

                tok_dir = self.lora_dir if (self.lora_dir / "tokenizer.json").exists() else self.base_dir
                tok = AutoTokenizer.from_pretrained(str(tok_dir), local_files_only=True)
                if tok.pad_token is None:
                    tok.pad_token = tok.eos_token

                use_cuda = torch.cuda.is_available()
                if use_cuda:
                    free_bytes, _ = torch.cuda.mem_get_info()
                    use_cuda = free_bytes >= int(2.60 * 1024**3)

                dtype = torch.float16 if use_cuda else torch.float32

                if self.int8_weights_path.exists():
                    from safetensors import safe_open

                    cfg = AutoConfig.from_pretrained(str(self.base_dir), local_files_only=True)
                    with torch.device("meta"):
                        model = AutoModelForCausalLM.from_config(cfg, dtype=dtype)

                    with safe_open(str(self.int8_weights_path), framework="pt", device="cpu") as f:
                        keys = set(f.keys())
                        for k in keys:
                            if k.endswith(".__scale__"):
                                continue
                            tensor = f.get_tensor(k)
                            scale_key = f"{k}.__scale__"
                            if scale_key in keys:
                                tensor = tensor.to(dtype) * f.get_tensor(scale_key).to(dtype)
                            else:
                                tensor = tensor.to(dtype)
                            mod_path, _, param_name = k.rpartition(".")
                            mod = model.get_submodule(mod_path) if mod_path else model
                            if param_name in mod._parameters:
                                mod._parameters[param_name] = torch.nn.Parameter(tensor, requires_grad=False)
                            else:
                                mod.register_buffer(param_name, tensor, persistent=True)

                    # Materialize any non-persistent meta buffers (e.g. rotary_emb.inv_freq) on CPU
                    if hasattr(model, "model") and hasattr(model.model, "rotary_emb"):
                        rotary_cls = type(model.model.rotary_emb)
                        model.model.rotary_emb = rotary_cls(config=cfg)
                    model.tie_weights()
                else:
                    from peft import PeftModel

                    base = AutoModelForCausalLM.from_pretrained(
                        str(self.base_dir),
                        dtype=dtype,
                        low_cpu_mem_usage=True,
                        local_files_only=True,
                        use_kernels=False,
                    )
                    model = PeftModel.from_pretrained(base, str(self.lora_dir), local_files_only=True)
                    model = model.merge_and_unload()
                if use_cuda:
                    free_after, _ = torch.cuda.mem_get_info()
                    if free_after >= int(3.15 * 1024**3):
                        model.to("cuda")
                    else:
                        from accelerate import dispatch_model, infer_auto_device_map
                        dmap = infer_auto_device_map(
                            model,
                            max_memory={0: f"{max(2000, int(free_after / (1024**2)) - 350)}MiB", "cpu": "12GiB"},
                            no_split_module_classes=["Qwen2DecoderLayer"],
                        )
                        model = dispatch_model(model, device_map=dmap)
                model.eval()

                self._tokenizer = tok
                self._model = model
                return True
            except Exception as exc:
                print(f"[PersonalBot] Could not load local LLM ({exc}); using fallback engine.", flush=True)
                self._load_failed = True
                return False

    def generate(
        self,
        message: str,
        analysis_context: str = "",
        custom_memories: Optional[List[str]] = None,
        history: Optional[List[Dict[str, str]]] = None,
        language: str = "en",
        max_new_tokens: int = 340,
        pretranslated_english_message: Optional[str] = None,
    ) -> Optional[str]:
        if not self._ensure_loaded():
            return None

        lang_code = normalize_lang(language)
        if pretranslated_english_message is not None:
            english_msg = pretranslated_english_message.strip() or message.strip()
            detected = detect_message_language(message, ui_lang=lang_code)
            target_lang = detected if detected != "en" else lang_code
        else:
            english_msg, target_lang = offline_translator.translate_to_english(message, ui_lang=lang_code)

        # Reason in clear, everyday plain English (where Qwen2.5-1.5B is genuinely accurate
        # and ChatGPT/Claude-like), then translate cleanly via offline NLLB-200 when target_lang != 'en'.
        style_directive = (
            "STYLE INSTRUCTION: Reply naturally, warmly, and clearly like ChatGPT and Claude. "
            "Use short, well-structured paragraphs or clean bullet points. "
            "Whenever discussing any skin disease or medical term, ALWAYS explain the disease name "
            "and symptoms in simple everyday words that any patient can easily understand."
        )
        if target_lang != "en":
            style_directive += (
                " Write your response in clean, simple English sentences (avoid jargon or slang) "
                "so it translates smoothly and accurately for the user."
            )

        system_parts = [SYSTEM_PROMPT, style_directive]
        if custom_memories:
            mem_lines = "\n".join(f"- {m}" for m in custom_memories[:12])
            system_parts.append(
                "Personal facts and preferences the user taught you (always honor these when relevant):\n"
                + mem_lines
            )
        if analysis_context:
            system_parts.append(
                "Referenced skin scan & verified plain-language facts from DermaScan AI:\n"
                + analysis_context
            )

        msgs: List[Dict[str, str]] = [{"role": "system", "content": "\n\n".join(system_parts)}]
        for turn in (history or [])[-4:]:
            role = turn.get("role")
            content = (turn.get("content") or "").strip()
            if role in {"user", "assistant"} and content:
                # Avoid duplicating the current user message if frontend already appended it
                if role == "user" and content == message.strip() and turn is (history or [])[-1]:
                    continue
                if not is_mostly_latin(content):
                    content, _ = offline_translator.translate_to_english(content, ui_lang=target_lang)
                msgs.append({"role": role, "content": content[:600]})
        msgs.append({"role": "user", "content": english_msg})

        effective_tokens = min(max_new_tokens, 210) if target_lang != "en" else max_new_tokens

        with self._lock:
            import torch

            tok = self._tokenizer
            model = self._model
            if tok is None or model is None:
                return None

            prompt = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
            inputs = tok(prompt, return_tensors="pt", truncation=True, max_length=1536).to(model.device)
            with torch.no_grad():
                output_ids = model.generate(
                    **inputs,
                    max_new_tokens=effective_tokens,
                    do_sample=True,
                    temperature=0.55,
                    top_p=0.9,
                    repetition_penalty=1.08,
                    pad_token_id=tok.eos_token_id,
                )
            new_tokens = output_ids[0][inputs["input_ids"].shape[1]:]
            reply_en = tok.decode(new_tokens, skip_special_tokens=True).strip()

        if not reply_en:
            return None
        if target_lang != "en":
            return offline_translator.translate_markdown(reply_en, src_lang="en", tgt_lang=target_lang)
        return reply_en


personal_bot_engine = LocalPersonalBot()
