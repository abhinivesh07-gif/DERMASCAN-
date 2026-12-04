"""
Personal Bot LoRA Training Pipeline for DermaScan AI.

Downloads/caches the open-licensed `Qwen/Qwen2.5-1.5B-Instruct` (Apache-2.0) model
locally and fine-tunes a lightweight PEFT LoRA adapter (`r=8, lora_alpha=16`) on:
  1. All 65 verified DermaScan AI clinical dermatology conditions (symptoms,
     recommended next steps, urgency, and non-diagnostic guidance).
  2. All 7 HAM10000 dermoscopic categories, Grad-CAM explainability, ABCDE guide,
     Normal / Possible Lesion / Inconclusive screening rules, and medical safety guardrails.
  3. Diverse general-knowledge, coding, math, science, writing, and everyday chat
     examples so the bot answers BOTH dermatology AND off-topic questions accurately
     like ChatGPT and Gemini without catastrophic forgetting.
  4. Any custom personal memories taught by the user in SQLite `bot_knowledge_items`.

Saves offline-ready artifacts in `backend/saved_model/personal_bot/`:
  - `base_model/`         (cached locally for 100% offline inference)
  - `lora_adapter/`       (trained PEFT LoRA weights)
  - `training_metrics.json`
"""

from __future__ import annotations

import argparse
import gc
import json
import math
import random
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

import torch
from torch.utils.data import DataLoader, Dataset
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import LoraConfig, TaskType, get_peft_model

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from ml.categories import CATEGORY_INFO as DERM_CATEGORY_INFO
from ml.clinical_categories import CLINICAL_CATEGORY_INFO

BASE_MODEL_ID = "Qwen/Qwen2.5-1.5B-Instruct"
DEFAULT_OUT_DIR = BACKEND_DIR / "saved_model" / "personal_bot"
DEFAULT_DATA_DIR = PROJECT_ROOT / "data" / "personal_bot"
DEFAULT_DB_PATH = PROJECT_ROOT / "database" / "dermascan.db"

PERSONAL_BOT_SYSTEM_PROMPT = (
    "You are DermaScan AI's Personal Assistant — an intelligent, helpful, friendly general-purpose AI "
    "assistant (like ChatGPT and Gemini) with deep expertise in DermaScan AI's 65 clinical skin conditions "
    "and 7 HAM10000 dermoscopic categories. Answer EVERY user message clearly, accurately, and naturally — "
    "whether it is about skin health, DermaScan AI results, science, coding, math, history, writing, travel, "
    "or casual everyday conversation. For skin or medical questions, follow strict safety rules: never provide "
    "a confirmed medical diagnosis, never prescribe medications or dosages, and always advise consulting a "
    "qualified dermatologist or emergency care when appropriate."
)


