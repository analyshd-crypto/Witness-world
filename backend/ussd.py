"""USSD BEO creation and action reporting.

The handler accepts the accumulated ``text`` field used by Africa's Talking and
similar USSD gateways. Every session is stored in SQLite/TimescaleDB so a
gateway retry does not repeat an action. Responses use the standard ``CON``
(continue) and ``END`` prefixes.

This is a functional local gateway. A live deployment still needs a telecom
short code, a public HTTPS callback, and provider credentials.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import datetime, timezone
from typing import Any

from . import action_economy, akashic, akashic_store, beo

SESSION_TTL_SECONDS = 300
MAX_SESSION_ATTEMPTS = 12
ACTION_MENU = (
    ("observe", "Observe"),
    ("document", "Document"),
    ("build", "Build"),
    ("repair", "Repair"),
    ("care", "Care"),
    ("teach", "Teach"),
    ("verify", "Verify"),
)
KIND_MENU = ("Person", "Collective", "Ecosystem", "Machine", "Nation", "Institution", "AI Agent", "Plant", "Animal")
PIN_ITERATIONS = 140_000


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def normalize_phone(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("A phone number is required.")
    compact = re.sub(r"[\s().-]+", "", value.strip())
    if compact.startswith("00"):
        compact = "+" + compact[2:]
    if not re.fullmatch(r"\+?\d{7,20}", compact):
        raise ValueError("The phone number format is not recognized.")
    return compact


def phone_digest(value: str) -> str:
    normalized = normalize_phone(value)
    return hashlib.sha3_256(("ussd-phone:" + normalized).encode("utf-8")).hexdigest()


def _pin_hash(pin: str, salt_hex: str) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256", pin.encode("utf-8"), bytes.fromhex(salt_hex), PIN_ITERATIONS
    ).hex()


def _pin_record(pin: str) -> tuple[str, str]:
    salt = secrets.token_bytes(16).hex()
    return salt, _pin_hash(pin, salt)


def _pin_matches(pin: str, salt_hex: str, digest_hex: str) -> bool:
    try:
        return hmac.compare_digest(_pin_hash(pin, salt_hex), digest_hex)
    except (TypeError, ValueError):
        return False


def _session_id(value: str | None) -> str:
    if value and re.fullmatch(r"[A-Za-z0-9_.:-]{1,80}", value):
        return value
    return "ussd_" + secrets.token_hex(12)


def _short_code(connection) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(20):
        code = "W" + "".join(secrets.choice(alphabet) for _ in range(6))
        exists = connection.execute(
            "SELECT id FROM ussd_accounts WHERE short_code=?", (code,)
        ).fetchone()
        if not exists:
            return code
    raise RuntimeError("Could not allocate a USSD short code.")


def _account(connection, phone_hash: str) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT * FROM ussd_accounts WHERE phone_digest=?", (phone_hash,)
    ).fetchone()
    return dict(row) if row else None


def _load_session(connection, session_id: str, phone_hash: str) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT * FROM ussd_sessions WHERE id=? AND phone_digest=?",
        (session_id, phone_hash),
    ).fetchone()
    if row is None:
        return None
    session = dict(row)
    if float(session["expires_at"]) < time.time():
        connection.execute("DELETE FROM ussd_sessions WHERE id=?", (session_id,))
        return None
    try:
        session["data"] = json.loads(session["data_json"] or "{}")
    except (TypeError, ValueError):
        session["data"] = {}
    return session


def _save_session(
    connection,
    session_id: str,
    phone_hash: str,
    state: str,
    data: dict[str, Any],
    *,
    attempts: int = 0,
    created: bool = False,
) -> None:
    now = utc_now()
    if created:
        connection.execute(
            "INSERT INTO ussd_sessions(id,phone_digest,state,data_json,attempts,"
            "created_at,updated_at,expires_at) VALUES(?,?,?,?,?,?,?,?)",
            (session_id, phone_hash, state, json.dumps(data, sort_keys=True), attempts, now, now, time.time() + SESSION_TTL_SECONDS),
        )
    else:
        connection.execute(
            "UPDATE ussd_sessions SET state=?,data_json=?,attempts=?,updated_at=?,"
            "expires_at=? WHERE id=?",
            (state, json.dumps(data, sort_keys=True), attempts, now, time.time() + SESSION_TTL_SECONDS, session_id),
        )


def _delete_session(connection, session_id: str) -> None:
    connection.execute("DELETE FROM ussd_sessions WHERE id=?", (session_id,))


def _menu(account: dict[str, Any] | None = None) -> str:
    if account:
        header = f"Witness World\n{account['short_code']} | {account['display_name'][:24]}\n"
    else:
        header = "Witness World\nCreate and witness BEOs\n"
    return (
        header
        + "1 Create a BEO\n"
        + "2 Report an action\n"
        + "3 Check a BEO\n"
        + "4 Commons summary\n"
        + "0 Exit"
    )


def _kind_menu() -> str:
    lines = [f"{index + 1} {kind}" for index, kind in enumerate(KIND_MENU)]
    return "Choose the entity kind:\n" + "\n".join(lines) + "\n0 Back"


def _action_menu() -> str:
    lines = [f"{index + 1} {label}" for index, (_, label) in enumerate(ACTION_MENU)]
    return "What did the entity do?\n" + "\n".join(lines) + "\n0 Back"


def _commons_summary(connection, language: str = "en") -> str:
    totals = connection.execute(
        "SELECT COUNT(*) AS investments, COALESCE(SUM(amount_units),0) AS gross, "
        "COALESCE(SUM(commons_units),0) AS commons FROM beo_investments"
    ).fetchone()
    return (
        "Commons (local WIT)\n"
        f"Investments: {int(totals['investments'] or 0)}\n"
        f"Gross: {int(totals['gross'] or 0)} WIT\n"
        f"Commons: {int(totals['commons'] or 0)} WIT\n"
        "85/15 split. WIT is local accounting, not money."
    )


def _create_account(
    connection,
    *,
    phone_hash: str,
    display_name: str,
    entity_kind: str,
    pin: str,
) -> dict[str, Any]:
    existing_account = connection.execute(
        "SELECT * FROM ussd_accounts WHERE phone_digest=?", (phone_hash,)
    ).fetchone()
    if existing_account is not None:
        # Idempotent re-registration: never insert a duplicate phone_digest.
        return {
            "account_id": existing_account["id"],
            "beo_id": existing_account["beo_id"],
            "display_name": existing_account["display_name"],
            "short_code": existing_account["short_code"],
            "entity_id": None,
            "existing": True,
        }
    resolved_beo = beo.phone_beo_id(display_name, entity_kind, phone_hash)
    entity = beo.create_entity(
        connection,
        display_name=display_name,
        entity_kind=entity_kind,
        owner_user_id=None,
        visibility="public",
        location="",
        beo_id=resolved_beo,
    )
    profile = connection.execute(
        "SELECT beo_id FROM beo_profiles WHERE beo_id=?", (resolved_beo,)
    ).fetchone()
    if profile is None:
        at = utc_now()
        connection.execute(
            "INSERT INTO beo_profiles(beo_id,sequence,depth,coherence,love_score,"
            "negative_space,archetype,signal_type,brt_phase,moat_factor,moat_multiplier,"
            "action_count,funded_units,last_action_at,updated_at) "
            "VALUES(?,0,0,NULL,NULL,NULL,NULL,'SILENCE','NIGHT',0,1,0,0,NULL,?)",
            (resolved_beo, at),
        )
    salt, digest = _pin_record(pin)
    account_id = "ussd_acc_" + secrets.token_hex(12)
    short_code = _short_code(connection)
    at = utc_now()
    connection.execute(
        "INSERT INTO ussd_accounts(id,phone_digest,beo_id,display_name,entity_kind,"
        "pin_salt,pin_hash,short_code,status,failed_attempts,created_at,verified_at) "
        "VALUES(?,?,?,?,?,?,?,?,'active',0,?,?)",
        (
            account_id,
            phone_hash,
            resolved_beo,
            display_name,
            entity_kind,
            salt,
            digest,
            short_code,
            at,
            at,
        ),
    )
    akashic_store.append_entry(
        connection,
        beo_id=resolved_beo,
        kind="identity.created_ussd",
        payload={
            "entity_id": entity["id"],
            "display_name": display_name,
            "entity_kind": entity_kind,
            "short_code": short_code,
            "phone_digest": phone_hash,
            "channel": "ussd",
            "verified": False,
        },
        information_gain=0.2,
        entropy_cost=0.01,
        actor_id=None,
        is_public=True,
        occurred_at=at,
    )
    action_economy.rotate_genesis_snapshot(connection, resolved_beo, at)
    return {
        "account_id": account_id,
        "beo_id": resolved_beo,
        "display_name": display_name,
        "short_code": short_code,
        "entity_id": entity["id"],
    }


def _receipt(
    connection,
    *,
    account: dict[str, Any],
    session_id: str,
    action: str,
    beo_id: str,
    detail: dict[str, Any],
) -> dict[str, Any]:
    at = utc_now()
    receipt_id = "ussd_rcpt_" + secrets.token_hex(12)
    digest = akashic.payload_digest(
        {
            "account_id": account["id"],
            "session_id": session_id,
            "action": action,
            "beo_id": beo_id,
            "detail": detail,
            "created_at": at,
        }
    )
    connection.execute(
        "INSERT INTO ussd_receipts(id,account_id,session_id,action,beo_id,"
        "receipt_digest,detail_json,created_at) VALUES(?,?,?,?,?,?,?,?)",
        (
            receipt_id,
            account["id"],
            session_id,
            action,
            beo_id,
            digest,
            json.dumps(detail, sort_keys=True),
            at,
        ),
    )
    return {"id": receipt_id, "receipt_digest": digest, "created_at": at}


def _account_locked(account: dict[str, Any]) -> bool:
    return bool(account.get("locked_until") and float(account["locked_until"]) > time.time())


def handle(
    connection,
    *,
    phone: str,
    text: str = "",
    session_id: str | None = None,
    service_code: str = "*384*777#",
) -> dict[str, Any]:
    """Process one accumulated USSD request and return a gateway response."""
    phone_hash = phone_digest(phone)
    account = _account(connection, phone_hash)
    sid = _session_id(session_id)
    session = _load_session(connection, sid, phone_hash)
    created = session is None
    if created:
        session = {
            "id": sid,
            "state": "menu",
            "attempts": 0,
            "data": {},
        }
    if _account_locked(account or {}):
        return {
            "session_id": sid,
            "state": "locked",
            "end": True,
            "response": "END This account is locked. Contact the commons steward.",
            "account": _public_account(account),
        }
    steps = [part.strip() for part in str(text or "").split("*")]
    current = steps[-1] if steps else ""
    state = str(session["state"])
    data = dict(session.get("data") or {})
    attempts = int(session.get("attempts") or 0)
    end = False
    receipt = None
    response = ""

    if current == "" and state == "menu":
        response = "CON " + _menu(account)
        _save_session(connection, sid, phone_hash, "menu", data, attempts=attempts, created=created)
        return _result(sid, "menu", False, response, account, None)

    if attempts >= MAX_SESSION_ATTEMPTS:
        _delete_session(connection, sid)
        return _result(sid, "closed", True, "END Too many attempts. Dial again.", account, None)

    if state == "need_account":
        if current == "1":
            state = "create_name"
            response = "CON Enter the name of the person, group, place or living system."
        elif current == "0":
            end = True
            response = "END No BEO was created."
        else:
            response = "CON 1 Create a BEO\n0 Exit"
    elif state == "menu":
        if current == "1":
            state = "create_name"
            response = "CON Enter the name of the person, group, place or living system."
        elif current == "2":
            if account is None:
                state = "need_account"
                response = "CON A BEO is needed first.\n1 Create a BEO\n0 Exit"
            else:
                state = "report_pin"
                response = "CON Enter your 4-8 digit PIN to report an action."
        elif current == "3":
            if account is None:
                state = "need_account"
                response = "CON A BEO is needed first.\n1 Create a BEO\n0 Exit"
            else:
                response = "END " + _beo_view(connection, account["beo_id"], account)
                end = True
        elif current == "4":
            response = "END " + _commons_summary(connection)
            end = True
        elif current == "0":
            response = "END Thank you for witnessing."
            end = True
        else:
            attempts += 1
            response = "CON " + _menu(account)
    elif state == "create_name":
        name = " ".join(current.split())
        if len(name) < 2 or len(name) > 80:
            attempts += 1
            response = "CON Enter a name between 2 and 80 characters."
        else:
            data["display_name"] = name
            state = "create_kind"
            response = "CON " + _kind_menu()
    elif state == "create_kind":
        if current == "0":
            state = "menu"
            response = "CON " + _menu(account)
        elif current.isdigit() and 1 <= int(current) <= len(KIND_MENU):
            data["entity_kind"] = KIND_MENU[int(current) - 1]
            state = "create_pin"
            response = "CON Choose a 4-8 digit PIN. It protects reports from this phone."
        else:
            attempts += 1
            response = "CON " + _kind_menu()
    elif state == "create_pin":
        if re.fullmatch(r"\d{4,8}", current):
            data["pin"] = current
            state = "create_confirm"
            response = "CON Enter the same PIN again."
        else:
            attempts += 1
            response = "CON The PIN must be 4-8 digits."
    elif state == "create_confirm":
        if current == data.get("pin"):
            try:
                created_account = _create_account(
                    connection,
                    phone_hash=phone_hash,
                    display_name=data["display_name"],
                    entity_kind=data["entity_kind"],
                    pin=data["pin"],
                )
                delivery = _receipt(
                    connection,
                    account={"id": created_account["account_id"], "short_code": created_account["short_code"], "display_name": created_account["display_name"]},
                    session_id=sid,
                    action="beo.created",
                    beo_id=created_account["beo_id"],
                    detail={"short_code": created_account["short_code"], "entity_kind": data["entity_kind"]},
                )
                end = True
                response = (
                    "END BEO created.\n"
                    f"Name: {created_account['display_name']}\n"
                    f"Code: {created_account['short_code']}\n"
                    f"ID: {created_account['beo_id'][:18]}...\n"
                    "Dial again and choose 2 to report an action."
                )
                account = _account(connection, phone_hash)
                receipt = delivery
            except (ValueError, RuntimeError) as exc:
                attempts += 1
                response = "END Could not create the BEO: " + str(exc)[:120]
                end = True
        elif current == "0":
            state = "menu"
            response = "CON " + _menu(account)
        else:
            attempts += 1
            data.pop("pin", None)
            state = "create_pin"
            response = "CON The PINs did not match. Choose a 4-8 digit PIN."
    elif state == "report_pin":
        if account is None:
            state = "need_account"
            response = "CON A BEO is needed first.\n1 Create a BEO\n0 Exit"
        elif _pin_matches(current, account["pin_salt"], account["pin_hash"]):
            connection.execute(
                "UPDATE ussd_accounts SET failed_attempts=0 WHERE id=?", (account["id"],)
            )
            state = "report_type"
            response = "CON " + _action_menu()
        else:
            attempts += 1
            failed = int(account["failed_attempts"] or 0) + 1
            locked_until = time.time() + 900 if failed >= 5 else None
            connection.execute(
                "UPDATE ussd_accounts SET failed_attempts=?,locked_until=?,status=? WHERE id=?",
                (failed, locked_until, "locked" if locked_until else account["status"], account["id"]),
            )
            if locked_until:
                end = True
                response = "END Too many wrong PINs. This phone is locked for 15 minutes."
            else:
                response = f"CON Wrong PIN. {5 - failed} attempt(s) left."
    elif state == "report_type":
        if current == "0":
            state = "menu"
            response = "CON " + _menu(account)
        elif current.isdigit() and 1 <= int(current) <= len(ACTION_MENU):
            data["action_type"] = ACTION_MENU[int(current) - 1][0]
            state = "report_detail"
            response = "CON Describe the action in a few words (3-280 characters)."
        else:
            attempts += 1
            response = "CON " + _action_menu()
    elif state == "report_detail":
        detail = " ".join(current.split())
        if not 3 <= len(detail) <= 280:
            attempts += 1
            response = "CON Describe the action in 3-280 characters."
        else:
            action_type = data.get("action_type", "observe")
            label = dict(ACTION_MENU).get(action_type, action_type.title())
            record = action_economy.record_action(
                connection,
                beo_id=account["beo_id"],
                action_type=action_type,
                title=f"{label}: {detail[:80]}",
                detail=detail,
                actor_id=None,
                source="ussd",
                is_public=True,
            )
            receipt = _receipt(
                connection,
                account=account,
                session_id=sid,
                action=f"action.{action_type}",
                beo_id=account["beo_id"],
                detail={
                    "action_id": record["id"],
                    "coherence": record["coherence"],
                    "depth_delta": record["depth_delta"],
                    "signal_type": record["signal_type"],
                },
            )
            end = True
            response = (
                "END Action witnessed.\n"
                f"BEO: {record['beo_id'][:18]}...\n"
                f"Signal: {record['signal_type']}\n"
                f"Depth +{record['depth_delta']:.2f}\n"
                f"Receipt: {receipt['receipt_digest'][:12]}"
            )
    else:
        state = "menu"
        response = "CON " + _menu(account)

    if end:
        _delete_session(connection, sid)
    else:
        _save_session(connection, sid, phone_hash, state, data, attempts=attempts, created=created)
    return _result(sid, state, end, response, account, receipt)


def _public_account(account: dict[str, Any] | None) -> dict[str, Any] | None:
    if not account:
        return None
    return {
        "short_code": account["short_code"],
        "display_name": account["display_name"],
        "entity_kind": account["entity_kind"],
        "beo_id": account["beo_id"],
        "status": account["status"],
    }


def _result(
    session_id: str,
    state: str,
    end: bool,
    response: str,
    account: dict[str, Any] | None,
    receipt: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        "session_id": session_id,
        "state": state,
        "end": end,
        "response": response,
        "account": _public_account(account),
        "receipt": receipt,
        "notice": (
            "USSD is a live local simulator. A production short code requires a telecom "
            "operator, a public HTTPS callback, and provider credentials."
        ),
    }


def _beo_view(connection, beo_id: str, account: dict[str, Any] | None) -> str:
    profile = connection.execute(
        "SELECT depth,coherence,signal_type,action_count,archetype FROM beo_profiles "
        "WHERE beo_id=?",
        (beo_id,),
    ).fetchone()
    if profile is None:
        return "No BEO record is available yet."
    name = (account or {}).get("display_name", "BEO")
    return (
        f"{name}\n"
        f"Depth: {float(profile['depth'] or 0):.2f}\n"
        f"Coherence: {float(profile['coherence'] or 0):.2f}\n"
        f"Actions: {int(profile['action_count'] or 0)}\n"
        f"Signal: {profile['signal_type']}\n"
        f"Archetype: {profile['archetype'] or 'Awakening'}"
    )


def account_for_phone(connection, phone: str) -> dict[str, Any] | None:
    return _public_account(_account(connection, phone_digest(phone)))
