"""Evaluate observed grant records against the supplied policy at a fixed time."""

from collections import defaultdict

from .inputs import digest, in_window
from .policy import EXCEPTION_RULE, PAYMENT_PERMISSIONS, RULES


def employed(row, at):
    return row is not None and in_window(at, row["starts"], row["ends"])


def exception_status(rows, staff, identity, at):
    if not rows:
        return "none", None
    row = next((row for row in rows if in_window(at, row["starts"], row["expires"])), None)
    if row is None:
        past = [row for row in rows if row["expires"] <= at]
        if past:
            return "expired", max(past, key=lambda row: row["expires"])
        return "not yet effective", min(rows, key=lambda row: row["starts"])
    approver = staff[row["approver"]]
    if (
        approver["identity"] == identity
        or approver["can_approve"] != "yes"
        or not employed(approver, row["starts"])
        or not employed(approver, at)
    ):
        return "invalid approver", row
    return "valid", row


def policy_version(snapshot):
    entitlements = sorted((row["role"], row["permission"]) for row in snapshot.rows["policy"])
    policy = {
        "rules": RULES,
        "entitlements": entitlements,
        "exception_rule": EXCEPTION_RULE,
        "payment_pair": sorted(PAYMENT_PERMISSIONS),
        "evaluator_version": 1,
    }
    return digest(policy), policy


def detect(snapshot, at):
    staff = {row["identity"]: row for row in snapshot.rows["staff"]}
    role_policy = defaultdict(list)
    for row in snapshot.rows["policy"]:
        role_policy[row["role"]].append(row)
    memberships = {
        row["identity"]: row
        for row in snapshot.rows["memberships"]
        if in_window(at, row["starts"], row["ends"])
    }
    exceptions = defaultdict(list)
    for row in snapshot.rows["exceptions"]:
        exceptions[row["identity"], row["permission"]].append(row)
    grants = defaultdict(dict)
    for row in snapshot.rows["grants"]:
        if row["starts"] <= at:
            grants[row["identity"]][row["permission"]] = row

    findings, accepted = [], []
    for identity, observed in grants.items():
        person = staff[identity]
        membership = memberships.get(identity)
        active = employed(person, at)
        department = membership["department"] if membership else person["department"]
        policy_rows = role_policy[membership["role"]] if membership and active else []
        expected = {row["permission"] for row in policy_rows}

        def evidence(rule, subject, source, status="not waivable", approval=None):
            return {
                "id": digest([rule, identity, subject]),
                "rule": rule,
                "identity": identity,
                "subject": subject,
                "department": department,
                "policy": RULES[rule],
                "expected": sorted(expected),
                "observed": sorted(observed),
                "source": source,
                "membership": membership,
                "role_policy": policy_rows,
                "staff": person,
                "exception_status": status,
                "exception": approval,
            }

        for permission, row in observed.items():
            if not active:
                findings.append(evidence("AR-01", permission, [row]))
            elif permission not in expected:
                status, approval = exception_status(
                    exceptions[identity, permission], staff, identity, at
                )
                result = evidence(EXCEPTION_RULE, permission, [row], status, approval)
                (accepted if status == "valid" else findings).append(result)
            if row["expires"] and row["expires"] <= at:
                findings.append(evidence("AR-03", permission, [row]))
            if not employed(staff.get(row["owner"]), at):
                findings.append(evidence("AR-04", permission, [row]))
        if PAYMENT_PERMISSIONS <= observed.keys():
            source = [observed[permission] for permission in sorted(PAYMENT_PERMISSIONS)]
            findings.append(evidence("AR-05", "payment-duty-pair", source))
    return sorted(findings, key=lambda row: row["id"]), sorted(accepted, key=lambda row: row["id"])
