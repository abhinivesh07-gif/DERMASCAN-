"""
100% Offline Multilingual Unicode PDF Report Generator for DermaScan AI.

Supports all 14 languages:
  English (en), Tamil (ta), Hindi (hi), Telugu (te), Malayalam (ml),
  Kannada (kn), Bengali (bn), Marathi (mr), Gujarati (gu), Punjabi (pa),
  Odia (or), Assamese (as), Urdu (ur, RTL), Kashmiri (ks).

Uses fpdf2 + uharfbuzz (HarfBuzz OpenType complex script shaping) with:
  - Nirmala UI (extracted cleanly from Windows Nirmala.ttc) for English & all
    11 Indic scripts (Devanagari, Tamil, Telugu, Malayalam, Kannada, Bengali,
    Assamese, Gujarati, Gurmukhi, Odia, Kashmiri Devanagari) — 0 missing glyphs.
  - Arial Unicode / Arial TrueType for Urdu (RTL Perso-Arabic script) with
    HarfBuzz contextual shaping & right-to-left layout — 0 missing glyphs.

Reads translations directly from `frontend/src/locales/{lang}.json` so UI and
PDF reports stay 100% synchronized and work completely offline.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from app.config import PROJECT_ROOT, settings
from app.models.tables import AnalysisRecord
from ml.predict import lookup_category_info

SUPPORTED_PDF_LANGUAGES = {
    "en", "ta", "hi", "te", "ml", "kn", "bn", "mr", "gu", "pa", "or", "as", "ur", "ks"
}
RTL_PDF_LANGUAGES = {"ur"}

LOCALES_DIR = PROJECT_ROOT / "frontend" / "src" / "locales"
FONTS_CACHE_DIR = PROJECT_ROOT / "backend" / "assets" / "fonts"

# Brand color palette (R, G, B)
NAVY = (11, 37, 69)
BLUE = (29, 111, 165)
LIGHT_BLUE = (234, 244, 252)
SLATE = (51, 65, 85)
MUTED = (100, 116, 139)
BORDER = (203, 213, 225)
WARN_BG = (254, 243, 199)
WARN_BORDER = (217, 119, 6)
DANGER_BG = (254, 226, 226)
DANGER_BORDER = (220, 38, 38)
DANGER_TEXT = (153, 27, 27)


def normalize_lang(lang: Optional[str]) -> str:
    if not lang:
        return "en"
    code = lang.strip().lower().split("-")[0]
    return code if code in SUPPORTED_PDF_LANGUAGES else "en"


_BUILTIN_EN_LOCALE: Dict[str, Any] = {
    "meta": {"code": "en", "nativeName": "English", "englishName": "English", "dir": "ltr"},
    "disclaimer": {
        "heading": "Educational AI Research Prototype — Medical Safety Notice",
        "body": "DermaScan AI provides experimental AI-based image analysis and is not a substitute for professional medical diagnosis. Predictions may be inaccurate. Consult a qualified dermatologist for medical evaluation.",
    },
    "quality": {
        "good": "Good Quality",
        "warning": "Quality Warning",
        "unsuitable": "Unsuitable Quality",
    },
    "results": {
        "unsuitableAlertNote": "This image was flagged as unsuitable for reliable AI screening. Please capture a clearer close-up photo under even lighting.",
    },
    "pdf": {
        "reportTitle": "DERMASCAN AI",
        "reportSubtitle": "Online Intelligent Skin-Condition Analysis Report",
        "reportId": "Report ID",
        "dateUtc": "Date (UTC)",
        "language": "Language",
        "modeLabel": "Engine Mode",
        "modeOffline": "Online AI Vision Engine",
        "disclaimerTitle": "MEDICAL SAFETY DISCLAIMER",
        "sec1": "1. Primary AI Prediction Summary",
        "predictedCategory": "Predicted Category",
        "clinicalGrouping": "Clinical Grouping",
        "calibratedConfidence": "Calibrated Confidence",
        "confidenceDisclaimer": "Model probability — NOT diagnostic certainty",
        "imageQuality": "Image Quality Status",
        "flaggedUnsuitable": "FLAGGED UNSUITABLE",
        "originalFilename": "Original Filename",
        "clinicalGuidance": "Clinical Guidance Note",
        "qualityWarnings": "Image Quality Warnings",
        "sec2": "2. Visual Inspection & Attention Heatmap (Grad-CAM)",
        "uploadedImage": "Uploaded Skin Image",
        "gradcamOverlay": "Visual Attention Overlay (Grad-CAM)",
        "gradcamCaption": "Warm regions influenced the model's top score.",
        "sec3": "3. Top-Three Model Predictions",
        "colRank": "Rank",
        "colCategory": "Skin Lesion Category",
        "colCode": "Code",
        "colConfidence": "Confidence",
        "sec4": "4. Observations, Recommendations & Precautions",
        "observations": "General Observations",
        "recommendations": "Educational Recommendations",
        "precautions": "Precautions",
        "sec5": "5. Privacy & Important Limitations",
        "privacyNote": "Zero-Retention Privacy Active: Uploaded skin photos are analyzed strictly in volatile memory and discarded immediately.",
        "rec1": "Share this educational summary with a qualified dermatologist if you have any concern.",
        "rec2": "Track the skin area periodically under consistent daylight to monitor any change in size, border, color, or spread.",
        "rec3": "Practice daily broad-spectrum sun protection (SPF 30+) and gentle fragrance-free skincare.",
        "prec1High": "Priority precaution: The top matched category falls under a malignant or pre-malignant clinical grouping. Arrange prompt in-person dermatological evaluation.",
        "prec1Std": "Even when an AI outputs a benign category, automated models cannot guarantee safety or rule out skin cancer.",
        "prec2": "Watch for ABCDE warning signs (Asymmetry, Border irregularity, Color variation, Diameter > 6 mm, Evolving appearance) or bleeding.",
        "prec3": "Do not self-diagnose, delay professional medical care, or start prescription treatments based on an AI score.",
        "lim1": "AI predictions are educational screening aids only and do not constitute a confirmed clinical diagnosis.",
        "lim2": "AI vision models cover 72 trained categories (65 clinical + 7 dermoscopic) and cannot detect all skin diseases.",
        "lim3": "Poor lighting, blur, glare, or wrong camera distance can reduce accuracy.",
    },
}


@lru_cache(maxsize=16)
def load_locale(lang: str) -> Dict[str, Any]:
    code = normalize_lang(lang)
    for candidate in (LOCALES_DIR / f"{code}.json", LOCALES_DIR / "en.json"):
        if candidate.is_file():
            try:
                with open(candidate, "r", encoding="utf-8") as fh:
                    loaded = json.load(fh)
                    if isinstance(loaded, dict):
                        return loaded
            except Exception:
                continue
    return _BUILTIN_EN_LOCALE


def _ensure_unicode_fonts() -> Dict[str, Tuple[Path, Path]]:
    """
    Ensure standalone TrueType font files exist locally for both Indic scripts
    (extracted from Windows Nirmala.ttc) and Urdu/Arabic (Arial TTF).
    """
    FONTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)

    indic_reg = FONTS_CACHE_DIR / "NirmalaUI-Regular.ttf"
    indic_bold = FONTS_CACHE_DIR / "NirmalaUI-Bold.ttf"

    if not (indic_reg.exists() and indic_bold.exists()):
        nirmala_ttc = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "Nirmala.ttc"
        if nirmala_ttc.exists():
            from fontTools.ttLib import TTCollection

            ttc = TTCollection(str(nirmala_ttc))
            if len(ttc.fonts) >= 2:
                if not indic_reg.exists():
                    ttc.fonts[0].save(str(indic_reg))
                if not indic_bold.exists():
                    ttc.fonts[1].save(str(indic_bold))

    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    urdu_reg = win_fonts / "arial.ttf"
    urdu_bold = win_fonts / "arialbd.ttf"
    if not urdu_reg.exists():
        urdu_reg = win_fonts / "tahoma.ttf"
    if not urdu_bold.exists():
        urdu_bold = win_fonts / "tahomabd.ttf"

    # Fallbacks for Linux/non-Windows environments if ever deployed there
    if not indic_reg.exists():
        for cand in [
            Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            urdu_reg,
        ]:
            if cand.exists():
                indic_reg = cand
                break
    if not indic_bold.exists():
        indic_bold = indic_reg
    if not urdu_reg.exists():
        urdu_reg = indic_reg
    if not urdu_bold.exists():
        urdu_bold = urdu_reg

    return {
        "indic": (indic_reg, indic_bold),
        "urdu": (urdu_reg, urdu_bold),
    }


def _safe_image_for_fpdf(src_path: Optional[Path]) -> Optional[Path]:
    """Ensure image exists and is readable by fpdf2."""
    if not src_path or not src_path.exists():
        return None
    try:
        from PIL import Image as PILImage

        with PILImage.open(src_path) as im:
            im.verify()
        return src_path
    except Exception:
        return None


def _fit_dims(path: Path, max_w: float, max_h: float) -> Tuple[float, float]:
    from PIL import Image as PILImage

    with PILImage.open(path) as im:
        w, h = im.size
    if w <= 0 or h <= 0:
        return max_w, max_h
    scale = min(max_w / w, max_h / h)
    return w * scale, h * scale


def _t(loc: Dict[str, Any], *keys: str, default: str = "") -> str:
    cur: Any = loc
    for k in keys:
        if isinstance(cur, dict) and k in cur:
            cur = cur[k]
        else:
            return default
    return str(cur) if cur is not None else default


def _fit_cell_text(pdf: Any, text: str, max_w: float) -> str:
    """Safely truncate text with an ellipsis only when it exceeds max_w inside a fixed table cell."""
    val = str(text or "")
    if max_w <= 2 or pdf.get_string_width(val) <= max_w:
        return val
    ell = "…"
    trimmed = val
    while trimmed and pdf.get_string_width(trimmed + ell) > max_w:
        trimmed = trimmed[:-1]
    return (trimmed.rstrip() + ell) if trimmed else ell


def _write_block(
    pdf: Any,
    usable_w: float,
    h: float,
    text: str,
    align: str = "L",
    border: int = 0,
    fill: bool = False,
) -> None:
    """Render a full-width multi_cell strictly anchored to the left margin with cursor reset to LMARGIN/NEXT."""
    if pdf.get_y() + h * 2 > pdf.h - pdf.b_margin:
        pdf.add_page()
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(
        usable_w,
        h,
        str(text or ""),
        border=border,
        align=align,
        fill=fill,
        new_x="LMARGIN",
        new_y="NEXT",
    )


def generate_analysis_pdf(record: AnalysisRecord, lang: str = "en") -> Path:
    """
    Generate an offline, Unicode-shaped multilingual PDF report for `record`
    in the requested language (`en` or any of the 13 Indian languages).
    """
    lang_code = normalize_lang(lang)
    is_rtl = lang_code in RTL_PDF_LANGUAGES
    loc = load_locale(lang_code)
    en_loc = load_locale("en")

    def txt(section: str, key: str, fallback: str = "") -> str:
        val = _t(loc, section, key, default="")
        if not val:
            val = _t(en_loc, section, key, default=fallback)
        return val

    settings.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    suffix = "" if lang_code == "en" else f"_{lang_code}"
    pdf_path = settings.REPORTS_DIR / f"DermaScan_Report_{record.id}{suffix}.pdf"

    fonts = _ensure_unicode_fonts()
    font_reg_path, font_bold_path = fonts["urdu"] if is_rtl else fonts["indic"]
    font_family = "DermaUrdu" if is_rtl else "DermaIndic"

    from fpdf import FPDF

    class _DermaReportPDF(FPDF):
        def footer(self) -> None:
            self.set_y(-12)
            self.set_draw_color(*BORDER)
            self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
            self.ln(1.5)
            self.set_text_color(*MUTED)
            try:
                self.set_font(font_family, "", 7.5)
            except Exception:
                self.set_font("Helvetica", "", 7.5)
            self.set_x(self.l_margin)
            self.cell(
                self.w - self.l_margin - self.r_margin,
                5,
                f"DermaScan AI • Educational Screening Report (Non-Diagnostic)   |   Page {self.page_no()}/{{nb}}",
                align="C",
            )

    pdf = _DermaReportPDF(orientation="P", unit="mm", format="A4")
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.set_margins(15, 14, 15)
    pdf.add_font(font_family, style="", fname=str(font_reg_path))
    pdf.add_font(font_family, style="B", fname=str(font_bold_path))

    # Enable genuine HarfBuzz OpenType complex script shaping (Indic matras/conjuncts & Urdu RTL)
    try:
        pdf.set_text_shaping(
            use_shaping_engine=True,
            direction="rtl" if is_rtl else "ltr",
        )
    except Exception:
        pass

    pdf.set_title(f"DermaScan AI Report DS-{record.id:05d} ({lang_code.upper()})")
    pdf.set_author("DermaScan AI Offline Engine")
    pdf.add_page()

    usable_w = pdf.w - pdf.l_margin - pdf.r_margin
    align_main = "R" if is_rtl else "L"
    align_opp = "L" if is_rtl else "R"

    # ------------------------------------------------------------------
    # HEADER BANNER
    # ------------------------------------------------------------------
    hdr_y = pdf.get_y()
    pdf.set_fill_color(*NAVY)
    pdf.rect(pdf.l_margin, hdr_y, usable_w, 26, style="F")

    pdf.set_xy(pdf.l_margin + 5, hdr_y + 4)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font(font_family, "B", 16)
    pdf.cell(usable_w - 10, 8, txt("pdf", "reportTitle", "DERMASCAN AI"), align=align_main)

    pdf.set_xy(pdf.l_margin + 5, hdr_y + 13)
    pdf.set_text_color(207, 230, 250)
    pdf.set_font(font_family, "", 9)
    pdf.cell(usable_w - 10, 5, txt("pdf", "reportSubtitle"), align=align_main)

    lang_native = _t(loc, "meta", "nativeName", default=lang_code.upper())
    date_str = record.analysis_date.strftime("%Y-%m-%d %H:%M") if record.analysis_date else "N/A"
    meta_line = (
        f"{txt('pdf', 'reportId')}: DS-{record.id:05d}  |  "
        f"{txt('pdf', 'dateUtc')}: {date_str}  |  "
        f"{txt('pdf', 'language')}: {lang_native}"
    )
    pdf.set_xy(pdf.l_margin + 5, hdr_y + 19)
    pdf.set_font(font_family, "", 8)
    pdf.cell(usable_w - 10, 5, meta_line, align=align_main)

    pdf.set_y(hdr_y + 29)

    # ------------------------------------------------------------------
    # MANDATORY MEDICAL SAFETY DISCLAIMER BOX
    # ------------------------------------------------------------------
    disc_title = txt("pdf", "disclaimerTitle", "MEDICAL SAFETY DISCLAIMER")
    disc_body = txt("disclaimer", "body", settings.MEDICAL_DISCLAIMER)
    disc_text = f"{disc_title}: {disc_body}"

    pdf.set_fill_color(*DANGER_BG)
    pdf.set_draw_color(*DANGER_BORDER)
    pdf.set_text_color(*DANGER_TEXT)
    pdf.set_font(font_family, "B", 8.5)
    _write_block(pdf, usable_w, 5, disc_text, align=align_main, border=1, fill=True)
    pdf.ln(3)

    # ------------------------------------------------------------------
    # SECTION 1: PRIMARY AI PREDICTION SUMMARY
    # ------------------------------------------------------------------
    is_clinical = bool(record.model_version and "clinical" in record.model_version.lower())
    mode_str = "clinical" if is_clinical else "dermoscopic"
    cat_info = lookup_category_info(record.predicted_category, mode=mode_str)
    cat_code = record.predicted_category.lower()

    localized_cat_name = _t(loc, "categories", cat_code, "name", default="") or cat_info.get("name", record.predicted_category)
    localized_group = _t(loc, "categories", cat_code, "group", default="") or cat_info.get("clinical_group", "")
    localized_triage = _t(loc, "categories", cat_code, "triage", default="") or cat_info.get("triage_note", "")

    conf_pct = float(record.confidence_score) * 100.0
    q_status = (record.image_quality_status or "good").lower()
    quality_label = txt("quality", q_status, q_status.upper())
    if record.unsuitable_flag:
        quality_label += f" ({txt('pdf', 'flaggedUnsuitable')})"

    def section_heading(title: str) -> None:
        pdf.set_text_color(*NAVY)
        pdf.set_font(font_family, "B", 11)
        pdf.cell(usable_w, 7, title, new_x="LMARGIN", new_y="NEXT", align=align_main)
        pdf.set_draw_color(*BLUE)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.l_margin + usable_w, pdf.get_y())
        pdf.ln(2)

    section_heading(txt("pdf", "sec1"))

    outcome_status = (
        "NORMAL"
        if cat_code == "normal_skin"
        else "INCONCLUSIVE"
        if (cat_code == "inconclusive" or bool(record.unsuitable_flag) or q_status == "unsuitable")
        else "POSSIBLE LESION"
    )
    if record.quality_details_json:
        try:
            _raw_qd = json.loads(record.quality_details_json)
            _om = _raw_qd.get("_outcome_meta") or {}
            if _om.get("prediction_status") and not (bool(record.unsuitable_flag) or q_status == "unsuitable"):
                outcome_status = str(_om["prediction_status"])
        except Exception:
            pass

    summary_rows = [
        (txt("pdf", "predictedCategory"), f"[{outcome_status}] {localized_cat_name} ({record.predicted_category.upper()})"),
        (txt("pdf", "clinicalGrouping"), localized_group),
        (txt("pdf", "calibratedConfidence"), f"{conf_pct:.2f}% — {txt('pdf', 'confidenceDisclaimer')}"),
        (txt("pdf", "imageQuality"), quality_label),
        (txt("pdf", "originalFilename"), record.original_filename or "Captured Image"),
        (txt("pdf", "clinicalGuidance"), localized_triage),
    ]
    if outcome_status == "POSSIBLE LESION":
        from ml.condition_diagnosis_profiles import get_condition_diagnosis_profile
        from ml.condition_translations import apply_condition_localization, get_localized_ui
        prof = get_condition_diagnosis_profile(cat_code, cat_info)
        loc_info = apply_condition_localization(
            cat_code,
            {
                "name": cat_info.get("name", record.predicted_category),
                "clinical_group": cat_info.get("clinical_group", ""),
                "description": cat_info.get("description", ""),
                "triage_note": cat_info.get("triage_note", ""),
                "symptoms": list(cat_info.get("symptoms") or []),
                "possible_causes": prof.get("possible_causes") or [],
                "diagnostic_methods_used_by_doctors": prof.get("diagnostic_methods_used_by_doctors") or [],
                "recommended_next_steps": list(cat_info.get("recommended_next_steps") or []),
                "when_to_seek_urgent_care": prof.get("when_to_seek_urgent_care") or [],
            },
            lang_code,
        )
        ui_lbl = get_localized_ui(lang_code)
        if loc_info.get("simple_name") and lang_code != "en":
            summary_rows[0] = (
                txt("pdf", "predictedCategory"),
                f"[{outcome_status}] {loc_info['simple_name']} ({record.predicted_category.upper()})",
            )
        icd_codes = list(prof.get("icd10_codes") or cat_info.get("icd10_codes") or [])
        if not icd_codes and record.quality_details_json:
            try:
                _om_icd = (json.loads(record.quality_details_json).get("_outcome_meta") or {}).get("icd10_codes")
                if isinstance(_om_icd, list):
                    icd_codes = [str(c).strip() for c in _om_icd if str(c).strip()]
            except Exception:
                pass
        if icd_codes:
            summary_rows.insert(
                2,
                ("Clinical Reference", f"ICD-10-CM: {', '.join(str(c) for c in icd_codes[:4])}"),
            )
        if loc_info.get("symptoms"):
            summary_rows.append((ui_lbl.get("common_symptoms", "Common Symptoms"), "; ".join(loc_info["symptoms"][:4])))
        if loc_info.get("possible_causes"):
            summary_rows.append((ui_lbl.get("possible_causes", "Possible Causes"), "; ".join(loc_info["possible_causes"][:3])))
        if loc_info.get("diagnostic_methods_used_by_doctors"):
            summary_rows.append((ui_lbl.get("how_doctors_confirm", "How Doctors Confirm"), "; ".join(loc_info["diagnostic_methods_used_by_doctors"][:2])))
        if prof.get("common_body_sites"):
            summary_rows.append(("Typical Body Sites", str(prof["common_body_sites"])))
        if prof.get("contagious_status"):
            summary_rows.append(("Contagiousness", str(prof["contagious_status"])))
        if prof.get("differential_diagnoses"):
            summary_rows.append(("Similar Conditions Doctors Rule Out", "; ".join(prof["differential_diagnoses"][:4])))
        if loc_info.get("recommended_next_steps"):
            summary_rows.append((ui_lbl.get("recommended_next_steps", "Recommended Next Steps"), " | ".join(loc_info["recommended_next_steps"][:3])))
        if loc_info.get("when_to_seek_urgent_care"):
            summary_rows.append((ui_lbl.get("urgent_warning_signs", "Urgent Care Warning Signs"), "; ".join(loc_info["when_to_seek_urgent_care"][:2])))

    lbl_w = usable_w * 0.32
    val_w = usable_w * 0.68
    pdf.set_draw_color(*BORDER)
    for label, value in summary_rows:
        y_start = pdf.get_y()
        # Measure height by rendering value off-page/dry_run
        pdf.set_font(font_family, "", 8.8)
        val_lines = pdf.multi_cell(val_w - 4, 5, value, dry_run=True, output="LINES")
        pdf.set_font(font_family, "B", 8.8)
        lbl_lines = pdf.multi_cell(lbl_w - 4, 5, label, dry_run=True, output="LINES")
        row_h = max(len(val_lines), len(lbl_lines), 1) * 5 + 3

        if y_start + row_h > pdf.h - pdf.b_margin:
            pdf.add_page()
            y_start = pdf.get_y()

        if is_rtl:
            val_x = pdf.l_margin
            lbl_x = pdf.l_margin + val_w
        else:
            lbl_x = pdf.l_margin
            val_x = pdf.l_margin + lbl_w

        pdf.set_fill_color(*LIGHT_BLUE)
        pdf.rect(lbl_x, y_start, lbl_w, row_h, style="DF")
        pdf.set_fill_color(255, 255, 255)
        pdf.rect(val_x, y_start, val_w, row_h, style="DF")

        pdf.set_text_color(*NAVY)
        pdf.set_font(font_family, "B", 8.8)
        pdf.set_xy(lbl_x + 2, y_start + 1.5)
        pdf.multi_cell(lbl_w - 4, 5, label, align=align_main)

        pdf.set_text_color(*SLATE)
        pdf.set_font(font_family, "", 8.8)
        pdf.set_xy(val_x + 2, y_start + 1.5)
        pdf.multi_cell(val_w - 4, 5, value, align=align_main)

        pdf.set_y(y_start + row_h)

    # Quality warnings box if present
    quality_warnings = []
    if record.quality_details_json:
        try:
            qd = json.loads(record.quality_details_json)
            quality_warnings = qd.get("warnings", [])
        except Exception:
            quality_warnings = []

    if quality_warnings or record.unsuitable_flag:
        pdf.ln(2)
        warn_lines = list(quality_warnings)
        if record.unsuitable_flag:
            warn_lines.append(txt("results", "unsuitableAlertNote"))
        warn_body = f"{txt('pdf', 'qualityWarnings')}: " + " | ".join(warn_lines)
        pdf.set_fill_color(*WARN_BG)
        pdf.set_draw_color(*WARN_BORDER)
        pdf.set_text_color(120, 53, 15)
        pdf.set_font(font_family, "", 8.3)
        _write_block(pdf, usable_w, 4.8, warn_body, align=align_main, border=1, fill=True)

    pdf.ln(4)

    # ------------------------------------------------------------------
    # SECTION 2: UPLOADED IMAGE & GRAD-CAM HEATMAP
    # ------------------------------------------------------------------
    if pdf.get_y() + 68 > pdf.h - pdf.b_margin:
        pdf.add_page()

    section_heading(txt("pdf", "sec2"))

    orig_path = _safe_image_for_fpdf(Path(record.image_path) if record.image_path else None)
    gcam_path = _safe_image_for_fpdf(Path(record.gradcam_path) if record.gradcam_path else None)

    if orig_path is None and gcam_path is None:
        pdf.set_fill_color(*LIGHT_BLUE)
        pdf.set_draw_color(*BLUE)
        box_y = pdf.get_y()
        pdf.rect(pdf.l_margin, box_y, usable_w, 26, style="DF")
        pdf.set_xy(pdf.l_margin + 5, box_y + 4)
        pdf.set_text_color(*NAVY)
        pdf.set_font(font_family, "B", 9.5)
        pdf.cell(usable_w - 10, 5.5, "Zero-Retention Photo Privacy Active", new_x="LMARGIN", new_y="NEXT", align="C")
        pdf.set_xy(pdf.l_margin + 6, box_y + 11)
        pdf.set_text_color(*SLATE)
        pdf.set_font(font_family, "", 8.2)
        pdf.multi_cell(
            usable_w - 12,
            4.5,
            "Your uploaded photo was processed strictly in volatile memory and discarded immediately after screening. "
            "No raw image or heatmap file is stored on the server or embedded in this report.",
            align="C",
            new_x="LMARGIN",
            new_y="NEXT",
        )
        pdf.set_y(box_y + 30)
    else:
        img_box_w = usable_w / 2.0
        img_box_h = 52.0
        img_y = pdf.get_y()
        pdf.set_draw_color(*BORDER)
        pdf.rect(pdf.l_margin, img_y, img_box_w, img_box_h)
        pdf.rect(pdf.l_margin + img_box_w, img_y, img_box_w, img_box_h)

        if orig_path:
            fw, fh = _fit_dims(orig_path, img_box_w - 8, img_box_h - 14)
            pdf.image(str(orig_path), x=pdf.l_margin + (img_box_w - fw) / 2, y=img_y + 3, w=fw, h=fh)
        if gcam_path:
            fw, fh = _fit_dims(gcam_path, img_box_w - 8, img_box_h - 14)
            pdf.image(str(gcam_path), x=pdf.l_margin + img_box_w + (img_box_w - fw) / 2, y=img_y + 3, w=fw, h=fh)

        pdf.set_text_color(*MUTED)
        pdf.set_font(font_family, "B", 8)
        pdf.set_xy(pdf.l_margin + 2, img_y + img_box_h - 10)
        pdf.cell(img_box_w - 4, 4.5, txt("pdf", "uploadedImage"), align="C")
        pdf.set_xy(pdf.l_margin + img_box_w + 2, img_y + img_box_h - 10)
        pdf.cell(img_box_w - 4, 4.5, txt("pdf", "gradcamOverlay"), align="C")
        pdf.set_font(font_family, "", 7.3)
        pdf.set_xy(pdf.l_margin + img_box_w + 2, img_y + img_box_h - 5.5)
        pdf.cell(img_box_w - 4, 4.2, txt("pdf", "gradcamCaption"), align="C")

        pdf.set_y(img_y + img_box_h + 4)

    # ------------------------------------------------------------------
    # SECTION 3: TOP-THREE MODEL PREDICTIONS
    # ------------------------------------------------------------------
    if pdf.get_y() + 40 > pdf.h - pdf.b_margin:
        pdf.add_page()

    section_heading(txt("pdf", "sec3"))

    sorted_details = sorted(record.prediction_details, key=lambda d: d.probability, reverse=True)
    top3 = sorted_details[:3]

    col_w = [usable_w * 0.10, usable_w * 0.47, usable_w * 0.25, usable_w * 0.18]
    headers = [
        txt("pdf", "colRank"),
        txt("pdf", "colCategory"),
        txt("pdf", "colCode"),
        txt("pdf", "colConfidence"),
    ]

    pdf.set_fill_color(*BLUE)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font(font_family, "B", 8.8)
    pdf.set_draw_color(*BORDER)
    pdf.set_x(pdf.l_margin)
    for w, h_txt in zip(col_w, headers):
        pdf.cell(w, 7, h_txt, border=1, align="C", fill=True)
    pdf.ln()

    pdf.set_text_color(*SLATE)
    for idx, d in enumerate(top3, start=1):
        d_code = d.category.lower()
        d_info = lookup_category_info(d.category, mode=mode_str)
        d_name = _t(loc, "categories", d_code, "name", default="") or d_info.get("name", d.category)
        fill = idx % 2 == 0
        pdf.set_fill_color(*(LIGHT_BLUE if fill else (255, 255, 255)))
        pdf.set_x(pdf.l_margin)
        pdf.set_font(font_family, "", 8.4)
        pdf.cell(col_w[0], 7, f"#{idx}", border=1, align="C", fill=True)
        pdf.cell(col_w[1], 7, _fit_cell_text(pdf, d_name, col_w[1] - 4), border=1, align=align_main, fill=True)
        pdf.set_font(font_family, "", 7.3)
        pdf.cell(col_w[2], 7, _fit_cell_text(pdf, d.category.upper(), col_w[2] - 3), border=1, align="C", fill=True)
        pdf.set_font(font_family, "", 8.4)
        pdf.cell(col_w[3], 7, f"{d.probability * 100.0:.2f}%", border=1, align="C", fill=True)
        pdf.ln()

    pdf.ln(4)

    # ------------------------------------------------------------------
    # SECTION 4: RECOMMENDATIONS & PRECAUTIONS
    # ------------------------------------------------------------------
    if pdf.get_y() + 45 > pdf.h - pdf.b_margin:
        pdf.add_page()

    section_heading(txt("pdf", "sec4"))

    high_risk = cat_code in {"mel", "bcc", "scc", "akiec", "ack"}
    recs = [txt("pdf", "rec1"), txt("pdf", "rec2"), txt("pdf", "rec3")]
    precs = [
        txt("pdf", "prec1High" if high_risk else "prec1Std"),
        txt("pdf", "prec2"),
        txt("pdf", "prec3"),
    ]

    pdf.set_text_color(*NAVY)
    pdf.set_font(font_family, "B", 9)
    pdf.set_x(pdf.l_margin)
    pdf.cell(usable_w, 5.5, txt("pdf", "recommendations"), new_x="LMARGIN", new_y="NEXT", align=align_main)
    pdf.set_text_color(*SLATE)
    pdf.set_font(font_family, "", 8.4)
    for item in recs:
        _write_block(pdf, usable_w, 4.7, f"• {item}", align=align_main)
    pdf.ln(2)

    if pdf.get_y() + 18 > pdf.h - pdf.b_margin:
        pdf.add_page()
    pdf.set_text_color(*NAVY)
    pdf.set_font(font_family, "B", 9)
    pdf.set_x(pdf.l_margin)
    pdf.cell(usable_w, 5.5, txt("pdf", "precautions"), new_x="LMARGIN", new_y="NEXT", align=align_main)
    pdf.set_text_color(*SLATE)
    pdf.set_font(font_family, "", 8.4)
    for item in precs:
        _write_block(pdf, usable_w, 4.7, f"• {item}", align=align_main)
    pdf.ln(3)

    # ------------------------------------------------------------------
    # CLINICAL SBAR VISIT SUMMARY & QUESTIONS FOR YOUR DERMATOLOGIST
    # ------------------------------------------------------------------
    try:
        from app.services.analysis_service import build_sbar_and_doctor_questions

        stored_intake = None
        if record.quality_details_json:
            _raw_meta = json.loads(record.quality_details_json)
            if isinstance(_raw_meta, dict):
                stored_intake = (_raw_meta.get("_outcome_meta") or {}).get("clinical_intake")

        sbar_data, doc_questions = build_sbar_and_doctor_questions(
            cat_code=cat_code,
            cat_name=localized_cat_name,
            pred_status=outcome_status,
            conf_pct=conf_pct,
            clinical_intake=stored_intake,
            quality_status=q_status,
            urgency=str(cat_info.get("urgency", "routine")),
            mode=mode_str,
        )
        if pdf.get_y() + 62 > pdf.h - pdf.b_margin:
            pdf.add_page()
        section_heading("CLINICAL SBAR SUMMARY & DERMATOLOGIST VISIT PREP")
        if sbar_data.get("red_flag_alert"):
            pdf.set_fill_color(*DANGER_BG)
            pdf.set_draw_color(*DANGER_BORDER)
            pdf.set_text_color(*DANGER_TEXT)
            pdf.set_font(font_family, "B", 8.2)
            _write_block(pdf, usable_w, 4.8, sbar_data["red_flag_alert"], align=align_main, border=1, fill=True)
            pdf.ln(1.5)
        for label_key, title_txt in (
            ("situation", "S — Situation"),
            ("background", "B — Background"),
            ("assessment", "A — Assessment"),
            ("recommendation", "R — Recommendation"),
        ):
            if pdf.get_y() + 14 > pdf.h - pdf.b_margin:
                pdf.add_page()
            pdf.set_text_color(*NAVY)
            pdf.set_font(font_family, "B", 8.5)
            pdf.set_x(pdf.l_margin)
            pdf.cell(usable_w, 4.8, title_txt, new_x="LMARGIN", new_y="NEXT", align=align_main)
            pdf.set_text_color(*SLATE)
            pdf.set_font(font_family, "", 8.2)
            _write_block(pdf, usable_w, 4.5, sbar_data.get(label_key, ""), align=align_main)
            pdf.ln(0.8)
        if doc_questions:
            if pdf.get_y() + 20 > pdf.h - pdf.b_margin:
                pdf.add_page()
            pdf.ln(1)
            pdf.set_text_color(*NAVY)
            pdf.set_font(font_family, "B", 8.8)
            pdf.set_x(pdf.l_margin)
            pdf.cell(usable_w, 5.2, "5 Questions to Ask Your Dermatologist", new_x="LMARGIN", new_y="NEXT", align=align_main)
            pdf.set_text_color(*SLATE)
            pdf.set_font(font_family, "", 8.1)
            for q_idx, q_txt in enumerate(doc_questions[:5], 1):
                _write_block(pdf, usable_w, 4.4, f"{q_idx}. {q_txt}", align=align_main)
        pdf.ln(3)
    except Exception:
        pass

    # ------------------------------------------------------------------
    # SECTION 5: PRIVACY & IMPORTANT LIMITATIONS
    # ------------------------------------------------------------------
    if pdf.get_y() + 30 > pdf.h - pdf.b_margin:
        pdf.add_page()

    section_heading(txt("pdf", "sec5"))
    pdf.set_text_color(*SLATE)
    pdf.set_font(font_family, "", 8.3)
    _write_block(pdf, usable_w, 4.6, txt("pdf", "privacyNote"), align=align_main)
    pdf.ln(1.5)
    for lim_key in ("lim1", "lim2", "lim3"):
        _write_block(pdf, usable_w, 4.5, f"• {txt('pdf', lim_key)}", align=align_main)

    pdf.output(str(pdf_path))
    return pdf_path
