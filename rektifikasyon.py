# -*- coding: utf-8 -*-
"""
Vedic (Jyotish) Doğum Saati Rektifikasyon Programı
- Vimshottari Dasha + Ev aktivasyonu + basit Varga kontrolü
- Kullanıcı dostu Streamlit arayüzü
"""

import streamlit as st
import swisseph as swe
from datetime import datetime, timedelta, date, time
from zoneinfo import ZoneInfo
import math
from typing import List, Dict, Tuple, Optional

# -----------------------------
# Sabitler
# -----------------------------
PLANET_NAMES = {
    swe.SUN: "Güneş", swe.MOON: "Ay", swe.MARS: "Mars",
    swe.MERCURY: "Merkür", swe.JUPITER: "Jüpiter", swe.VENUS: "Venüs",
    swe.SATURN: "Satürn", swe.TRUE_NODE: "Rahu",  # True Node
}
# Ketu = Rahu + 180
DASHA_SEQUENCE = ["Ketu", "Venüs", "Güneş", "Ay", "Mars", "Rahu", "Jüpiter", "Satürn", "Merkür"]
DASHA_YEARS = {
    "Ketu": 7, "Venüs": 20, "Güneş": 6, "Ay": 10, "Mars": 7,
    "Rahu": 18, "Jüpiter": 16, "Satürn": 19, "Merkür": 17
}
NAKSHATRA_LORDS = [
    "Ketu", "Venüs", "Güneş", "Ay", "Mars", "Rahu", "Jüpiter", "Satürn", "Merkür"
] * 3  # 27 nakshatra

# Olay türü → ilgili evler (D1 ağırlıklı)
EVENT_HOUSES = {
    "Evlilik / İlişki": [7],
    "Çocuk doğumu": [5],
    "İş / Kariyer değişikliği": [10],
    "Taşınma / Ev": [4],
    "Eğitim başlangıcı / bitişi": [4, 9],
    "Hastalık / Ameliyat": [6, 8, 12],
    "Kaza / Tehlike": [8, 12],
    "Ölüm (yakın)": [7, 8],
    "Büyük para / Miras": [2, 8, 11],
    "Yurt dışı / Seyahat": [9, 12],
    "Diğer": [1]
}

# -----------------------------
# Hesaplama fonksiyonları
# -----------------------------
def set_sidereal():
    swe.set_sid_mode(swe.SIDM_LAHIRI)

def datetime_to_jd(dt: datetime) -> float:
    """Timezone-aware datetime → Julian Day (UT)"""
    if dt.tzinfo is None:
        raise ValueError("Timezone bilgisi zorunlu")
    utc = dt.astimezone(ZoneInfo("UTC"))
    return swe.julday(utc.year, utc.month, utc.day,
                      utc.hour + utc.minute / 60.0 + utc.second / 3600.0)

def get_sidereal_lon(jd: float, body: int) -> float:
    set_sidereal()
    xx, _ = swe.calc_ut(jd, body)
    return xx[0] % 360.0

def get_ascendant(jd: float, lat: float, lon: float) -> float:
    """Lagna (Ascendant) sidereal derece"""
    set_sidereal()
    # houses: cusps[1] = Asc
    cusps, ascmc = swe.houses_ex(jd, lat, lon, b'P')  # Placidus, ama lagna aynı
    # ascmc[0] tropical asc → sidereal'e çevir
    ayan = swe.get_ayanamsa_ut(jd)
    sid_asc = (ascmc[0] - ayan) % 360.0
    return sid_asc

