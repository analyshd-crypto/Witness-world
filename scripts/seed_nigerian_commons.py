"""Add northern Nigerian commons works to the local demo community.

Creates local fictional northern Nigerian accounts and at least 500 public
work records about common problems in northern Nigeria: water, dry-season
farming, grain storage, solar power, clinics, schools, sanitation, grazing
corridors, roads, markets, craft work and local records. Every work has a
varied illustrative image or video, evidence on many records, witnesses and
comments. All activity goes through the same FastAPI routes the browser uses.

All accounts and records are local fictional demo data. Media is illustrative
(Picsum/Unsplash images and public sample clips) and is not evidence of real
events. Demo accounts share the local demo password printed at the end.

Usage:
    .venv/Scripts/python.exe scripts/seed_nigerian_commons.py
    .venv/Scripts/python.exe scripts/seed_nigerian_commons.py --works 520 --accounts 70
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
SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

DEMO_PASSWORD = "LocalDemoWitness2026!"
MEDIA_CACHE = ROOT / "data" / "demo_media"
SENTINEL_USERNAME = "hadiza.abubakar"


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
from fetch_demo_media import ensure_media  # noqa: E402

FIRST_NAMES = [
    "Hadiza", "Aisha", "Zainab", "Hauwa", "Fatima", "Maryam", "Amina", "Safiya",
    "Bilkisu", "Rahma", "Halima", "Jamila", "Ladi", "Talatu", "Maimuna", "Rukayya",
    "Khadija", "Sumayya", "Nafisa", "Asma'u", "Musa", "Ibrahim", "Abubakar", "Umar",
    "Usman", "Sani", "Bello", "Aliyu", "Suleiman", "Yakubu", "Idris", "Kabiru",
    "Nasiru", "Garba", "Shehu", "Adamu", "Isa", "Lawal", "Mohammed", "Abdullahi",
    "Bashir", "Danladi", "Emmanuel", "Danjuma", "Terseer", "Terwase", "Yusuf", "Auwal",
    "Sadiq", "Haruna", "Salihu", "Mubarak", "Nura", "Farouk", "Ismail", "Aminu",
    "Tijjani", "Sule", "Bala", "Dahiru", "Hassan", "Jibrin", "Kamilu", "Lukman",
    "Mansur", "Nasir", "Rabi", "Sa'adatu", "Ummi", "Yalwa", "Zulaihat", "Hajara",
]
LAST_NAMES = [
    "Abubakar", "Abdullahi", "Adamu", "Ahmad", "Aliyu", "Bala", "Bello", "Dahiru",
    "Garba", "Hassan", "Idris", "Isa", "Jibrin", "Kabir", "Kamilu", "Lawal",
    "Lukman", "Mansur", "Mohammed", "Musa", "Nasir", "Nura", "Salihu", "Sani",
    "Shehu", "Suleiman", "Umar", "Usman", "Yakubu", "Yusuf", "Danjuma", "Audu",
    "Oche", "Adaji", "Onoja", "Dogo", "Bature", "Gimba", "Saidu", "Waziri",
]

NORTH_CITIES = [
    ("Kano", "Kano State"), ("Kaduna", "Kaduna State"), ("Katsina", "Katsina State"),
    ("Sokoto", "Sokoto State"), ("Maiduguri", "Borno State"), ("Bauchi", "Bauchi State"),
    ("Gombe", "Gombe State"), ("Damaturu", "Yobe State"), ("Yola", "Adamawa State"),
    ("Jalingo", "Taraba State"), ("Lafia", "Nasarawa State"), ("Minna", "Niger State"),
    ("Jos", "Plateau State"), ("Zaria", "Kaduna State"), ("Birnin Kebbi", "Kebbi State"),
    ("Gusau", "Zamfara State"), ("Dutse", "Jigawa State"), ("Kontagora", "Niger State"),
    ("Azare", "Bauchi State"), ("Hadejia", "Jigawa State"), ("Potiskum", "Yobe State"),
    ("Bama", "Borno State"), ("Kafanchan", "Kaduna State"), ("Otukpo", "Benue State"),
    ("Lokoja", "Kogi State"), ("Abuja", "FCT"),
]

WARDS = [
    "Sabon Gari", "Tudun Wada", "Unguwar Rimi", "Unguwar Dodo", "Unguwar Shanu",
    "Unguwar Hausawa", "Unguwar Makera", "Unguwar Sarki", "Unguwar Liman", "Unguwar Dandali",
    "Unguwar Kasuwa", "Unguwar Masallaci", "Kasuwa", "Tsohon Kasuwa", "Kofar Mata",
    "Kofar Wambai", "Kofar Dukawiya", "Yakasai", "Gwammaja", "Dorayi",
    "Kurnar Asabe", "Zango", "Rijiyar Zaki", "Naibawa", "Panshekara",
    "Challawa", "Hotoro", "Bompai", "Hayin Banki", "Kabala",
    "Barnawa", "Malali", "Kawo", "Sabon Layi", "Low Cost",
    "Old Market", "New Layout", "Railway Quarter", "GRA", "Unguwar Fulani",
    "Unguwar Nupe", "Unguwar Kanuri", "Unguwar Gwari", "Unguwar Bassa", "Unguwar Kano",
    "Unguwar Daji", "Unguwar Kada", "Unguwar Kura", "Unguwar Sule", "Unguwar Tanko",
]

# (title with {place}, domain, summary with {place}, tags)
TEMPLATES: list[tuple[str, str, str, list[str]]] = [
    ("Repairing a community borehole in {place}", "Water",
     "The water committee in {place} replaced a worn pump seal and two cracked pipes at a shared borehole. They logged the parts, the cost and the hours worked so another ward can repeat the repair. The pump now runs for longer before the pressure drops.",
     ["borehole", "water", "repair", "water committee"]),
    ("Rainwater harvesting for a school in {place}", "Water",
     "Parents and teachers in {place} fixed gutters to two classroom roofs and connected them to storage tanks. The first rain was flushed to clear dust before the taps were opened. Children now use the water point for handwashing.",
     ["rainwater", "school", "tanks", "handwashing"]),
    ("Clearing a blocked drainage channel in {place}", "Water",
     "Neighbours in {place} cleared silt and plastic from the main drainage channel before the rains. The group marked the two places where the channel still narrows and agreed a cleaning rota. The work was recorded with photos and a simple sketch.",
     ["drainage", "flood", "sanitation", "community work"]),
    ("Dry-season irrigation channel in {place}", "Water",
     "Smallholder farmers in {place} repaired an earth channel that carries water from a shallow well to vegetable beds. They agreed a water rotation by plot and wrote the times on a board. The next task is to line the weakest section with local stone.",
     ["irrigation", "dry season", "farmers", "water"]),
    ("Water quality testing at wells in {place}", "Water",
     "Volunteers in {place} recorded colour, smell and clarity at six wells after heavy rain. They used a simple local test kit and wrote down the results with the date and place. The notes are a starting point for a repeat test next season.",
     ["water quality", "wells", "testing", "field notes"]),
    ("Solar-powered water point in {place}", "Water",
     "A solar pump in {place} now fills a raised tank for a cluster of homes. The users' group keeps a small maintenance fund and checks the panel and pipes each week. The record lists the battery settings and the contact for repairs.",
     ["solar", "water point", "pump", "maintenance"]),
    ("Handwashing station at a market in {place}", "Water",
     "Traders in {place} built three handwashing stations with buckets, taps and soap at the market entrances. The market association agreed a rota to refill them each morning. They also put a small sign showing how to use the station.",
     ["market", "handwashing", "soap", "public health"]),
    ("Repairing a culvert on the road to {place}", "Water",
     "After the last storm, residents in {place} cleared a blocked culvert and rebuilt its stone edge. They recorded where the water still runs across the road and shared the sketch with the ward office. The repair took three days of shared work.",
     ["culvert", "road", "erosion", "drainage"]),
    ("Grain storage crib for farmers in {place}", "Food systems",
     "A farmers' group in {place} built a raised grain crib with a roof and hermetic bags for maize and sorghum. They recorded moisture and losses for the first two weeks. The group now shares the crib between twelve households.",
     ["grain", "storage", "farmers", "post-harvest"]),
    ("Community seed bank in {place}", "Food systems",
     "Farmers in {place} set up a seed bank with labelled jars of millet, sorghum and cowpea. Each jar notes where the seed came from and the last planting date. Members borrow seed after harvest and return a portion to keep the bank going.",
     ["seed bank", "millet", "sorghum", "cowpea"]),
    ("Solar dryer for tomatoes and peppers in {place}", "Food systems",
     "A women's cooperative in {place} built a solar dryer from timber, mesh and glass. They tested two batches of tomatoes and peppers and wrote down drying times and spoilage. The second batch was faster and kept a better colour.",
     ["solar dryer", "tomatoes", "peppers", "cooperative"]),
    ("Dry-season vegetable garden for women in {place}", "Food systems",
     "A women's group in {place} cultivated a dry-season garden with beds for okra, spinach and tomatoes. Each bed has a caretaker and a watering day. The group records harvests and shares surplus with older neighbours.",
     ["garden", "dry season", "women", "vegetables"]),
    ("Aflatoxin awareness and drying rack in {place}", "Food systems",
     "Groundnut farmers in {place} built raised drying racks and sorted nuts on clean tarpaulin. A local extension worker showed how damp nuts can carry aflatoxin. The group now records drying days before storing the harvest.",
     ["groundnut", "aflatoxin", "drying", "food safety"]),
    ("Livestock water point and grazing plan in {place}", "Food systems",
     "Cattle keepers and crop farmers in {place} marked a shared water point and agreed a grazing corridor for the dry months. They drew the route on a simple map with the elders and the ward head. The plan will be reviewed at the next meeting.",
     ["livestock", "grazing", "water point", "dialogue"]),
    ("Millet and sorghum threshing floor in {place}", "Food systems",
     "A youth group in {place} prepared a shared threshing floor with a swept surface and tarpaulin. Farmers recorded losses before and after using the floor. The group charges a small fee that goes to roof repairs and brooms.",
     ["threshing", "millet", "sorghum", "youth"]),
    ("Fish pond for a youth group in {place}", "Food systems",
     "A youth group in {place} dug a small fish pond and stocked it with fingerlings from a nearby hatchery. They record feeding, water colour and losses each week. The first harvest is planned for the end of the rains.",
     ["fish pond", "youth", "food", "small business"]),
    ("Poultry vaccination and record book in {place}", "Food systems",
     "Poultry keepers in {place} agreed a simple record book for vaccinations, feed and sales. A local veterinary officer showed the team how to check the birds and keep the pen dry. The group meets every two weeks to compare notes.",
     ["poultry", "vaccination", "record book", "livestock"]),
    ("Date palm and moringa nursery in {place}", "Food systems",
     "A community nursery in {place} raised date palm and moringa seedlings in reused tubes. Volunteers count survival each month and water the beds on a rota. The first seedlings will be shared with schools and roadside plots.",
     ["nursery", "date palm", "moringa", "seedlings"]),
    ("Solar mini-grid for a market in {place}", "Engineering",
     "Stall owners in {place} connected a small solar mini-grid to lights and phone charging points. The committee records daily sales from charging and sets aside part for battery checks. The market now stays open later for evening trade.",
     ["solar", "mini-grid", "market", "electricity"]),
    ("Clean cooking stove demonstration in {place}", "Engineering",
     "A women's group in {place} tested a clay and metal stove that uses less firewood. They weighed firewood before and after the test and recorded smoke in the kitchen. The next step is to build five more stoves for the group.",
     ["cooking stove", "firewood", "smoke", "women"]),
    ("Solar cold room for tomato sellers in {place}", "Engineering",
     "Tomato sellers in {place} pooled funds for a small solar cold room near the market. They record crates in and out and spoilage each day. The cooperative keeps a simple fee book for maintenance.",
     ["solar", "cold room", "tomatoes", "market"]),
    ("Solar street lights on a school road in {place}", "Engineering",
     "Residents in {place} fitted four solar street lights on the path to a primary school. A small team checks the panels and records faults in a notebook. The lights make the morning walk to school easier during the harmattan.",
     ["street lights", "solar", "school", "safety"]),
    ("Phone charging and repair kiosk in {place}", "Engineering",
     "Young people in {place} opened a small solar charging and phone repair kiosk. They log every repair, the fault and whether it worked. The income pays for tools and a new charger.",
     ["repair", "phones", "solar", "youth"]),
    ("Fuel-efficient stove for a school kitchen in {place}", "Engineering",
     "A school in {place} replaced its open fire with a fuel-efficient stove built by a local welder. The cook records the bundles of firewood used each week. The school plans to compare the cost with the old stove next term.",
     ["school", "stove", "firewood", "kitchen"]),
    ("Solar power for a rural clinic in {place}", "Community",
     "A small clinic in {place} installed solar panels for lights and a vaccine fridge. The staff keep a daily temperature and power log. The clinic committee collects a small fund for the next battery check.",
     ["clinic", "solar", "vaccine fridge", "health"]),
    ("Maternal health transport fund in {place}", "Community",
     "A women's group in {place} set up a small transport fund for pregnant women who need urgent care. The fund pays for a tricycle trip to the clinic and is repaid slowly by the family. The group keeps the rota and the expenses in a notebook.",
     ["maternal health", "transport", "clinic", "fund"]),
    ("Community sanitation latrines in {place}", "Community",
     "Households in {place} built two shared latrines with slabs, walls and handwashing points. A cleaning rota is pinned beside each door. The group records how many families use the latrines and what repairs are needed.",
     ["sanitation", "latrines", "handwashing", "community"]),
    ("Waste collection and composting in {place}", "Community",
     "Traders and residents in {place} started a weekly waste collection for the market and nearby lanes. They separate plastic from food scraps and compost the scraps in a shared pit. The record lists the amount collected and where it went.",
     ["waste", "composting", "market", "sanitation"]),
    ("Malaria net follow-up in {place}", "Community",
     "Community health volunteers in {place} visited households to check insecticide-treated nets and record tears. They showed families how to repair small holes and when to seek care for fever. The team recorded the streets covered and the next visit date.",
     ["malaria", "bed nets", "health", "households"]),
    ("Cold chain for medicines in {place}", "Community",
     "A clinic in {place} set up a solar cold chain for medicines and recorded the temperature twice a day. Staff trained two volunteers to check the fridge and the backup battery. The record lists the gaps found during the first month.",
     ["clinic", "cold chain", "medicines", "solar"]),
    ("Girls' reading circle in {place}", "Learning",
     "A girls' reading circle in {place} meets twice a week in a safe room provided by the school. Mentors read with the girls in Hausa and English and record attendance. The group is collecting books for a small shelf.",
     ["girls", "reading", "school", "books"]),
    ("Teacher housing repair in {place}", "Learning",
     "Parents and teachers in {place} repaired the roof and windows of two teacher houses. They recorded the materials, the cost and the days worked. Keeping teachers close to the school has reduced late arrivals.",
     ["teacher housing", "school", "repair", "parents"]),
    ("Digital learning corner in {place}", "Learning",
     "A school in {place} set up a small digital learning corner with tablets, a solar charger and offline lessons. A teacher records which lessons are used and which tablets need repair. The corner opens after school for older learners.",
     ["digital learning", "tablets", "school", "solar"]),
    ("Adult literacy class in {place}", "Learning",
     "Adults in {place} started an evening literacy class in a classroom borrowed from the primary school. Learners practise reading in Hausa and English and keep a simple diary. The class records attendance and the topics for the next week.",
     ["adult literacy", "Hausa", "English", "evening class"]),
    ("Tailoring and solar repair skills in {place}", "Learning",
     "A skills centre in {place} runs short courses in tailoring and solar repair for young people. Apprentices record the tools they use and the faults they fix. The centre is saving for two more sewing machines.",
     ["skills", "tailoring", "solar repair", "youth"]),
    ("School garden and meal in {place}", "Learning",
     "Pupils and parents in {place} planted a school garden with spinach, okra and moringa. Each class waters one bed and records the harvest. The produce goes to the school meal on Fridays.",
     ["school garden", "meal", "parents", "pupils"]),
    ("Tree planting along a dusty road in {place}", "Living systems",
     "Neighbours in {place} planted 120 seedlings along a dusty road and agreed a watering rota. Each tree has a simple guard made from reused sticks. The group counts surviving seedlings every month.",
     ["trees", "road", "watering", "restoration"]),
    ("Sand dune stabilization with tree belts in {place}", "Living systems",
     "A community group in {place} planted grass and tree belts to slow moving sand near homes and farms. They recorded wind direction and the first survival count. The next step is to replace the seedlings that dried out.",
     ["sand dunes", "tree belt", "windbreak", "restoration"]),
    ("Flood early warning in {place}", "Living systems",
     "Residents in {place} set up a simple river gauge and a phone tree for flood warnings. A volunteer reads the gauge each morning and shares the level with the ward. The group recorded the two lowest paths that flood first.",
     ["flood", "early warning", "river gauge", "ward"]),
    ("Erosion control on a gully in {place}", "Living systems",
     "A group in {place} built small check dams and planted grass along a growing gully. They recorded the width before the work and after the first rains. The next task is to protect the upper edge with stones and trees.",
     ["erosion", "gully", "check dams", "soil"]),
    ("Heat shelter and shade trees at a market in {place}", "Living systems",
     "Traders in {place} built a simple shade shelter and planted trees beside a busy market lane. The shelter has benches and a water point. The record lists who cares for the trees and when they are watered.",
     ["heat", "shade", "market", "trees"]),
    ("Farmer-herder dialogue circle in {place}", "Community",
     "Crop farmers and cattle keepers in {place} met to discuss water, grazing and crop damage. They agreed to mark a corridor and share a water point in the dry season. The group keeps minutes and a list of the next meeting.",
     ["farmer-herder", "dialogue", "grazing", "water"]),
    ("Community land and boundary records in {place}", "Community",
     "Elders and young people in {place} drew a simple map of shared land and boundaries. They recorded the names of the plots and the agreed footpaths. The map is kept with the ward office for the next meeting.",
     ["land", "mapping", "elders", "records"]),
    ("Market sanitation and price board in {place}", "Community",
     "The market association in {place} started a cleaning rota and a daily price board for grain and vegetables. Prices are written in Hausa and English. The record notes the cleaning days and the prices for one week.",
     ["market", "sanitation", "price board", "trade"]),
    ("Women's cooperative grain mill in {place}", "Engineering",
     "A women's cooperative in {place} set up a small grain mill for millet and maize. Members record the grain milled, fees and spare parts. The mill cuts the distance women travel to grind grain.",
     ["grain mill", "women", "cooperative", "millet"]),
    ("Youth apprenticeship register in {place}", "Learning",
     "A youth group in {place} opened a register that matches apprentices with local tailors, welders and phone repairers. Mentors record the skills taught and the days attended. The group is looking for two more workshops.",
     ["apprenticeship", "youth", "skills", "register"]),
    ("Community radio listener club in {place}", "Learning",
     "A listener club in {place} meets weekly to discuss weather, market prices and health news from community radio. Members write down useful dates on a board. The club shares the notes with neighbours who missed the programme.",
     ["radio", "weather", "market prices", "listener club"]),
    ("Oral history of Hausa proverbs in {place}", "Art",
     "Students and elders in {place} recorded Hausa proverbs with the speaker's permission and the meaning in two languages. The recordings are being transcribed and stored on a memory card. The group plans a small public reading.",
     ["oral history", "proverbs", "Hausa", "audio"]),
    ("Indigo dyeing and craft archive in {place}", "Art",
     "Dyers in {place} documented indigo patterns, dye mixtures and cloth names with photos. They recorded the time each dye bath takes and the local materials used. The archive is meant to help young dyers learn the craft.",
     ["indigo", "dyeing", "craft", "Kano"]),
    ("Leatherwork and repair cooperative in {place}", "Community",
     "Leatherworkers in {place} formed a small cooperative to share tools and take repair orders together. They record orders, costs and training days. The group is building a simple price list for common repairs.",
     ["leatherwork", "cooperative", "repair", "craft"]),
    ("Community welcome and skills circle in {place}", "Community",
     "Neighbours in {place} started a welcome circle for families who moved to the area after displacement. The circle shares tailoring, literacy and cooking skills and records requests privately. The group asks each family what help they want first.",
     ["welcome", "displacement", "skills", "community"]),
    ("Neighbourhood lighting and watch rota in {place}", "Community",
     "Residents in {place} fitted two solar lights at a junction and agreed a simple evening watch rota. The rota is shared with the ward head and local police liaison. The group recorded the dark spots that still need light.",
     ["lighting", "safety", "watch", "solar"]),
    ("Road drainage and pedestrian path in {place}", "Water",
     "A community team in {place} dug a shallow drain and raised a walking path beside a busy road. They recorded the length, the stones used and the places that still collect water. The ward office was given a copy of the sketch.",
     ["road", "drainage", "walking", "ward"]),
    ("Community grain bank for the lean season in {place}", "Food systems",
     "Farmers in {place} set up a grain bank to store sorghum and millet for the lean season. Members borrow a small measure and repay after harvest with a small fee. The group keeps a ledger and a key holder rota.",
     ["grain bank", "lean season", "storage", "farmers"]),
    ("Solar borehole maintenance fund in {place}", "Water",
     "Users of a solar borehole in {place} agreed a small monthly maintenance fund. The committee recorded the opening balance, spare parts and the next service date. A notice beside the tap shows the fund balance.",
     ["borehole", "maintenance", "solar", "fund"]),
    ("School latrine repair in {place}", "Community",
     "Parents in {place} repaired the roof and doors of two school latrines and added handwashing water. Teachers recorded attendance before and after the repair. The group is keeping a simple cleaning rota for each class.",
     ["school", "latrines", "repair", "attendance"]),
    ("Solar borehole for a livestock route in {place}", "Water",
     "Cattle keepers and farmers in {place} installed a solar pump at a water point on a livestock route. They agreed opening hours and a cleaning rota for the trough. The record notes the water hours and the next repair check.",
     ["livestock", "solar", "borehole", "water point"]),
    ("Market cold storage for vegetables in {place}", "Food systems",
     "Vegetable sellers in {place} shared a small solar cold storage room for tomatoes, peppers and okra. They record the crates stored and the spoilage each week. The cooperative is saving for a second shelf and a spare fan.",
     ["cold storage", "vegetables", "market", "solar"]),
    ("Community library box in {place}", "Learning",
     "A weatherproof box of books now stands at a busy corner in {place}. People can take a book or leave one for someone else. A notebook records the titles and short notes from readers.",
     ["books", "library", "sharing", "reading"]),
    ("Rain gauge and weather diary in {place}", "Living systems",
     "Volunteers in {place} set up a simple rain gauge and keep a daily weather diary. Farmers use the notes to plan planting and dry-season watering. The readings are shared on a board at the weekly market.",
     ["rain gauge", "weather", "farmers", "diary"]),
    ("Community ambulance tricycle in {place}", "Community",
     "A community group in {place} bought a used tricycle to take people to the clinic at night. A rota lists the drivers and the phone numbers. The group records each trip and asks families to contribute only what they can.",
     ["transport", "clinic", "tricycle", "rota"]),
]

DETAILS = [
    "the materials bought locally and their prices",
    "the number of volunteers and the hours worked",
    "the faults found on the first inspection",
    "how much water or produce was saved in the first week",
    "the people who took on the maintenance rota",
    "the rainfall and temperature observed during the trial",
    "the spare parts needed for the next repair",
    "the feedback from women and older residents",
    "the transport cost and the distance to the market",
    "the training steps shown to new volunteers",
    "the places where the work still leaks or breaks",
    "the dates of the ward meetings and who attended",
    "the amount of waste collected and where it went",
    "the seedlings that survived after two weeks",
    "the questions raised by young people in the ward",
    "the grain moisture and storage losses before and after",
    "the fuel used before and after the change",
    "the queue times at the water point",
    "the gaps in the record that still need checking",
    "the local names for tools and materials",
]

NEXT_STEPS = [
    "repair the worn handle before the next rainy season",
    "agree a small monthly maintenance fund with the users",
    "repeat the test after four weeks and compare the notes",
    "train two more volunteers to keep the record going",
    "share the notes with the ward office and nearby groups",
    "check the spare parts list at the market",
    "add a second storage tank when funds allow",
    "put the rota on the school notice board",
    "test a stronger bracket on the frame",
    "review the grazing and water plan with both groups",
    "buy a cover for the stored grain",
    "print the price list in Hausa and English",
    "check the solar battery every month",
    "clear the drainage channel before the next storm",
    "keep a simple cash book for the group",
    "invite the local clinic to the next meeting",
    "measure the next batch and record the result",
    "plant shade trees around the waiting area",
    "ask elders to check the boundary notes",
    "publish a short update next month",
]

DETAILS_BY_DOMAIN = {
    "Water": [
        "the materials bought locally and their prices",
        "the number of volunteers and the hours worked",
        "the places where the channel still leaks or blocks",
        "the queue times at the water point",
        "the spare parts needed for the next repair",
        "the rainfall recorded during the trial",
        "the feedback from women and older residents",
        "the cleaning rota agreed by the users",
    ],
    "Food systems": [
        "the grain moisture and storage losses before and after",
        "the cost of transport and the distance to the market",
        "the number of households that joined the trial",
        "the seedlings that survived after two weeks",
        "the harvest weight and the price at the market",
        "the feed and water used each week",
        "the sorting steps shown to new members",
        "the feedback from women and older residents",
    ],
    "Engineering": [
        "the spare parts needed for the next repair",
        "the fuel used before and after the change",
        "the battery voltage and cleaning times",
        "the faults found on the first inspection",
        "the cost of the materials and who paid",
        "the queue times at the charging point",
        "the training steps shown to new volunteers",
        "the places where the frame still needs support",
    ],
    "Community": [
        "the number of volunteers and the hours worked",
        "the dates of the ward meetings and who attended",
        "the feedback from women and older residents",
        "the cost of transport and the distance to the clinic",
        "the cleaning rota agreed by the users",
        "the people who took on the maintenance rota",
        "the questions raised by young people in the ward",
        "the gaps in the record that still need checking",
    ],
    "Learning": [
        "the number of learners and the days attended",
        "the books and materials bought locally",
        "the training steps shown to new volunteers",
        "the questions raised by young people in the ward",
        "the feedback from parents and teachers",
        "the cost of the materials and who paid",
        "the gaps in the record that still need checking",
        "the local names for tools and materials",
    ],
    "Living systems": [
        "the seedlings that survived after two weeks",
        "the rainfall and temperature observed during the trial",
        "the amount of waste collected and where it went",
        "the places where the gully or dune still moves",
        "the number of volunteers and the hours worked",
        "the local names for plants and tools",
        "the dates of the watering rota",
        "the gaps in the record that still need checking",
    ],
    "Art": [
        "the local names for tools and materials",
        "the dates of the recording sessions and who attended",
        "the cost of the materials and who paid",
        "the feedback from elders and young people",
        "the patterns and dye mixtures recorded",
        "the gaps in the record that still need checking",
        "the people who took on the archive rota",
        "the questions raised by young people in the ward",
    ],
}

NEXT_STEPS_BY_DOMAIN = {
    "Water": [
        "repair the worn handle before the next rainy season",
        "agree a small monthly maintenance fund with the users",
        "repeat the water test after four weeks and compare the notes",
        "clear the drainage channel before the next storm",
        "check the spare parts list at the market",
        "add a second storage tank when funds allow",
        "put the cleaning rota beside the tap",
        "share the notes with the ward office and nearby groups",
    ],
    "Food systems": [
        "buy a cover for the stored grain",
        "measure the next batch and record the result",
        "test a stronger drying rack with local timber",
        "share the seed list with nearby farmers",
        "review the water rota for the dry season",
        "check the spare parts list at the market",
        "invite the local extension worker to the next meeting",
        "publish a short update after the next harvest",
    ],
    "Engineering": [
        "check the solar battery every month",
        "test a stronger bracket on the frame",
        "train two more volunteers to keep the repair log",
        "add a spare charger and a simple tool list",
        "compare the fuel cost with the old stove next term",
        "check the spare parts list at the market",
        "put the maintenance rota on the notice board",
        "review the wiring with a local technician",
    ],
    "Community": [
        "agree a small monthly maintenance fund with the users",
        "share the notes with the ward office and nearby groups",
        "invite the local clinic to the next meeting",
        "keep a simple cash book for the group",
        "review the cleaning rota with the market association",
        "ask elders to check the boundary notes",
        "train two more volunteers to keep the record going",
        "publish a short update next month",
    ],
    "Learning": [
        "train two more volunteers to keep the class going",
        "add a small shelf of books in Hausa and English",
        "put the class rota on the school notice board",
        "share the notes with nearby schools",
        "check the spare parts list for the tablets",
        "invite parents to the next reading day",
        "repeat the lesson after four weeks and compare notes",
        "publish a short update next month",
    ],
    "Living systems": [
        "replace the seedlings that dried out",
        "clear the drainage channel before the next storm",
        "check the rain gauge every morning",
        "plant shade trees around the waiting area",
        "review the watering rota with the volunteers",
        "share the notes with the ward office and nearby groups",
        "measure the next batch and record the result",
        "publish a short update next month",
    ],
    "Art": [
        "record two more sessions with elders",
        "print a short booklet in Hausa and English",
        "train two young people to keep the archive going",
        "share the notes with the local school",
        "check the spare parts for the recorder",
        "plan a small public reading",
        "ask elders to check the names and meanings",
        "publish a short update next month",
    ],
}

ACTION_TEMPLATES = [
    ("repair", "Repaired a hand pump in {place}", "Replaced a worn seal and wrote down the steps for the water committee in {place}."),
    ("observe", "Logged rainfall and well levels in {place}", "Recorded morning rainfall, well depth and the number of people using the water point in {place}."),
    ("document", "Wrote down the grain storage steps in {place}", "Checked the crib, the bags and the moisture notes with farmers in {place}."),
    ("teach", "Showed neighbours how to clean a solar panel in {place}", "Held a short practical session at the charging kiosk in {place}."),
    ("care", "Checked on an older neighbour after the harmattan wind in {place}", "Visited two households in {place} and helped fix a door and a water container."),
    ("build", "Fitted a new frame for a school garden bed in {place}", "Used local timber and mesh with parents and pupils in {place}."),
    ("restore", "Cleared plastic from a drainage channel in {place}", "Worked with the sanitation rota in {place} before the rains."),
    ("share", "Shared vegetable seedlings with a women's group in {place}", "Gave surplus okra and spinach seedlings from the nursery in {place}."),
    ("verify", "Checked the clinic cold-chain log in {place}", "Compared the morning and evening temperatures recorded at the clinic in {place}."),
    ("connect", "Introduced a grain mill cooperative to a repairer in {place}", "Connected the women's mill group with a local mechanic in {place}."),
    ("governance", "Reviewed the market cleaning rota in {place}", "Met traders and ward leaders to agree the cleaning days in {place}."),
    ("document", "Recorded market prices in {place}", "Wrote prices for millet, sorghum, tomatoes and peppers for the market board in {place}."),
    ("observe", "Counted surviving seedlings along the road in {place}", "Walked the planting line in {place} and counted the seedlings that need replacement."),
    ("repair", "Fixed a cracked water trough in {place}", "Repaired the trough at the livestock water point in {place} with the keepers."),
    ("teach", "Held a reading circle for girls in {place}", "Read a short story in Hausa and English with the girls' circle in {place}."),
    ("build", "Built raised drying racks for groundnuts in {place}", "Made two racks with local timber and mesh with farmers in {place}."),
    ("restore", "Planted grass on a small gully in {place}", "Placed stones and grass along the gully edge with neighbours in {place}."),
    ("share", "Shared spare books with the library box in {place}", "Added ten books and a notebook to the community box in {place}."),
    ("verify", "Checked the rainwater tank tap for leaks in {place}", "Inspected the gutters, first-flush and tap at the school in {place}."),
    ("connect", "Met cattle keepers and crop farmers in {place}", "Helped arrange a short dialogue on water and the grazing corridor in {place}."),
    ("care", "Delivered a food parcel to a displaced family in {place}", "Visited a family in {place} and recorded what they asked for next."),
    ("governance", "Updated the grain bank ledger in {place}", "Recorded loans and repayments for the lean-season grain bank in {place}."),
    ("observe", "Read the river gauge after rain in {place}", "Recorded the water level and warned the low streets in {place}."),
    ("repair", "Replaced a broken school latrine door in {place}", "Fixed the hinge and latch at the school latrine in {place}."),
    ("teach", "Demonstrated a clean cooking stove in {place}", "Showed a women's group how to use less firewood with the new stove in {place}."),
    ("document", "Sketched the road drainage in {place}", "Measured and sketched the blocked culvert and path in {place}."),
    ("build", "Helped build a solar dryer in {place}", "Cut timber and fitted mesh for the cooperative dryer in {place}."),
    ("restore", "Cleared silt from a culvert in {place}", "Shovelled sand and plastic from the culvert after the storm in {place}."),
    ("witness", "Visited a borehole repair in {place}", "Observed the repair and recorded attention in the commons for {place}."),
    ("share", "Posted the seed list on the market board in {place}", "Wrote the millet, sorghum and cowpea seed list for farmers in {place}."),
]

WITNESS_NOTES = [
    "Useful record from the ward. Witnessed.",
    "Clear steps and useful lessons. Witnessed.",
    "Seen in the commons. Thanks for the practical notes.",
    "Good to see the maintenance plan written down.",
    "Witnessed. The local materials list is helpful.",
    "This answers a question our group also had.",
    "Witnessed. Keep the update coming.",
    "The record is clear about what still needs work.",
    "Thanks for sharing the costs and the next step.",
    "Witnessed from another state. The method is easy to follow.",
    "I appreciate that the group named the gap openly.",
    "Useful for our own ward. Witnessed.",
    "Clear record. The photos help.",
    "Witnessed. The rota idea is simple to copy.",
    "Good local knowledge in this record.",
    "Witnessed. Hope the next test goes well.",
    "The notes on spare parts are helpful.",
    "Seen and witnessed. Thanks for writing it down.",
    "A practical record. Witnessed.",
    "This gives our group a good question to ask.",
]

COMMENTS = [
    "This is a clear record. Thanks for sharing the steps.",
    "The maintenance plan is the part many groups forget. Good to see it here.",
    "How did the group choose the site? The photos help.",
    "We have the same problem in our ward. The local materials list is useful.",
    "Thanks for naming what did not work yet.",
    "Did the group train new volunteers? That would help it last.",
    "The cost notes are helpful for planning.",
    "Good to see women and elders included in the meeting.",
    "Please post an update after the next rain.",
    "Useful to see the water point hours recorded.",
    "Clear and honest notes. Witnessed.",
    "The storage idea could work for our grain sellers.",
    "Thanks for sharing the local names for the tools.",
    "How long did the repair take?",
    "The solar battery check is a good habit.",
    "Would like to see the next batch result.",
    "This is a practical record for other wards.",
    "The drainage photos show the problem well.",
    "Good to see a simple cash book in the record.",
    "Thanks for keeping the notes in plain language.",
    "The school garden rota is easy to follow.",
    "Can the group share the price list they used?",
    "The seed bank labels are a good idea.",
    "Hope the seedlings survive the dry spell.",
    "The farmer-herder meeting note is useful.",
    "I appreciate the clear next step.",
    "The clinic power log is a helpful example.",
    "Good record. The rota can be copied.",
    "This is the kind of local detail that helps.",
    "Did the market committee agree to the cleaning rota?",
    "Thanks for recording the transport cost.",
    "The repair steps are written well enough to repeat.",
    "Nice to see the old and new methods compared.",
    "How many households joined the compost trial?",
    "The solar dryer results are encouraging.",
    "Please add a photo of the finished work.",
    "Witnessed and shared with our reading circle.",
    "Thanks for keeping the record public.",
    "The grain bank ledger is a good example.",
    "Hope the next ward meeting goes well.",
]

EVIDENCE_TYPES = ["field_note", "observation", "measurement", "design", "learning", "source"]
EVIDENCE_LABELS = {
    "field_note": "Field note",
    "observation": "Observation log",
    "measurement": "Measurement note",
    "design": "Design sketch note",
    "learning": "Learning note",
    "source": "Source list",
}

MEDIA_IMAGES: list[Path] = []
MEDIA_VIDEOS: list[Path] = []


def _load_media_pool() -> None:
    images = sorted(MEDIA_CACHE.glob("varied_*.jpg"))
    videos = sorted(MEDIA_CACHE.glob("video_*.mp4"))
    if len(images) < 100 or not videos:
        print("Fetching varied media first...", flush=True)
        ensure_media(300)
        images = sorted(MEDIA_CACHE.glob("varied_*.jpg"))
        videos = sorted(MEDIA_CACHE.glob("video_*.mp4"))
    if len(images) < 100:
        raise RuntimeError(f"Not enough varied images in {MEDIA_CACHE}. Run scripts/fetch_demo_media.py.")
    if not videos:
        raise RuntimeError(f"No demo videos in {MEDIA_CACHE}. Run scripts/fetch_demo_media.py.")
    MEDIA_IMAGES.extend(images)
    MEDIA_VIDEOS.extend(videos)


def _make_accounts(count: int, existing_usernames: set[str]) -> list[dict[str, str]]:
    accounts: list[dict[str, str]] = []
    seen = set(existing_usernames)
    index = 0
    while len(accounts) < count:
        first = FIRST_NAMES[index % len(FIRST_NAMES)]
        last = LAST_NAMES[(index // len(FIRST_NAMES) + index * 3) % len(LAST_NAMES)]
        base = f"{first}.{last}".casefold().replace("'", "")
        username = base
        suffix = 1
        while username in seen:
            username = f"{base}{suffix}"
            suffix += 1
        seen.add(username)
        city, state = NORTH_CITIES[index % len(NORTH_CITIES)]
        accounts.append(
            {
                "username": username,
                "display_name": f"{first} {last}",
                "city": city,
                "state": state,
                "location": f"{city}, {state}, Nigeria",
                "index": str(index),
            }
        )
        index += 1
    # Make the first account the fixed sentinel when it is available.
    if accounts and accounts[0]["username"] != SENTINEL_USERNAME and SENTINEL_USERNAME not in existing_usernames:
        accounts[0]["username"] = SENTINEL_USERNAME
    return accounts


def _seed_users(accounts: list[dict[str, str]]) -> int:
    created = 0
    with app_main.db() as connection:
        existing_rows: dict[str, dict] = {}
        for row in connection.execute(
            "SELECT u.id AS user_id,u.username,e.id AS profile_id,e.beo_id,e.display_name,e.location "
            "FROM users u LEFT JOIN entities e ON e.owner_id=u.id AND e.is_profile=1"
        ).fetchall():
            existing_rows.setdefault(row["username"].casefold(), dict(row))
        missing = [account for account in accounts if account["username"].casefold() not in existing_rows]
        with ThreadPoolExecutor(max_workers=2) as pool:
            hashes = list(pool.map(lambda _: password_hash(DEMO_PASSWORD), missing))
        now = datetime.now(timezone.utc)
        hash_by_username = {
            account["username"].casefold(): value for account, value in zip(missing, hashes)
        }
        for account in accounts:
            key = account["username"].casefold()
            if key in existing_rows:
                row = existing_rows[key]
                if row.get("user_id"):
                    raw, csrf = app_main.start_session(connection, row["user_id"])
                    account.update(
                        {
                            "user_id": row["user_id"],
                            "profile_id": row.get("profile_id"),
                            "beo_id": row.get("beo_id"),
                            "raw_session": raw,
                            "csrf": csrf,
                        }
                    )
                continue
            salt, digest = hash_by_username[key]
            user_id = uuid.uuid4().hex
            created_at = (
                now - timedelta(days=1 + (int(account["index"]) % 30), hours=int(account["index"]) % 23)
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
                (profile_id, profile_beo_id, account["display_name"], account["location"], user_id, created_at),
            )
            raw, csrf = app_main.start_session(connection, user_id)
            app_main.audit(
                connection,
                user_id,
                "account.demo_seed",
                {"username": account["username"], "demo_community": True, "region": "northern_nigeria"},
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
        index = int(account["index"])
        count = 6 + (index % 3)
        for step in range(count):
            action_type, title_template, detail_template = ACTION_TEMPLATES[
                (index * 5 + step * 7) % len(ACTION_TEMPLATES)
            ]
            place = f"{WARDS[(index * 3 + step * 5) % len(WARDS)]}, {account['city']}"
            title = title_template.format(place=place)[:140]
            detail = (
                f"{detail_template.format(place=place)} "
                f"Recorded by {account['display_name']} as a local fictional demo action."
            )[:5000]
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


def _add_evidence(
    client: TestClient,
    author: dict[str, str],
    creation_id: str,
    place: str,
    detail: str,
    next_step: str,
    index: int,
    slot: int,
) -> bool:
    evidence_type = EVIDENCE_TYPES[(index + slot) % len(EVIDENCE_TYPES)]
    label = EVIDENCE_LABELS[evidence_type]
    response = client.post(
        f"/api/creations/{creation_id}/evidence",
        json={
            "evidence_type": evidence_type,
            "title": f"{label} from {place}"[:140],
            "detail": (
                f"Recorded by {author['display_name']} for the local fictional demo record in {place}: "
                f"{detail}. Next step: {next_step}."
            )[:5000],
            "visibility": "public",
        },
        headers=_auth_headers(author),
    )
    return response.status_code == 201


def _seed_works(
    client: TestClient,
    accounts: list[dict[str, str]],
    works_count: int,
) -> tuple[list[dict[str, str]], dict[str, int]]:
    counts = {
        "creations": 0,
        "creation_failed": 0,
        "media_ok": 0,
        "media_failed": 0,
        "evidence_ok": 0,
        "evidence_failed": 0,
        "videos": 0,
    }
    accounts_by_city: dict[str, list[dict[str, str]]] = {}
    for account in accounts:
        accounts_by_city.setdefault(account["city"], []).append(account)
    city_counters: dict[str, int] = {}

    places = [(ward, city, state) for city, state in NORTH_CITIES for ward in WARDS]
    combos = [(template_index, place) for template_index in range(len(TEMPLATES)) for place in places]
    random.Random(20261219).shuffle(combos)
    selected = combos[:works_count]

    creations: list[dict[str, str]] = []
    for index, (template_index, (ward, city, state)) in enumerate(selected):
        template = TEMPLATES[template_index]
        city_accounts = accounts_by_city[city]
        author = city_accounts[city_counters.get(city, 0) % len(city_accounts)]
        city_counters[city] = city_counters.get(city, 0) + 1
        place = f"{ward}, {city}"
        location = f"{ward}, {city}, {state}, Nigeria"[:80]
        title = template[0].format(place=place)[:110]
        domain_details = DETAILS_BY_DOMAIN.get(template[1], DETAILS)
        domain_next_steps = NEXT_STEPS_BY_DOMAIN.get(template[1], NEXT_STEPS)
        detail = domain_details[(index * 7 + template_index) % len(domain_details)]
        next_step = domain_next_steps[(index * 11 + template_index * 3) % len(domain_next_steps)]
        summary = (
            f"{template[2].format(place=place)} The record notes {detail}. Next step: {next_step}."
        )[:2000]
        tags = list(dict.fromkeys([*template[3], "nigeria", "northern nigeria"]))[:8]
        response = client.post(
            "/api/creations",
            json={
                "title": title,
                "creator": author["display_name"],
                "location": location,
                "domain": template[1],
                "entity_kind": "Person",
                "summary": summary,
                "tags": tags,
                "public": True,
            },
            headers=_auth_headers(author),
        )
        if response.status_code != 201:
            counts["creation_failed"] += 1
            if counts["creation_failed"] <= 5:
                print(f"Creation failed ({response.status_code}): {response.text[:200]}", flush=True)
            continue
        created = response.json()
        creation_id = created["id"]
        counts["creations"] += 1
        creations.append(
            {
                "id": creation_id,
                "author": author["username"],
                "title": title,
                "place": place,
                "city": city,
            }
        )

        if index % 20 == 13:
            video_index = (index // 20) % len(MEDIA_VIDEOS)
            video_path = MEDIA_VIDEOS[video_index]
            uploaded = client.post(
                f"/api/creations/{creation_id}/media",
                files={
                    "file": (
                        f"northern-commons-video-{video_index + 1:02d}.mp4",
                        video_path.read_bytes(),
                        "video/mp4",
                    )
                },
                headers=_auth_headers(author),
            )
            if uploaded.status_code == 201:
                counts["media_ok"] += 1
                counts["videos"] += 1
            else:
                counts["media_failed"] += 1
        else:
            image_index = (index * 53 + 7) % len(MEDIA_IMAGES)
            image_path = MEDIA_IMAGES[image_index]
            uploaded = client.post(
                f"/api/creations/{creation_id}/media",
                files={
                    "file": (
                        f"northern-commons-photo-{image_index + 1:03d}.jpg",
                        image_path.read_bytes(),
                        "image/jpeg",
                    )
                },
                headers=_auth_headers(author),
            )
            if uploaded.status_code == 201:
                counts["media_ok"] += 1
            else:
                counts["media_failed"] += 1
            if index % 7 == 0:
                second_index = (image_index + 97) % len(MEDIA_IMAGES)
                second_path = MEDIA_IMAGES[second_index]
                second = client.post(
                    f"/api/creations/{creation_id}/media",
                    files={
                        "file": (
                            f"northern-commons-photo-{second_index + 1:03d}-b.jpg",
                            second_path.read_bytes(),
                            "image/jpeg",
                        )
                    },
                    headers=_auth_headers(author),
                )
                if second.status_code == 201:
                    counts["media_ok"] += 1
                else:
                    counts["media_failed"] += 1

        if index % 2 == 0:
            if _add_evidence(client, author, creation_id, place, detail, next_step, index, 0):
                counts["evidence_ok"] += 1
            else:
                counts["evidence_failed"] += 1
        if index % 5 == 0:
            if _add_evidence(client, author, creation_id, place, detail, next_step, index, 1):
                counts["evidence_ok"] += 1
            else:
                counts["evidence_failed"] += 1

        if (index + 1) % 50 == 0:
            print(
                f"  works {index + 1}/{len(selected)}: creations {counts['creations']}, "
                f"media {counts['media_ok']}, evidence {counts['evidence_ok']}",
                flush=True,
            )
    return creations, counts


def _seed_interactions(
    client: TestClient,
    accounts: list[dict[str, str]],
    creations: list[dict[str, str]],
    rng: random.Random,
) -> dict[str, int]:
    account_by_username = {account["username"]: account for account in accounts}
    counts = {"witness_ok": 0, "witness_failed": 0, "comment_ok": 0, "comment_failed": 0}
    for index, creation in enumerate(creations):
        author = account_by_username[creation["author"]]
        others = [account for account in accounts if account["username"] != author["username"]]
        witness_count = 3 + (index % 2)
        witnesses = rng.sample(others, witness_count)
        for position, witness in enumerate(witnesses):
            note = WITNESS_NOTES[(index * 3 + position * 5) % len(WITNESS_NOTES)]
            response = client.post(
                f"/api/creations/{creation['id']}/witness",
                json={"note": note},
                headers=_auth_headers(witness),
            )
            if response.status_code == 201:
                counts["witness_ok"] += 1
            else:
                counts["witness_failed"] += 1

        comment_count = 2 + (index % 2)
        commenters = rng.sample(others, comment_count)
        for position, commenter in enumerate(commenters):
            text = COMMENTS[(index * 5 + position * 7) % len(COMMENTS)]
            response = client.post(
                f"/api/creations/{creation['id']}/comments",
                json={"body": text},
                headers=_auth_headers(commenter),
            )
            if response.status_code == 201:
                counts["comment_ok"] += 1
            else:
                counts["comment_failed"] += 1

        if (index + 1) % 50 == 0:
            print(
                f"  interactions {index + 1}/{len(creations)}: witnesses {counts['witness_ok']}, "
                f"comments {counts['comment_ok']}",
                flush=True,
            )
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed northern Nigerian commons demo works")
    parser.add_argument("--works", type=int, default=520)
    parser.add_argument("--accounts", type=int, default=70)
    args = parser.parse_args()
    if args.works < 500:
        print("Refusing fewer than 500 northern commons works.", file=sys.stderr)
        return 2
    if args.accounts < 40:
        print("Refusing fewer than 40 northern demo accounts.", file=sys.stderr)
        return 2
    _load_media_pool()
    rng = random.Random(20261219)

    with app_main.db() as connection:
        existing = connection.execute(
            "SELECT username FROM users WHERE lower(username)=lower(?)", (SENTINEL_USERNAME,)
        ).fetchone()
        if existing is not None:
            print(f"Northern commons already seeded ({SENTINEL_USERNAME} exists). Nothing to do.")
            return 0
        existing_usernames = {
            row["username"].casefold() for row in connection.execute("SELECT username FROM users").fetchall()
        }

    accounts = _make_accounts(args.accounts, existing_usernames)
    print(f"Creating {len(accounts)} northern Nigerian demo accounts and profiles...", flush=True)
    created_users = _seed_users(accounts)
    print(f"Created {created_users} accounts.", flush=True)

    with TestClient(app_main.app) as client:
        print("Recording varied northern commons actions...", flush=True)
        actions_ok, actions_failed = _seed_actions(client, accounts)
        print(f"Actions: {actions_ok} recorded, {actions_failed} failed.", flush=True)

        print(f"Creating {args.works} northern commons works with varied media and evidence...", flush=True)
        creations, counts = _seed_works(client, accounts, args.works)
        print(
            f"Works: {counts['creations']} created, {counts['creation_failed']} failed; "
            f"media uploaded: {counts['media_ok']} (videos {counts['videos']}), failed: {counts['media_failed']}; "
            f"evidence added: {counts['evidence_ok']}, failed: {counts['evidence_failed']}.",
            flush=True,
        )

        print("Recording varied witnesses and comments across the northern commons...", flush=True)
        interaction_counts = _seed_interactions(client, accounts, creations, rng)
        print(
            f"Witnesses: {interaction_counts['witness_ok']} recorded, "
            f"{interaction_counts['witness_failed']} failed; "
            f"Comments: {interaction_counts['comment_ok']} recorded, "
            f"{interaction_counts['comment_failed']} failed.",
            flush=True,
        )

        dashboard = client.get("/api/dashboard").json()
        print("Live dashboard network counts:", dashboard.get("network"), flush=True)

    print("", flush=True)
    print(f"Northern demo accounts: {len(accounts)} (password for all: {DEMO_PASSWORD})", flush=True)
    print("Example usernames:", ", ".join(account["username"] for account in accounts[:8]), flush=True)
    print("All records are local, fictional demo data for UI evaluation.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())