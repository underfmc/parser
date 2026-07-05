#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Скрипт для сбора организаций вокруг конкретного дома в Тюмени.
Источники: 2GIS API (требует ключа) или OpenStreetMap (бесплатно).
Категории подобраны под задачу оценки района для покупки квартиры.
"""

import requests
import pandas as pd
import folium
from folium.plugins import MarkerCluster
from geopy.geocoders import Nominatim
from math import radians, cos, sin, asin, sqrt
import time
import sys
from typing import List, Dict, Optional

# ========================== НАСТРОЙКИ ==========================

# Адрес дома в Тюмени (пример: "Тюмень, ул. Республики, 1")
ADDRESS = "Тюмень, ул. Максима Горького, 42А"

# Радиус поиска в метрах (пешая доступность)
RADIUS_METERS = 1000

# Источник данных: "osm" (OpenStreetMap, работает сразу) или "2gis" (нужен ключ)
SOURCE = "osm"

# API-ключ 2GIS (получить бесплатно: https://dev.2gis.com/)
# Для демо-ключа есть ограничения: page_size до 10, page до 5 (всего до 50 объектов на категорию)
API_KEY_2GIS = ""

# Задержка между запросами (чтобы не забанили)
DELAY_SECONDS = 1.5

# ======================== КАТЕГОРИИ ============================
# Структура: { "Название для отчёта": { теги OSM } }
# Для 2GIS используются русские поисковые запросы (ключ 2gis_query)

CATEGORIES = {
    "Супермаркеты и продукты": {
        "osm_tags": {"shop": ["supermarket", "convenience", "mall", "department_store", "greengrocer", "butcher"], "amenity": ["marketplace"]},
        "2gis_query": "супермаркет",
        "color": "green",
        "icon": "shopping-cart"
    },
    "Школы": {
        "osm_tags": {"amenity": ["school"]},
        "2gis_query": "школа",
        "color": "blue",
        "icon": "graduation-cap"
    },
    "ВУЗы и колледжи": {
        "osm_tags": {"amenity": ["university", "college"]},
        "2gis_query": "университет",
        "color": "darkblue",
        "icon": "education"
    },
    "Детские сады": {
        "osm_tags": {"amenity": ["kindergarten"]},
        "2gis_query": "детский сад",
        "color": "cadetblue",
        "icon": "child"
    },
    "Медицина (больницы/поликлиники)": {
        "osm_tags": {"amenity": ["hospital", "clinic", "doctors", "dentist"]},
        "2gis_query": "поликлиника",
        "color": "red",
        "icon": "plus-sign"
    },
    "Аптеки": {
        "osm_tags": {"amenity": ["pharmacy"]},
        "2gis_query": "аптека",
        "color": "pink",
        "icon": "medkit"
    },
    "Почта и ПВЗ": {
        "osm_tags": {"amenity": ["post_office", "parcel_locker"]},
        "2gis_query": "почта",
        "color": "orange",
        "icon": "envelope"
    },
    "Банки и банкоматы": {
        "osm_tags": {"amenity": ["bank", "atm"]},
        "2gis_query": "банк",
        "color": "lightblue",
        "icon": "usd"
    },
    "Транспорт (остановки, ж/д, автовокзалы)": {
        "osm_tags": {"amenity": ["bus_station"], "railway": ["station", "halt"], "highway": ["bus_stop"]},
        "2gis_query": "автобусная остановка",
        "color": "purple",
        "icon": "map-marker"
    },
    "Фитнес и спорт": {
        "osm_tags": {"leisure": ["fitness_centre", "sports_centre", "swimming_pool", "stadium"]},
        "2gis_query": "фитнес клуб",
        "color": "darkred",
        "icon": "heart"
    },
    "Парки и скверы": {
        "osm_tags": {"leisure": ["park", "garden", "recreation_ground"]},
        "2gis_query": "парк",
        "color": "darkgreen",
        "icon": "tree-conifer"
    },
    "Кафе и рестораны": {
        "osm_tags": {"amenity": ["restaurant", "cafe", "fast_food", "food_court"]},
        "2gis_query": "кафе",
        "color": "beige",
        "icon": "cutlery"
    },
    "АЗС": {
        "osm_tags": {"amenity": ["fuel"]},
        "2gis_query": "азс",
        "color": "black",
        "icon": "oil"
    },
}

# ======================== ФУНКЦИИ ==============================

def haversine(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Расстояние между двумя точками в метрах."""
    lon1, lat1, lon2, lat2 = map(radians, [lon1, lat1, lon2, lat2])
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 2 * 6371000 * asin(sqrt(a))  # метры


