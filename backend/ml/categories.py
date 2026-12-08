"""
Official HAM10000 Dermoscopic Pigmented-Lesion Categories.

Strictly reflects ONLY the seven diagnostic categories present in the HAM10000
dataset (Tschandl et al., Scientific Data 2018, DOI: 10.7910/DVN/DBW86T).
Does NOT claim support for general dermatological conditions (such as acne,
eczema, psoriasis, or fungal infections) that are absent from HAM10000.
"""

from typing import Dict, List, TypedDict


class LesionCategoryInfo(TypedDict):
    code: str
    name: str
    short_name: str
    clinical_group: str
    triage_note: str
    description: str
    dataset_count: int


# Canonical deterministic class ordering (alphabetical by official HAM10000 dx code)
HAM10000_CLASSES: List[str] = ["akiec", "bcc", "bkl", "df", "mel", "nv", "vasc"]

CATEGORY_INFO: Dict[str, LesionCategoryInfo] = {
    "akiec": {
        "code": "akiec",
        "name": "Actinic Keratoses & Intraepithelial Carcinoma",
        "short_name": "Actinic Keratosis / Bowen's",
        "clinical_group": "Pre-malignant / Non-invasive Carcinoma",
        "triage_note": "Potentially pre-cancerous or early in-situ lesion. Prompt dermatological evaluation is strongly recommended.",
        "description": (
            "Includes actinic keratoses and Bowen's disease (intraepithelial carcinoma), "
            "which are common non-invasive variants of squamous cell carcinoma often found on sun-exposed skin."
        ),
        "dataset_count": 327,
    },
    "bcc": {
        "code": "bcc",
        "name": "Basal Cell Carcinoma",
        "short_name": "Basal Cell Carcinoma",
        "clinical_group": "Malignant Epithelial Tumor",
        "triage_note": "Malignant skin lesion category. Seek timely professional evaluation by a qualified dermatologist.",
        "description": (
            "A common form of epithelial skin cancer that rarely metastasizes but grows locally "
            "and can cause tissue destruction if left untreated."
        ),
        "dataset_count": 514,
    },
    "bkl": {
        "code": "bkl",
        "name": "Benign Keratosis-like Lesions",
        "short_name": "Benign Keratosis",
        "clinical_group": "Benign Pigmented Lesion Category",
        "triage_note": "Non-malignant category in HAM10000, but AI predictions cannot rule out malignancy. Have new or changing lesions checked by a dermatologist.",
        "description": (
            "Encompasses seborrheic keratoses, solar lentigines, and lichen-planus-like keratoses. "
            "Dermoscopically these can sometimes visually resemble melanoma."
        ),
        "dataset_count": 1099,
    },
    "df": {
        "code": "df",
        "name": "Dermatofibroma",
        "short_name": "Dermatofibroma",
        "clinical_group": "Benign Fibrous Lesion Category",
        "triage_note": "Benign category in HAM10000, but minority class (115 samples). AI output is not diagnostic certainty; consult a dermatologist for evaluation.",
        "description": (
            "A benign fibrous skin lesion regarded either as a benign proliferation or an inflammatory reaction "
            "to minor trauma. Represents the smallest class in HAM10000."
        ),
        "dataset_count": 115,
    },
    "mel": {
        "code": "mel",
        "name": "Melanoma",
        "short_name": "Melanoma",
        "clinical_group": "High-Risk Malignant Melanocytic Tumor",
        "triage_note": "High-risk malignant category. Urgent professional evaluation by a qualified dermatologist is strongly advised.",
        "description": (
            "A malignant neoplasm derived from melanocytes that can occur in invasive or in-situ forms. "
            "Early clinical detection and histopathological confirmation are critical."
        ),
        "dataset_count": 1113,
    },
    "nv": {
        "code": "nv",
        "name": "Melanocytic Nevi",
        "short_name": "Melanocytic Nevus",
        "clinical_group": "Benign Melanocytic Lesion Category",
        "triage_note": "Majority benign category in HAM10000 (67% of data). An AI prediction of nevus NEVER guarantees a lesion is harmless — consult a dermatologist for any concerning lesion.",
        "description": (
            "Benign neoplasms of melanocytes appearing in diverse variants. Because nv comprises 66.95% of HAM10000, "
            "models can exhibit bias toward this category on out-of-distribution clinical photos."
        ),
        "dataset_count": 6705,
    },
    "vasc": {
        "code": "vasc",
        "name": "Vascular Lesions",
        "short_name": "Vascular Lesion",
        "clinical_group": "Benign Vascular Lesion Category",
        "triage_note": "Vascular lesion category (142 samples in HAM10000). AI predictions cannot guarantee benign status; consult a clinician if bleeding, growing, or changing.",
        "description": (
            "Includes cherry angiomas, angiokeratomas, pyogenic granulomas, and hemorrhage. "
            "Represents a small minority class in HAM10000."
        ),
        "dataset_count": 142,
    },
}