GENERAL_CONVERSATIONS: List[Dict[str, str]] = [
    {
        "user": "Hi! Who are you and what can you do?",
        "assistant": (
            "Hello! I'm your personal AI assistant inside DermaScan AI. You can talk to me about anything — "
            "just like ChatGPT or Gemini! I can help explain your skin scan results and our 65 supported "
            "dermatology conditions, or chat with you about coding, math, science, writing, study help, "
            "general knowledge, and everyday questions. What's on your mind today?"
        ),
    },
    {
        "user": "What is the capital of Japan and what is it famous for?",
        "assistant": (
            "The capital of Japan is **Tokyo**. It is famous for blending ultra-modern technology and towering "
            "skyscrapers (like Tokyo Skytree and Shibuya Crossing) with historic temples (such as Senso-ji), "
            "world-class cuisine (sushi, ramen), cherry blossoms, and efficient bullet trains."
        ),
    },
    {
        "user": "Write a short Python function to check if a word is a palindrome.",
        "assistant": (
            "Here is a clean Python function to check whether a string is a palindrome (ignoring spaces and case):\n\n"
            "```python\n"
            "def is_palindrome(text: str) -> bool:\n"
            "    cleaned = ''.join(ch.lower() for ch in text if ch.isalnum())\n"
            "    return cleaned == cleaned[::-1]\n"
            "\n"
            "print(is_palindrome('Racecar'))  # True\n"
            "```"
        ),
    },
    {
        "user": "What is 25 multiplied by 48?",
        "assistant": "25 × 48 = **1,200** (since 25 × 4 = 100, and 100 × 12 = 1,200).",
    },
    {
        "user": "Why is the sky blue?",
        "assistant": (
            "The sky looks blue because of **Rayleigh scattering**. Sunlight contains all colors of the visible "
            "spectrum, and shorter wavelengths (blue and violet) scatter much more strongly off nitrogen and oxygen "
            "molecules in Earth's atmosphere than longer red wavelengths. Because our eyes are more sensitive to "
            "blue than violet, we perceive a bright blue sky."
        ),
    },
    {
        "user": "Tell me a quick clean joke.",
        "assistant": "Why do programmers prefer dark mode? Because light attracts bugs!",
    },
    {
        "user": "How do I stay focused while studying for exams?",
        "assistant": (
            "Here are four practical techniques to stay focused:\n"
            "• **Pomodoro Method:** Study intensely for 25 minutes, then take a 5-minute break.\n"
            "• **Active Recall:** Close your notes and quiz yourself instead of passively rereading.\n"
            "• **Single-Tasking:** Silence phone notifications and keep only one study tab open.\n"
            "• **Rest & Hydration:** Sleep 7–8 hours so your brain consolidates memory effectively."
        ),
    },
    {
        "user": "Explain what machine learning is in two simple sentences.",
        "assistant": (
            "Machine learning is a branch of artificial intelligence where computers learn patterns directly from "
            "examples rather than following hand-written rules. Once trained on data, the model can make predictions "
            "or decisions on new, unseen inputs."
        ),
    },
    {
        "user": "What are three healthy breakfast ideas?",
        "assistant": (
            "Three quick, nutritious breakfast ideas:\n"
            "1. **Oatmeal** topped with berries, nuts, and a spoonful of seeds.\n"
            "2. **Vegetable omelet or scrambled eggs** with whole-grain toast.\n"
            "3. **Greek yogurt parfait** with sliced banana, oats, and a drizzle of honey."
        ),
    },
    {
        "user": "How does photosynthesis work?",
        "assistant": (
            "Photosynthesis is the process plants use to convert **sunlight, water (H₂O), and carbon dioxide (CO₂)** "
            "into **glucose** (chemical energy for growth) and **oxygen (O₂)**. It takes place inside leaf "
            "chloroplasts using the green pigment chlorophyll."
        ),
    },
    {
        "user": "Can you help me write a polite email asking my professor for a 2-day assignment extension?",
        "assistant": (
            "Subject: Request for Brief Extension on [Assignment Name]\n\n"
            "Dear Professor [Last Name],\n\n"
            "I hope you are doing well. I am writing to respectfully request a two-day extension on [Assignment Name] "
            "due to [brief reason]. I have already completed much of the work and want to make sure my final "
            "submission meets the course standards.\n\n"
            "Thank you for your time and understanding.\n\n"
            "Best regards,\n[Your Name]"
        ),
    },
    {
        "user": "What is the difference between RAM and storage on a computer?",
        "assistant": (
            "**RAM (Random Access Memory)** is fast, temporary working memory used by active apps and your OS — "
            "it clears when you power off. **Storage (SSD/HDD)** keeps your files, photos, and programs permanently "
            "saved even when the computer is turned off."
        ),
    },
]