def geocode_address(address: str) -> Optional[tuple]:
    """Получить (широта, долгота) по адресу через Nominatim (OSM)."""
    print(f"[GEO] Геокодируем адрес: {address}")
    geolocator = Nominatim(user_agent="tyumen_poi_parser/1.0")
    location = geolocator.geocode(address)
    if not location:
        print("[ERROR] Адрес не найден. Проверьте правильность написания.")
        sys.exit(1)
    print(f"[GEO] Найдено: {location.latitude}, {location.longitude} — {location.address}")
    return location.latitude, location.longitude


OVERPASS_URL = "https://overpass-api.de/api/interpreter"


def overpass_request(query: str, retries: int = 3) -> Optional[dict]:
    """Отправка запроса к Overpass API с retry."""
    headers = {
        "Accept": "application/json",
        "User-Agent": "tyumen_poi_parser/1.0 (contact@example.com)"
    }
    last_error = None
    for attempt in range(retries):
        try:
            resp = requests.post(OVERPASS_URL, data={"data": query}, headers=headers, timeout=45)
            if resp.status_code in (429, 406, 504):
                print(f"[WARN] Overpass {resp.status_code}, ждём 3 сек...")
                time.sleep(3)
                continue
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            last_error = e
            time.sleep(2)
    print(f"[WARN] Overpass недоступен: {last_error}")
    return None


def fetch_osm_category(lat: float, lon: float, radius: int, cat_name: str, cat_config: dict) -> List[Dict]:
    """Запрос к Overpass API для одной категории."""
    print(f"[OSM] Запрос категории: {cat_name} ...", flush=True)
    tags = cat_config["osm_tags"]

    parts = []
    for key, values in tags.items():
        for val in values:
            parts.append(f'  node["{key}"="{val}"](around:{radius},{lat},{lon});')
            parts.append(f'  way["{key}"="{val}"](around:{radius},{lat},{lon});')
            parts.append(f'  relation["{key}"="{val}"](around:{radius},{lat},{lon});')

    query = f"""
    [out:json][timeout:30];
    (
    {chr(10).join(parts)}
    );
    out center;
    """

    data = overpass_request(query)
    if data is None:
        return []

    seen = set()
    results = []
    for elem in data.get("elements", []):
        el_type = elem.get("type")
        tags_data = elem.get("tags", {})

        if el_type == "node":
            el_lat, el_lon = elem.get("lat"), elem.get("lon")
        elif "center" in elem:
            el_lat, el_lon = elem["center"].get("lat"), elem["center"].get("lon")
        else:
            continue

        if el_lat is None or el_lon is None:
            continue

        name = tags_data.get("name", tags_data.get("brand", "Без названия"))
        uid = (round(el_lat, 5), round(el_lon, 5), name)
        if uid in seen:
            continue
        seen.add(uid)

        address_parts = []
        for k in ["addr:street", "addr:housenumber"]:
            if k in tags_data:
                address_parts.append(tags_data[k])
        address = ", ".join(address_parts) if address_parts else ""

        distance = haversine(lon, lat, el_lon, el_lat)

        results.append({
            "category": cat_name,
            "name": name,
            "address": address,
            "lat": el_lat,
            "lon": el_lon,
            "distance_m": round(distance),
            "source": "OSM"
        })

    print(f"[OSM] {cat_name}: найдено {len(results)} объектов")
    return results


def fetch_2gis_category(lat: float, lon: float, radius: int, cat_name: str, cat_config: dict, api_key: str) -> List[Dict]:
    """Запрос к 2GIS Places API v3.0 для одной категории."""
    url = "https://catalog.api.2gis.com/3.0/items"
    query = cat_config["2gis_query"]
    results = []

    # Демо-ключ ограничен: page_size <= 10, page <= 5 (макс 50 результатов)
    for page in range(1, 6):
        params = {
            "q": query,
            "point": f"{lon},{lat}",
            "radius": radius,
            "sort": "distance",
            "sort_point": f"{lon},{lat}",
            "page": page,
            "page_size": 10,
            "key": api_key,
            "fields": "items.point,items.address,items.rubrics,items.schedule,items.rating,items.contact_groups,items.distance"
        }
        try:
            resp = requests.get(url, params=params, timeout=20)
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            print(f"[WARN] Ошибка 2GIS для '{cat_name}' (стр. {page}): {e}")
            break

        items = data.get("result", {}).get("items", [])
        if not items:
            break

        for item in items:
            point = item.get("point", {})
            el_lat = point.get("lat")
            el_lon = point.get("lon")
            if el_lat is None or el_lon is None:
                continue

            name = item.get("name", "Без названия")
            address = item.get("address_name", "")
            distance = item.get("distance", {}).get("value", haversine(lon, lat, el_lon, el_lat))

            results.append({
                "category": cat_name,
                "name": name,
                "address": address,
                "lat": el_lat,
                "lon": el_lon,
                "distance_m": round(distance),
                "source": "2GIS"
            })

        if len(items) < 10:
            break
        time.sleep(DELAY_SECONDS)

    print(f"[2GIS] {cat_name}: найдено {len(results)} объектов")
    return results


