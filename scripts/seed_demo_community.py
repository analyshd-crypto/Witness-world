"""Populate the local Witness World with a demo community.

Creates local demo accounts (default 105), public profiles, witnessed actions,
public work records with photos and a short video, evidence, witnesses and
comments. All work records, media, actions, witnesses and comments go through
the same FastAPI routes the browser uses.

Demo accounts share one local demo password (printed by the script and listed
in README.md). They are local, fictional demo records, not verified people.
The script refuses to run twice (it checks for a sentinel demo account).

Usage:
    .venv/Scripts/python.exe scripts/seed_demo_community.py
    .venv/Scripts/python.exe scripts/seed_demo_community.py --accounts 105 --creations 130
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEMO_PASSWORD = "LocalDemoWitness2026!"
MEDIA_CACHE = ROOT / "data" / "demo_media"
SENTINEL_USERNAME = "amara.obi"


def load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        trimmed = line.strip()
        if not trimmed or trimmed.startswith("#") or "=" not in trimmed:
            continue
        key, value = trimmed.split("=", 1)
        if key.strip():
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env_file(ROOT / ".env")

from fastapi.testclient import TestClient  # noqa: E402
from backend import main as app_main  # noqa: E402
from backend.security import password_hash  # noqa: E402

FIRST_NAMES = [
    "Amara", "Tunde", "Zainab", "Kwame", "Aisha", "Chidi", "Nia", "Kofi",
    "Femi", "Halima", "Sipho", "Lerato", "Yusuf", "Mariam", "Obinna", "Adaeze",
    "Musa", "Grace", "Daniel", "Esther", "Ibrahim", "Fatima", "Samuel", "Ruth",
    "Peter", "Joy", "Emeka", "Ngozi", "Bello", "Sadia", "Kojo", "Efua",
    "Tariro", "Farai", "Neema", "Baraka", "Wanjiku", "Kamau", "Amina", "Juma",
]
LAST_NAMES = [
    "Obi", "Bello", "Mensah", "Adeyemi", "Nwosu", "Okafor", "Mwangi", "Otieno",
    "Diallo", "Traore", "Kone", "Banda", "Phiri", "Dlamini", "Nkosi", "Chanda",
    "Mutua", "Kariuki", "Eze", "Uche", "Sani", "Yakubu", "Asante", "Boateng",
    "Moyo", "Ncube", "Sesay", "Kamara",
]
CITIES = [
    "Nairobi, Kenya", "Lagos, Nigeria", "Kano, Nigeria", "Accra, Ghana",
    "Kampala, Uganda", "Kigali, Rwanda", "Dakar, Senegal", "Abidjan, Côte d'Ivoire",
    "Addis Ababa, Ethiopia", "Cape Town, South Africa", "Dar es Salaam, Tanzania",
    "Lusaka, Zambia", "Harare, Zimbabwe", "Maputo, Mozambique", "Freetown, Sierra Leone",
    "Monrovia, Liberia", "Bamako, Mali", "Ouagadougou, Burkina Faso", "Kumasi, Ghana",
    "Ibadan, Nigeria", "Mombasa, Kenya", "Gaborone, Botswana", "Windhoek, Namibia",
    "Kisumu, Kenya",
]

PROJECT_TEMPLATES = [
    {
        "title": "Rainwater harvesting at a school in {city}",
        "domain": "Water",
        "summary": "We fitted gutters and two storage tanks at a primary school in {city}. The first rain fill was recorded and the children now use the tap for handwashing. Next step: check the filter mesh every month.",
        "tags": ["rainwater", "school", "water storage"],
    },
    {
        "title": "Repairing a neighbourhood hand pump in {city}",
        "domain": "Water",
        "summary": "A small repair team replaced the worn seal and pump rod in {city}. We wrote down the parts and the time it took, so another group can repeat the repair. The pump has run cleanly for three weeks.",
        "tags": ["repair", "hand pump", "water"],
    },
    {
        "title": "Seed-sharing shelf at a market in {city}",
        "domain": "Food systems",
        "summary": "Farmers in {city} set up a free seed shelf with labelled jars for beans, sorghum and leafy greens. Each jar has a note on where the seed came from. The shelf now opens every Saturday morning.",
        "tags": ["seeds", "market", "food"],
    },
    {
        "title": "Solar dryer for fruit slices in {city}",
        "domain": "Food systems",
        "summary": "Our co-op in {city} built a small solar dryer from timber, mesh and glass. We tested two batches of mango and recorded drying times and spoilage. The second batch was faster and sweeter.",
        "tags": ["solar", "food preservation", "co-op"],
    },
    {
        "title": "Tree nursery along the river bank in {city}",
        "domain": "Living systems",
        "summary": "Neighbours in {city} raised 600 seedlings in reused tubes and planted them along a bare river bank. We keep a weekly watering rota and count how many seedlings survive each month.",
        "tags": ["trees", "river", "restoration"],
    },
    {
        "title": "Wetland clean-up and bird count in {city}",
        "domain": "Living systems",
        "summary": "A volunteer group in {city} cleared plastic from the edge of the wetland and counted birds at sunrise. The list and photos are shared so the next count can compare numbers.",
        "tags": ["wetland", "clean-up", "birds"],
    },
    {
        "title": "Saturday repair class for teenagers in {city}",
        "domain": "Learning",
        "summary": "We run a practical repair class in {city} with old radios, lamps and bicycles. Learners work in pairs and show each other the fault they found. All notes and safety steps are written down.",
        "tags": ["repair", "learning", "youth"],
    },
    {
        "title": "Open notes on local plant names in {city}",
        "domain": "Learning",
        "summary": "Elders and students in {city} collected local plant names, uses and seasons on index cards. The cards are being typed up with photos so the names are not lost between generations.",
        "tags": ["plants", "language", "notes"],
    },
    {
        "title": "Bicycle-powered water pump test in {city}",
        "domain": "Engineering",
        "summary": "A makers group in {city} adapted a bicycle to turn a small water pump. We recorded flow at three pedalling speeds and learned that the frame needs a stronger bracket. Details are open for advice.",
        "tags": ["bicycle", "pump", "prototype"],
    },
    {
        "title": "Phone-repair bench with shared tools in {city}",
        "domain": "Engineering",
        "summary": "Our bench in {city} has shared screwdrivers, a heat pad and a light. We log every repair, the fault and whether it worked. People are welcome to bring a phone and learn on their own device.",
        "tags": ["repair", "phones", "tools"],
    },
    {
        "title": "Mural made from bottle caps in {city}",
        "domain": "Art",
        "summary": "Children and adults in {city} collected bottle caps and arranged them into a large river mural on the community hall wall. The work took four weekends and every helper signed the back panel.",
        "tags": ["mural", "recycling", "art"],
    },
    {
        "title": "Neighbourhood tool library in {city}",
        "domain": "Community",
        "summary": "A tool library in {city} lends drills, ladders and gardening tools for a small returnable deposit. Borrowers sign a simple sheet and share tips in a notebook. Ten tools were repaired after first use.",
        "tags": ["tools", "sharing", "library"],
    },
    {
        "title": "Care circle for older neighbours in {city}",
        "domain": "Community",
        "summary": "A small circle in {city} organises weekly visits, shopping runs and phone check-ins for older neighbours. We keep the rota simple and always ask what each person wants. Fourteen households take part.",
        "tags": ["care", "neighbours", "rota"],
    },
    {
        "title": "Small solar charging kiosk in {city}",
        "domain": "Engineering",
        "summary": "A kiosk in {city} uses a 100 W solar panel to charge lights and phones on a pay-per-use basis. We record charging times and panel cleaning. The income pays for the next battery check.",
        "tags": ["solar", "charging", "micro-business"],
    },
    {
        "title": "Mapping footpaths after the rains in {city}",
        "domain": "Community",
        "summary": "After heavy rain in {city}, volunteers walked the footpaths and marked the places that turn into streams. The hand-drawn map is being shared with the district office to explain the drainage problem.",
        "tags": ["mapping", "drainage", "walking"],
    },
    {
        "title": "Beehives at the edge of the farm in {city}",
        "domain": "Living systems",
        "summary": "Two farmers in {city} hung beehives along a flowering hedge. We check the hives weekly and record bee activity and rainfall. The hedge has been left uncut to give the bees food.",
        "tags": ["bees", "farm", "pollination"],
    },
    {
        "title": "Community kitchen garden in {city}",
        "domain": "Food systems",
        "summary": "Families in {city} share a kitchen garden with beds for spinach, tomatoes and herbs. Each bed has a caretaker and a log of planting and harvest. Surplus produce goes to the weekly meal.",
        "tags": ["garden", "food", "harvest"],
    },
    {
        "title": "Clay-pot filter test log in {city}",
        "domain": "Water",
        "summary": "Our workshop in {city} tested clay-pot filters with local sand and charcoal. We logged fill times and clarity for five runs. Results show the filter works better after a day of settling.",
        "tags": ["filter", "clay", "water quality"],
    },
    {
        "title": "Open library box at a bus stop in {city}",
        "domain": "Learning",
        "summary": "A weatherproof box of books now stands at a bus stop in {city}. People can take a book or leave one for someone else. A small notebook tracks the titles and readers' short notes.",
        "tags": ["books", "sharing", "library"],
    },
    {
        "title": "Community water-quality walk in {city}",
        "domain": "Water",
        "summary": "A group in {city} walked along a stream and recorded colour, smell and nearby waste at six points. The notes and photos form a simple baseline that the community can repeat each season.",
        "tags": ["water quality", "walk", "baseline"],
    },
    {
        "title": "Solar reading lamp for a study room in {city}",
        "domain": "Learning",
        "summary": "We installed two rechargeable lamps in a shared study room in {city}. The room stays open until 20:30 and the lamp charge log shows how many evenings it works. Simple and easy to fix.",
        "tags": ["lamps", "study", "solar"],
    },
    {
        "title": "Mushroom-growing trial in {city}",
        "domain": "Food systems",
        "summary": "Our youth group in {city} tried growing oyster mushrooms on sawdust bags. We recorded humidity and the first harvest weight. The next run will add more shade and a better misting bottle.",
        "tags": ["mushrooms", "trial", "food"],
    },
    {
        "title": "Shared compost pit on a housing lane in {city}",
        "domain": "Community",
        "summary": "Eight households on one lane in {city} share a compost pit for leaves and kitchen scraps. We turn the pile twice a month and use the compost for a small pavement garden.",
        "tags": ["compost", "neighbours", "soil"],
    },
    {
        "title": "Voice recordings of local proverbs in {city}",
        "domain": "Art",
        "summary": "Students in {city} recorded proverbs shared by grandparents, with the speaker's permission and the meaning in two languages. The audio is being transcribed and stored on a community memory card.",
        "tags": ["oral history", "proverbs", "audio"],
    },
]

ACTION_TITLES = [
    ("build", "Fitted a new frame for the garden shelf"),
    ("document", "Wrote down the pump repair steps"),
    ("teach", "Showed two neighbours how to use the tool bench"),
    ("care", "Checked in on an older neighbour"),
    ("observe", "Logged rain and water levels this week"),
    ("repair", "Replaced a torn pump seal"),
    ("share", "Shared spare seedlings with a neighbour"),
    ("connect", "Introduced two groups working on water"),
    ("verify", "Checked the filter notes against the test log"),
    ("restore", "Cleared rubbish from the river path"),
    ("witness", "Recorded attention on a nearby community project"),
    ("governance", "Reviewed the shared tool lending rules"),
]

COMMENTS = [
    "This is a clear record. Thanks for sharing the details.",
    "Thanks for writing down the steps. Other groups can follow them.",
    "How did the group test it? The photos help a lot.",
    "We tried something similar nearby. The part about maintenance is useful.",
    "Great practical notes. Keep us posted on the next round.",
    "I like that the materials and lessons are listed openly.",
    "Useful to see the local knowledge included.",
    "The weekly rota idea is simple and easy to copy.",
    "Thanks for sharing both what worked and what was hard.",
    "Would love to see the results after a month.",
    "This gives me a good question to ask my own group.",
    "Clear and honest record. Witnessed.",
]

MEDIA_POOL: list[Path] = []


def _load_media_pool() -> None:
    images = sorted(MEDIA_CACHE.glob("community_*.jpg"))
    if not images:
        raise RuntimeError(
            f"No demo images in {MEDIA_CACHE}. Download community_*.jpg into it first."
        )
    MEDIA_POOL.extend(images)
    if not (MEDIA_CACHE / "demo_video.mp4").is_file():
        raise RuntimeError(f"Missing demo video at {MEDIA_CACHE / 'demo_video.mp4'}")


def _make_accounts(count: int) -> list[dict[str, str]]:
    accounts: list[dict[str, str]] = []
    seen_usernames: set[str] = set()
    index = 0
    while len(accounts) < count:
        first = FIRST_NAMES[index % len(FIRST_NAMES)]
        last = LAST_NAMES[(index // len(FIRST_NAMES) + index) % len(LAST_NAMES)]
        username = f"{first}.{last}".casefold()
        if username in seen_usernames:
            username = f"{username}.{index}"
        seen_usernames.add(username)
        city = CITIES[(index * 7) % len(CITIES)]
        accounts.append(
            {
                "username": username,
                "display_name": f"{first} {last}",
                "city": city,
                "index": str(index),
            }
        )
        index += 1
    return accounts


def _seed_users(accounts: list[dict[str, str]]) -> int:
    created = 0
    with app_main.db() as connection:
        existing = {
            row["username"].casefold()
            for row in connection.execute("SELECT username FROM users").fetchall()
        }
        missing = [account for account in accounts if account["username"].casefold() not in existing]
        if not missing:
            return 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            hashes = list(pool.map(lambda _: password_hash(DEMO_PASSWORD), missing))
        now = datetime.now(timezone.utc)
        for account, (salt, digest) in zip(missing, hashes):
            user_id = uuid.uuid4().hex
            created_at = (
                now - timedelta(days=1 + (int(account["index"]) % 38), hours=int(account["index"]) % 23)
            ).isoformat(timespec="microseconds")
            connection.execute(
                "INSERT INTO users(id,username,password_salt,password_hash,role,created_at,email,email_verified_at) "
                "VALUES(?,?,?,?,'member',?,NULL,NULL)",
                (user_id, account["username"], salt, digest, created_at),
            )
            _codes, records = app_main.generate_recovery_codes()
            app_main.store_recovery_codes(connection, user_id, records)
            profile_id = f"profile-{uuid.uuid4().hex}"
            profile_beo_id = app_main.make_beo_id(f"profile:{uuid.uuid4().hex}")
            connection.execute(
                "INSERT INTO entities(id,beo_id,display_name,entity_kind,location,visibility,owner_id,is_profile,created_at) "
                "VALUES(?,?,?,'Person',?,'public',?,1,?)",
                (profile_id, profile_beo_id, account["display_name"], account["city"], user_id, created_at),
            )
            raw, csrf = app_main.start_session(connection, user_id)
            app_main.audit(
                connection,
                user_id,
                "account.demo_seed",
                {"username": account["username"], "demo_community": True},
            )
            account.update(
                {
                    "user_id": user_id,
                    "profile_id": profile_id,
                    "beo_id": profile_beo_id,
                    "raw_session": raw,
                    "csrf": csrf,
                }
            )
            created += 1
    return created


def _auth_headers(account: dict[str, str]) -> dict[str, str]:
    return {
        "Origin": "http://testserver",
        "X-CSRF-Token": account["csrf"],
        "Cookie": f"trion_session={account['raw_session']}; trion_csrf={account['csrf']}",
    }


def _seed_actions(client: TestClient, accounts: list[dict[str, str]]) -> tuple[int, int]:
    ok = 0
    failed = 0
    for account in accounts:
        count = 4 + (int(account["index"]) % 3)
        for step in range(count):
            action_type, base_title = ACTION_TITLES[(int(account["index"]) + step * 3) % len(ACTION_TITLES)]
            city = account["city"]
            title = f"{base_title} in {city}"[:140]
            detail = (
                f"Recorded by {account['display_name']} as a local action in {city}. "
                "This demo action is part of the seeded community activity and is not a measured profile of a real person."
            )
            response = client.post(
                "/api/actions",
                json={
                    "action_type": action_type,
                    "title": title,
                    "detail": detail,
                    "is_public": True,
                },
                headers=_auth_headers(account),
            )
            if response.status_code == 201:
                ok += 1
            else:
                failed += 1
    return ok, failed


def _seed_creations_and_media(
    client: TestClient,
    accounts: list[dict[str, str]],
    creation_count: int,
) -> tuple[list[dict[str, str]], int, int, int, int]:
    creations: list[dict[str, str]] = []
    media_ok = 0
    evidence_ok = 0
    failed = 0
    video_indices = {3, 37, 71, 101}
    for index in range(creation_count):
        author = accounts[(index * 17) % len(accounts)]
        template = PROJECT_TEMPLATES[index % len(PROJECT_TEMPLATES)]
        city = author["city"]
        title = template["title"].format(city=city)
        summary = template["summary"].format(city=city, name=author["display_name"])
        response = client.post(
            "/api/creations",
            json={
                "title": title[:110],
                "creator": author["display_name"],
                "location": city,
                "domain": template["domain"],
                "entity_kind": "Person",
                "summary": summary[:2000],
                "tags": template["tags"][:8],
                "public": True,
            },
            headers=_auth_headers(author),
        )
        if response.status_code != 201:
            failed += 1
            continue
        created = response.json()
        creation_id = created["id"]
        creations.append({"id": creation_id, "author": author["username"], "title": title})

        if index in video_indices:
            media_bytes = (MEDIA_CACHE / "demo_video.mp4").read_bytes()
            media_name = "community-demo-video.mp4"
            media_mime = "video/mp4"
        else:
            image_path = MEDIA_POOL[index % len(MEDIA_POOL)]
            media_bytes = image_path.read_bytes()
            media_name = f"community-photo-{(index % len(MEDIA_POOL)) + 1:02d}.jpg"
            media_mime = "image/jpeg"
        uploaded = client.post(
            f"/api/creations/{creation_id}/media",
            files={"file": (media_name, media_bytes, media_mime)},
            headers=_auth_headers(author),
        )
        if uploaded.status_code == 201:
            media_ok += 1

        if index % 3 == 0:
            evidence = client.post(
                f"/api/creations/{creation_id}/evidence",
                json={
                    "evidence_type": "field_note",
                    "title": f"Field note from {city}",
                    "detail": (
                        f"A short field note recorded by {author['display_name']} while the group worked in {city}. "
                        "It lists the materials checked, the people who helped and the next step the group agreed on."
                    ),
                    "visibility": "public",
                },
                headers=_auth_headers(author),
            )
            if evidence.status_code == 201:
                evidence_ok += 1
    return creations, media_ok, evidence_ok, failed, len(video_indices)


def _seed_witnesses_and_comments(
    client: TestClient,
    accounts: list[dict[str, str]],
    creations: list[dict[str, str]],
    rng: random.Random,
) -> tuple[int, int, int, int]:
    account_by_username = {account["username"]: account for account in accounts}
    witness_ok = 0
    witness_failed = 0
    comment_ok = 0
    comment_failed = 0
    for index, creation in enumerate(creations):
        author = account_by_username[creation["author"]]
        others = [account for account in accounts if account["username"] != author["username"]]
        witness_count = 3 + (index % 4)
        witnesses = rng.sample(others, witness_count)
        notes = [
            "Recorded attention on this public record.",
            "Useful local work. Witnessed.",
            "Seen in the commons. Thanks for sharing.",
            "Witnessed. The steps are clear.",
        ]
        for witness in witnesses:
            response = client.post(
                f"/api/creations/{creation['id']}/witness",
                json={"note": notes[index % len(notes)]},
                headers=_auth_headers(witness),
            )
            if response.status_code == 201:
                witness_ok += 1
            else:
                witness_failed += 1

        comment_count = 2 + (index % 3)
        commenters = rng.sample(others, comment_count)
        for position, commenter in enumerate(commenters):
            text = COMMENTS[(index + position * 5) % len(COMMENTS)]
            response = client.post(
                f"/api/creations/{creation['id']}/comments",
                json={"body": text},
                headers=_auth_headers(commenter),
            )
            if response.status_code == 201:
                comment_ok += 1
            else:
                comment_failed += 1
    return witness_ok, witness_failed, comment_ok, comment_failed


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed a local Witness World demo community")
    parser.add_argument("--accounts", type=int, default=105)
    parser.add_argument("--creations", type=int, default=130)
    args = parser.parse_args()
    if args.accounts < 100:
        print("Refusing fewer than 100 demo accounts.", file=sys.stderr)
        return 2
    _load_media_pool()
    rng = random.Random(20261218)

    with app_main.db() as connection:
        existing = connection.execute(
            "SELECT username FROM users WHERE lower(username)=lower(?)", (SENTINEL_USERNAME,)
        ).fetchone()
    if existing is not None:
        print(f"Demo community already seeded ({SENTINEL_USERNAME} exists). Nothing to do.")
        return 0

    accounts = _make_accounts(args.accounts)
    print(f"Creating {len(accounts)} local demo accounts and profiles...", flush=True)
    created_users = _seed_users(accounts)
    print(f"Created {created_users} accounts.", flush=True)

    with TestClient(app_main.app) as client:
        print("Recording public actions for demo profiles...", flush=True)
        actions_ok, actions_failed = _seed_actions(client, accounts)
        print(f"Actions: {actions_ok} recorded, {actions_failed} failed.", flush=True)

        print(f"Creating {args.creations} public work records with photos/video and evidence...", flush=True)
        creations, media_ok, evidence_ok, creations_failed, videos = _seed_creations_and_media(
            client, accounts, args.creations
        )
        print(
            f"Creations: {len(creations)} created, {creations_failed} failed; "
            f"media uploaded: {media_ok}; evidence added: {evidence_ok}; video attachments planned: {videos}.",
            flush=True,
        )

        print("Recording witnesses and comments across the community...", flush=True)
        witness_ok, witness_failed, comment_ok, comment_failed = _seed_witnesses_and_comments(
            client, accounts, creations, rng
        )
        print(
            f"Witnesses: {witness_ok} recorded, {witness_failed} failed; "
            f"Comments: {comment_ok} recorded, {comment_failed} failed.",
            flush=True,
        )

        dashboard = client.get("/api/dashboard").json()
        print("Live dashboard network counts:", dashboard.get("network"), flush=True)

    print("", flush=True)
    print(f"Demo accounts: {len(accounts)} (password for all: {DEMO_PASSWORD})", flush=True)
    print("Example usernames:", ", ".join(account["username"] for account in accounts[:8]), flush=True)
    print("All demo records are local, fictional examples for UI evaluation.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
