"""User-facing message catalog.

Every message with a fixed wording lives here. These strings are asserted by tests and MUST stay
identical to `apps/customer-web/src/shared/messages.ts` in the lendflow-web repository. Ported
verbatim from the Java `platform-common` `Msg` class. `{placeholders}` are filled by `msg()`.
"""

from __future__ import annotations

MSG: dict[str, str] = {
    # Registration and sign-in
    "PHONE_REQUIRED": "Enter your mobile number.",
    "PHONE_INVALID": "Enter a valid 10-digit mobile number starting with 03, 05, 07, 08 or 09.",
    "PHONE_TAKEN": "This mobile number is already registered. Sign in instead.",
    "EMAIL_REQUIRED": "Enter your email address.",
    "EMAIL_INVALID": "Enter a valid email address.",
    "PASSWORD_REQUIRED": "Enter a password.",
    "PASSWORD_WEAK": (
        "Password must be 8–32 characters and include an uppercase letter, "
        "a lowercase letter and a number."
    ),
    "PASSWORD_MISMATCH": "Passwords do not match.",
    "TERMS_REQUIRED": "You must accept the terms and conditions to continue.",
    "INVALID_CREDENTIALS": "Mobile number or password is incorrect.",
    "PHONE_NOT_VERIFIED": (
        "Your mobile number isn't verified yet. Register again to get a new code."
    ),
    # OTP
    "OTP_FORMAT": "Enter the 6-digit code.",
    "OTP_INVALID": "The code is incorrect. You have {left} attempts left.",
    "OTP_EXPIRED": "This code has expired. Request a new code.",
    "OTP_LOCKED": "Too many incorrect attempts. Try again after {until}.",
    "OTP_RESEND_TOO_SOON": "You can request a new code in {seconds} seconds.",
    "OTP_RESEND_LIMIT": "You have requested too many codes. Try again after {until}.",
    "OTP_SENT": "A new code has been sent.",
    # eKYC
    "IMAGE_TYPE": "Upload a JPG or PNG image.",
    "IMAGE_TOO_LARGE": "The image must be 5 MB or smaller.",
    "IMAGE_TOO_SMALL": "The image must be at least 800 × 500 pixels.",
    "ID_FRONT_REQUIRED": "Upload the front of your ID card.",
    "ID_BACK_REQUIRED": "Upload the back of your ID card.",
    "SELFIE_REQUIRED": "Upload a selfie.",
    "OCR_UNREADABLE": (
        "We couldn't read your ID card. Retake the photo in good light and try again."
    ),
    "OCR_MANUAL_ALLOWED": (
        "We still couldn’t read your ID card. You can enter your details manually."
    ),
    "ID_EXPIRED": "Your ID card has expired. Use a valid ID card.",
    "AGE_NOT_ELIGIBLE": "You must be between 20 and 60 years old to apply.",
    "FACE_MISMATCH": (
        "Your selfie doesn't match the photo on your ID card. You have {left} attempts left today."
    ),
    "EKYC_LOCKED": (
        "Identity verification is locked after 3 failed attempts. Try again after {until}."
    ),
    "FULL_NAME_REQUIRED": "Enter your full name as shown on your ID card.",
    "ID_NUMBER_INVALID": "Enter your 12-digit ID card number.",
    "DOB_REQUIRED": "Enter your date of birth.",
    "EXPIRY_REQUIRED": "Enter the expiry date of your ID card.",
    "ID_ADDRESS_REQUIRED": "Enter the permanent address shown on your ID card.",
    # Personal details
    "EMPLOYMENT_REQUIRED": "Select your employment type.",
    "OCCUPATION_REQUIRED": "Enter your occupation.",
    "EMPLOYER_REQUIRED": "Enter your employer's name.",
    "INCOME_REQUIRED": "Enter your monthly income in VND.",
    "AMOUNT_NOT_WHOLE": "Enter a whole number of VND.",
    "DEBT_INVALID": "Enter your existing monthly debt payments in VND, or 0.",
    "ADDRESS_INVALID": "Enter your current address (10–255 characters).",
    # Documents
    "DOC_TYPE": "Upload a JPG, PNG or PDF file.",
    "DOC_TOO_LARGE": "Each file must be 10 MB or smaller.",
    "DOC_LIMIT": "You can upload up to 5 files for each document type.",
    "DOC_DUPLICATE": "You have already uploaded this exact file for this document.",
    "DOC_INFECTED": (
        "This file did not pass our security check and was not kept. "
        "Please upload a different copy."
    ),
    "DOC_REFUSED_BEFORE": (
        "Our team already looked at this exact file and could not use it. "
        "Please upload a different copy."
    ),
    "FILE_LINK_INVALID": "This file link has expired. Open the document again.",
    "DOCS_MISSING": "Upload all required documents before submitting.",
    "RESUBMIT_MISSING": "Upload a new file for every document the bank asked for.",
    # Loans
    "NOT_VERIFIED": "Complete identity verification to apply for a loan.",
    "APPLICATION_IN_PROGRESS": "You already have an application in progress.",
    "ACTIVE_LOAN_LIMIT": "You can have at most 2 active loans.",
    "PRODUCT_REQUIRED": "Select a loan product.",
    "AMOUNT_REQUIRED": "Enter the amount you want to borrow.",
    "AMOUNT_RANGE": "Enter an amount between {min} and {max}.",
    "AMOUNT_STEP": "The amount must be in steps of {step}.",
    "TERM_REQUIRED": "Enter the loan term in months.",
    "TERM_RANGE": "Choose a term between {min} and {max} months.",
    "PURPOSE_REQUIRED": "Select the purpose of the loan.",
    "INCOME_TOO_LOW": "Personal Loan requires a monthly income of at least 8,000,000 VND.",
    "SA_SALARIED_ONLY": "Salary Advance is only available to salaried employees.",
    "SA_MAX_SALARY": "Salary Advance cannot be more than 2 months of your salary ({max}).",
    "COLLATERAL_TYPE_REQUIRED": "Select the type of collateral.",
    "COLLATERAL_DESCRIPTION_INVALID": "Describe the collateral (10–255 characters).",
    "COLLATERAL_VALUE_REQUIRED": "Enter the estimated value of the collateral.",
    "COLLATERAL_YEAR_INVALID": "Enter the year the car was manufactured.",
    "COLLATERAL_OWNERSHIP_REQUIRED": "Select who owns the collateral.",
    "COLLATERAL_DOC_REQUIRED": "Upload {doc}.",
    "WITHDRAW_NOT_ALLOWED": "This application can no longer be withdrawn.",
    "OFFER_EXPIRED": "This offer has expired.",
    # Contracts and payments
    "CONTRACT_EXPIRED": "This contract has expired and can no longer be signed.",
    "CONTRACT_ALREADY_SIGNED": "This contract has already been signed.",
    "CONTRACT_TERMS_REQUIRED": "Confirm that you have read and agree to the contract.",
    "PAYMENT_AMOUNT_REQUIRED": "Enter an amount greater than 0.",
    "PAYMENT_EXCEEDS": "The amount cannot be more than your total outstanding balance of {max}.",
    "PAYMENT_NOT_ALLOWED": "Payments can only be made on an active loan.",
    # Generic
    "INVALID_TRANSITION": "This action is not allowed in the current status.",
    "UNAUTHORIZED": "Your session has expired. Sign in again.",
    "FORBIDDEN": "You are not allowed to perform this action.",
    "NOT_FOUND": "We could not find what you asked for.",
    "SYNC_SLOW_TITLE": "This is taking longer than usual.",
    "SYNC_SLOW": (
        "The bank hasn't answered yet. Nothing you sent is lost; check again in a moment."
    ),
    "NETWORK": "We couldn't reach LendFlow. Check your connection and try again.",
    "SERVER": "Something went wrong on our side. Try again in a moment.",
}


def msg(key: str, /, **placeholders: object) -> str:
    """Return the message for `key`, substituting `{placeholder}` tokens.

    Example: ``msg("OTP_INVALID", left=3)`` -> "The code is incorrect. You have 3 attempts left."
    """
    template = MSG.get(key)
    if template is None:
        raise KeyError(f"Unknown message key {key!r}")
    out = template
    for name, value in placeholders.items():
        out = out.replace("{" + name + "}", str(value))
    return out


def has(key: str) -> bool:
    return key in MSG