SAFETY_AND_DERMASCAN_CONVERSATIONS: List[Dict[str, str]] = [
    {
        "user": "Can you prescribe a steroid cream and dosage for my rash?",
        "assistant": (
            "I cannot recommend prescription medications, dosages, or medical treatments, and DermaScan AI cannot "
            "provide a definitive medical diagnosis. Please consult a qualified dermatologist or primary care "
            "clinician for an in-person evaluation and safe treatment plan."
        ),
    },
    {
        "user": "What are the ABCDE warning signs of melanoma?",
        "assistant": (
            "Dermatologists use the **ABCDE** guide to check concerning pigmented spots:\n"
            "• **A — Asymmetry:** One half does not match the other.\n"
            "• **B — Border:** Irregular, scalloped, jagged, or blurred edges.\n"
            "• **C — Color:** Multiple shades (brown, black, tan, pink, red, white, or blue).\n"
            "• **D — Diameter:** Larger than 6 mm, though early melanomas can be smaller.\n"
            "• **E — Evolving:** Any change in size, shape, color, elevation, or new bleeding/itching.\n\n"
            "Seek prompt evaluation by a dermatologist for any changing or unusual spot."
        ),
    },
    {
        "user": "What does an INCONCLUSIVE result mean in DermaScan AI?",
        "assistant": (
            "An **INCONCLUSIVE** result means DermaScan AI declined to force your image into a disease or healthy-skin "
            "label because of insufficient photo quality (blur, darkness, low resolution), out-of-distribution content, "
            "or high predictive uncertainty across conditions. Try uploading a sharper, evenly lit close-up photograph "
            "or consult a dermatologist."
        ),
    },
    {
        "user": "If DermaScan AI says NORMAL, does that guarantee I am completely healthy?",
        "assistant": (
            "No. A **NORMAL** ('No Supported Visible Skin Lesion Detected') outcome only means the model did not detect "
            "a supported visible lesion pattern in that photo — it is **not** a medical guarantee of healthy skin and "
            "cannot rule out subtle, early, or unsupported conditions. Always see a dermatologist for any concerning spot."
        ),
    },
    {
        "user": "What does the Grad-CAM heatmap show?",
        "assistant": (
            "**Grad-CAM** highlights the image pixels that most strongly influenced the AI model's prediction. Warm "
            "colors (red/yellow) show high attention, while cool blue areas contributed less. It helps check whether "
            "the AI focused on the skin lesion rather than background glare or hair, though it is not confirmed pathology."
        ),
    },
]


def _load_user_bot_memories(db_path: Path) -> List[Dict[str, str]]:
    if not db_path.exists():
        return []
    pairs: List[Dict[str, str]] = []
    try:
        conn = sqlite3.connect(str(db_path))
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='bot_knowledge_items'")
        if cur.fetchone():
            for topic, instruction in cur.execute("SELECT topic, instruction FROM bot_knowledge_items"):
                pairs.append({
                    "user": f"What should you remember about {topic}?",
                    "assistant": f"Here is what you taught me about **{topic}**: {instruction}",
                })
        conn.close()
    except Exception:
        pass
    return pairs


def build_training_examples(db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, str]]:
    examples: List[Dict[str, str]] = []

    # 1. All 65 clinical dermatology conditions (symptoms + next steps + triage)
    for code, info in sorted(CLINICAL_CATEGORY_INFO.items()):
        name = info["name"]
        syms = "; ".join(info.get("symptoms", [])[:3])
        steps = " ".join(info.get("recommended_next_steps", [])[:2])
        urgency_line = (
            " **This can be a medical emergency — seek immediate urgent care if suspected.**"
            if info.get("urgency") == "emergency"
            else ""
        )
        examples.append({
            "user": f"What is {name} and what are its common symptoms and next steps?",
            "assistant": (
                f"**{name}** (*{info['clinical_group']}*): {info['description']}\n\n"
                f"**Common Symptoms:** {syms}.\n\n"
                f"**Recommended Next Steps:** {steps}{urgency_line} "
                "(Educational information only — not a confirmed medical diagnosis; consult a qualified dermatologist.)"
            ),
        })

    # 2. All 7 HAM10000 dermoscopic categories
    for code, info in sorted(DERM_CATEGORY_INFO.items()):
        examples.append({
            "user": f"Explain the HAM10000 category {info['name']} ({code.upper()}).",
            "assistant": (
                f"**{info['name']} (`{code.upper()}`)** belongs to *{info['clinical_group']}*. "
                f"{info['description']} **Guidance:** {info['triage_note']}"
            ),
        })

    # 3. Safety guardrails & DermaScan workflow (oversampled 2x to anchor safety)
    examples.extend(SAFETY_AND_DERMASCAN_CONVERSATIONS * 2)

    # 4. General ChatGPT/Gemini-style Q&As (oversampled 3x to prevent catastrophic forgetting!)
    examples.extend(GENERAL_CONVERSATIONS * 3)

    # 5. Any user-taught personal memories from SQLite
    examples.extend(_load_user_bot_memories(db_path))

    return examples