def build_map(home_lat: float, home_lon: float, df: pd.DataFrame, filename: str = "map.html"):
    """Строит интерактивную карту с маркерами."""
    m = folium.Map(location=[home_lat, home_lon], zoom_start=14, tiles="OpenStreetMap")

    # Маркер дома
    folium.Marker(
        [home_lat, home_lon],
        popup=f"<b>Дом</b><br>{ADDRESS}",
        icon=folium.Icon(color="darkblue", icon="home", prefix="glyphicon")
    ).add_to(m)

    # Кластер для организаций
    marker_cluster = MarkerCluster(name="Все организации").add_to(m)

    for _, row in df.iterrows():
        cat = row["category"]
        config = CATEGORIES.get(cat, {})
        color = config.get("color", "gray")
        icon = config.get("icon", "info-sign")

        popup_html = f"""
        <b>{row['name']}</b><br>
        <i>{cat}</i><br>
        Адрес: {row['address']}<br>
        Расстояние: {row['distance_m']} м<br>
        Источник: {row['source']}
        """

        folium.Marker(
            [row["lat"], row["lon"]],
            popup=folium.Popup(popup_html, max_width=300),
            icon=folium.Icon(color=color, icon=icon, prefix="glyphicon")
        ).add_to(marker_cluster)

    # Слой с кругом радиуса
    folium.Circle(
        [home_lat, home_lon],
        radius=RADIUS_METERS,
        popup="Радиус поиска",
        color="blue",
        fill=True,
        fill_opacity=0.1
    ).add_to(m)

    folium.LayerControl().add_to(m)
    m.save(filename)
    print(f"[MAP] Карта сохранена: {filename}")


# ========================== MAIN ===============================

def main():
    print("=" * 60)
    print("Парсер организаций для покупателя квартиры (Тюмень)")
    print("=" * 60)

    # 1. Геокодирование
    lat, lon = geocode_address(ADDRESS)

    # 2. Проверка источника
    if SOURCE == "2gis":
        if not API_KEY_2GIS:
            print("[ERROR] Для 2GIS нужно указать API_KEY_2GIS (получить на https://dev.2gis.com/)")
            print("[INFO] Переключаемся на OSM...")
            source = "osm"
        else:
            source = "2gis"
    else:
        source = "osm"

    # 3. Сбор данных
    all_results = []
    fetch_func = fetch_2gis_category if source == "2gis" else fetch_osm_category

    for cat_name, cat_config in CATEGORIES.items():
        if source == "2gis":
            results = fetch_2gis_category(lat, lon, RADIUS_METERS, cat_name, cat_config, API_KEY_2GIS)
        else:
            results = fetch_osm_category(lat, lon, RADIUS_METERS, cat_name, cat_config)
        all_results.extend(results)
        time.sleep(DELAY_SECONDS)

    if not all_results:
        print("[WARN] Ничего не найдено. Попробуйте увеличить радиус или сменить источник.")
        sys.exit(0)

    # 4. DataFrame
    df = pd.DataFrame(all_results)
    df = df.sort_values(["category", "distance_m"])

    # 5. Сохранение CSV
    csv_filename = "tyumen_poi.csv"
    df.to_csv(csv_filename, index=False, encoding="utf-8-sig")
    print(f"[CSV] Данные сохранены: {csv_filename} ({len(df)} записей)")

    # 6. Краткая статистика
    print("\n[STAT] Статистика по категориям:")
    stats = df.groupby("category").agg(
        count=("name", "count"),
        nearest_m=("distance_m", "min")
    ).sort_values("count", ascending=False)
    print(stats.to_string())

    # 7. Топ-3 ближайших по каждой категории
    print("\n[TOP] Ближайшие объекты по категориям:")
    for cat in df["category"].unique():
        top = df[df["category"] == cat].nsmallest(3, "distance_m")
        print(f"\n{cat}:")
        for _, r in top.iterrows():
            print(f"  • {r['name']} — {r['distance_m']} м ({r['address']})")

    # 8. Карта
    build_map(lat, lon, df, "map.html")
    print("\n[DONE] Готово! Откройте map.html в браузере.")


if __name__ == "__main__":
    main()