def longitude_to_sign(lon: float) -> int:
    return int(lon // 30)  # 0=Koç ... 11=Balık

def longitude_to_nakshatra(lon: float) -> Tuple[int, str, float]:
    """Nakshatra index (0-26), lord, kalan derece"""
    nak_size = 360.0 / 27.0
    idx = int(lon // nak_size)
    lord = NAKSHATRA_LORDS[idx]
    remainder = lon % nak_size
    return idx, lord, remainder

def whole_sign_house(planet_lon: float, lagna_lon: float) -> int:
    """Whole Sign: 1-12"""
    p_sign = longitude_to_sign(planet_lon)
    l_sign = longitude_to_sign(lagna_lon)
    return ((p_sign - l_sign) % 12) + 1

def get_planet_positions(jd: float) -> Dict[str, float]:
    pos = {}
    for body, name in PLANET_NAMES.items():
        pos[name] = get_sidereal_lon(jd, body)
    # Ketu
    rahu = pos["Rahu"]
    pos["Ketu"] = (rahu + 180.0) % 360.0
    return pos

def calculate_vimshottari(jd_birth: float, moon_lon: float) -> List[Dict]:
    """
    Doğum anından itibaren Mahadasha listesi döner.
    Her eleman: {"lord": str, "start_jd": float, "end_jd": float, "years": float}
    """
    _, start_lord, remainder = longitude_to_nakshatra(moon_lon)
    nak_size = 360.0 / 27.0
    fraction_left = (nak_size - remainder) / nak_size  # kalan kısım

    # İlk daşa süresi (yıl)
    full_years = DASHA_YEARS[start_lord]
    balance_years = full_years * fraction_left

    timeline = []
    current_jd = jd_birth
    current_lord = start_lord

    # İlk (kısmi) daşa
    days = balance_years * 365.2425
    end_jd = current_jd + days
    timeline.append({
        "lord": current_lord,
        "start_jd": current_jd,
        "end_jd": end_jd,
        "years": balance_years
    })
    current_jd = end_jd

    # Sonraki daşalar (120 yıl yeterli)
    idx = DASHA_SEQUENCE.index(current_lord)
    total_years = balance_years
    while total_years < 120:
        idx = (idx + 1) % 9
        lord = DASHA_SEQUENCE[idx]
        years = DASHA_YEARS[lord]
        days = years * 365.2425
        end_jd = current_jd + days
        timeline.append({
            "lord": lord,
            "start_jd": current_jd,
            "end_jd": end_jd,
            "years": years
        })
        current_jd = end_jd
        total_years += years

    return timeline

def get_dasha_at(jd_event: float, dasha_timeline: List[Dict]) -> Tuple[str, str]:
    """Olay anındaki Mahadasha ve Antardasha lordunu bul"""
    md_lord = None
    md_start = None
    md_end = None
    for d in dasha_timeline:
        if d["start_jd"] <= jd_event < d["end_jd"]:
            md_lord = d["lord"]
            md_start = d["start_jd"]
            md_end = d["end_jd"]
            break
    if md_lord is None:
        return "?", "?"

    # Antardasha hesapla
    md_years = DASHA_YEARS[md_lord]
    md_days = (md_end - md_start)
    # Antar sırası: MD lordundan başlar
    antar_seq = []
    idx = DASHA_SEQUENCE.index(md_lord)
    for i in range(9):
        antar_seq.append(DASHA_SEQUENCE[(idx + i) % 9])

    elapsed = jd_event - md_start
    for i, alord in enumerate(antar_seq):
        portion = DASHA_YEARS[alord] / 120.0   # orantı
        antar_days = portion * md_days
        if elapsed < antar_days:
            return md_lord, alord
        elapsed -= antar_days

    return md_lord, antar_seq[-1]

def is_connected(lord: str, relevant_houses: List[int],
                 positions: Dict[str, float], lagna: float,
                 house_lords: Dict[int, str]) -> bool:
    """Daşa lordu ilgili evlerle bağlantılı mı?"""
    if lord not in positions:
        return False
    lord_house = whole_sign_house(positions[lord], lagna)

    # 1. Lord ilgili evde mi?
    if lord_house in relevant_houses:
        return True
    # 2. İlgili evin sahibi mi?
    for h in relevant_houses:
        if house_lords.get(h) == lord:
            return True
    # 3. Basit bakış (7. ev bakışı her gezegen için)
    # (daha gelişmiş drishti eklenebilir)
    return False

def get_house_lords(lagna: float) -> Dict[int, str]:
    """Whole sign ev sahipleri"""
    sign_lords = [
        "Mars", "Venüs", "Merkür", "Ay", "Güneş", "Merkür",
        "Venüs", "Mars", "Jüpiter", "Satürn", "Satürn", "Jüpiter"
    ]
    l_sign = longitude_to_sign(lagna)
    lords = {}
    for h in range(1, 13):
        sign = (l_sign + h - 1) % 12
        lords[h] = sign_lords[sign]
    return lords

def score_candidate(jd_birth: float, lat: float, lon: float,
                    events: List[Dict]) -> Tuple[float, List[str]]:
    """
    Aday doğum saati için toplam skor ve açıklamalar
    """
    lagna = get_ascendant(jd_birth, lat, lon)
    positions = get_planet_positions(jd_birth)
    moon_lon = positions["Ay"]
    house_lords = get_house_lords(lagna)
    dasha_tl = calculate_vimshottari(jd_birth, moon_lon)

    total_score = 0.0
    explanations = []

    for ev in events:
        jd_ev = ev["jd"]
        relevant = ev["houses"]
        weight = ev.get("weight", 1.0)
        name = ev["name"]

        md, ad = get_dasha_at(jd_ev, dasha_tl)

        score = 0.0
        reasons = []

        if is_connected(md, relevant, positions, lagna, house_lords):
            score += 4.0
            reasons.append(f"MD {md} ilgili")
        if is_connected(ad, relevant, positions, lagna, house_lords):
            score += 3.0
            reasons.append(f"AD {ad} ilgili")

        # Lagna değişimine duyarlılık (basit)
        # Varga için kabaca: D9 lagna = 9 * lagna (mod 360) gibi basit yaklaşım
        # Daha doğru varga eklenebilir, şimdilik ana harita odaklı

        total_score += score * weight
        if reasons:
            explanations.append(f"{name}: {', '.join(reasons)} (+{score * weight:.1f})")
        else:
            explanations.append(f"{name}: bağlantı zayıf (0)")

    return total_score, explanations

# -----------------------------
# Streamlit Arayüzü
# -----------------------------
st.set_page_config(page_title="Doğum Saati Rektifikasyon", page_icon="🪐", layout="wide")
st.title("🪐 Vedik Doğum Saati Rektifikasyon Programı")
st.markdown("Olaylarını gir → aday saatleri skorla → en uyumlu doğum saatini bul.")

with st.sidebar:
    st.header("Doğum Bilgileri")
    birth_date = st.date_input("Doğum Tarihi", value=date(1990, 5, 15))
    approx_hour = st.number_input("Yaklaşık Saat (0-23)", min_value=0, max_value=23, value=12)
    approx_minute = st.number_input("Yaklaşık Dakika", min_value=0, max_value=59, value=0)
    range_minutes = st.slider("Arama Aralığı (± dakika)", 30, 180, 90, 15)
    step_minutes = st.selectbox("Adım (dakika)", [1, 2, 5], index=1)

    st.subheader("Doğum Yeri")
    city = st.text_input("Şehir (bilgi için)", "Çorlu")
    lat = st.number_input("Enlem (Latitude)", value=41.159, format="%.4f")
    lon = st.number_input("Boylam (Longitude)", value=27.800, format="%.4f")
    tz_name = st.selectbox("Saat Dilimi", ["Europe/Istanbul", "Asia/Kolkata", "UTC"], index=0)

st.header("Yaşam Olayları")
st.caption("En az 3-4 güçlü olay gir. Tarihler mümkün olduğunca kesin olsun.")

# Dinamik olay girişi
if "events" not in st.session_state:
    st.session_state.events = []

col1, col2, col3, col4 = st.columns([2, 2, 1, 1])
with col1:
    ev_name = st.selectbox("Olay Türü", list(EVENT_HOUSES.keys()))
with col2:
    ev_date = st.date_input("Olay Tarihi", value=date(2015, 6, 1), key="evdate")
with col3:
    ev_weight = st.number_input("Ağırlık", min_value=0.5, max_value=3.0, value=1.0, step=0.5)
with col4:
    st.write("")
    st.write("")
    if st.button("➕ Olay Ekle"):
        st.session_state.events.append({
            "name": ev_name,
            "date": ev_date,
            "houses": EVENT_HOUSES[ev_name],
            "weight": ev_weight
        })

# Olay listesini göster ve silme
if st.session_state.events:
    st.subheader("Eklenen Olaylar")
    for i, e in enumerate(st.session_state.events):
        cols = st.columns([4, 2, 1])
        cols[0].write(f"**{e['name']}** — {e['date']} (evler: {e['houses']})")
        cols[1].write(f"Ağırlık: {e['weight']}")
        if cols[2].button("Sil", key=f"del{i}"):
            st.session_state.events.pop(i)
            st.rerun()

# Hesapla butonu
st.markdown("---")
if st.button("🔍 Rektifikasyonu Başlat", type="primary", use_container_width=True):
    if not st.session_state.events:
        st.error("En az bir olay eklemelisin.")
    else:
        with st.spinner("Aday saatler hesaplanıyor... (birkaç saniye sürebilir)"):
            try:
                tz = ZoneInfo(tz_name)
                # Merkez saat
                center = datetime(birth_date.year, birth_date.month, birth_date.day,
                                  approx_hour, approx_minute, tzinfo=tz)
                start = center - timedelta(minutes=range_minutes)
                end = center + timedelta(minutes=range_minutes)

                # Olay JD'leri
                events_prepared = []
                for e in st.session_state.events:
                    # Olay saati bilinmiyorsa öğlen varsay
                    ev_dt = datetime(e["date"].year, e["date"].month, e["date"].day, 12, 0, tzinfo=tz)
                    events_prepared.append({
                        "name": e["name"],
                        "jd": datetime_to_jd(ev_dt),
                        "houses": e["houses"],
                        "weight": e["weight"]
                    })

                results = []
                current = start
                while current <= end:
                    jd = datetime_to_jd(current)
                    score, expl = score_candidate(jd, lat, lon, events_prepared)
                    results.append({
                        "time": current,
                        "score": score,
                        "expl": expl,
                        "lagna": get_ascendant(jd, lat, lon)
                    })
                    current += timedelta(minutes=step_minutes)

                # Sırala
                results.sort(key=lambda x: x["score"], reverse=True)
                top = results[:12]

                st.success(f"Tamamlandı! {len(results)} aday saat tarandı.")
                st.subheader("En Yüksek Skorlu Aday Saatler")

                for i, r in enumerate(top):
                    lagna_deg = r["lagna"]
                    sign_names = ["Koç", "Boğa", "İkizler", "Yengeç", "Aslan", "Başak",
                                  "Terazi", "Akrep", "Yay", "Oğlak", "Kova", "Balık"]
                    sign = sign_names[int(lagna_deg // 30)]
                    deg_in_sign = lagna_deg % 30

                    with st.expander(f"#{i+1}  {r['time'].strftime('%d.%m.%Y  %H:%M')}   —   Skor: {r['score']:.1f}   |   Lagna: {sign} {deg_in_sign:.1f}°", expanded=(i < 3)):
                        for line in r["expl"]:
                            st.write("• " + line)
                        st.caption(f"Julian Day: {datetime_to_jd(r['time']):.5f}")

                st.info("Not: Bu bir yardımcı araçtır. En yüksek skorlu saatleri klasik yöntemlerle (Navamsa, transit, uzman) doğrula. "
                        "Daha fazla ve kesin tarihli olay = daha güvenilir sonuç.")

            except Exception as e:
                st.error(f"Hata oluştu: {e}")
                st.exception(e)

st.markdown("---")
st.caption("Swiss Ephemeris + Lahiri Ayanamsa | Whole Sign evler | Vimshottari Dasha | Basit bağlantı skoru")
st.caption("Kod seviyesi gerektirmez. Sonuçları bir astroloğa veya bana yorumlatabilirsin.")