DATASET_CITATION = {
    "name": "HAM10000 (Human Against Machine with 10000 training images)",
    "authors": "Philipp Tschandl, Cliff Rosendahl, Harald Kittler",
    "year": 2018,
    "journal": "Scientific Data, 5, 180161",
    "doi": "10.7910/DVN/DBW86T",
    "source_url": "https://dataverse.harvard.edu/dataset.xhtml?persistentId=doi:10.7910/DVN/DBW86T",
    "license": "CC BY-NC 4.0 (Research & Educational Use)",
    "total_images": 10015,
    "unique_lesions": 7470,
    "num_classes": 7,
    "modality": "Dermoscopic images of pigmented skin lesions",
}

MODEL_LIMITATIONS: List[str] = [
    "Trained exclusively on HAM10000 dermoscopic images of 7 pigmented skin-lesion categories (akiec, bcc, bkl, df, mel, nv, vasc).",
    "Does NOT recognize general skin conditions such as acne, eczema, psoriasis, hives, rashes, or fungal infections.",
    "Smartphone camera photos differ from clinical dermatoscope images (lighting, zoom, hair, skin reflections), which can reduce prediction reliability.",
    "HAM10000 has significant class imbalance (67% melanocytic nevi vs. ~1% dermatofibroma/vascular lesions) and limited skin-tone diversity.",
    "Model probability scores reflect relative class likelihoods under the 7-class closed-world assumption and must NEVER be interpreted as medical certainty.",
    "Grad-CAM heatmaps highlight image regions contributing to the model's activation, not verified clinical pathology.",
]


def get_category_label(code: str) -> str:
    info = CATEGORY_INFO.get(code) or SCREENING_OUTCOME_INFO.get(code)
    if not info:
        return code
    return f"{info['name']} ({code.upper()})"


# Non-disease screening outcomes returned by Stage-1 Normal-vs-Lesion & Quality/OOD gates.
# Kept strictly separate from HAM10000_CLASSES so the 7 lesion categories remain unchanged.
SCREENING_OUTCOME_INFO: Dict[str, LesionCategoryInfo] = {
    "normal_skin": {
        "code": "normal_skin",
        "name": "Normal Skin — No Infection or Disease Detected",
        "short_name": "Normal Skin",
        "clinical_group": "Healthy / Unremarkable Skin (No Visible Disease)",
        "triage_note": (
            "Your skin appears normal with no visible signs of skin infection or disease detected. "
            "This screening is educational and cannot replace an in-person clinical exam — if you "
            "experience itching, pain, or notice a tiny spot not clearly visible in the photo, "
            "please consult a qualified dermatologist."
        ),
        "description": (
            "Stage-1 screening and skin-surface evaluation found normal, unremarkable skin with "
            "no visible signs of skin infection, rash, or supported skin lesion."
        ),
        "dataset_count": 6160,
    },
    "inconclusive": {
        "code": "inconclusive",
        "name": "Inconclusive — Cannot Be Reliably Interpreted",
        "short_name": "Inconclusive",
        "clinical_group": "Insufficient Quality / Out-of-Distribution / High Uncertainty",
        "triage_note": (
            "The uploaded image could not be reliably interpreted due to insufficient image quality, "
            "out-of-distribution content, or high predictive uncertainty. Please upload a clearer, "
            "sharply focused close-up photograph under even lighting, or consult a dermatologist."
        ),
        "description": (
            "DermaScan AI declines to force uncertain, low-quality, or out-of-distribution images into "
            "either a disease label or a healthy-skin label. Low confidence is never treated as proof of healthy skin."
        ),
        "dataset_count": 0,
    },
    "supported_lesion": {
        "code": "supported_lesion",
        "name": "Supported Skin Lesion Pattern",
        "short_name": "Supported Lesion",
        "clinical_group": "Stage-1 Positive Screen (Evaluated by Stage-2 Classifier)",
        "triage_note": (
            "Stage-1 screening detected a visual pattern consistent with the supported skin-lesion domain "
            "and routed the image to the Stage-2 category classifier."
        ),
        "description": (
            "Binary Stage-1 class representing HAM10000 dermoscopic lesions and clinical smartphone skin conditions."
        ),
        "dataset_count": 15229,
    },
}
