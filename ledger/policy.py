"""Versioned review rules. Only a role-policy mismatch may be excepted."""

RULES = {
    "AR-01": "Flag observed access when the identity is outside its employment window.",
    "AR-02": "Flag permission absent from an employed identity's effective role policy.",
    "AR-03": "Flag temporary access at or after the recorded grant expiry.",
    "AR-04": "Flag grants without an identified, currently employed owner.",
    "AR-05": "Flag simultaneous payment creation and approval permissions.",
}

EXCEPTION_RULE = "AR-02"
PAYMENT_PERMISSIONS = frozenset({"payment.create", "payment.approve"})