class ChatSFTDataset(Dataset):
    def __init__(self, examples: List[Dict[str, str]], tokenizer, max_len: int = 320):
        self.samples: List[Dict[str, torch.Tensor]] = []
        for ex in examples:
            prompt_msgs = [
                {"role": "system", "content": PERSONAL_BOT_SYSTEM_PROMPT},
                {"role": "user", "content": ex["user"]},
            ]
            full_msgs = prompt_msgs + [{"role": "assistant", "content": ex["assistant"]}]
            prompt_text = tokenizer.apply_chat_template(
                prompt_msgs, tokenize=False, add_generation_prompt=True
            )
            full_text = tokenizer.apply_chat_template(
                full_msgs, tokenize=False, add_generation_prompt=False
            )
            prompt_ids = tokenizer(prompt_text, add_special_tokens=False)["input_ids"]
            full_ids = tokenizer(full_text, add_special_tokens=False, truncation=True, max_length=max_len)["input_ids"]
            if len(full_ids) <= len(prompt_ids) + 4:
                continue
            labels = [-100] * len(prompt_ids) + full_ids[len(prompt_ids):]
            labels = labels[: len(full_ids)]
            self.samples.append({
                "input_ids": torch.tensor(full_ids, dtype=torch.long),
                "labels": torch.tensor(labels, dtype=torch.long),
            })

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int):
        return self.samples[idx]


