from typing import Iterable, Optional, Tuple
from PIL import Image


def compute_phash(image_path: str) -> Optional[str]:
    """
    Computes a 64-bit Perceptual Hash (pHash) fingerprint for an uploaded image.
    Returns hex string or None if image cannot be decoded.
    """
    try:
        import imagehash
        with Image.open(image_path) as img:
            rgb_img = img.convert("RGB")
            return str(imagehash.phash(rgb_img))
    except Exception:
        return None


def detect_duplicate_image(
    image_path: str,
    existing_hashes: Iterable[Tuple[int, str]],
    similarity_threshold: int = 6,
) -> dict:
    """
    Compares the perceptual hash of the uploaded image against previously submitted
    complaint photos to detect exact or resized/re-compressed duplicates.
    """
    phash_str = compute_phash(image_path)
    if not phash_str:
        return {
            "phash": None,
            "is_duplicate": False,
            "match_type": "UNAVAILABLE",
            "matched_issues": [],
            "closest_distance": None,
            "similarity_percent": None,
            "explanation": "Perceptual hash could not be computed for this file format.",
            "risk_points": 0,
        }

    try:
        import imagehash
        current_hash = imagehash.hex_to_hash(phash_str)
    except Exception:
        return {
            "phash": phash_str,
            "is_duplicate": False,
            "match_type": "UNAVAILABLE",
            "matched_issues": [],
            "closest_distance": None,
            "similarity_percent": None,
            "explanation": "Perceptual hash comparison unavailable.",
            "risk_points": 0,
        }

    matched_issues = []
    closest_distance = None

    for issue_id, prev_phash in existing_hashes:
        if not prev_phash:
            continue
        try:
            prev_hash = imagehash.hex_to_hash(prev_phash)
            dist = int(current_hash - prev_hash)
        except Exception:
            continue

        if closest_distance is None or dist < closest_distance:
            closest_distance = dist

        if dist <= similarity_threshold:
            similarity = round(max(0.0, (1.0 - dist / 64.0) * 100.0), 1)
            matched_issues.append({
                "issue_id": issue_id,
                "hamming_distance": dist,
                "similarity_percent": similarity,
            })

    matched_issues.sort(key=lambda x: x["hamming_distance"])

    if matched_issues:
        top = matched_issues[0]
        if top["hamming_distance"] == 0:
            match_type = "EXACT_DUPLICATE"
            risk_points = 45
            explanation = (
                f"Exact duplicate detected: identical perceptual fingerprint (pHash {phash_str}) "
                f"already submitted in Report #{top['issue_id']}."
            )
        else:
            match_type = "SIMILAR_DUPLICATE"
            risk_points = 35
            explanation = (
                f"Visually similar / resized duplicate detected: matches Report #{top['issue_id']} "
                f"(pHash Hamming distance {top['hamming_distance']}, {top['similarity_percent']}% visual similarity)."
            )
        return {
            "phash": phash_str,
            "is_duplicate": True,
            "match_type": match_type,
            "matched_issues": matched_issues,
            "closest_distance": top["hamming_distance"],
            "similarity_percent": top["similarity_percent"],
            "explanation": explanation,
            "risk_points": risk_points,
        }

    return {
        "phash": phash_str,
        "is_duplicate": False,
        "match_type": "UNIQUE",
        "matched_issues": [],
        "closest_distance": closest_distance,
        "similarity_percent": round((1.0 - closest_distance / 64.0) * 100.0, 1) if closest_distance is not None else 0.0,
        "explanation": f"Unique photograph (pHash {phash_str}); no matching prior complaint evidence found.",
        "risk_points": 0,
    }
