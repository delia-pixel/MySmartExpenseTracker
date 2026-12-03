import re
import os
import pytesseract

from PIL import Image, ImageOps
from datetime import datetime, date
from decimal import Decimal
from difflib import SequenceMatcher
from collections import Counter


# ==========================================
# 1. CONFIGURATION
# ==========================================

# Use an environment variable when available; otherwise use the Windows installation path.
pytesseract.pytesseract.tesseract_cmd = os.getenv(
    "TESSERACT_CMD",
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

# Map canonical merchant names to known aliases, including common OCR variations.
KNOWN_MERCHANTS = {
    "Dollarama": ["dollarama"],
    "Loblaws": ["loblaws"],
    "Metro": ["metro"],
    "Food Basics": ["foodbasics"],
    "Green Fresh Supermarket": ["greenfresh"],
    "Best Buy": ["bestbuy"],
    "Walmart": ["walmart"],
    "Costco": ["costco"],
    "T&T Supermarket": [
        "t&tsupermarket",
        "tntsupermarket"
    ],
    "African BBQ House": ["africanbbqhouse"]
}

# Monetary values, including thousands separators
AMOUNT_PATTERN = (
    r"(?<![\d.,])"
    r"(?:\d{1,3}(?:,\d{3})+|\d+)"
    r"[.,]\d{2}"
    r"(?![\d.,])"
)

# Identify labels that may indicate the final transaction total.
TOTAL_PATTERN = (
    r"\b(?:grand\s+total|amount\s+due|"
    r"total\s+due|total)\b"
)

# Identify payment-related labels as alternative evidence for the amount.
PAYMENT_PATTERN = (
    r"\b(?:amount|debit|credit|mastercard|"
    r"visa|cash|cad|paid)\b"
)

# Exclude lines that describe intermediate amounts or unrelated financial values.
EXCLUDED_PATTERN = (
    r"\b(?:sub\s*total|tax|hst|gst|savings?|"
    r"discounts?|change|items?|balance|"
    r"points|cashback|coupon|tendered)\b"
)

# ==========================================
# 2. IMAGE PREPROCESSING
# ==========================================

def preprocess_image(image):
    """Prepare a receipt image for consistent OCR input."""

    # Apply the orientation stored in the image EXIF metadata.
    image = ImageOps.exif_transpose(image)

    # Convert to RGB for consistent input to the OCR engine.
    return image.convert("RGB")


def detect_orientation(image):
    """Select the right-angle rotation with the highest mean OCR confidence."""

    # Track the rotation with the highest average word confidence.
    best_score = -1
    best_image = image

    # Evaluate all four right-angle orientations.
    for angle in [0, 90, 180, 270]:

        # Expand the canvas so rotation does not crop the receipt.
        rotated = image.rotate(
            angle,
            expand=True
        )

        # Request recognized words and confidence scores using block text segmentation.
        data = pytesseract.image_to_data(
            rotated,
            lang="eng",
            config="--oem 3 --psm 6",
            output_type=pytesseract.Output.DICT,
            timeout=30
        )

        # Collect confidence scores only for valid, non-empty recognized words.
        scores = []

        for word, confidence in zip(
            data["text"],
            data["conf"]
        ):

            confidence = float(confidence)

            if word.strip() and confidence >= 0:
                scores.append(confidence)

        # Calculate mean OCR confidence as a heuristic for orientation, not accuracy.
        average_score = (
            sum(scores) / len(scores)
            if scores else 0
        )

        # Keep the highest-scoring orientation encountered so far.
        if average_score > best_score:

            best_score = average_score
            best_image = rotated

    return best_image


# ==========================================
# 3. TEXT RECOGNITION
# ==========================================

def extract_text(image, psm=6, scale=1):
    """Recognize receipt text using configurable segmentation and image scaling."""

    # Optionally enlarge the image to help recognize small printed characters.
    if scale != 1:

        width, height = image.size

        # Use Lanczos resampling to preserve detail during enlargement.
        image = image.resize(
            (width * scale, height * scale),
            Image.Resampling.LANCZOS
        )

    # Run English OCR with the selected page segmentation mode and a time limit.
    return pytesseract.image_to_string(
        image,
        lang="eng",
        config=f"--oem 3 --psm {psm}",
        timeout=30
    )

# ==========================================
# 4. MERCHANT EXTRACTION
# ==========================================

def normalize_text(text):
    """Normalize text for case-insensitive merchant matching."""

    # Remove spaces and punctuation except ampersands, and normalize case.
    return re.sub(
        r"[^a-z0-9&]",
        "",
        text.lower()
    )


def extract_merchant(text):
    """Identify a merchant using exact, fuzzy and header-based matching."""

    # Split OCR output into non-empty lines for header analysis.
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    # Normalize the entire receipt for substring matching.
    normalized_text = normalize_text(text)

    # Method 1: Known merchant matching

    # Use a set to avoid counting repeated mentions of the same merchant.
    matches = set()

    for merchant, aliases in KNOWN_MERCHANTS.items():

        for alias in aliases:

            if normalize_text(alias) in normalized_text:
                matches.add(merchant)

    # Accept a unique known merchant; reject conflicting known names.
    if len(matches) == 1:
        return next(iter(matches))

    if len(matches) > 1:
        return None

    # Method 2: Fuzzy matching on receipt header

    # Track the strongest approximate match when exact matching fails.
    best_merchant = None
    best_score = 0

    # Limit fuzzy matching to the first twelve non-empty receipt lines.
    for line in lines[:12]:

        normalized_line = normalize_text(line)

        # Skip short strings that are unlikely to provide reliable matches.
        if len(normalized_line) < 5:
            continue

        for merchant, aliases in KNOWN_MERCHANTS.items():

            for alias in aliases:

                # Measure similarity between the normalized line and merchant alias (0 to 1).
                score = SequenceMatcher(
                    None,
                    normalized_line,
                    normalize_text(alias)
                ).ratio()

                if score > best_score:

                    best_score = score
                    best_merchant = merchant

    # Accept the best fuzzy match only when it reaches the similarity threshold.
    if best_score >= 0.85:
        return best_merchant

    # Method 3: Unknown merchant detection

    # Exclude common receipt labels from the unknown-merchant fallback.
    ignored_words = (
        r"\b(?:welcome|thank|receipt|invoice|"
        r"customer|purchase|download|member|"
        r"phone|store\s*#|tax|hst|gst|"
        r"sale|total|subtotal|address|"
        r"join|survey|copy)\b"
    )

    # Inspect the first eight non-empty lines for a plausible merchant name.
    for line in lines[:8]:

        if re.search(ignored_words, line, re.I):
            continue

        # Reject unusually short or long candidate names.
        if not 3 <= len(line) <= 45:
            continue

        # Reject lines containing digits, such as addresses or phone numbers.
        if re.search(r"\d", line):
            continue

        # Allow only letters and a limited set of name punctuation.
        if not re.fullmatch(
            r"[A-Za-z][A-Za-z &.'-]+",
            line
        ):
            continue

        # Return the first plausible header line; this is a heuristic.
        return line.strip().title()

    return None

# ==========================================
# 5. AMOUNT EXTRACTION
# ==========================================

# Normalize common monetary separators before converting to Decimal.
def convert_amount(value):
    """Convert a recognized monetary string into a Decimal."""

    if "." in value and "," in value:

        value = value.replace(",", "")

    else:

        value = value.replace(",", ".")

    return Decimal(value)


def is_refund_receipt(text):
    """Detect explicit refund labels or negative final totals."""

    # Explicit refund transaction labels
    refund_pattern = (
        r"(?im)^\s*(?:"
        r"refund(?:\s+receipt)?|"
        r"return\s+transaction|"
        r"(?:trans(?:action)?\.?\s*type|type)"
        r"\s*:\s*(?:refund|return)"
        r")\s*$"
    )

    # Flag receipts with explicit refund or return transaction labels.
    if re.search(refund_pattern, text):
        return True

    # Negative monetary values on total lines
    for line in text.splitlines():

        # Inspect final-total lines only, ignoring excluded labels.
        if not re.search(TOTAL_PATTERN, line, re.I):
            continue

        if re.search(EXCLUDED_PATTERN, line, re.I):
            continue

        # Recognize minus signs and parentheses as possible negative totals.
        if re.search(
            r"(?:-\s*\$?\s*\d+[.,]\d{2}|"
            r"\$\s*-\s*\d+[.,]\d{2}|"
            r"\(\s*\$?\s*\d+[.,]\d{2}\s*\))",
            line
        ):
            return True

    return False


def extract_amount(text):
    """Extract a positive transaction amount using total and payment evidence."""

    # Avoid automatically treating a possible refund as an expense.
    if is_refund_receipt(text):
        return None

    # Normalize receipt lines while preserving their order.
    lines = [
        line.strip().lower()
        for line in text.splitlines()
        if line.strip()
    ]

    # Collect final-total and payment candidates separately for comparison.
    totals = []
    payments = []

    # Inspect each line and its position to support adjacent-line extraction.
    for i, line in enumerate(lines):

        # Skip subtotal, tax, discount and other excluded lines.
        if re.search(EXCLUDED_PATTERN, line):
            continue

        # Prioritize total labels over payment labels when both appear.
        if re.search(TOTAL_PATTERN, line):

            candidates = totals

        elif re.search(PAYMENT_PATTERN, line):

            candidates = payments

        else:
            continue

        # Extract monetary values containing exactly two decimal digits.
        matches = re.findall(
            AMOUNT_PATTERN,
            line
        )

        # Handle amounts on the following line
        if not matches and i + 1 < len(lines):

            next_line = lines[i + 1]

            # Only inspect the next line if it resembles a standalone monetary value.
            if re.fullmatch(
                r"[\s$\d.,]+",
                next_line
            ):

                matches = re.findall(
                    AMOUNT_PATTERN,
                    next_line
                )

        # Handle PSM 11 reversed label/value order
        if not matches and i > 0:

            previous_line = lines[i - 1]

            # Apply the same check to the previous line for reversed OCR reading order.
            if re.fullmatch(
                r"[\s$\d.,]+",
                previous_line
            ):

                matches = re.findall(
                    AMOUNT_PATTERN,
                    previous_line
                )

        # Convert each candidate to Decimal and retain positive amounts only.
        for match in matches:

            amount = convert_amount(match)

            if amount > 0:
                candidates.append(amount)

    # Remove duplicate values before checking agreement.
    total_values = set(totals)
    payment_values = set(payments)

    # Find amounts supported by both total and payment labels.
    confirmed = total_values.intersection(
        payment_values
    )

    # Total and payment agree
    if len(confirmed) == 1:

        return float(next(iter(confirmed)))

    # Only one distinct total
    if len(total_values) == 1 and not payment_values:

        return float(next(iter(total_values)))

    # Payment fallback
    if not total_values and len(payment_values) == 1:

        return float(next(iter(payment_values)))

    # Missing or conflicting amounts
    return None
# ==========================================
# 6. DATE EXTRACTION
# ==========================================

# Support ISO-style, ambiguous numeric and written-month dates.
DATE_PATTERNS = [

    (
        r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b",
        ["%Y-%m-%d"]
    ),

    (
        r"\b\d{1,2}[-/]\d{1,2}[-/]\d{4}\b",
        ["%m-%d-%Y", "%d-%m-%Y"]
    ),

    (
        r"\b\d{1,2}[-/]\d{1,2}[-/]\d{2}\b",
        ["%y-%m-%d", "%m-%d-%y", "%d-%m-%y"]
    ),

    (
        r"\b\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}\b",
        ["%d %b %Y", "%d %B %Y"]
    ),

    (
        r"\b[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}\b",
        ["%b %d %Y", "%B %d %Y"]
    )
]


def extract_date(text):
    """Extract a plausible transaction date while handling ambiguous formats."""

    # Store each recognized date string as a set of possible interpretations.
    date_candidates = []

    # Try every supported date pattern against the OCR text.
    for pattern, formats in DATE_PATTERNS:

        matches = re.findall(pattern, text)

        for match in matches:

            # Standardize separators and remove commas before parsing.
            normalized = match.replace(
                "/", "-"
            ).replace(",", "")

            # Keep all valid interpretations instead of assuming a day/month order.
            possible_dates = set()

            # Try each date format associated with the matched pattern.
            for date_format in formats:

                try:

                    parsed_date = datetime.strptime(
                        normalized,
                        date_format
                    ).date()

                    # Ignore unreasonable dates
                    if date(2000, 1, 1) <= parsed_date <= date.today():

                        possible_dates.add(
                            parsed_date.isoformat()
                        )

                # Ignore invalid calendar dates or incompatible formats.
                except ValueError:

                    continue

            # Retain only matches with at least one valid interpretation.
            if possible_dates:

                date_candidates.append(possible_dates)

    # Return no date if none of the supported formats produced a candidate.
    if not date_candidates:
        return None

    # Find dates supported by unambiguous matches
    certain_dates = set()

    for candidates in date_candidates:

        if len(candidates) == 1:
            certain_dates.update(candidates)

    # Accept a single unambiguous date; reject conflicting unambiguous dates.
    if len(certain_dates) == 1:

        return next(iter(certain_dates))

    if len(certain_dates) > 1:
        return None

    # Resolve ambiguous dates through agreement
    common_dates = set.intersection(
        *date_candidates
    )

    if len(common_dates) == 1:

        return next(iter(common_dates))

    return None

# ==========================================
# 7. STRUCTURED INFORMATION EXTRACTION
# ==========================================

def parse_receipt(text):
    """Transform recognized receipt text into structured transaction information."""

    # Use the extracted merchant as the default transaction description.
    merchant = extract_merchant(text)

    # Convert raw OCR text into structured transaction fields.
    return {
        "merchant": merchant,
        "description": merchant,
        "amount": extract_amount(text),
        "transaction_date": extract_date(text),
        "transaction_type": "expense",
        "is_refund": is_refund_receipt(text)
    }

# ==========================================
# 8. RESULT SELECTION
# ==========================================

def select_field(results, field):
    """Select a field using agreement across successful OCR attempts."""

    # Ignore missing values when comparing OCR results.
    values = [
        result[field]
        for result in results
        if result.get(field) is not None
    ]

    if not values:
        return None

    # Count how often each extracted value appears across configurations.
    counts = Counter(values)

    # Select the most frequently occurring candidate.
    value, count = counts.most_common(1)[0]

    # Stricter validation for financial amounts
    if field == "amount":

        # Require at least two OCR configurations to agree on a financial amount.
        if count < 2:
            return None

    # Require a strict majority of available values
    if count > len(values) / 2:
        return value

    # Missing or conflicting information
    return None

# ==========================================
# 9. COMPLETE OCR PIPELINE
# ==========================================

def process_receipt(image):
    """Run the complete OCR pipeline and return values for manual review."""

    # Standardize the image before running OCR.
    image = preprocess_image(image)

    # Correct the receipt orientation using the confidence-based heuristic.
    image = detect_orientation(image)

    # Compare block text (PSM 6) and sparse text (PSM 11) at original and double size.
    configurations = [
        {"psm": 6, "scale": 1},
        {"psm": 6, "scale": 2},
        {"psm": 11, "scale": 1},
        {"psm": 11, "scale": 2}
    ]

    # Store successful parsing results and errors separately.
    results = []
    errors = []

    # Run each OCR configuration independently so partial failures can be tolerated.
    for config in configurations:

        try:

            text = extract_text(
                image,
                psm=config["psm"],
                scale=config["scale"]
            )

            # Parse recognized text into structured fields for this attempt.
            parsed = parse_receipt(text)
            # Print intermediate extraction results for debugging and evaluation.
            print(
                f"PSM: {config['psm']} | "
                f"Scale: {config['scale']}"
            )

            print("Merchant:", parsed["merchant"])
            print("Amount:", parsed["amount"])
            print("Date:", parsed["transaction_date"])
            print("-" * 40)

            

            # Keep the parsed result for cross-configuration comparison.
            results.append(parsed)

        # Capture OCR failures without discarding other successful attempts.
        except (
            RuntimeError,
            pytesseract.TesseractError
        ) as error:

            errors.append(str(error))

    # Stop processing if every text extraction attempt failed.
    if not results:

        raise RuntimeError(
            "Unable to recognize receipt text."
        )

    # Select each field independently using agreement between OCR results.
    merchant = select_field(results, "merchant")
    amount = select_field(results, "amount")
    transaction_date = select_field(
        results,
        "transaction_date"
    )

    # Treat a refund indication from any successful attempt as a reason for review.
    refund_detected = any(
        result["is_refund"]
        for result in results
    )

    # Collect user-facing warnings for missing or uncertain information.
    warnings = []

    if refund_detected:

        # Withhold the amount when a possible refund is detected.
        amount = None

        warnings.append(
            "Possible refund detected. "
            "Please review the transaction type and amount."
        )

    # Report fields that could not be selected reliably.
    if merchant is None:

        warnings.append(
            "Merchant could not be reliably identified."
        )

    if amount is None:

        warnings.append(
            "Total amount could not be reliably identified."
        )

    if transaction_date is None:

        warnings.append(
            "Transaction date could not be reliably identified."
        )

    # Notify the user if any OCR configuration failed.
    if errors:

        warnings.append(
            "Some OCR attempts could not be completed."
        )

    # Return prefill values and warnings; always require user review before saving.
    return {
        "merchant": merchant,
        "description": merchant,
        "amount": amount,
        "transaction_date": transaction_date,
        "transaction_type": (
            None if refund_detected else "expense"
        ),
        "is_refund": refund_detected,
        "requires_review": True,
        "warnings": warnings
    }