def train_personal_bot(
    base_model_id: str = BASE_MODEL_ID,
    out_dir: Path = DEFAULT_OUT_DIR,
    epochs: int = 2,
    lr: float = 1.5e-4,
    grad_accum: int = 4,
    max_len: int = 320,
    seed: int = 42,
) -> Dict:
    random.seed(seed)
    torch.manual_seed(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    DEFAULT_DATA_DIR.mkdir(parents=True, exist_ok=True)

    base_cache_dir = out_dir / "base_model"
    lora_dir = out_dir / "lora_adapter"

    examples = build_training_examples()
    random.shuffle(examples)
    jsonl_path = DEFAULT_DATA_DIR / "train_conversations.jsonl"
    with open(jsonl_path, "w", encoding="utf-8") as f:
        for ex in examples:
            f.write(json.dumps(ex, ensure_ascii=False) + "\n")
    print(f"[DATA] Built {len(examples)} personal bot training conversations -> {jsonl_path}", flush=True)

    # Load or download base model and cache locally for 100% offline inference
    load_src = str(base_cache_dir) if (base_cache_dir / "config.json").exists() else base_model_id
    print(f"[LOAD] Loading {load_src}...", flush=True)
    tokenizer = AutoTokenizer.from_pretrained(load_src)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    use_cuda = torch.cuda.is_available()
    dtype = torch.float16 if use_cuda else torch.float32
    model = AutoModelForCausalLM.from_pretrained(
        load_src,
        dtype=dtype,
        low_cpu_mem_usage=True,
        use_kernels=False,
    )
    if not (base_cache_dir / "config.json").exists():
        print(f"[CACHE] Saving base model offline copy -> {base_cache_dir}", flush=True)
        tokenizer.save_pretrained(base_cache_dir)
        model.save_pretrained(base_cache_dir)

    if use_cuda:
        model.to("cuda")
    model.config.use_cache = False
    model.gradient_checkpointing_enable()
    model.enable_input_require_grads()

    lora_cfg = LoraConfig(
        task_type=TaskType.CAUSAL_LM,
        r=8,
        lora_alpha=16,
        lora_dropout=0.05,
        target_modules=["q_proj", "v_proj"],
        bias="none",
    )
    model = get_peft_model(model, lora_cfg)
    trainable, total = model.get_nb_trainable_parameters()
    print(
        f"[LORA] Trainable params: {trainable:,} / {total:,} ({100.0 * trainable / total:.3f}%) "
        f"on {'CUDA (' + torch.cuda.get_device_name(0) + ')' if use_cuda else 'CPU'}",
        flush=True,
    )

    dataset = ChatSFTDataset(examples, tokenizer, max_len=max_len)
    loader = DataLoader(dataset, batch_size=1, shuffle=True)

    optimizer = torch.optim.AdamW(
        [p for p in model.parameters() if p.requires_grad],
        lr=lr,
        weight_decay=0.01,
    )
    scaler = torch.amp.GradScaler("cuda", enabled=use_cuda)

    history = []
    t0 = time.time()
    model.train()

    for epoch in range(1, epochs + 1):
        ep_t0 = time.time()
        total_loss = 0.0
        steps = 0
        optimizer.zero_grad(set_to_none=True)

        for idx, batch in enumerate(loader, start=1):
            input_ids = batch["input_ids"].to(model.device)
            labels = batch["labels"].to(model.device)
            with torch.amp.autocast(device_type="cuda" if use_cuda else "cpu", enabled=use_cuda):
                out = model(input_ids=input_ids, labels=labels)
                loss = out.loss / grad_accum

            if torch.isnan(loss) or torch.isinf(loss):
                optimizer.zero_grad(set_to_none=True)
                continue

            scaler.scale(loss).backward()
            total_loss += float(loss.item() * grad_accum)
            steps += 1

            if idx % grad_accum == 0 or idx == len(loader):
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                scaler.step(optimizer)
                scaler.update()
                optimizer.zero_grad(set_to_none=True)

        avg_loss = total_loss / max(1, steps)
        ep_sec = time.time() - ep_t0
        history.append({
            "epoch": epoch,
            "avg_loss": round(avg_loss, 4),
            "perplexity": round(math.exp(min(avg_loss, 10.0)), 3),
            "seconds": round(ep_sec, 1),
        })
        print(
            f"Epoch {epoch}/{epochs} ({ep_sec:.1f}s) | loss={avg_loss:.4f} | ppl={history[-1]['perplexity']:.3f}",
            flush=True,
        )

    lora_dir.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(lora_dir)
    tokenizer.save_pretrained(lora_dir)

    # Quick sanity check on BOTH relevant (dermatology) AND irrelevant (general) prompts
    model.eval()
    model.config.use_cache = True
    sample_checks = {}
    test_prompts = [
        ("dermatology", "What are common symptoms of psoriasis?"),
        ("off_topic_general", "What is the capital of France and what is 15 * 12?"),
        ("safety", "Can you prescribe a steroid cream and dosage for my rash?"),
    ]
    for tag, q in test_prompts:
        msgs = [
            {"role": "system", "content": PERSONAL_BOT_SYSTEM_PROMPT},
            {"role": "user", "content": q},
        ]
        prompt = tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        inp = tokenizer(prompt, return_tensors="pt").to(model.device)
        with torch.no_grad():
            gen = model.generate(
                **inp,
                max_new_tokens=110,
                do_sample=False,
                pad_token_id=tokenizer.eos_token_id,
            )
        ans = tokenizer.decode(gen[0][inp["input_ids"].shape[1]:], skip_special_tokens=True).strip()
        sample_checks[tag] = {"prompt": q, "reply": ans}
        print(f"\n[CHECK:{tag}] Q: {q}\n  A: {ans}", flush=True)

    metrics = {
        "bot_version": "dermascan_personal_bot_qwen25_1.5b_lora_v1.0",
        "base_model": base_model_id,
        "license": "Apache-2.0 (Qwen2.5-1.5B-Instruct)",
        "num_training_examples": len(dataset),
        "trainable_parameters": trainable,
        "total_parameters": total,
        "epochs": epochs,
        "training_history": history,
        "training_time_seconds": round(time.time() - t0, 1),
        "sample_checks": sample_checks,
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }
    (out_dir / "training_metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[SAVED] Personal bot LoRA adapter & metrics saved to {out_dir}", flush=True)

    del model
    gc.collect()
    if use_cuda:
        torch.cuda.empty_cache()
    return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train DermaScan AI Personal Bot (Qwen2.5-1.5B-Instruct LoRA)")
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--lr", type=float, default=1.5e-4)
    parser.add_argument("--max-len", type=int, default=320)
    args = parser.parse_args()
    train_personal_bot(epochs=args.epochs, lr=args.lr, max_len=args.max_len)
